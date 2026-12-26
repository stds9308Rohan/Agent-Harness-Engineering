"""Starlette/Uvicorn web server for the Agent Harness Engineering Studio.

Run locally::

    python -m app.server

Opens on ``http://127.0.0.1:8000`` with:
- Interactive M1-M8 architecture & roadmap overview
- Recorded Plain Agent vs Agent Harness race viewer (from ``opening-demo/``)
- Multi-Agent Orchestration Lab (M5: sequential, fan-out/fan-in, typed graph, handoff, group chat, HITL)
- Contoso Retail Evaluation & CI Quality Gate (M6)
- Observability, Guardrails & Trace Waterfall (M7)
- Capstone Trip Planner, Skills, Memory, Tool Tester, MCP Catalog & live A2A endpoint (M8)
"""

from __future__ import annotations

import json
import os
import sys
import warnings
from pathlib import Path
from typing import Any

import uvicorn
from dotenv import load_dotenv
from starlette.applications import Starlette
from starlette.middleware.cors import CORSMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

load_dotenv(REPO_ROOT / ".env")
warnings.filterwarnings("ignore", message=".*is experimental.*")

from agent_framework import Agent  # noqa: E402
from harness_lab.a2a import A2ATaskStore, build_agent_card, handle_a2a_request  # noqa: E402
from harness_lab.capstone import (  # noqa: E402
    get_memory_snapshot,
    get_skills_inventory,
    run_capstone_trip_planner,
)
from harness_lab.demo_client import live_provider_configured, resolve_chat_client  # noqa: E402
from harness_lab.evaluation import load_catalog, run_contoso_evaluation  # noqa: E402
from harness_lab.mcp_server import get_mcp_tool_catalog  # noqa: E402
from harness_lab.middleware import (  # noqa: E402
    GuardLog,
    TraceRecorder,
    UsageAccumulator,
    create_secret_guard_middleware,
    create_tracing_middleware,
    create_usage_middleware,
)
from harness_lab.orchestration import (  # noqa: E402
    run_fan_out_fan_in,
    run_group_chat,
    run_handoff_support,
    run_hitl_approval_workflow,
    run_revision_loop,
    run_sequential_pipeline,
    run_typed_graph,
)
from harness_lab.tools import get_all_tools  # noqa: E402

WEB_DIR = Path(__file__).resolve().parent / "web"
RECORDINGS_DIR = REPO_ROOT / "opening-demo" / "recordings"
OUT_DIR = REPO_ROOT / "opening-demo" / "out"
A2A_STORE = A2ATaskStore()

MODULES = [
    {"id": "M1", "title": "Your First Agent", "focus": "Agent loop, streaming, provider-agnostic client", "status": "complete", "file": "docs/modules/01-first-agent.ipynb"},
    {"id": "M2", "title": "Tools & MCP", "focus": "Function calling, approvals & local FastMCP server", "status": "complete", "file": "docs/modules/02-tools.ipynb"},
    {"id": "M3", "title": "Context Engineering", "focus": "Sessions, ContextProvider, skills & compaction", "status": "complete", "file": "docs/modules/03-context-engineering.ipynb"},
    {"id": "M4", "title": "The Agent Harness", "focus": "create_harness_agent: todos, modes, memory & loop", "status": "complete", "file": "docs/modules/04-agent-harness.ipynb"},
    {"id": "M5", "title": "Multi-Agent Orchestration", "focus": "Sequential, Fan-out/Fan-in, Graph, Handoff, GroupChat & HITL", "status": "complete", "file": "docs/modules/05-orchestration.ipynb"},
    {"id": "M6", "title": "Evaluation & CI Gate", "focus": "Golden dataset, extended CR-1090 cases, vague vs improved", "status": "complete", "file": "docs/modules/06-evaluation.ipynb"},
    {"id": "M7", "title": "Operationalizing", "focus": "Usage/cost middleware, secret redact/block & trace waterfall", "status": "complete", "file": "docs/modules/07-operationalize.ipynb"},
    {"id": "M8", "title": "Capstone, MCP & A2A", "focus": "TripPlanner harness, A2A Agent Card, Docker & CI", "status": "complete", "file": "docs/modules/08-capstone.ipynb"},
]


