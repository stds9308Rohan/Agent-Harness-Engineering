"""Intelligent ChatGPT-style conversational assistant for User login (live LLM first + smart local fallback).

How it works:
1. If any live provider is configured in ``.env`` (OpenAI, Azure OpenAI, Gemini,
   Anthropic, Ollama, or Azure AI Foundry), sends the full multi-turn conversation
   to that real model via ``workshop_utils.get_chat_client()``.
2. When running offline with zero API keys, uses a fast, conversational local
   engine backed by the repository's real ``@tool`` functions, safe AST math,
   live clock, knowledge base, multi-agent handoff, guardrail middleware, and
   curated technical/general explanations formatted in clean Markdown.
"""

from __future__ import annotations

import ast
import operator
import re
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

# --- Safe AST math evaluator ---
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


def _try_solve_math(text: str) -> str | None:
    low = text.strip().lower()
    # Percentage: "15% of 2400"
    pct = re.search(r"(\d+(?:\.\d+)?)\s*%\s*of\s*(\d+(?:\.\d+)?)", low)
    if pct:
        p, base = float(pct.group(1)), float(pct.group(2))
        val = (p / 100.0) * base
        return f"**{p:g}% of {base:g}** = **{val:,.4f}".rstrip("0").rstrip(".") + "**"

    cleaned = re.sub(r"^(?:what\s+is|calculate|compute|solve|eval|evaluate)\s+", "", low)
    cleaned = cleaned.rstrip("?=. ").replace("×", "*").replace("÷", "/").replace("^", "**")
    if not cleaned or not re.fullmatch(r"[\d\s+\-*/().%]+", cleaned):
        return None
    if not re.search(r"[+\-*/%]", cleaned):
        return None
    try:
        tree = ast.parse(cleaned, mode="eval")
        val = _eval_math_node(tree)
    except Exception:
        return None
    formatted = f"{val:,.6f}".rstrip("0").rstrip(".")
    return f"`{cleaned}` = **{formatted}**"


def _extract_user_name(history: list[dict[str, Any]], latest: str) -> str | None:
    for text in [latest] + [str(h.get("text") or "") for h in reversed(history) if h.get("sender") == "user"]:
        m = re.search(r"\b(?:my name is|i am|i'm|call me)\s+([A-Z][a-z]{1,20})\b", text, re.I)
        if m:
            candidate = m.group(1).strip()
            if candidate.lower() not in {"a", "an", "the", "going", "looking", "trying", "having", "asking", "here", "back", "not", "sure", "new", "from", "working", "building", "testing", "fine", "good", "great", "ok", "okay"}:
                return candidate.capitalize()
    return None


