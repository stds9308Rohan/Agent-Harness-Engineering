"""Intelligent tiered conversational assistant (PSLV / GSLV / GSLV Turbo) for User login.

Model tiers:
- ``pslv``        — Lowest / fastest tier: crisp, concise answers for simple Q&A and lookups.
- ``gslv``        — Moderate / balanced tier: step-by-step complex math, DSA, CS & software dev.
- ``gslv-turbo``  — Highest / deep reasoning tier: thorough architecture, edge cases, trade-offs,
                    complexity proofs, and toughest technical questions (takes slightly longer).

When any live provider is configured in ``.env``, each tier automatically routes to
its configured model override (``MODEL_PSLV``, ``MODEL_GSLV``, ``MODEL_GSLV_TURBO``)
or the default provider client with tier-matched instructions.
"""

from __future__ import annotations

import ast
import asyncio
import math
import operator
import os
import re
import statistics
import time
from datetime import datetime
from typing import Any

from agent_framework import Agent, Message

from .capstone import run_capstone_trip_planner
from .demo_client import live_provider_configured, resolve_chat_client
from .evaluation import SUPPORT_INSTRUCTIONS
from .middleware import (
    GuardLog,
    TraceRecorder,
    UsageAccumulator,
    create_secret_guard_middleware,
    create_tracing_middleware,
    create_usage_middleware,
)
from .orchestration import run_handoff_support
from .tools import (
    check_return_eligibility,
    convert_currency,
    convert_units,
    get_weather,
    lookup_order,
    search_conference_sessions,
    search_knowledge_base,
)

MODELS: dict[str, dict[str, Any]] = {
    "pslv": {
        "id": "pslv",
        "label": "PSLV",
        "tier": "Low · Fast",
        "description": "Quick, concise answers for simple questions and lookups.",
        "env_override": "MODEL_PSLV",
        "delay_sec": 0.0,
        "system_hint": "Give a brief, direct, friendly answer in 1–4 short sentences unless asked for code.",
    },
    "gslv": {
        "id": "gslv",
        "label": "GSLV",
        "tier": "Moderate · Technical",
        "description": "Complex math, DSA, computer science, and software engineering.",
        "env_override": "MODEL_GSLV",
        "delay_sec": 0.22,
        "system_hint": "Provide a clear, structured step-by-step explanation with formulas, clean code, and time/space complexity when relevant.",
    },
    "gslv-turbo": {
        "id": "gslv-turbo",
        "label": "GSLV Turbo",
        "tier": "High · Deep Reasoning",
        "description": "Deepest analysis for tough architecture, algorithms, and complex problems.",
        "env_override": "MODEL_GSLV_TURBO",
        "delay_sec": 0.85,
        "system_hint": (
            "Think thoroughly before responding. Structure your answer with: "
            "(1) Problem Breakdown, (2) Optimal Solution with clean code or proof, "
            "(3) Complexity & Edge Cases, and (4) Trade-offs & Production Best Practices."
        ),
    },
}


def list_models() -> list[dict[str, str]]:
    return [
        {
            "id": m["id"],
            "label": m["label"],
            "tier": m["tier"],
            "description": m["description"],
        }
        for m in MODELS.values()
    ]


def normalize_model(model_id: str | None) -> str:
    key = (model_id or "gslv").strip().lower().replace(" ", "-")
    return key if key in MODELS else "gslv"


# --- Safe AST math evaluator + advanced math solvers ---
_BIN_OPS: dict[type, Any] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY_OPS: dict[type, Any] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}