def _list_recordings() -> list[dict[str, Any]]:
    if not RECORDINGS_DIR.is_dir():
        return []
    out = []
    for folder in sorted(RECORDINGS_DIR.glob("*/"), reverse=True):
        if not ((folder / "baseline.jsonl").exists() and (folder / "harness.jsonl").exists()):
            continue
        summary: dict[str, Any] = {"name": folder.name, "persona": folder.name.split("-")[0]}
        for side in ("baseline", "harness"):
            lines = (folder / f"{side}.jsonl").read_text(encoding="utf-8", errors="ignore").splitlines()
            done = next((json.loads(x) for x in reversed(lines) if '"type": "done"' in x), None)
            summary[side] = {
                "seconds": round(done["t"], 1) if done and "t" in done else None,
                "submitted": bool(done.get("submitted")) if done else False,
                "files": done.get("files", []) if done else [],
                "workspace": done.get("workspace") if done else None,
                "metrics": done.get("metrics", {}) if done else {},
                "researched": done.get("researched", []) if done else [],
            }
        out.append(summary)
    return out


async def index(_: Request) -> FileResponse:
    return FileResponse(WEB_DIR / "index.html")


async def health(_: Request) -> JSONResponse:
    configured, provider = live_provider_configured()
    return JSONResponse(
        {
            "status": "ok",
            "service": "agent-harness-engineering-studio",
            "mode": f"live:{provider}" if configured else "demo",
            "completion_pct": 100,
        }
    )


async def api_overview(request: Request) -> JSONResponse:
    configured, provider = live_provider_configured()
    base_url = str(request.base_url).rstrip("/")
    catalog = load_catalog()
    return JSONResponse(
        {
            "project": "Agent Harness Engineering",
            "completion_pct": 100,
            "live_configured": configured,
            "provider": provider if configured else "harness-local-demo",
            "mode": f"live:{provider}" if configured else "demo",
            "modules": MODULES,
            "skills": get_skills_inventory(),
            "memory": get_memory_snapshot(),
            "mcp_tools": get_mcp_tool_catalog(),
            "recordings": _list_recordings(),
            "catalog_policy": catalog["policy"],
            "catalog_as_of": catalog["as_of"],
            "catalog_orders_count": len(catalog["orders"]),
            "a2a_card": build_agent_card(base_url),
        }
    )


async def api_orchestration(request: Request) -> JSONResponse:
    pattern = request.path_params["pattern"]
    try:
        body = await request.json()
    except Exception:
        body = {}
    prompt = str(body.get("prompt") or "").strip()
    prefer_live = bool(body.get("live", False))
    client, mode = resolve_chat_client(prefer_live=prefer_live)

    if pattern == "sequential":
        res = await run_sequential_pipeline(prompt or "Write a tagline for a budget-friendly eBike.", client=client)
    elif pattern == "revision_loop":
        res = await run_revision_loop(prompt or "Write a tagline for a budget-friendly eBike.", client=client)
    elif pattern == "fan_out_fan_in":
        res = await run_fan_out_fan_in(prompt or "Idea: a subscription service for refillable cleaning products.", client=client)
    elif pattern == "typed_graph":
        res = await run_typed_graph(prompt or "hello world")
        mode = "deterministic"
    elif pattern == "handoff":
        res = await run_handoff_support(prompt or "My payment failed twice and I was charged anyway.", client=client)
    elif pattern == "group_chat":
        rounds = max(1, min(int(body.get("max_rounds", 3)), 6))
        res = await run_group_chat(prompt or "How should we safely deploy an AI agent harness to production?", client=client, max_rounds=rounds)
    elif pattern == "hitl_approval":
        approved = bool(body.get("approved", True))
        res = await run_hitl_approval_workflow(prompt or "Enterprise agent harness best practices", approved=approved, client=client)
    else:
        return JSONResponse({"error": f"Unknown pattern: {pattern}"}, status_code=404)

    res["mode"] = mode
    return JSONResponse(res)