# --- Curated Knowledge & Technical Q&A ---
_QA_TOPICS: list[tuple[tuple[str, ...], str]] = [
    (
        ("rag", "retrieval augmented"),
        "**RAG (Retrieval-Augmented Generation)** grounds an LLM's answers in external documents fetched at query time:\n\n"
        "1. **Ingest & Chunk** — Split docs into searchable chunks and embed them (or index with BM25/hybrid search).\n"
        "2. **Retrieve** — Fetch the top relevant chunks for the user's question.\n"
        "3. **Augment** — Inject those passages (with citations) into the prompt context.\n"
        "4. **Generate** — Produce an answer grounded strictly in the retrieved evidence.\n\n"
        "**Tip:** Pair RAG with deterministic groundedness checks to catch hallucinations before shipping.",
    ),
    (
        ("agent harness", "what is a harness"),
        "An **Agent Harness** is the runtime layer around an LLM that makes it reliable on real multi-step tasks:\n\n"
        "- **Tool loop** — Typed function calling with validation & approvals\n"
        "- **Planning (`TodoProvider`)** — Breaks goals into tracked steps\n"
        "- **Durable memory & compaction** — Keeps useful context across long runs without overflowing the window\n"
        "- **Skills** — Loads domain instructions & scripts progressively on demand\n"
        "- **Completion loop** — Re-runs until deliverables and checks actually pass\n"
        "- **Observability & evals** — OpenTelemetry spans, token tracking, guardrails, and CI gates",
    ),
    (
        ("mcp", "model context protocol"),
        "**MCP (Model Context Protocol)** is an open standard for connecting AI agents to external tools, APIs, and data sources.\n\n"
        "- **MCP Server** exposes typed tools over stdio, HTTP/SSE, or WebSockets (e.g., `python -m harness_lab.mcp_server`).\n"
        "- **MCP Client** inside your agent discovers tools dynamically via handshake.\n"
        "- **Security best practice:** Use allow-lists, scoped tokens, and human approval for write/destructive tools.",
    ),
    (
        ("a2a", "agent-to-agent", "agent to agent"),
        "**A2A (Agent-to-Agent Protocol)** lets independent agents communicate across frameworks and services:\n\n"
        "- **Agent Card** (`/.well-known/agent-card.json`) advertises capabilities, skills, and endpoint URL.\n"
        "- **Tasks & JSON-RPC 2.0** (`POST /a2a`) handles `message/send`, `tasks/get`, `tasks/list`, and `tasks/cancel`.\n"
        "- Use **MCP** for *agent → tool* connections and **A2A** for *agent → agent* delegation.",
    ),
    (
        ("python", "decorator", "async", "list comprehension"),
        "Here is a quick **Python** example covering async functions and list comprehensions:\n\n"
        "```python\n"
        "import asyncio\n\n"
        "async def square_evens(nums: list[int]) -> list[int]:\n"
        "    await asyncio.sleep(0)\n"
        "    return [n * n for n in nums if n % 2 == 0]\n\n"
        "print(asyncio.run(square_evens([1, 2, 3, 4, 5, 6])))  # [4, 16, 36]\n"
        "```\n\n"
        "Ask me about a specific Python concept (decorators, generators, typing, `asyncio`, Pydantic, etc.) and I'll tailor the example.",
    ),
    (
        ("git", "commit", "branch", "merge", "rebase", "push"),
        "Common **Git** workflow commands:\n\n"
        "```bash\n"
        "git status                 # inspect changes\n"
        "git checkout -b feat/x     # create feature branch\n"
        "git add -p                 # stage selectively\n"
        "git commit -m \"feat: x\"    # commit\n"
        "git push -u origin feat/x  # push branch\n"
        "```\n\n"
        "- Use **`git merge`** to preserve branch history.\n"
        "- Use **`git rebase`** to keep a linear history on unshared feature branches.",
    ),
    (
        ("docker", "container", "dockerfile"),
        "**Docker** packages an app and its dependencies into a portable container image:\n\n"
        "```bash\n"
        "docker build -t agent-harness .\n"
        "docker run -p 8000:8000 agent-harness\n"
        "# or with Compose:\n"
        "docker compose up --build\n"
        "```\n\n"
        "Always add a `HEALTHCHECK` (like `/health`) and keep secrets out of images using env vars at runtime.",
    ),
    (
        ("sql", "database", "join", "index"),
        "**SQL** essentials:\n\n"
        "```sql\n"
        "SELECT o.order_id, c.name, o.status\n"
        "FROM orders o\n"
        "INNER JOIN customers c ON c.id = o.customer_id\n"
        "WHERE o.status = 'shipped'\n"
        "ORDER BY o.order_date DESC;\n"
        "```\n\n"
        "- **`INNER JOIN`** returns only matching rows.\n"
        "- **`LEFT JOIN`** keeps all left-table rows with `NULL` when unmatched.\n"
        "- Add **indexes** on frequent `WHERE` / `JOIN` / `ORDER BY` columns to avoid full table scans.",
    ),
    (
        ("big o", "time complexity", "dsa", "algorithm", "binary search", "sorting"),
        "Core **Data Structures & Algorithms** complexity cheat sheet:\n\n"
        "- **Hash Map lookup:** `O(1)` average\n"
        "- **Binary Search:** `O(log n)` time, `O(1)` space\n"
        "- **Merge Sort / Heap Sort:** `O(n log n)` worst-case\n"
        "- **BFS / DFS on graph:** `O(V + E)`\n"
        "- **Dynamic Programming:** trade memory for avoiding repeated subproblems\n\n"
        "```python\n"
        "def binary_search(arr: list[int], target: int) -> int:\n"
        "    lo, hi = 0, len(arr) - 1\n"
        "    while lo <= hi:\n"
        "        mid = (lo + hi) // 2\n"
        "        if arr[mid] == target: return mid\n"
        "        if arr[mid] < target: lo = mid + 1\n"
        "        else: hi = mid - 1\n"
        "    return -1\n"
        "```",
    ),
    (
        ("rest api", "http status", "api design", "endpoint"),
        "**REST API** quick reference:\n\n"
        "- **`GET`** — Read resource (`200 OK`)\n"
        "- **`POST`** — Create resource or trigger action (`201 Created` / `200 OK`)\n"
        "- **`PUT` / `PATCH`** — Replace / partially update\n"
        "- **`DELETE`** — Remove resource (`204 No Content`)\n\n"
        "**Key status codes:** `400` bad input · `401` unauthenticated · `403` forbidden · `404` not found · `429` rate limited · `500` server error.",
    ),
    (
        ("machine learning", "neural network", "transformer", "llm", "overfitting"),
        "**How modern LLMs (Transformers) work — in 4 steps:**\n\n"
        "1. **Tokenization** — Text is split into subword token IDs.\n"
        "2. **Embeddings + Positional Encoding** — Tokens become vectors with order information.\n"
        "3. **Self-Attention** — Every token weighs how relevant every other token in the context is.\n"
        "4. **Next-Token Prediction** — The model outputs a probability distribution for the next token.\n\n"
        "**Overfitting** happens when a model memorizes training data and performs poorly on unseen inputs; mitigate it with more data, regularization, dropout, and early stopping.",
    ),
    (
        ("email", "write an email", "draft an email"),
        "Here is a clean, professional **email template** you can customize:\n\n"
        "> **Subject:** Quick follow-up on [Topic]\n>\n"
        "> Hi [Name],\n>\n"
        "> I hope you're doing well. I wanted to follow up on [specific item] and confirm our next step for [date/time].\n>\n"
        "> Please let me know if you need anything else from my side.\n>\n"
        "> Best regards,\n"
        "> [Your Name]\n\n"
        "Share the exact recipient, goal, and tone (formal / friendly / concise) and I'll tailor it for you.",
    ),
    (
        ("resume", "interview", "cover letter"),
        "**High-impact resume & interview tips:**\n\n"
        "- Use **Action + Tool + Measurable Impact**: *\"Built an automated eval gate cutting regression triage time by 60%.\"*\n"
        "- Keep bullet points under 2 lines and lead with strong verbs.\n"
        "- In interviews, structure answers using **STAR** (Situation → Task → Action → Result).\n"
        "- Match keywords honestly to the job description.",
    ),
    (
        ("joke", "funny", "laugh"),
        "Why do programmers prefer dark mode?\n\nBecause light attracts bugs. 🐛",
    ),
    (
        ("quote", "motivat", "inspire"),
        "> *\"Simplicity is the soul of efficiency.\"* — Austin Freeman\n\nTake one clean step forward at a time — progress compounds quickly.",
    ),
    (
        ("context engineering", "compaction", "prompt engineering"),
        "**Context Engineering** is the discipline of deciding *what enters the LLM's context window on every turn*:\n\n"
        "- **Sessions** keep multi-turn state.\n"
        "- **Memory** persists durable facts across conversations.\n"
        "- **Skills** load specialized instructions only when needed (progressive disclosure).\n"
        "- **Compaction** trims or summarizes older tool outputs before hitting token limits.\n\n"
        "Better context beats longer prompts every time.",
    ),
    (
        ("evaluation", "eval", "golden dataset", "hallucination"),
        "**Evaluating AI Agents reliably:**\n\n"
        "1. Build a **golden dataset** with frozen inputs, expected facts, minimum required tools, and refusal cases.\n"
        "2. Prefer **deterministic checks** (`key_facts`, `no_hallucination`, `tool_call_args_match`) as CI gates.\n"
        "3. Use **LLM-as-judge** only as a secondary signal for subjective qualities like tone or groundedness.\n"
        "4. Compare **BEFORE vs AFTER** changes on the exact same suite.",
    ),
    (
        ("observability", "opentelemetry", "otel", "tracing", "middleware"),
        "**Production Agent Observability:**\n\n"
        "- **Tracing (OpenTelemetry)** records nested spans for each workflow, model call, and tool execution.\n"
        "- **Usage middleware** tracks input/output tokens and estimated USD cost per run.\n"
        "- **Guardrail middleware** intercepts requests before inference to redact or block secrets/PII.\n"
        "- **Health probes** (`/health`) verify runtime readiness.",
    ),
]


