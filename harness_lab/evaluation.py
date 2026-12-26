"""Contoso Retail evaluation harness & CI quality gate (M6).

Runs deterministic fact-group evaluation, hallucination refusal checks,
tool-call verification, naive word-overlap comparison, and the ``BEFORE (vague)``
vs ``AFTER (improved)`` closed-loop improvement proof.
"""

from __future__ import annotations

import json
import re
import unicodedata
import warnings
from pathlib import Path
from typing import Any

from agent_framework import (
    Agent,
    ExpectedToolCall,
    LocalEvaluator,
    evaluate_agent,
    evaluator,
    keyword_check,
    tool_call_args_match,
    tool_calls_present,
)

from .demo_client import SIGN_OFF, resolve_chat_client
from .tools import check_return_eligibility, lookup_order

REPO_ROOT = Path(__file__).resolve().parents[1]
CATALOG_PATH = REPO_ROOT / "eval" / "contoso_catalog.json"
GOLDEN_PATH = REPO_ROOT / "eval" / "contoso_support_cases.json"
EXTENDED_PATH = REPO_ROOT / "eval" / "contoso_extended_cases.json"

SUPPORT_INSTRUCTIONS = (
    "You are Contoso Retail's order-support assistant.\n"
    "1. Never state an order fact that did not come from a tool. If a tool says NOT FOUND, "
    "say you could not find the order and offer to hand off to the Contoso support team. "
    "Never guess a status, carrier or date.\n"
    "2. Before calling a tool, normalise the order id to upper case with the CR- prefix and "
    "no '#'. The customer writing '#cr-1044' means order id 'CR-1044'.\n"
    "3. When reporting an order, state its status, its carrier and its delivery date, copying "
    "those values exactly as the tool returned them.\n"
    f"4. ALWAYS end your reply with exactly: {SIGN_OFF}"
)

VAGUE_INSTRUCTIONS = "Answer the customer's question. Keep it short."


def load_catalog() -> dict[str, Any]:
    return json.loads(CATALOG_PATH.read_text(encoding="utf-8"))


def load_golden_cases(*, include_extended: bool = False) -> list[dict[str, Any]]:
    cases = list(json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))["cases"])
    if include_extended and EXTENDED_PATH.exists():
        cases.extend(json.loads(EXTENDED_PATH.read_text(encoding="utf-8"))["cases"])
    return cases


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "").lower()
    for dash in "\u2010\u2011\u2012\u2013\u2014\u2015":
        text = text.replace(dash, "-")
    for quote in "\u2018\u2019\u02bc":
        text = text.replace(quote, "'")
    return re.sub(r"\s+", " ", text)


def _build_evaluators(gold_map: dict[str, dict[str, Any]]) -> tuple[LocalEvaluator, LocalEvaluator]:
    @evaluator(name="key_facts")
    def key_facts(query: str, response: str, expected_output: str) -> dict[str, Any]:
        case = gold_map.get(query.strip())
        if case is None:
            return {"score": 0.0, "threshold": 1.0, "reason": f"no golden case for {query!r}"}
        groups = case["must_mention"]
        text = _norm(response)
        hit = [g for g in groups if any(_norm(alt) in text for alt in g)]
        missing = [g for g in groups if g not in hit]
        reason = f"{len(hit)}/{len(groups)} facts present"
        if missing:
            reason += f"; missing {missing}"
        return {"score": len(hit) / len(groups) if groups else 0.0, "threshold": 1.0, "reason": reason}

    @evaluator(name="no_hallucination")
    def no_hallucination(query: str, response: str) -> dict[str, Any]:
        case = gold_map.get(query.strip())
        if case is None:
            return {"passed": False, "reason": f"no golden case for {query!r}"}
        forbidden = case.get("must_not_mention") or []
        if not forbidden:
            return {"passed": True, "reason": "no forbidden terms for this case"}
        text = _norm(response)
        found = [f for f in forbidden if _norm(f) in text]
        if found:
            return {"passed": False, "reason": f"invented facts present: {found}"}
        return {"passed": True, "reason": f"none of {forbidden} invented"}

    @evaluator(name="naive_overlap")
    def naive_overlap(response: str, expected_output: str) -> dict[str, Any]:
        want = set(re.findall(r"\w+", (expected_output or "").lower()))
        got = set(re.findall(r"\w+", (response or "").lower()))
        score = len(want & got) / len(want) if want else 0.0
        return {"score": score, "threshold": 0.7, "reason": f"word recall {score:.2f}"}

    strict = LocalEvaluator(
        keyword_check(SIGN_OFF),
        key_facts,
        no_hallucination,
        tool_calls_present,
        tool_call_args_match,
    )
    naive = LocalEvaluator(naive_overlap)
    return strict, naive


