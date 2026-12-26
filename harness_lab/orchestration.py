"""Multi-agent orchestration patterns built with real Microsoft Agent Framework primitives (M5 & Lab 4).

Includes every pattern covered in ``agenda.md`` and ``docs/modules/05-orchestration.ipynb``:
- Sequential pipeline (``SequentialBuilder``)
- Fan-out → Fan-in aggregator (``WorkflowBuilder``: intake → optimist/skeptic/risk → editor)
- Revision loop (``WorkflowBuilder``: writer → reviewer → editor second draft)
- Low-level typed ``Executor`` + ``@handler`` graph (upper → excite "!!!" → reverse + checkpoint storage)
- Specialist handoff triage (``HandoffBuilder``: triage ↔ billing / technical / refunds)
- Managed group chat (``GroupChatBuilder``: architect / sre / security reviewer)
- Human-in-the-loop approval workflow (checkpointed Research → Approval Gate → Writer)
"""

from __future__ import annotations

from typing import Any, cast

from agent_framework import (
    Agent,
    AgentResponse,
    Executor,
    InMemoryCheckpointStorage,
    Message,
    WorkflowBuilder,
    WorkflowContext,
    executor,
    handler,
)
from agent_framework.orchestrations import GroupChatBuilder, HandoffBuilder, SequentialBuilder
from typing_extensions import Never

from .demo_client import resolve_chat_client
from .middleware import TraceRecorder, UsageAccumulator, create_tracing_middleware, create_usage_middleware


def _extract_outputs(events: Any) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    for output in cast(list[Any], events.get_outputs()):
        if isinstance(output, AgentResponse):
            text = (output.text or "").strip()
            if not text:
                continue
            author = "agent"
            if output.messages and getattr(output.messages[0], "author_name", None):
                author = str(output.messages[0].author_name)
            items.append({"agent": author, "text": text})
        elif isinstance(output, list):
            for msg in output:
                txt = getattr(msg, "text", None) or ""
                if str(txt).strip():
                    author = str(getattr(msg, "author_name", None) or getattr(msg, "role", "agent"))
                    items.append({"agent": author, "text": str(txt).strip()})
        else:
            s = str(output).strip()
            if s:
                items.append({"agent": "executor", "text": s})
    return items


def _make_agent(
    client: Any,
    name: str,
    instructions: str,
    *,
    handoff: bool = False,
    recorder: TraceRecorder | None = None,
    accumulator: UsageAccumulator | None = None,
) -> Agent:
    mw = []
    if accumulator is not None:
        mw.append(create_usage_middleware(accumulator, agent_name=name))
    if recorder is not None:
        chat_mw, tool_mw = create_tracing_middleware(recorder, agent_name=name)
        mw.extend([chat_mw, tool_mw])
    return Agent(
        client=client,
        name=name,
        instructions=instructions,
        require_per_service_call_history_persistence=handoff,
        middleware=mw or None,
    )


async def run_sequential_pipeline(
    prompt: str = "Write a tagline for a budget-friendly eBike.",
    *,
    client: Any | None = None,
) -> dict[str, Any]:
    """Run ``SequentialBuilder``: writer → reviewer."""
    client, mode = (client, "custom") if client is not None else resolve_chat_client()
    recorder = TraceRecorder("sequential-pipeline")
    acc = UsageAccumulator()
    sid, t0 = recorder.start_span("workflow:sequential", "workflow")

    writer = _make_agent(
        client,
        "writer",
        "You are a concise copywriter. Write a single punchy marketing sentence for the prompt.",
        recorder=recorder,
        accumulator=acc,
    )
    reviewer = _make_agent(
        client,
        "reviewer",
        "You are a thoughtful reviewer. Give brief, actionable feedback on the previous message.",
        recorder=recorder,
        accumulator=acc,
    )
    wf = SequentialBuilder(participants=[writer, reviewer], output_from="all").build()
    events = await wf.run(prompt)
    recorder.end_span(sid, "workflow:sequential", "workflow", t0)

    return {
        "pattern": "sequential",
        "mode": mode,
        "prompt": prompt,
        "steps": _extract_outputs(events),
        "final_state": str(events.get_final_state()),
        "usage": acc.summary(),
        "trace": recorder.to_dict(),
    }