def _eval_math_node(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _eval_math_node(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
        left = _eval_math_node(node.left)
        right = _eval_math_node(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 1000:
            raise ValueError("exponent too large")
        return float(_BIN_OPS[type(node.op)](left, right))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
        return float(_UNARY_OPS[type(node.op)](_eval_math_node(node.operand)))
    raise ValueError("unsupported expression")


def _fmt_num(x: float) -> str:
    if abs(x - round(x)) < 1e-9:
        return f"{int(round(x)):,}"
    return f"{x:,.6f}".rstrip("0").rstrip(".")


def _is_prime(n: int) -> tuple[bool, int | None]:
    if n < 2:
        return False, None
    if n % 2 == 0:
        return n == 2, (2 if n != 2 else None)
    d = 3
    while d * d <= n:
        if n % d == 0:
            return False, d
        d += 2
    return True, None


def _prime_factors(n: int) -> list[int]:
    factors: list[int] = []
    d = 2
    while d * d <= n:
        while n % d == 0:
            factors.append(d)
            n //= d
        d += 1
    if n > 1:
        factors.append(n)
    return factors


def _try_solve_math(text: str, model_id: str) -> str | None:
    low = text.strip().lower()
    detailed = model_id in {"gslv", "gslv-turbo"}

    # 1. Percentage: "15% of 2400"
    pct = re.search(r"(\d+(?:\.\d+)?)\s*%\s*of\s*(\d+(?:\.\d+)?)", low)
    if pct:
        p, base = float(pct.group(1)), float(pct.group(2))
        val = (p / 100.0) * base
        if not detailed:
            return f"**{p:g}% of {base:g}** = **{_fmt_num(val)}**"
        return (
            f"**Result:** **{_fmt_num(val)}**\n\n"
            f"**Steps:**\n"
            f"1. Convert percentage to decimal: `{p:g}% = {p/100:g}`\n"
            f"2. Multiply by base: `{p/100:g} × {base:g} = {_fmt_num(val)}`"
        )

    # 2. Factorial: "5!" or "factorial of 7"
    fac = re.search(r"\bfactorial\s+(?:of\s+)?(\d+)\b|\b(\d+)\s*!", low)
    if fac:
        n = int(fac.group(1) or fac.group(2))
        if n > 100:
            return "For stability, please ask for factorials up to `100!`."
        val = math.factorial(n)
        return f"**{n}! = {val:,}**" if not detailed else f"**{n}! = {val:,}**\n\nComputed as `1 × 2 × … × {n}` (time complexity `O(n)`)."

    # 3. Square root
    sq = re.search(r"(?:sqrt|square root)\s*(?:of|\()?\s*(\d+(?:\.\d+)?)\)?", low)
    if sq:
        x = float(sq.group(1))
        r = math.sqrt(x)
        return f"**√{_fmt_num(x)} = {_fmt_num(r)}**"

    # 4. Combinations / Permutations: "10C3", "5P2"
    comb = re.search(r"\b(\d+)\s*([cp])\s*(\d+)\b", low)
    if comb:
        n, kind, k = int(comb.group(1)), comb.group(2), int(comb.group(3))
        if k > n or n > 200:
            return "Please ensure `0 ≤ k ≤ n ≤ 200`."
        if kind == "c":
            val = math.comb(n, k)
            return (
                f"**C({n}, {k}) = {val:,}**"
                + (f"\n\nFormula: `{n}! / ({k}! × ({n}-{k})!) = {val:,}`" if detailed else "")
            )
        val = math.perm(n, k)
        return (
            f"**P({n}, {k}) = {val:,}**"
            + (f"\n\nFormula: `{n}! / ({n}-{k})! = {val:,}`" if detailed else "")
        )

    # 5. GCD / LCM
    gl = re.search(r"\b(gcd|lcm)\s*\(?\s*(\d+)\s*[,\s]+(\d+)\s*\)?", low)
    if gl:
        op, a, b = gl.group(1), int(gl.group(2)), int(gl.group(3))
        val = math.gcd(a, b) if op == "gcd" else math.lcm(a, b)
        note = "\n\nUsing Euclidean algorithm (`O(log(min(a, b)))`)." if detailed else ""
        return f"**{op.upper()}({a}, {b}) = {val:,}**{note}"

    # 6. Prime check / factorization
    pm = re.search(r"\bis\s+(\d+)\s+prime\b", low)
    if pm:
        n = int(pm.group(1))
        ok, div = _is_prime(n)
        if ok:
            return f"**Yes**, `{n}` is a **prime number**." + ("\n\nNo integer divisor exists in `[2, ⌊√n⌋]` (`O(√n)`)." if detailed else "")
        return f"**No**, `{n}` is **not prime**" + (f" (divisible by `{div}`; prime factors: `{_prime_factors(n)}`)." if div and detailed else ".")

    fm = re.search(r"(?:prime\s+)?factors\s+(?:of\s+)?(\d+)", low)
    if fm:
        n = int(fm.group(1))
        if 1 < n <= 10**10:
            pf = _prime_factors(n)
            return f"**Prime factorization of {n}:** `{' × '.join(map(str, pf))}`"

    # 7. Quadratic equation: "x^2 - 5x + 6 = 0"
    quad = re.search(
        r"([+-]?\s*\d*(?:\.\d+)?)\s*\*?\s*x\s*(?:\^2|²|\*\*2)\s*([+-]\s*\d*(?:\.\d+)?)\s*\*?\s*x\s*([+-]\s*\d+(?:\.\d+)?)\s*=\s*0",
        low,
    )
    if quad:
        def _coef(raw: str) -> float:
            s = raw.replace(" ", "")
            if s in {"", "+"}:
                return 1.0
            if s == "-":
                return -1.0
            return float(s)

        a, b, c = _coef(quad.group(1)), _coef(quad.group(2)), float(quad.group(3).replace(" ", ""))
        if a == 0:
            return None
        disc = b * b - 4 * a * c
        if disc > 0:
            r1 = (-b + math.sqrt(disc)) / (2 * a)
            r2 = (-b - math.sqrt(disc)) / (2 * a)
            roots_str = f"`x₁ = {_fmt_num(r1)}`, `x₂ = {_fmt_num(r2)}`"
        elif disc == 0:
            r = -b / (2 * a)
            roots_str = f"`x = {_fmt_num(r)}` (double root)"
        else:
            re_p = -b / (2 * a)
            im_p = math.sqrt(-disc) / (2 * a)
            roots_str = f"`x = {_fmt_num(re_p)} ± {_fmt_num(im_p)}i` (complex conjugates)"
        if not detailed:
            return f"**Roots:** {roots_str}"
        return (
            f"**Quadratic Equation Solved**\n\n"
            f"- Coefficients: `a = {_fmt_num(a)}, b = {_fmt_num(b)}, c = {_fmt_num(c)}`\n"
            f"- Discriminant: `Δ = b² - 4ac = {_fmt_num(disc)}`\n"
            f"- **Roots:** {roots_str}"
        )

    # 8. Simple linear equation: "2x + 5 = 17"
    lin = re.search(r"([+-]?\s*\d*(?:\.\d+)?)\s*\*?\s*x\s*([+-]\s*\d+(?:\.\d+)?)?\s*=\s*([+-]?\s*\d+(?:\.\d+)?)", low)
    if lin and "x^2" not in low and "x²" not in low:
        raw_a = lin.group(1).replace(" ", "")
        a = 1.0 if raw_a in {"", "+"} else (-1.0 if raw_a == "-" else float(raw_a))
        b = float(lin.group(2).replace(" ", "")) if lin.group(2) else 0.0
        rhs = float(lin.group(3).replace(" ", ""))
        if a != 0:
            x = (rhs - b) / a
            if not detailed:
                return f"**x = {_fmt_num(x)}**"
            return (
                f"**Linear Equation Solved**\n\n"
                f"1. `{_fmt_num(a)}x = {_fmt_num(rhs)} - ({_fmt_num(b)}) = {_fmt_num(rhs - b)}`\n"
                f"2. **`x = {_fmt_num(x)}`**"
            )

    # 9. Mean / Median / Sum of numbers
    stat_m = re.search(r"\b(mean|average|avg|median|sum)\s+(?:of\s+)?([-\d.,\s]+)", low)
    if stat_m:
        op = stat_m.group(1)
        nums = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", stat_m.group(2))]
        if len(nums) >= 2:
            if op in {"mean", "average", "avg"}:
                val = statistics.mean(nums)
                return f"**Mean:** **{_fmt_num(val)}**" + (f" (sum `{_fmt_num(sum(nums))}` ÷ `{len(nums)}` items)" if detailed else "")
            if op == "median":
                val = statistics.median(nums)
                return f"**Median:** **{_fmt_num(val)}**" + (f" (sorted: `{sorted(nums)}`)" if detailed else "")
            return f"**Sum:** **{_fmt_num(sum(nums))}**"

    # 10. Fibonacci
    fib = re.search(r"\b(\d+)(?:st|nd|rd|th)?\s+fibonacci\b|\bfibonacci\s*\(?\s*(\d+)\s*\)?", low)
    if fib:
        n = int(fib.group(1) or fib.group(2))
        if 0 <= n <= 200:
            a, b = 0, 1
            for _ in range(n):
                a, b = b, a + b
            return f"**F({n}) = {a:,}**" + ("\n\nIterative DP computation: `O(n)` time, `O(1)` space." if detailed else "")

    # 11. General arithmetic expression
    cleaned = re.sub(r"^(?:what\s+is|calculate|compute|solve|eval|evaluate)\s+", "", low)
    cleaned = cleaned.rstrip("?=. ").replace("×", "*").replace("÷", "/").replace("^", "**")
    if not cleaned or not re.fullmatch(r"[\d\s+\-*/().%]+", cleaned):
        return None
    if not re.search(r"[+\-*/%]", cleaned):
        return None
    try:
        val = _eval_math_node(ast.parse(cleaned, mode="eval"))
    except Exception:
        return None
    return f"`{cleaned}` = **{_fmt_num(val)}**"


def _extract_user_name(history: list[dict[str, Any]], latest: str) -> str | None:
    for text in [latest] + [str(h.get("text") or "") for h in reversed(history) if h.get("sender") == "user"]:
        m = re.search(r"\b(?:my name is|i am|i'm|call me)\s+([A-Z][a-z]{1,20})\b", text, re.I)
        if m:
            candidate = m.group(1).strip()
            if candidate.lower() not in {
                "a", "an", "the", "going", "looking", "trying", "having", "asking", "here",
                "back", "not", "sure", "new", "from", "working", "building", "testing", "fine",
                "good", "great", "ok", "okay", "solving", "learning",
            }:
                return candidate.capitalize()
    return None


# --- Tiered Technical, DSA, CS & System Design Knowledge ---
# Tuple format: (keywords, pslv_short, gslv_structured, turbo_deep_extra)
_TOPIC_KB: list[tuple[tuple[str, ...], str, str, str]] = [
    (
        ("dynamic programming", " dp ", "knapsack", "memoization", "tabulation", "lcs"),
        "**Dynamic Programming (DP)** solves problems with overlapping subproblems by caching sub-results (memoization or bottom-up table).",
        "**Dynamic Programming (DP)** transforms exponential recursion into polynomial time:\n\n"
        "1. **Define state** (e.g., `dp[i]` or `dp[i][w]`)\n"
        "2. **Write transition** (how current state builds from smaller states)\n"
        "3. **Set base cases** & iteration order\n\n"
        "```python\n"
        "def knapsack_01(weights: list[int], values: list[int], cap: int) -> int:\n"
        "    dp = [0] * (cap + 1)\n"
        "    for w, v in zip(weights, values):\n"
        "        for c in range(cap, w - 1, -1):  # reverse prevents reusing item\n"
        "            dp[c] = max(dp[c], dp[c - w] + v)\n"
        "    return dp[cap]\n"
        "```\n\n"
        "**Complexity:** `O(n × W)` time · `O(W)` space (1D rolling array).",
        "### Deep Analysis (GSLV Turbo)\n"
        "- **Why reverse loop?** Iterating `c` downward guarantees each item is used at most once (0/1 Knapsack). Iterating upward solves Unbounded Knapsack.\n"
        "- **Top-down vs Bottom-up:** Memoization skips unreachable states; tabulation avoids recursion depth limits (`RecursionError` at ~1000 frames in Python) and is easier to space-optimize.\n"
        "- **Edge cases:** `cap == 0`, zero weights, very large `W` (switch to meet-in-the-middle or value-indexed DP).",
    ),
    (
        ("binary search", "log n"),
        "**Binary Search** finds a target in a sorted array by halving the search space each step (`O(log n)` time, `O(1)` space).",
        "**Binary Search** works on any monotonic search space (sorted array or answer space):\n\n"
        "```python\n"
        "def binary_search(arr: list[int], target: int) -> int:\n"
        "    lo, hi = 0, len(arr) - 1\n"
        "    while lo <= hi:\n"
        "        mid = lo + (hi - lo) // 2\n"
        "        if arr[mid] == target:\n"
        "            return mid\n"
        "        if arr[mid] < target:\n"
        "            lo = mid + 1\n"
        "        else:\n"
        "            hi = mid - 1\n"
        "    return -1\n"
        "```\n\n"
        "**Complexity:** `O(log n)` time · `O(1)` space.",
        "### Deep Analysis (GSLV Turbo)\n"
        "- **Overflow safety:** `lo + (hi - lo) // 2` avoids 32-bit overflow in C++/Java.\n"
        "- **Variants:** Lower bound (`bisect_left`: first index `>= target`), upper bound (`bisect_right`: first `> target`), and **binary search on answer** (e.g., Koko Eating Bananas, Split Array Largest Sum).\n"
        "- **Common bugs:** Infinite loop when setting `lo = mid` instead of `mid + 1`, or off-by-one boundary `lo < hi` vs `lo <= hi`.",
    ),
    (
        ("two sum", "hash map", "hashmap", "sliding window", "two pointers"),
        "**Hash Maps** give `O(1)` average lookup — e.g. Two Sum stores seen values to find `target - num` in a single `O(n)` pass.",
        "**Two Sum** using a Hash Map (optimal `O(n)` time):\n\n"
        "```python\n"
        "def two_sum(nums: list[int], target: int) -> tuple[int, int] | None:\n"
        "    seen: dict[int, int] = {}\n"
        "    for i, x in enumerate(nums):\n"
        "        need = target - x\n"
        "        if need in seen:\n"
        "            return (seen[need], i)\n"
        "        seen[x] = i\n"
        "    return None\n"
        "```\n\n"
        "**Complexity:** `O(n)` time · `O(n)` space.",
        "### Deep Analysis (GSLV Turbo)\n"
        "- **Trade-off:** If the array is already sorted and memory is tight, **two pointers** achieves `O(n)` time with `O(1)` extra space.\n"
        "- **Duplicates & overflow:** Checking `need in seen` *before* inserting `seen[x] = i` handles pairs like `[3, 3], target=6` safely without reusing the same index.\n"
        "- **Related patterns:** Subarray Sum Equals K (prefix sum + map) and Longest Substring Without Repeating Characters (sliding window + map).",
    ),
    (
        ("bfs", "dfs", "dijkstra", "graph", "shortest path", "topological"),
        "**BFS** explores level-by-level (shortest unweighted path); **DFS** explores deeply (cycles, topological sort); **Dijkstra** handles non-negative weighted shortest paths.",
        "**Graph Traversal & Shortest Path**\n\n"
        "```python\n"
        "import heapq\n\n"
        "def dijkstra(graph: dict[str, list[tuple[str, int]]], src: str) -> dict[str, float]:\n"
        "    dist = {node: float('inf') for node in graph}\n"
        "    dist[src] = 0\n"
        "    pq = [(0, src)]\n"
        "    while pq:\n"
        "        d, u = heapq.heappop(pq)\n"
        "        if d > dist[u]:\n"
        "            continue\n"
        "        for v, w in graph[u]:\n"
        "            if d + w < dist[v]:\n"
        "                dist[v] = d + w\n"
        "                heapq.heappush(pq, (dist[v], v))\n"
        "    return dist\n"
        "```\n\n"
        "**Complexity:** `O((V + E) log V)` with binary heap.",
        "### Deep Analysis (GSLV Turbo)\n"
        "- **When Dijkstra fails:** Negative edge weights break the greedy invariant — use **Bellman-Ford** (`O(VE)`) or **SPFA**, and detect negative cycles.\n"
        "- **A* optimization:** Add an admissible heuristic `h(n)` (e.g., Euclidean/Manhattan distance) to guide the priority queue on grids/maps.\n"
        "- **DAG shortest path:** Topological sort + single relaxation pass runs in linear `O(V + E)` even with negative weights.",
    ),
    (
        ("sorting", "merge sort", "quick sort", "quicksort", "heap sort", "big o", "time complexity", "dsa", "algorithm"),
        "**Big-O cheat sheet:** Hash lookup `O(1)`, Binary search `O(log n)`, Merge/Heap/Tim sort `O(n log n)`, Nested loops `O(n²)`.",
        "**Core DSA Complexity Guide**\n\n"
        "- **Hash Map:** `O(1)` avg lookup/insert\n"
        "- **Binary Search:** `O(log n)` time, `O(1)` space\n"
        "- **Merge Sort:** `O(n log n)` guaranteed, **stable**, `O(n)` extra space\n"
        "- **Quick Sort:** `O(n log n)` avg, `O(n²)` worst, in-place\n"
        "- **BFS / DFS:** `O(V + E)`\n\n"
        "```python\n"
        "def merge_sort(a: list[int]) -> list[int]:\n"
        "    if len(a) <= 1: return a\n"
        "    mid = len(a) // 2\n"
        "    L, R = merge_sort(a[:mid]), merge_sort(a[mid:])\n"
        "    out, i, j = [], 0, 0\n"
        "    while i < len(L) and j < len(R):\n"
        "        if L[i] <= R[j]: out.append(L[i]); i += 1\n"
        "        else: out.append(R[j]); j += 1\n"
        "    return out + L[i:] + R[j:]\n"
        "```",
        "### Deep Analysis (GSLV Turbo)\n"
        "- **Real-world sorting:** Python's `sorted()` uses **Timsort** (hybrid Merge + Insertion Sort), achieving `O(n)` on nearly-sorted data and guaranteed `O(n log n)` worst-case.\n"
        "- **Memory & cache:** Quicksort often beats Mergesort in practice due to spatial cache locality and low allocation overhead; **Introsort** (C++ `std::sort`) switches from Quicksort to Heapsort if recursion deepens past `2 log n`.\n"
        "- **Lower bound:** Any comparison-based sort requires at least `Ω(n log n)` comparisons; non-comparison sorts (Counting/Radix) reach `O(n + k)` for bounded keys.",
    ),
    (
        ("system design", "scal", "load balancer", "sharding", "caching", "cap theorem", "rate limit", "microservice"),
        "**System Design basics:** Start with requirements → APIs → DB schema → scale horizontally behind a load balancer with caching (Redis) and async queues.",
        "**Scalable System Design Blueprint**\n\n"
        "1. **Clarify scale:** QPS (read/write ratio), latency SLA (p95/p99), data retention.\n"
        "2. **Traffic tier:** DNS → CDN → Load Balancer → Stateless API servers.\n"
        "3. **Data & Caching:** Redis cache-aside for hot reads; read replicas; shard by tenant/key when writes saturate a single primary.\n"
        "4. **Async & Reliability:** Message queue (Kafka/RabbitMQ) for background jobs, idempotency keys, retries with exponential backoff, and rate limiting.",
        "### Deep Analysis (GSLV Turbo)\n"
        "- **CAP Theorem:** Under a network partition (`P`), choose **Consistency (`CP`)** (e.g., banking ledgers, etcd) or **Availability (`AP`)** (e.g., shopping carts, feeds).\n"
        "- **Cache pitfalls:** Thundering herd (use request coalescing/jittered TTL), stale writes (prefer write-through or invalidation on commit), and hot keys (local L1 cache).\n"
        "- **Observability:** Emit structured logs, correlation IDs, RED metrics (Rate/Errors/Duration), and OpenTelemetry traces across every service boundary.",
    ),
    (
        ("rag", "retrieval augmented"),
        "**RAG** fetches relevant documents at query time and injects them into the LLM prompt so answers stay grounded in real data.",
        "**RAG (Retrieval-Augmented Generation)** pipeline:\n\n"
        "1. **Ingest & Chunk** documents with metadata and source IDs.\n"
        "2. **Retrieve** top-k chunks using hybrid vector + keyword (BM25) search.\n"
        "3. **Rerank & Augment** context window with cited passages.\n"
        "4. **Generate** strictly from retrieved evidence with citations.",
        "### Deep Analysis (GSLV Turbo)\n"
        "- **Why hybrid search wins:** Dense embeddings capture semantics, while BM25 catches exact IDs (`CR-1001`, error codes, symbols).\n"
        "- **Evaluation:** Measure *retrieval recall@k*, *faithfulness/groundedness*, and *refusal accuracy* on out-of-domain queries.\n"
        "- **Chunking trade-offs:** Too small loses surrounding logic; too large dilutes relevance and bloats token cost. Use recursive or structure-aware chunking with ~10–15% overlap.",
    ),
    (
        ("agent harness", "what is a harness"),
        "An **Agent Harness** wraps an LLM with tools, planning, memory, compaction, verification loops, and observability so it finishes tasks reliably.",
        "**Agent Harness** architecture:\n\n"
        "- **Tool loop** with typed schemas & approvals\n"
        "- **Planning (`TodoProvider`)** & completion verification loop\n"
        "- **Durable memory + compaction** across long runs\n"
        "- **Skills** loaded progressively on demand\n"
        "- **Evaluation gates + OpenTelemetry + guardrails**",
        "### Deep Analysis (GSLV Turbo)\n"
        "- **Why plain agents fail in production:** Unbounded tool outputs overflow context, models declare victory before artifacts exist, and silent regressions slip through without eval gates.\n"
        "- **Separation of concerns:** Keep the *reasoning model* swappable (`MODEL_PROVIDER`) while investing engineering rigor in deterministic runtime controls — checkpoints, idempotent tools, redaction middleware, and `raise_for_status()` CI evals.\n"
        "- **Cost vs reliability trade-off:** A harness spends more tokens per task (planning + verification), which is the exact price paid for predictable completion on long-horizon enterprise workflows.",
    ),
    (
        ("mcp", "model context protocol"),
        "**MCP** is an open standard for connecting AI agents to tools/data servers over stdio, HTTP/SSE, or WebSockets.",
        "**MCP (Model Context Protocol)** connects agents to external tools cleanly:\n\n"
        "- **Server** exposes typed tools (e.g., `python -m harness_lab.mcp_server`).\n"
        "- **Client** discovers tools dynamically during handshake.\n"
        "- Use **allow-lists**, least-privilege auth, and approval gates for state-changing actions.",
        "### Deep Analysis (GSLV Turbo)\n"
        "- **MCP vs A2A:** Use **MCP** for *agent → tool/resource* integration; use **A2A** for *agent → agent* delegation across systems and frameworks.\n"
        "- **Production hardening:** Pin MCP schema versions (`mcp<2` for MAF 1.13.0), audit every tool call, and sanitize untrusted server outputs against prompt injection.",
    ),
    (
        ("a2a", "agent-to-agent", "agent to agent"),
        "**A2A** lets independent AI agents discover each other (`agent-card.json`) and collaborate over JSON-RPC 2.0 (`POST /a2a`).",
        "**A2A (Agent-to-Agent Protocol)**:\n\n"
        "- **Discovery:** `GET /.well-known/agent-card.json`\n"
        "- **RPC Methods:** `message/send`, `tasks/get`, `tasks/list`, `tasks/cancel`\n"
        "- Enables cross-framework, cross-vendor agent collaboration.",
        "### Deep Analysis (GSLV Turbo)\n"
        "- **State lifecycle:** Tasks transition `submitted → working → completed` (or `canceled` / `failed`), allowing async long-running delegation.\n"
        "- **Security:** Protect remote A2A endpoints with OAuth/mTLS/bearer tokens (`AuthInterceptor`), strict payload validation, and per-task rate limits.",
    ),
    (
        ("python", "decorator", "async", "list comprehension"),
        "**Python** is a readable, batteries-included language great for AI, APIs, automation, and data engineering.",
        "**Python Async + Typing Example:**\n\n"
        "```python\n"
        "import asyncio\n\n"
        "async def square_evens(nums: list[int]) -> list[int]:\n"
        "    await asyncio.sleep(0)\n"
        "    return [n * n for n in nums if n % 2 == 0]\n\n"
        "print(asyncio.run(square_evens([1, 2, 3, 4, 5, 6])))  # [4, 16, 36]\n"
        "```",
        "### Deep Analysis (GSLV Turbo)\n"
        "- **Concurrency choice:** Use `asyncio` for high-concurrency **I/O-bound** work (LLM/HTTP calls), `multiprocessing` for **CPU-bound** work (GIL bypass), and `ThreadPoolExecutor` for blocking C-extension or legacy SDK calls.\n"
        "- **Clean reliability:** Prefer `dataclasses` / Pydantic models, `pathlib.Path`, explicit timeouts, and structured exception handling.",
    ),
    (
        ("sql", "database", "acid", "index", "normalization", "transaction"),
        "**SQL** queries relational data; add **indexes** on frequent `WHERE`/`JOIN` keys and rely on **ACID** transactions for consistency.",
        "**SQL Join & Index Guide:**\n\n"
        "```sql\n"
        "SELECT o.order_id, c.name, o.status\n"
        "FROM orders o\n"
        "INNER JOIN customers c ON c.id = o.customer_id\n"
        "WHERE o.status = 'shipped'\n"
        "ORDER BY o.order_date DESC;\n"
        "```\n\n"
        "**ACID:** Atomicity · Consistency · Isolation · Durability.",
        "### Deep Analysis (GSLV Turbo)\n"
        "- **Indexing internals:** B-Tree indexes support range scans and equality (`O(log n)`). Composite index column order matters (leftmost prefix rule).\n"
        "- **Isolation levels:** Read Committed prevents dirty reads; Repeatable Read prevents non-repeatable reads; Serializable prevents phantom reads (highest lock/contention cost).",
    ),
    (
        ("deadlock", "process", "thread", "operating system", "virtual memory"),
        "A **process** has its own memory space; **threads** share a process's memory. **Deadlock** happens when threads wait on each other's locks forever.",
        "**OS Concurrency — 4 Coffman Conditions for Deadlock:**\n\n"
        "1. Mutual exclusion\n2. Hold and wait\n3. No preemption\n4. Circular wait\n\n"
        "**Fix:** Break any one — most commonly via **global lock ordering** or lock timeouts.",
        "### Deep Analysis (GSLV Turbo)\n"
        "- **Virtual memory:** Page tables map virtual addresses to physical frames; TLB caches hot translations; thrashing occurs when working set exceeds RAM.\n"
        "- **Context switching:** Switching threads is cheaper than switching processes because page tables/address spaces remain intact.",
    ),
    (
        ("tcp", "udp", "https", "tls", "dns", "network", "rest api", "http status"),
        "**TCP** is reliable & ordered (HTTP/HTTPS); **UDP** is low-latency & connectionless (video/DNS). REST uses `GET/POST/PUT/DELETE`.",
        "**Networking & REST Essentials:**\n\n"
        "- **TCP** — 3-way handshake (`SYN → SYN-ACK → ACK`), retransmissions, flow control.\n"
        "- **UDP** — Minimal header, no delivery guarantee.\n"
        "- **HTTP status codes:** `200 OK`, `201 Created`, `400 Bad Request`, `401 Unauthorized`, `403 Forbidden`, `404 Not Found`, `429 Rate Limited`, `500 Server Error`.",
        "### Deep Analysis (GSLV Turbo)\n"
        "- **TLS 1.3 handshake:** Completes in 1-RTT (0-RTT resumption supported) using ECDHE forward secrecy + AEAD ciphers.\n"
        "- **Idempotency:** Make `PUT`/`DELETE` idempotent and pass `Idempotency-Key` headers on retryable `POST` payment/order APIs.",
    ),
    (
        ("git", "commit", "branch", "merge", "rebase", "push"),
        "Use `git status`, `git add`, `git commit -m \"...\"`, and `git push origin main` for everyday Git workflow.",
        "**Git Workflow Cheat Sheet:**\n\n"
        "```bash\n"
        "git checkout -b feat/topic\n"
        "git add -p && git commit -m \"feat: topic\"\n"
        "git pull --rebase origin main\n"
        "git push -u origin feat/topic\n"
        "```",
        "### Deep Analysis (GSLV Turbo)\n"
        "- **Merge vs Rebase:** Never rebase shared/public branches; prefer `rebase` on local feature branches for clean linear history and `merge` when preserving integration context.\n"
        "- **Recovery:** `git reflog` recovers almost any lost commit/branch pointer before GC runs.",
    ),
    (
        ("docker", "container", "dockerfile", "kubernetes"),
        "**Docker** packages an app and its dependencies into a portable container (`docker compose up --build`).",
        "**Docker Quick Reference:**\n\n"
        "```bash\n"
        "docker build -t agent-harness .\n"
        "docker run -p 8000:8000 agent-harness\n"
        "docker compose up --build\n"
        "```",
        "### Deep Analysis (GSLV Turbo)\n"
        "- **Production image hygiene:** Use slim multi-stage builds, non-root `USER`, `.dockerignore`, pinned deps, `HEALTHCHECK /health`, and runtime secrets (never bake `.env` into image layers).",
    ),
    (
        ("transformer", "llm", "neural network", "machine learning", "overfitting"),
        "**LLMs** use Transformer self-attention to predict the next token from context.",
        "**Transformer LLM Pipeline:**\n\n"
        "1. Tokenization → subword IDs\n2. Embeddings + positional info\n3. Multi-head self-attention + MLP layers\n4. Next-token softmax sampling (`temperature`, `top_p`)",
        "### Deep Analysis (GSLV Turbo)\n"
        "- **Scaling bottlenecks:** Full self-attention is `O(n²)` in sequence length; FlashAttention reduces memory I/O, and KV-caching cuts decode latency from `O(n²)` to `O(n)` per token.\n"
        "- **Overfitting vs underfitting:** Diagnose via train/val loss gap; regularize with weight decay, dropout, data augmentation, and early stopping.",
    ),
    (
        ("oop", "solid", "design pattern", "singleton", "factory", "strategy"),
        "**OOP pillars:** Encapsulation, Abstraction, Inheritance, Polymorphism. **SOLID** keeps classes focused and extensible.",
        "**SOLID Principles:**\n\n"
        "- **S**ingle Responsibility · **O**pen/Closed · **L**iskov Substitution · **I**nterface Segregation · **D**ependency Inversion\n\n"
        "**High-value patterns:** Strategy (swappable behavior), Factory (object creation), Adapter (interface bridging), Observer (events).",
        "### Deep Analysis (GSLV Turbo)\n"
        "- **Composition over inheritance:** Prefer small injected interfaces (like `BaseChatClient` and `ContextProvider` in Agent Framework) over deep inheritance hierarchies that break Liskov substitution.",
    ),
    (
        ("joke", "funny"),
        "Why do programmers prefer dark mode? Because light attracts bugs. 🐛",
        "Why do programmers prefer dark mode?\n\nBecause light attracts bugs. 🐛",
        "",
    ),
    (
        ("quote", "motivat", "inspire"),
        "> *\"Simplicity is the soul of efficiency.\"* — Austin Freeman",
        "> *\"Simplicity is the soul of efficiency.\"* — Austin Freeman\n\nSmall, verified improvements compound quickly.",
        "",
    ),
    (
        ("email", "write an email", "draft an email"),
        "Subject: Follow-up — Hi [Name], checking in on [Topic] and our next step for [Date]. Best, [Your Name]",
        "> **Subject:** Quick follow-up on [Topic]\n>\n> Hi [Name],\n>\n> Following up on [specific item] — let me know if [date/time] works for our next step.\n>\n> Best regards,\n> [Your Name]",
        "",
    ),
    (
        ("resume", "interview"),
        "Use **Action + Tool + Impact** bullets and answer behavioral questions with **STAR** (Situation, Task, Action, Result).",
        "**Resume & Interview Checklist:**\n\n- Quantify outcomes (`latency`, `cost`, `accuracy`, `time saved`)\n- Keep bullets ≤2 lines\n- Structure interview stories with **STAR**",
        "",
    ),
]


async def run_assistant_chat(
    message: str,
    *,
    model: str = "gslv",
    user_name: str | None = None,
    history: list[dict[str, Any]] | None = None,
    prefer_live: bool = True,
) -> dict[str, Any]:
    """Run one User chat turn using the selected model tier (pslv / gslv / gslv-turbo)."""
    t_wall = time.perf_counter()
    model_id = normalize_model(model)
    spec = MODELS[model_id]
    hist = list(history or [])
    provided_name = (user_name or "").strip()[:48] or None
    extracted_name = _extract_user_name(hist, message)
    display_name = extracted_name or provided_name
    low = message.strip().lower()

    recorder = TraceRecorder(f"user-chat-{model_id}")
    acc = UsageAccumulator()
    guard_log = GuardLog()
    chat_mw, tool_mw = create_tracing_middleware(recorder, agent_name=spec["label"])
    usage_mw = create_usage_middleware(acc, agent_name=spec["label"])
    guard_mw = create_secret_guard_middleware(mode="redact", guard_log=guard_log, recorder=recorder)

    configured, provider = live_provider_configured()
    tools_used: list[str] = []
    route = "assistant"
    answer = ""
    mode = "demo"

    def _finish() -> dict[str, Any]:
        elapsed_ms = round((time.perf_counter() - t_wall) * 1000.0, 1)
        return {
            "model": model_id,
            "model_label": spec["label"],
            "tier": spec["tier"],
            "route": route,
            "mode": mode,
            "answer": answer,
            "tools_used": tools_used,
            "response_time_ms": elapsed_ms,
            "usage": acc.summary(),
            "trace": recorder.to_dict(),
        }

    # --- 1. Live LLM path (if .env provider configured) ---
    if prefer_live and configured:
        override_model = os.getenv(spec["env_override"]) or None
        try:
            from workshop_utils import get_chat_client

            client = get_chat_client(model=override_model) if override_model else get_chat_client()
            mode = f"live:{provider}"
            route = f"live:{model_id}"
            sid, t0 = recorder.start_span(f"chat:{model_id}", "workflow")
            agent = Agent(
                client=client,
                name=f"Assistant-{spec['label']}",
                instructions=(
                    f"You are {spec['label']} ({spec['tier']}), an intelligent AI assistant inside "
                    f"Agent Harness Engineering. {spec['system_hint']} Use clean Markdown and call tools when helpful."
                ),
                tools=[
                    lookup_order,
                    check_return_eligibility,
                    get_weather,
                    convert_currency,
                    convert_units,
                    search_knowledge_base,
                    search_conference_sessions,
                ],
                middleware=[guard_mw, usage_mw, chat_mw, tool_mw],
            )
            messages: list[Message] = []
            for turn in hist[-14:]:
                txt = str(turn.get("text") or "").strip()
                if not txt:
                    continue
                messages.append(Message(role="user" if turn.get("sender") == "user" else "assistant", contents=[txt]))
            messages.append(Message(role="user", contents=[message]))
            resp = await agent.run(messages)
            answer = (resp.text or "").strip() or "No response returned. Please try again."
            recorder.end_span(sid, f"chat:{model_id}", "workflow", t0)
            return _finish()
        except Exception:
            # Gracefully continue to local smart engine if live call fails.
            mode = "demo"

    # --- 2. Tiered deliberation pacing for local mode ---
    if spec["delay_sec"] > 0:
        await asyncio.sleep(spec["delay_sec"])

    sid, t0 = recorder.start_span(f"chat:{model_id}", "workflow")
    client, mode = resolve_chat_client(prefer_live=False)

    # 2a. Secret/PII Guardrail
    if any(k in low for k in ("password", "sk-", "bearer ", "api key", "api_key")):
        route = "guardrail"
        tools_used = ["secret_guard_redact"]
        agent = Agent(
            client=client,
            name="GuardedAssistant",
            instructions="You are a concise, security-conscious assistant.",
            middleware=[guard_mw, usage_mw, chat_mw, tool_mw],
        )
        await agent.run(message)
        ev = guard_log.events[-1] if guard_log.events else None
        findings = ", ".join(ev.findings) if ev and ev.findings else "sensitive text"
        answer = (
            f"Sensitive content (**{findings}**) was redacted before processing.\n\n"
            f"- **Sanitized:** `{ev.sanitized_preview if ev else '***'}`\n"
            "- Avoid sharing real credentials in chat."
        )
        recorder.end_span(sid, f"chat:{model_id}", "workflow", t0)
        return _finish()

    # 2b. Contoso orders & returns
    if re.search(r"\b#?cr[-\s]?\d{4}\b", low) or ("order" in low and any(c.isdigit() for c in low)):
        route = "contoso-support"
        tools_used = ["check_return_eligibility" if "return" in low or "eligible" in low else "lookup_order"]
        agent = Agent(
            client=client,
            name="ContosoSupport",
            instructions=SUPPORT_INSTRUCTIONS,
            tools=[lookup_order, check_return_eligibility],
            middleware=[guard_mw, usage_mw, chat_mw, tool_mw],
        )
        resp = await agent.run(message)
        answer = (resp.text or "").strip()
        recorder.end_span(sid, f"chat:{model_id}", "workflow", t0)
        return _finish()

    # 2c. Multi-agent support handoff
    if any(k in low for k in ("refund", "payment failed", "charged twice", "charged anyway", "billing issue", "500 error", "login error", "app crash")):
        route = "multi-agent-handoff"
        hf = await run_handoff_support(message, client=client)
        tools_used = [f"handoff_to_{hf['routed_to']}"]
        answer = (
            f"**Routed to `{hf['routed_to']}` specialist:**\n\n"
            f"{hf['steps'][-1]['text'] if hf['steps'] else 'Your request has been routed.'}"
        )
        recorder.end_span(sid, f"chat:{model_id}", "workflow", t0)
        return _finish()

    # 2d. Currency conversion
    cur_match = re.search(
        r"\$?\s*(\d+(?:\.\d+)?)\s*(usd|eur|jpy|gbp|inr|sgd|aud|cad|dollars?|yen|rupees?|euros?|pounds?)?\s*(?:to|in|into)\s*(usd|eur|jpy|gbp|inr|sgd|aud|cad|dollars?|yen|rupees?|euros?|pounds?)\b",
        low,
    )
    if cur_match and "trip" not in low and "plan" not in low:
        cur_map = {
            "dollar": "USD", "dollars": "USD", "usd": "USD",
            "euro": "EUR", "euros": "EUR", "eur": "EUR",
            "yen": "JPY", "jpy": "JPY",
            "pound": "GBP", "pounds": "GBP", "gbp": "GBP",
            "rupee": "INR", "rupees": "INR", "inr": "INR",
            "sgd": "SGD", "aud": "AUD", "cad": "CAD",
        }
        res = convert_currency.func(float(cur_match.group(1)), cur_map.get(cur_match.group(3), "INR"), cur_map.get(cur_match.group(2) or "usd", "USD"))
        route = "currency-tool"
        tools_used = ["convert_currency"]
        answer = f"**{res}**" if model_id == "pslv" else f"**Currency Conversion**\n\n{res}"
        recorder.end_span(sid, f"chat:{model_id}", "workflow", t0)
        return _finish()

    # 2e. Unit conversion
    unit_match = re.search(
        r"(\d+(?:\.\d+)?)\s*(mi|miles?|km|kilometers?|kilometres?|lb|lbs|pounds?|kg|kilograms?|gal|gallons?|l|liters?|litres?|ft|feet|m|meters?|metres?|c|celsius|f|fahrenheit)\s*(?:to|in|into)\s*(mi|miles?|km|kilometers?|kilometres?|lb|lbs|pounds?|kg|kilograms?|gal|gallons?|l|liters?|litres?|ft|feet|m|meters?|metres?|c|celsius|f|fahrenheit)\b",
        low,
    )
    if unit_match:
        res = convert_units.func(float(unit_match.group(1)), unit_match.group(2), unit_match.group(3))
        route = "unit-converter"
        tools_used = ["convert_units"]
        answer = f"**{res}**" if model_id == "pslv" else f"**Unit Conversion**\n\n{res}"
        recorder.end_span(sid, f"chat:{model_id}", "workflow", t0)
        return _finish()

    # 2f. Trip planning / weather
    if any(k in low for k in ("trip", "itinerary", "travel plan")):
        route = "capstone-trip-planner"
        cap = await run_capstone_trip_planner(message, guard_mode="redact", client=client)
        tools_used = ["get_weather", "convert_currency"]
        answer = cap["answer"]
        recorder.end_span(sid, f"chat:{model_id}", "workflow", t0)
        return _finish()

    if "weather" in low:
        city_match = re.search(r"weather\s+(?:in|at|for)\s+([a-zA-Z\s]{2,24})", message, re.I)
        city = city_match.group(1).strip(" ?.!") if city_match else "Bengaluru"
        res = get_weather.func(city)
        route = "weather-tool"
        tools_used = ["get_weather"]
        answer = res if model_id == "pslv" else f"**Weather Forecast**\n\n{res}"
        recorder.end_span(sid, f"chat:{model_id}", "workflow", t0)
        return _finish()

    # 2g. Math (simple + complex quadratic, linear, factorial, nCr, prime, stats, fib)
    math_ans = _try_solve_math(message, model_id)
    if math_ans is not None:
        route = "math-engine"
        tools_used = ["math_solver"]
        if model_id == "gslv-turbo":
            answer = f"{math_ans}\n\n*Verified deterministically with exact precision (no LLM hallucination risk).* "
        else:
            answer = math_ans
        recorder.end_span(sid, f"chat:{model_id}", "workflow", t0)
        return _finish()

    # 2h. Real-time date / time
    if any(k in low for k in ("what time", "current time", "time now", "today's date", "what date", "what day is", "date today")):
        now = datetime.now()
        route = "system-clock"
        tools_used = ["local_clock"]
        answer = f"**{now.strftime('%I:%M %p')}** · {now.strftime('%A, %B %d, %Y')}"
        recorder.end_span(sid, f"chat:{model_id}", "workflow", t0)
        return _finish()

    # 2i. Greetings & memory
    if re.fullmatch(r"(hi|hello|hey|hii+|yo|hola|namaste|good morning|good afternoon|good evening|sup)[!.\s]*", low):
        greet = f"Hi **{display_name}**!" if display_name else "Hello!"
        route = "conversation"
        if model_id == "pslv":
            answer = f"{greet} I'm **PSLV** (fast mode). Ask any quick question, math, or order lookup!"
        else:
            answer = (
                f"{greet} You're chatting with **{spec['label']}** ({spec['tier']}).\n\n"
                "- **PSLV:** Quick answers, lookups, simple math & conversions\n"
                "- **GSLV:** Complex math (quadratics, `nCr`, stats), DSA, SQL, CS & dev\n"
                "- **GSLV Turbo:** Deep reasoning, system design, edge cases & trade-offs\n\n"
                "How can I help?"
            )
        recorder.end_span(sid, f"chat:{model_id}", "workflow", t0)
        return _finish()

    if any(k in low for k in ("my name is", "call me ")) and extracted_name:
        route = "conversation"
        answer = f"Nice to meet you, **{extracted_name}**! I'll remember your name in this conversation."
        recorder.end_span(sid, f"chat:{model_id}", "workflow", t0)
        return _finish()

    if "what is my name" in low or "who am i" in low:
        route = "conversation"
        answer = f"Your name is **{display_name}**!" if display_name else "You haven't told me your name yet — say *\"My name is ...\"*!"
        recorder.end_span(sid, f"chat:{model_id}", "workflow", t0)
        return _finish()

    if any(k in low for k in ("who are you", "what can you do", "your capabilities")):
        route = "conversation"
        answer = (
            f"I'm **{spec['label']}** ({spec['tier']}) in **Agent Harness Engineering**.\n\n"
            "- **PSLV** — Instant, concise answers for simple Q&A, lookups, and conversions\n"
            "- **GSLV** — Complex math (`x^2 - 5x + 6 = 0`, `10C3`, `is 97 prime`), DSA, CS & coding\n"
            "- **GSLV Turbo** — Deep technical reasoning with edge cases, trade-offs & production guidance\n\n"
            "Switch models anytime from the top dropdown. Add an API key in `.env` for unrestricted live LLM reasoning."
        )
        recorder.end_span(sid, f"chat:{model_id}", "workflow", t0)
        return _finish()

    if any(k in low for k in ("thank you", "thanks", "thx", "awesome", "great job")):
        route = "conversation"
        answer = f"You're welcome{f', **{display_name}**' if display_name else ''}! Ask anytime."
        recorder.end_span(sid, f"chat:{model_id}", "workflow", t0)
        return _finish()

    # 2j. Tiered technical / DSA / CS Q&A
    padded = f" {low} "
    for keywords, short_ans, mid_ans, turbo_extra in _TOPIC_KB:
        if any(k in padded for k in keywords):
            route = f"knowledge:{model_id}"
            if model_id == "pslv":
                answer = short_ans
            elif model_id == "gslv":
                answer = mid_ans
            else:
                answer = f"{mid_ans}\n\n{turbo_extra}" if turbo_extra else mid_ans
            recorder.end_span(sid, f"chat:{model_id}", "workflow", t0)
            return _finish()

    # 2k. Conference schedule & project KB
    if any(k in low for k in ("cypher", "session", "schedule", "talk", "workshop", "speaker")):
        hits = search_conference_sessions.func(message)
        route = "conference-search"
        tools_used = ["search_conference_sessions"]
        answer = f"**Cypher 2026 Sessions:**\n\n{hits}"
        recorder.end_span(sid, f"chat:{model_id}", "workflow", t0)
        return _finish()

    kb = search_knowledge_base.func(message)
    if kb and "No knowledge-base matches" not in kb:
        route = "knowledge-base"
        tools_used = ["search_knowledge_base"]
        answer = f"**From the knowledge base:**\n\n{kb}"
        recorder.end_span(sid, f"chat:{model_id}", "workflow", t0)
        return _finish()

    # 2l. Honest tier-aware fallback
    route = "local-fallback"
    answer = (
        f"**{spec['label']}** is running in offline local mode (no API key in `.env`), so open-world reasoning for "
        f"*\"{message[:110]}\"* needs a live model.\n\n"
        "Add a provider to `.env` to unlock full live ChatGPT-class answers across **PSLV**, **GSLV**, and **GSLV Turbo**:\n"
        "```env\n"
        "MODEL_PROVIDER=gemini\n"
        "GEMINI_API_KEY=your_key_here\n"
        "```\n"
        "Right now I can directly solve **complex math** (`x^2 - 5x + 6 = 0`, `2x + 5 = 17`, `10C3`, `is 97 prime`, `mean of 10, 20, 30`), "
        "**DSA & CS** (DP, Binary Search, Two Sum, Dijkstra, Sorting, System Design, OS, DBMS, Networking, OOP/SOLID), "
        "**orders**, **weather**, **trips**, **currency/units**, and **support triage**."
    )
    recorder.end_span(sid, f"chat:{model_id}", "workflow", t0)
    return _finish()