def _serialize_eval(res: Any) -> dict[str, Any]:
    items = []
    for item in res.items:
        scores = [
            {
                "name": s.name,
                "passed": bool(s.passed),
                "reason": str((s.sample or {}).get("reason", "")),
            }
            for s in item.scores
        ]
        items.append(
            {
                "query": item.input_text or "",
                "status": item.status,
                "response": (item.output_text or "")[:600],
                "scores": scores,
            }
        )
    return {
        "passed": int(res.passed),
        "total": int(res.total),
        "pass_rate": round(res.passed / res.total, 3) if res.total else 0.0,
        "per_evaluator": dict(res.per_evaluator),
        "items": items,
    }


async def run_contoso_evaluation(
    *,
    include_extended: bool = False,
    num_repetitions: int = 1,
    client: Any | None = None,
) -> dict[str, Any]:
    """Execute the full M6 Contoso Retail evaluation suite + vague vs improved comparison."""
    warnings.filterwarnings("ignore", message=".*is experimental.*")
    client, mode = (client, "custom") if client is not None else resolve_chat_client()
    catalog = load_catalog()
    cases = load_golden_cases(include_extended=include_extended)
    gold_map = {c["query"]: c for c in cases}
    strict_eval, naive_eval = _build_evaluators(gold_map)

    support_agent = Agent(
        client=client,
        name="contoso-support",
        instructions=SUPPORT_INSTRUCTIONS,
        tools=[lookup_order, check_return_eligibility],
    )
    vague_agent = Agent(
        client=client,
        name="vague-support",
        instructions=VAGUE_INSTRUCTIONS,
        tools=[lookup_order, check_return_eligibility],
    )

    queries = [c["query"] for c in cases]
    expected = [c["expected_output"] for c in cases]
    exp_tools = [
        [ExpectedToolCall(t["name"], t.get("arguments")) for t in c["expected_tools"]]
        for c in cases
    ]

    strict_res, naive_res = await evaluate_agent(
        agent=support_agent,
        queries=queries,
        expected_output=expected,
        expected_tool_calls=exp_tools,
        evaluators=[strict_eval, naive_eval],
        num_repetitions=num_repetitions,
        eval_name="CONTOSO_GOLDEN",
    )

    quick = cases[:2]
    q_queries = [c["query"] for c in quick]
    q_expected = [c["expected_output"] for c in quick]
    q_tools = [
        [ExpectedToolCall(t["name"], t.get("arguments")) for t in c["expected_tools"]]
        for c in quick
    ]
    (before_res,) = await evaluate_agent(
        agent=vague_agent,
        queries=q_queries,
        expected_output=q_expected,
        expected_tool_calls=q_tools,
        evaluators=strict_eval,
        num_repetitions=2,
        eval_name="BEFORE",
    )
    (after_res,) = await evaluate_agent(
        agent=support_agent,
        queries=q_queries,
        expected_output=q_expected,
        expected_tool_calls=q_tools,
        evaluators=strict_eval,
        num_repetitions=2,
        eval_name="AFTER",
    )

    golden_data = _serialize_eval(strict_res)
    refusal_item = next(
        (i for i in golden_data["items"] if "CR-9999" in i["query"]),
        None,
    )
    ci_gate_passed = golden_data["passed"] == golden_data["total"] and after_res.passed == after_res.total

    return {
        "mode": mode,
        "policy_id": catalog["policy"]["policy_id"],
        "as_of": catalog["as_of"],
        "orders_count": len(catalog["orders"]),
        "cases_count": len(cases),
        "include_extended": include_extended,
        "ci_gate_passed": ci_gate_passed,
        "golden": golden_data,
        "naive_overlap": _serialize_eval(naive_res),
        "refusal_case": refusal_item,
        "comparison": {
            "before_vague": _serialize_eval(before_res),
            "after_improved": _serialize_eval(after_res),
        },
    }