async def run_revision_loop(
    prompt: str = "Write a tagline for a budget-friendly eBike.",
    *,
    client: Any | None = None,
) -> dict[str, Any]:
    """Run ``WorkflowBuilder`` revision loop: writer → reviewer → editor (second draft)."""
    client, mode = (client, "custom") if client is not None else resolve_chat_client()
    recorder = TraceRecorder("revision-loop")
    acc = UsageAccumulator()
    sid, t0 = recorder.start_span("workflow:revision_loop", "workflow")

    writer = _make_agent(
        client,
        "writer",
        "You are a concise copywriter. Write a single punchy marketing sentence.",
        recorder=recorder,
        accumulator=acc,
    )
    reviewer = _make_agent(
        client,
        "reviewer",
        "You are a thoughtful reviewer. Give brief, actionable feedback.",
        recorder=recorder,
        accumulator=acc,
    )
    editor = _make_agent(
        client,
        "editor",
        "You are an editor. Revise the draft into a sharper second draft incorporating the reviewer feedback.",
        recorder=recorder,
        accumulator=acc,
    )
    wf = (
        WorkflowBuilder(start_executor=writer, output_from="all")
        .add_edge(writer, reviewer)
        .add_edge(reviewer, editor)
        .build()
    )
    events = await wf.run(prompt)
    recorder.end_span(sid, "workflow:revision_loop", "workflow", t0)

    return {
        "pattern": "revision_loop",
        "mode": mode,
        "prompt": prompt,
        "steps": _extract_outputs(events),
        "final_state": str(events.get_final_state()),
        "usage": acc.summary(),
        "trace": recorder.to_dict(),
    }


async def run_fan_out_fan_in(
    idea: str = "Idea: a subscription service for refillable cleaning products.",
    *,
    client: Any | None = None,
) -> dict[str, Any]:
    """Run ``WorkflowBuilder`` fan-out → fan-in: intake → [optimist, skeptic, risk_analyst] → editor."""
    client, mode = (client, "custom") if client is not None else resolve_chat_client()
    recorder = TraceRecorder("fan-out-fan-in")
    acc = UsageAccumulator()
    sid, t0 = recorder.start_span("workflow:fan_out_fan_in", "workflow")

    intake = _make_agent(
        client,
        "intake",
        "Restate the user's idea in one neutral sentence so reviewers can react to it.",
        recorder=recorder,
        accumulator=acc,
    )
    optimist = _make_agent(
        client,
        "optimist",
        "Give two upbeat PROS of the idea. Be brief.",
        recorder=recorder,
        accumulator=acc,
    )
    skeptic = _make_agent(
        client,
        "skeptic",
        "Give two honest CONS of the idea. Be brief.",
        recorder=recorder,
        accumulator=acc,
    )
    risk = _make_agent(
        client,
        "risk_analyst",
        "Name one key RISK to watch. One sentence.",
        recorder=recorder,
        accumulator=acc,
    )
    editor = _make_agent(
        client,
        "editor",
        "You are an aggregator editor that synthesizes one recommendation from all reviewers.",
        recorder=recorder,
        accumulator=acc,
    )

    @executor(id="aggregate")
    async def aggregate_panel(results: list[Any], ctx: WorkflowContext[list[Message]]) -> None:
        lines = []
        for r in results:
            resp = getattr(r, "agent_response", None)
            if resp is not None and (resp.text or "").strip():
                author = resp.messages[0].author_name if resp.messages else "reviewer"
                lines.append(f"[{author}] {resp.text.strip()}")
            else:
                lines.append(str(r))
        await ctx.send_message(
            [Message(role="user", contents=["Synthesize one concise recommendation from:\n" + "\n".join(lines)])]
        )

    panel = (
        WorkflowBuilder(start_executor=intake, output_from="all")
        .add_edge(intake, optimist)
        .add_edge(intake, skeptic)
        .add_edge(intake, risk)
        .add_fan_in_edges([optimist, skeptic, risk], aggregate_panel)
        .add_edge(aggregate_panel, editor)
        .build()
    )
    events = await panel.run(idea)
    recorder.end_span(sid, "workflow:fan_out_fan_in", "workflow", t0)

    return {
        "pattern": "fan_out_fan_in",
        "mode": mode,
        "prompt": idea,
        "steps": _extract_outputs(events),
        "final_state": str(events.get_final_state()),
        "usage": acc.summary(),
        "trace": recorder.to_dict(),
    }