async def api_eval(request: Request) -> JSONResponse:
    try:
        body = await request.json()
    except Exception:
        body = {}
    include_extended = bool(body.get("include_extended", True))
    prefer_live = bool(body.get("live", False))
    client, mode = resolve_chat_client(prefer_live=prefer_live)
    res = await run_contoso_evaluation(include_extended=include_extended, client=client)
    res["mode"] = mode
    return JSONResponse(res)


async def api_guard_test(request: Request) -> JSONResponse:
    try:
        body = await request.json()
    except Exception:
        body = {}
    message = str(body.get("message") or "My password is hunter2 and my key is sk-test1234567890. Can you help?").strip()
    guard_mode = "block" if body.get("guard_mode") == "block" else "redact"
    prefer_live = bool(body.get("live", False))
    client, mode = resolve_chat_client(prefer_live=prefer_live)

    recorder = TraceRecorder("guardrail-demo")
    acc = UsageAccumulator()
    guard_log = GuardLog()
    chat_mw, tool_mw = create_tracing_middleware(recorder, agent_name="GuardedAgent")
    usage_mw = create_usage_middleware(acc, agent_name="GuardedAgent")
    guard_mw = create_secret_guard_middleware(mode=guard_mode, guard_log=guard_log, recorder=recorder)

    agent = Agent(
        client=client,
        name="GuardedAgent",
        instructions="You are a concise, security-conscious assistant.",
        middleware=[guard_mw, usage_mw, chat_mw, tool_mw],
    )
    sid, t0 = recorder.start_span("scenario:guardrail_check", "workflow")
    resp = await agent.run(message)
    recorder.end_span(sid, "scenario:guardrail_check", "workflow", t0)

    return JSONResponse(
        {
            "mode": mode,
            "guard_mode": guard_mode,
            "input": message,
            "output": (resp.text or "").strip(),
            "guard_events": guard_log.to_list(),
            "usage": acc.summary(),
            "trace": recorder.to_dict(),
        }
    )


async def api_capstone(request: Request) -> JSONResponse:
    try:
        body = await request.json()
    except Exception:
        body = {}
    query = str(body.get("query") or "Plan a 2-day Tokyo trip. Include weather and tell me what $200 is in yen.").strip()
    guard_mode = "block" if body.get("guard_mode") == "block" else "redact"
    prefer_live = bool(body.get("live", False))
    client, mode = resolve_chat_client(prefer_live=prefer_live)
    res = await run_capstone_trip_planner(query, guard_mode=guard_mode, client=client)
    res["mode"] = mode
    return JSONResponse(res)