async def run_assistant_chat(
    message: str,
    *,
    history: list[dict[str, Any]] | None = None,
    prefer_live: bool = True,
) -> dict[str, Any]:
    """Run one conversational turn with live LLM preference and smart local fallback."""
    t_wall = time.perf_counter()
    hist = list(history or [])
    user_name = _extract_user_name(hist, message)
    low = message.strip().lower()

    recorder = TraceRecorder("user-chat")
    acc = UsageAccumulator()
    guard_log = GuardLog()
    chat_mw, tool_mw = create_tracing_middleware(recorder, agent_name="Assistant")
    usage_mw = create_usage_middleware(acc, agent_name="Assistant")
    guard_mw = create_secret_guard_middleware(mode="redact", guard_log=guard_log, recorder=recorder)

    configured, provider = live_provider_configured()
    tools_used: list[str] = []
    route = "assistant"
    answer = ""
    mode = "demo"

    def _finish() -> dict[str, Any]:
        elapsed_ms = round((time.perf_counter() - t_wall) * 1000.0, 1)
        return {
            "route": route,
            "mode": mode,
            "answer": answer,
            "tools_used": tools_used,
            "response_time_ms": elapsed_ms,
            "usage": acc.summary(),
            "trace": recorder.to_dict(),
        }

    # --- 1. Live LLM path (if any provider is configured in .env) ---
    if prefer_live and configured:
        client, mode = resolve_chat_client(prefer_live=True)
        if mode.startswith("live:"):
            route = f"live-llm:{provider}"
            sid, t0 = recorder.start_span("chat:live_llm", "workflow")
            agent = Agent(
                client=client,
                name="HarnessAssistant",
                instructions=(
                    "You are a helpful, accurate, conversational AI assistant (like ChatGPT) inside "
                    "Agent Harness Engineering. Answer all types of questions clearly using clean "
                    "Markdown formatting, and call tools when relevant."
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
            for turn in hist[-12:]:
                txt = str(turn.get("text") or "").strip()
                if not txt:
                    continue
                role = "user" if turn.get("sender") == "user" else "assistant"
                messages.append(Message(role=role, contents=[txt]))
            messages.append(Message(role="user", contents=[message]))
            resp = await agent.run(messages)
            answer = (resp.text or "").strip() or "I didn't receive a response from the model. Please try again."
            recorder.end_span(sid, "chat:live_llm", "workflow", t0)
            return _finish()

    # --- 2. Smart Local Mode (zero API keys) ---
    sid, t0 = recorder.start_span("chat:local_assistant", "workflow")
    client, mode = resolve_chat_client(prefer_live=False)

    # 2a. Secret/PII guardrail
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
            f"I detected and automatically redacted sensitive information (**{findings}**) before processing your message.\n\n"
            f"- **Sanitized preview:** `{ev.sanitized_preview if ev else '***'}`\n"
            "- Never paste real passwords or API keys into chat. How else can I help?"
        )
        recorder.end_span(sid, "chat:local_assistant", "workflow", t0)
        return _finish()

    # 2b. Contoso Retail order / return tools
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
        recorder.end_span(sid, "chat:local_assistant", "workflow", t0)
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
        recorder.end_span(sid, "chat:local_assistant", "workflow", t0)
        return _finish()

    # 2d. Currency conversion
    cur_match = re.search(
        r"\$?\s*(\d+(?:\.\d+)?)\s*(usd|eur|jpy|gbp|inr|sgd|aud|cad|dollars?|yen|rupees?|euros?|pounds?)?\s*(?:to|in|into)\s*(usd|eur|jpy|gbp|inr|sgd|aud|cad|dollars?|yen|rupees?|euros?|pounds?)\b",
        low,
    )
    if cur_match and ("trip" not in low and "plan" not in low):
        cur_map = {
            "dollar": "USD", "dollars": "USD", "usd": "USD",
            "euro": "EUR", "euros": "EUR", "eur": "EUR",
            "yen": "JPY", "jpy": "JPY",
            "pound": "GBP", "pounds": "GBP", "gbp": "GBP",
            "rupee": "INR", "rupees": "INR", "inr": "INR",
            "sgd": "SGD", "aud": "AUD", "cad": "CAD",
        }
        amt = float(cur_match.group(1))
        src = cur_map.get(cur_match.group(2) or "usd", "USD")
        dst = cur_map.get(cur_match.group(3), "INR")
        res = convert_currency.func(amt, dst, src)
        route = "currency-tool"
        tools_used = ["convert_currency"]
        answer = f"**Currency Conversion:**\n\n{res}"
        recorder.end_span(sid, "chat:local_assistant", "workflow", t0)
        return _finish()

    # 2e. Unit conversion
    unit_match = re.search(
        r"(\d+(?:\.\d+)?)\s*(mi|miles?|km|kilometers?|kilometres?|lb|lbs|pounds?|kg|kilograms?|gal|gallons?|l|liters?|litres?|ft|feet|m|meters?|metres?|c|celsius|f|fahrenheit)\s*(?:to|in|into)\s*(mi|miles?|km|kilometers?|kilometres?|lb|lbs|pounds?|kg|kilograms?|gal|gallons?|l|liters?|litres?|ft|feet|m|meters?|metres?|c|celsius|f|fahrenheit)\b",
        low,
    )
    if unit_match:
        val = float(unit_match.group(1))
        u1, u2 = unit_match.group(2), unit_match.group(3)
        res = convert_units.func(val, u1, u2)
        route = "unit-converter"
        tools_used = ["convert_units"]
        answer = f"**Unit Conversion:**\n\n{res}"
        recorder.end_span(sid, "chat:local_assistant", "workflow", t0)
        return _finish()

    # 2f. Trip planning / weather
    if any(k in low for k in ("trip", "itinerary", "travel plan")):
        route = "capstone-trip-planner"
        cap = await run_capstone_trip_planner(message, guard_mode="redact", client=client)
        tools_used = ["get_weather", "convert_currency"]
        answer = cap["answer"]
        recorder.end_span(sid, "chat:local_assistant", "workflow", t0)
        return _finish()

    if "weather" in low:
        city_match = re.search(r"weather\s+(?:in|at|for)\s+([a-zA-Z\s]{2,24})", message, re.I)
        city = city_match.group(1).strip(" ?.!") if city_match else "Bengaluru"
        res = get_weather.func(city)
        route = "weather-tool"
        tools_used = ["get_weather"]
        answer = f"**Weather Forecast:**\n\n{res}"
        recorder.end_span(sid, "chat:local_assistant", "workflow", t0)
        return _finish()

    # 2g. Math expressions
    math_ans = _try_solve_math(message)
    if math_ans is not None:
        route = "calculator"
        tools_used = ["safe_math_eval"]
        answer = math_ans
        recorder.end_span(sid, "chat:local_assistant", "workflow", t0)
        return _finish()

    # 2h. Real-time date / time
    if any(k in low for k in ("what time", "current time", "time now", "today's date", "what date", "what day is", "date today")):
        now = datetime.now()
        route = "system-clock"
        tools_used = ["local_clock"]
        answer = (
            f"Right now it is **{now.strftime('%I:%M %p')}** on **{now.strftime('%A, %B %d, %Y')}** (local system time)."
        )
        recorder.end_span(sid, "chat:local_assistant", "workflow", t0)
        return _finish()

    # 2i. Greetings & small talk
    if re.fullmatch(r"(hi|hello|hey|hii+|yo|hola|namaste|good morning|good afternoon|good evening|sup)[!.\s]*", low):
        greet = f"Hi **{user_name}**!" if user_name else "Hello!"
        route = "conversation"
        answer = (
            f"{greet} I'm your **Agent Harness Engineering** assistant.\n\n"
            "You can ask me anything — for example:\n"
            "- **Math & conversions:** `15% of 2400`, `$200 in INR`, `26.2 mi to km`\n"
            "- **Orders & support:** `Where is my order CR-1001?`, `Can I return CR-1133?`\n"
            "- **Planning & weather:** `Plan a 2-day Tokyo trip`, `Weather in Seattle`\n"
            "- **Coding & AI concepts:** `Explain RAG`, `Python async example`, `Docker basics`, `Git commands`\n"
            "- **Writing help:** `Write a follow-up email`, `Resume tips`, `Tell me a joke`\n\n"
            "What would you like to explore?"
        )
        recorder.end_span(sid, "chat:local_assistant", "workflow", t0)
        return _finish()

    if any(k in low for k in ("my name is", "call me ")) and user_name:
        route = "conversation"
        answer = f"Nice to meet you, **{user_name}**! I'll remember your name during this conversation. How can I help you today?"
        recorder.end_span(sid, "chat:local_assistant", "workflow", t0)
        return _finish()

    if "what is my name" in low or "who am i" in low:
        route = "conversation"
        answer = (
            f"Your name is **{user_name}**!" if user_name else "You haven't told me your name yet — say *\"My name is ...\"* and I'll remember it for this chat."
        )
        recorder.end_span(sid, "chat:local_assistant", "workflow", t0)
        return _finish()

    if any(k in low for k in ("who are you", "what can you do", "help me", "your capabilities")):
        route = "conversation"
        answer = (
            "I'm the **Agent Harness Engineering Assistant**, built on the **Microsoft Agent Framework**.\n\n"
            "Here's what I can help with right now:\n"
            "- **Contoso Retail Support:** Track orders (`CR-1001`…`CR-1133`) & check return eligibility (`CONTOSO-RET-30`)\n"
            "- **Multi-Agent Support Triage:** Automatically route billing, technical, and refund issues\n"
            "- **Travel & Tools:** Trip plans, weather, currency (`USD/EUR/JPY/INR/GBP/SGD/AUD/CAD`), and unit conversions\n"
            "- **Calculations & Time:** Arithmetic, percentages, current date & time\n"
            "- **Technical & AI Q&A:** Python, SQL, Git, Docker, REST APIs, DSA, LLMs, RAG, MCP, A2A, Agent Harnesses\n"
            "- **Knowledge Base & Cypher 2026:** Search project docs and conference sessions\n"
            "- **Live LLM Upgrade:** Add `OPENAI_API_KEY`, `GEMINI_API_KEY`, `ANTHROPIC_API_KEY`, or `OLLAMA_MODEL` to `.env` and I'll automatically switch to full live ChatGPT-class reasoning."
        )
        recorder.end_span(sid, "chat:local_assistant", "workflow", t0)
        return _finish()

    if any(k in low for k in ("thank you", "thanks", "thx", "awesome", "great job", "nice")):
        route = "conversation"
        name_part = f", **{user_name}**" if user_name else ""
        answer = f"You're welcome{name_part}! Let me know if there's anything else you'd like to ask or work on."
        recorder.end_span(sid, "chat:local_assistant", "workflow", t0)
        return _finish()

    # 2j. Curated Q&A match
    for keywords, reply in _QA_TOPICS:
        if any(k in low for k in keywords):
            route = "qa-knowledge"
            answer = reply
            recorder.end_span(sid, "chat:local_assistant", "workflow", t0)
            return _finish()

    # 2k. Conference schedule search
    if any(k in low for k in ("cypher", "session", "schedule", "talk", "workshop", "hall", "speaker")):
        hits = search_conference_sessions.func(message)
        route = "conference-search"
        tools_used = ["search_conference_sessions"]
        answer = f"**Matching Cypher 2026 Sessions:**\n\n{hits}"
        recorder.end_span(sid, "chat:local_assistant", "workflow", t0)
        return _finish()

    # 2l. Local knowledge base search fallback
    kb = search_knowledge_base.func(message)
    if kb and "No knowledge-base matches" not in kb:
        route = "knowledge-base"
        tools_used = ["search_knowledge_base"]
        answer = f"**From the Agent Harness Engineering knowledge base:**\n\n{kb}"
        recorder.end_span(sid, "chat:local_assistant", "workflow", t0)
        return _finish()

    # 2m. Honest, helpful general fallback (never a raw echo string!)
    route = "local-fallback"
    answer = (
        f"I'm currently running in **offline local mode** (no LLM API key configured in `.env`), "
        f"so I don't have full open-world reasoning for *\"{message[:120]}\"* yet.\n\n"
        "**To enable full ChatGPT-style answers for every question**, add a provider to `.env` and restart the server:\n"
        "```env\n"
        "MODEL_PROVIDER=gemini   # or openai | azure-openai | anthropic | ollama | foundry\n"
        "GEMINI_API_KEY=your_key_here\n"
        "```\n\n"
        "In the meantime, I can directly help with **math** (`15% of 2400`), **conversions** (`$200 in INR`, `10 km to miles`), "
        "**date/time**, **weather & trip plans**, **Contoso orders** (`CR-1001`), **support triage**, **coding/AI Q&A** "
        "(Python, SQL, Git, Docker, DSA, RAG, MCP, A2A), and **email/resume templates**."
    )
    recorder.end_span(sid, "chat:local_assistant", "workflow", t0)
    return _finish()