async def run_typed_graph(text: str = "hello world") -> dict[str, Any]:
    """Run low-level typed ``Executor`` graph: UpperCase → Exclaim ('!!!') → Reverse (checkpointed)."""
    recorder = TraceRecorder("typed-executor-graph")
    sid, t0 = recorder.start_span("workflow:typed_graph", "workflow")

    class UpperCase(Executor):
        def __init__(self, id: str):
            super().__init__(id=id)

        @handler
        async def to_upper(self, value: str, ctx: WorkflowContext[str]) -> None:
            esid, et0 = recorder.start_span("executor:upper", "tool")
            out = value.upper()
            recorder.end_span(esid, "executor:upper", "tool", et0, attributes={"output": out})
            await ctx.send_message(out)

    @executor(id="exclaim")
    async def add_exclaim(value: str, ctx: WorkflowContext[str]) -> None:
        esid, et0 = recorder.start_span("executor:exclaim", "tool")
        out = f"{value}!!!"
        recorder.end_span(esid, "executor:exclaim", "tool", et0, attributes={"output": out})
        await ctx.send_message(out)

    @executor(id="reverse")
    async def reverse_text(value: str, ctx: WorkflowContext[Never, str]) -> None:
        esid, et0 = recorder.start_span("executor:reverse", "tool")
        out = value[::-1]
        recorder.end_span(esid, "executor:reverse", "tool", et0, attributes={"output": out})
        await ctx.yield_output(out)

    checkpoints = InMemoryCheckpointStorage()
    upper = UpperCase(id="upper")
    graph = (
        WorkflowBuilder(
            name="typed-executor-graph",
            start_executor=upper,
            output_from="all",
            checkpoint_storage=checkpoints,
        )
        .add_edge(upper, add_exclaim)
        .add_edge(add_exclaim, reverse_text)
        .build()
    )
    events = await graph.run(text)
    saved = await checkpoints.list_checkpoints(workflow_name=graph.name)
    recorder.end_span(sid, "workflow:typed_graph", "workflow", t0)

    outputs = events.get_outputs()
    return {
        "pattern": "typed_graph",
        "mode": "deterministic",
        "input": text,
        "output": outputs[0] if outputs else "",
        "steps": [
            {"agent": "upper", "text": text.upper()},
            {"agent": "exclaim", "text": f"{text.upper()}!!!"},
            {"agent": "reverse", "text": f"{text.upper()}!!!"[::-1]},
        ],
        "checkpoints_saved": len(saved),
        "final_state": str(events.get_final_state()),
        "trace": recorder.to_dict(),
    }


async def run_handoff_support(
    ticket: str = "My payment failed twice and I was charged anyway.",
    *,
    client: Any | None = None,
) -> dict[str, Any]:
    """Run ``HandoffBuilder`` triage → billing / technical / refunds specialist."""
    client, mode = (client, "custom") if client is not None else resolve_chat_client()
    recorder = TraceRecorder("handoff-support")
    acc = UsageAccumulator()
    sid, t0 = recorder.start_span("workflow:handoff", "workflow")

    triage = _make_agent(
        client,
        "triage",
        "You route support tickets to the right specialist (billing, technical, or refunds). Do not answer the question yourself.",
        handoff=True,
        recorder=recorder,
        accumulator=acc,
    )
    billing = _make_agent(
        client,
        "billing",
        "You are a billing specialist. Handle billing questions and payment charges in two sentences.",
        handoff=True,
        recorder=recorder,
        accumulator=acc,
    )
    technical = _make_agent(
        client,
        "technical",
        "You are a technical specialist. Handle technical faults and outages in two sentences.",
        handoff=True,
        recorder=recorder,
        accumulator=acc,
    )
    refunds = _make_agent(
        client,
        "refunds",
        "You are a refunds specialist. Handle refunds, returns, and cancellations in two sentences.",
        handoff=True,
        recorder=recorder,
        accumulator=acc,
    )

    support = (
        HandoffBuilder(participants=[triage, billing, technical, refunds], output_from="all")
        .add_handoff(triage, [billing, technical, refunds])
        .add_handoff(billing, [triage])
        .add_handoff(technical, [triage])
        .add_handoff(refunds, [triage])
        .with_start_agent(triage)
        .build()
    )
    events = await support.run(ticket)
    recorder.end_span(sid, "workflow:handoff", "workflow", t0)

    steps = _extract_outputs(events)
    routed_to = steps[-1]["agent"] if steps else "triage"
    return {
        "pattern": "handoff",
        "mode": mode,
        "ticket": ticket,
        "routed_to": routed_to,
        "steps": steps,
        "final_state": str(events.get_final_state()),
        "usage": acc.summary(),
        "trace": recorder.to_dict(),
    }