async def api_chat(request: Request) -> JSONResponse:
    """Unified ChatGPT-style endpoint routing messages to the right real harness_lab capability."""
    try:
        body = await request.json()
    except Exception:
        body = {}
    message = str(body.get("message") or "").strip()
    if not message:
        return JSONResponse({"error": "Message cannot be empty"}, status_code=400)
    role = "developer" if body.get("role") == "developer" else "user"
    prefer_live = bool(body.get("live", False))
    client, mode = resolve_chat_client(prefer_live=prefer_live)
    low = message.lower()

    from harness_lab.evaluation import SUPPORT_INSTRUCTIONS
    from harness_lab.tools import check_return_eligibility, lookup_order, search_conference_sessions, search_knowledge_base

    recorder = TraceRecorder("studio-chat")
    acc = UsageAccumulator()
    guard_log = GuardLog()
    chat_mw, tool_mw = create_tracing_middleware(recorder, agent_name="HarnessChat")
    usage_mw = create_usage_middleware(acc, agent_name="HarnessChat")
    guard_mw = create_secret_guard_middleware(mode="redact", guard_log=guard_log, recorder=recorder)

    sid, t0 = recorder.start_span("chat:request", "workflow")
    route_label = "general"
    tools_used: list[str] = []
    answer = ""
    extra: dict[str, Any] = {}

    if any(k in low for k in ("password", "sk-", "bearer ", "api key", "api_key")):
        route_label = "guardrail"
        agent = Agent(
            client=client,
            name="GuardedAssistant",
            instructions="You are a concise, security-conscious enterprise assistant.",
            middleware=[guard_mw, usage_mw, chat_mw, tool_mw],
        )
        resp = await agent.run(message)
        answer = (resp.text or "").strip()
        extra["guard_events"] = guard_log.to_list()
    elif "cr-" in low or ("order" in low and any(c.isdigit() for c in low)):
        route_label = "contoso-support"
        tools_used = ["lookup_order" if "return" not in low else "check_return_eligibility"]
        agent = Agent(
            client=client,
            name="ContosoSupport",
            instructions=SUPPORT_INSTRUCTIONS,
            tools=[lookup_order, check_return_eligibility],
            middleware=[guard_mw, usage_mw, chat_mw, tool_mw],
        )
        resp = await agent.run(message)
        answer = (resp.text or "").strip()
    elif any(k in low for k in ("trip", "tokyo", "kyoto", "seattle", "bengaluru", "weather", "yen", "jpy", "inr", "eur", "currency")):
        route_label = "capstone-trip-planner"
        cap = await run_capstone_trip_planner(message, guard_mode="redact", client=client)
        answer = cap["answer"]
        tools_used = ["get_weather", "convert_currency"]
        recorder.end_span(sid, "chat:request", "workflow", t0)
        return JSONResponse(
            {
                "role": role,
                "route": route_label,
                "mode": mode,
                "answer": answer,
                "tools_used": tools_used,
                "usage": cap["usage"],
                "trace": cap["trace"],
                "quality_gate": cap["quality_gate"],
            }
        )
    elif any(k in low for k in ("refund", "payment", "charged", "billing", "500", "crash", "login error")):
        route_label = "multi-agent-handoff"
        hf = await run_handoff_support(message, client=client)
        answer = hf["steps"][-1]["text"] if hf["steps"] else "Ticket routed to specialist team."
        tools_used = [f"handoff_to_{hf['routed_to']}"]
        recorder.end_span(sid, "chat:request", "workflow", t0)
        return JSONResponse(
            {
                "role": role,
                "route": route_label,
                "routed_to": hf["routed_to"],
                "mode": mode,
                "answer": answer,
                "tools_used": tools_used,
                "usage": hf["usage"],
                "trace": hf["trace"],
            }
        )
    elif any(k in low for k in ("session", "cypher", "talk", "workshop", "schedule")):
        route_label = "conference-search"
        tools_used = ["search_conference_sessions"]
        hits = search_conference_sessions.func(message)
        answer = f"Here are matching Cypher 2026 sessions:\n\n{hits}"
    elif any(k in low for k in ("policy", "return window", "mcp", "a2a", "harness", "evaluation", "observability", "module")):
        route_label = "knowledge-base"
        tools_used = ["search_knowledge_base"]
        hits = search_knowledge_base.func(message)
        answer = f"From the project knowledge base:\n\n{hits}"
    else:
        agent = Agent(
            client=client,
            name="HarnessAssistant",
            instructions="You are a concise, helpful enterprise AI assistant built with Microsoft Agent Framework.",
            middleware=[guard_mw, usage_mw, chat_mw, tool_mw],
        )
        resp = await agent.run(message)
        answer = (resp.text or "").strip()

    recorder.end_span(sid, "chat:request", "workflow", t0)
    return JSONResponse(
        {
            "role": role,
            "route": route_label,
            "mode": mode,
            "answer": answer,
            "tools_used": tools_used,
            "usage": acc.summary(),
            "trace": recorder.to_dict(),
            **extra,
        }
    )


async def api_tool_run(request: Request) -> JSONResponse:
    body = await request.json()
    tool_name = str(body.get("name") or "")
    args = dict(body.get("args") or {})
    tools = {t.name: t for t in get_all_tools()}
    tool_obj = tools.get(tool_name)
    if not tool_obj:
        return JSONResponse({"error": f"Unknown tool: {tool_name}"}, status_code=404)
    try:
        output = tool_obj.func(**args)
    except Exception as exc:
        return JSONResponse({"error": f"{type(exc).__name__}: {exc}"}, status_code=400)
    return JSONResponse({"tool": tool_name, "args": args, "output": output})


