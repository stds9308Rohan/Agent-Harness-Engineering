"""M8 Capstone: Full Agent Harness integration (Tools + Skills + Memory + Todos + Middleware + Quality Gate)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from agent_framework import (
    AgentModeProvider,
    ContextWindowCompactionStrategy,
    FileMemoryProvider,
    InMemoryAgentFileStore,
    LocalEvaluator,
    TodoProvider,
    create_harness_agent,
    evaluate_agent,
    keyword_check,
)

from .demo_client import resolve_chat_client
from .middleware import (
    GuardLog,
    TraceRecorder,
    UsageAccumulator,
    create_secret_guard_middleware,
    create_tracing_middleware,
    create_usage_middleware,
)
from .tools import convert_currency, convert_units, get_weather, search_knowledge_base

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILLS_DIR = REPO_ROOT / "skills"
MEMORY_DIR = REPO_ROOT / "docs" / "modules" / "agent-file-memory"


def get_skills_inventory() -> list[dict[str, Any]]:
    """Discover all Agent Skills stored under ``skills/`` and ``opening-demo/skills/``."""
    out: list[dict[str, Any]] = []
    for base in (SKILLS_DIR, REPO_ROOT / "opening-demo" / "skills"):
        if not base.is_dir():
            continue
        for skill_md in sorted(base.rglob("SKILL.md")):
            folder = skill_md.parent
            text = skill_md.read_text(encoding="utf-8", errors="ignore")
            name = folder.name
            desc = ""
            if text.startswith("---"):
                parts = text.split("---", 2)
                if len(parts) >= 3:
                    for line in parts[1].splitlines():
                        if line.lower().startswith("name:"):
                            name = line.split(":", 1)[1].strip()
                        elif line.lower().startswith("description:"):
                            desc = line.split(":", 1)[1].strip()
            scripts = [p.name for p in sorted((folder / "scripts").glob("*.py"))] if (folder / "scripts").is_dir() else []
            out.append(
                {
                    "name": name,
                    "description": desc,
                    "path": skill_md.relative_to(REPO_ROOT).as_posix(),
                    "scripts": scripts,
                }
            )
    return out


def get_memory_snapshot() -> list[dict[str, str]]:
    """Return durable file-memory entries stored in ``docs/modules/agent-file-memory/``."""
    entries: list[dict[str, str]] = []
    if not MEMORY_DIR.is_dir():
        return entries
    for md in sorted(MEMORY_DIR.rglob("*.md")):
        entries.append(
            {
                "file": md.relative_to(REPO_ROOT).as_posix(),
                "content": md.read_text(encoding="utf-8", errors="ignore").strip(),
            }
        )
    return entries


async def run_capstone_trip_planner(
    query: str = "Plan a 2-day Tokyo trip. Include weather and tell me what $200 is in yen.",
    *,
    guard_mode: Literal["redact", "block"] = "redact",
    client: Any | None = None,
) -> dict[str, Any]:
    """Run the full M8 TripPlanner harness agent with memory, skills, todos, guardrails, usage, trace & quality gate."""
    client, mode = (client, "custom") if client is not None else resolve_chat_client()
    recorder = TraceRecorder("capstone-trip-planner")
    accumulator = UsageAccumulator()
    guard_log = GuardLog()

    store = InMemoryAgentFileStore()
    scope = "traveler-default"
    await store.write(
        f"{scope}/travel_preferences.md",
        "Prefers walkable itineraries, transit cards, and local street-food stops. Budget-conscious.",
    )
    await store.write(
        f"{scope}/travel_preferences_description.md",
        "Traveler style and transit preferences from previous planning sessions.",
    )
    await store.write(
        f"{scope}/memories.md",
        "# Memory Index\n\n- **travel_preferences.md**: Traveler style and transit preferences.\n",
    )
    memory = FileMemoryProvider(store, scope=scope)
    todo = TodoProvider()
    compaction = ContextWindowCompactionStrategy(max_context_window_tokens=64_000, max_output_tokens=8_192)
    chat_mw, tool_mw = create_tracing_middleware(recorder, agent_name="TripPlanner")
    usage_mw = create_usage_middleware(accumulator, agent_name="TripPlanner")
    guard_mw = create_secret_guard_middleware(mode=guard_mode, guard_log=guard_log, recorder=recorder)

    trip_agent = create_harness_agent(
        client=client,
        name="TripPlanner",
        description="Plans trips using weather, currency, unit conversion, and knowledge-base tools.",
        agent_instructions=(
            "You are a friendly enterprise trip planner. Use get_weather and convert_currency when relevant. "
            "Produce a concise day-by-day plan with practical tips."
        ),
        tools=[get_weather, convert_currency, convert_units, search_knowledge_base],
        max_context_window_tokens=64_000,
        max_output_tokens=8_192,
        before_compaction_strategy=compaction,
        after_compaction_strategy=compaction,
        todo_provider=todo,
        mode_provider=AgentModeProvider(default_mode="execute"),
        disable_file_memory=True,
        context_providers=[memory],
        skills_paths=[SKILLS_DIR] if SKILLS_DIR.is_dir() else None,
        disable_web_search=True,
        middleware=[guard_mw, usage_mw, chat_mw, tool_mw],
    )

    sid, t0 = recorder.start_span("capstone:trip_planner", "workflow")
    session = trip_agent.create_session()
    response = await trip_agent.run(query, session=session)
    answer = (response.text or "").strip()
    recorder.end_span(sid, "capstone:trip_planner", "workflow", t0)

    # Lightweight M6 quality gate check on the produced answer (reuse response — no extra model call).
    checks = LocalEvaluator(keyword_check("Tokyo" if "tokyo" in query.lower() else "plan"))
    (eval_res,) = await evaluate_agent(
        agent=trip_agent,
        queries=[query],
        responses=[response],
        evaluators=checks,
        eval_name="CAPSTONE_GATE",
    )

    return {
        "mode": mode,
        "agent": "TripPlanner (create_harness_agent)",
        "query": query,
        "answer": answer,
        "guard_mode": guard_mode,
        "guard_events": guard_log.to_list(),
        "quality_gate": {
            "passed": int(eval_res.passed),
            "total": int(eval_res.total),
            "status": "PASS" if eval_res.passed == eval_res.total else "FAIL",
        },
        "harness_components": [
            "TodoProvider",
            "AgentModeProvider",
            "FileMemoryProvider",
            "SkillsProvider",
            "ContextWindowCompactionStrategy",
            "SecretGuardMiddleware",
            "UsageAccumulator",
            "TraceRecorder",
        ],
        "seeded_memory": "Prefers walkable itineraries, transit cards, and local street-food stops. Budget-conscious.",
        "skills_loaded": [s["name"] for s in get_skills_inventory()],
        "usage": accumulator.summary(),
        "trace": recorder.to_dict(),
    }