async def run_group_chat(
    topic: str = "How should we safely deploy an AI agent harness to production?",
    *,
    client: Any | None = None,
    max_rounds: int = 3,
) -> dict[str, Any]:
    """Run ``GroupChatBuilder`` with round-robin turns across architect, sre, and security reviewer."""
    client, mode = (client, "custom") if client is not None else resolve_chat_client()
    recorder = TraceRecorder("group-chat")
    acc = UsageAccumulator()
    sid, t0 = recorder.start_span("workflow:group_chat", "workflow")

    architect = _make_agent(
        client,
        "architect",
        "You are a systems architect. Give one concise architectural guideline.",
        recorder=recorder,
        accumulator=acc,
    )
    sre = _make_agent(
        client,
        "sre",
        "You are a site reliability engineer (SRE). Give one concise observability or reliability guideline.",
        recorder=recorder,
        accumulator=acc,
    )
    security = _make_agent(
        client,
        "security_reviewer",
        "You are a security reviewer. Give one concise security or guardrail guideline.",
        recorder=recorder,
        accumulator=acc,
    )

    participants = [architect, sre, security]
    order = [p.name for p in participants]

    def round_robin(state: Any) -> str:
        round_idx = getattr(state, "current_round", 0) or 0
        return order[round_idx % len(order)]

    chat = (
        GroupChatBuilder(
            participants=participants,
            selection_func=round_robin,
            max_rounds=max_rounds,
            output_from="all",
        )
        .build()
    )
    events = await chat.run(topic)
    recorder.end_span(sid, "workflow:group_chat", "workflow", t0)

    return {
        "pattern": "group_chat",
        "mode": mode,
        "topic": topic,
        "max_rounds": max_rounds,
        "steps": _extract_outputs(events),
        "final_state": str(events.get_final_state()),
        "usage": acc.summary(),
        "trace": recorder.to_dict(),
    }


async def run_hitl_approval_workflow(
    topic: str = "Enterprise agent harness best practices",
    *,
    approved: bool = True,
    client: Any | None = None,
) -> dict[str, Any]:
    """Run Lab 4 Human-in-the-Loop pattern: Research Agent → Approval Gate (checkpoint) → Writer Agent."""
    client, mode = (client, "custom") if client is not None else resolve_chat_client()
    recorder = TraceRecorder("hitl-approval-workflow")
    acc = UsageAccumulator()
    sid, t0 = recorder.start_span("workflow:hitl", "workflow")

    researcher = _make_agent(
        client,
        "researcher",
        "You are a research agent. Gather 3 concise bullet findings on the topic.",
        recorder=recorder,
        accumulator=acc,
    )
    writer = _make_agent(
        client,
        "writer",
        "You are a writer agent that synthesizes findings into an executive brief.",
        recorder=recorder,
        accumulator=acc,
    )

    r_resp = await researcher.run(topic)
    research_text = (r_resp.text or "").strip()

    steps = [
        {"agent": "researcher", "text": research_text},
        {
            "agent": "human_approval_gate",
            "text": "APPROVED — proceeding to Writer Agent." if approved else "REJECTED — workflow paused before Writer Agent; revision requested.",
        },
    ]

    if approved:
        w_resp = await writer.run(f"Draft a summary from these approved research notes:\n{research_text}")
        steps.append({"agent": "writer", "text": (w_resp.text or "").strip()})
        final_state = "COMPLETED_AFTER_APPROVAL"
    else:
        recorder.add_instant_span(
            "hitl:rejected",
            "guard",
            {"topic": topic, "approved": False},
            status="warn",
        )
        final_state = "PAUSED_AWAITING_REVISION"

    recorder.end_span(sid, "workflow:hitl", "workflow", t0)
    return {
        "pattern": "hitl_approval",
        "mode": mode,
        "topic": topic,
        "approved": approved,
        "steps": steps,
        "final_state": final_state,
        "usage": acc.summary(),
        "trace": recorder.to_dict(),
    }


__all__ = [
    "Message",
    "run_fan_out_fan_in",
    "run_group_chat",
    "run_handoff_support",
    "run_hitl_approval_workflow",
    "run_revision_loop",
    "run_sequential_pipeline",
    "run_typed_graph",
]