async def api_race_summary(request: Request) -> JSONResponse:
    name = request.path_params["name"]
    folder = (RECORDINGS_DIR / name).resolve()
    if not folder.is_dir() or folder.parent != RECORDINGS_DIR.resolve():
        return JSONResponse({"error": "Unknown recording"}, status_code=404)

    result: dict[str, Any] = {"name": name, "sides": {}}
    for side in ("baseline", "harness"):
        lines = (folder / f"{side}.jsonl").read_text(encoding="utf-8", errors="ignore").splitlines()
        events = [json.loads(line) for line in lines if line.strip()]
        done = next((e for e in reversed(events) if e.get("type") == "done"), {})
        todos = next((e.get("items", []) for e in reversed(events) if e.get("type") == "todos"), [])
        skills = [e for e in events if e.get("type") in {"skill_run", "skill_load"}]
        loops = [e for e in events if e.get("type") == "loop"]
        memory = [e for e in events if e.get("type") == "memory_seed"]
        tool_calls = [e for e in events if e.get("type") == "tool_call"]
        compactions = [e for e in events if e.get("type") == "compaction"]
        result["sides"][side] = {
            "seconds": round(done.get("t", 0), 1),
            "submitted": bool(done.get("submitted")),
            "files": done.get("files", []),
            "workspace": done.get("workspace"),
            "metrics": done.get("metrics", {}),
            "researched": done.get("researched", []),
            "todos": todos,
            "skills_events": skills,
            "loop_events": loops,
            "memory_events": memory,
            "compactions": len(compactions),
            "tool_call_count": len(tool_calls),
            "timeline": [
                {
                    "t": round(e.get("t", 0), 1),
                    "type": e.get("type"),
                    "agent": e.get("agent", side),
                    "label": (
                        e.get("name")
                        or e.get("script")
                        or e.get("file")
                        or e.get("reason")
                        or e.get("type")
                    ),
                }
                for e in events
                if e.get("type") in {"memory_seed", "tool_call", "skill_run", "skill_load", "loop", "compaction", "done"}
            ][:80],
        }
    return JSONResponse(result)


async def serve_out_file(request: Request) -> FileResponse | JSONResponse:
    workspace = request.path_params["workspace"]
    filename = request.path_params["filename"]
    target = (OUT_DIR / workspace / filename).resolve()
    if not target.is_file() or OUT_DIR.resolve() not in target.parents:
        return JSONResponse({"error": "File not found"}, status_code=404)
    return FileResponse(target, filename=target.name)


async def a2a_agent_card(request: Request) -> JSONResponse:
    base_url = str(request.base_url).rstrip("/")
    return JSONResponse(build_agent_card(base_url))


async def a2a_endpoint(request: Request) -> JSONResponse:
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse(
            {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Invalid JSON"}},
            status_code=400,
        )
    resp = await handle_a2a_request(payload, A2A_STORE)
    return JSONResponse(resp)


routes = [
    Route("/", index),
    Route("/health", health),
    Route("/api/overview", api_overview),
    Route("/api/orchestration/{pattern}", api_orchestration, methods=["POST"]),
    Route("/api/eval", api_eval, methods=["POST"]),
    Route("/api/observability/guard", api_guard_test, methods=["POST"]),
    Route("/api/capstone", api_capstone, methods=["POST"]),
    Route("/api/chat", api_chat, methods=["POST"]),
    Route("/api/tools/run", api_tool_run, methods=["POST"]),
    Route("/api/race/summary/{name}", api_race_summary),
    Route("/out/{workspace}/{filename}", serve_out_file),
    Route("/.well-known/agent-card.json", a2a_agent_card),
    Route("/a2a", a2a_endpoint, methods=["POST"]),
    Mount("/web", app=StaticFiles(directory=WEB_DIR), name="web"),
]

app = Starlette(routes=routes)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def main() -> None:
    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "8000"))
    print(f"Agent Harness Engineering Studio running at http://{host}:{port}")
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == "__main__":
    main()
