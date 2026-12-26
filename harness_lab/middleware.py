"""Production middleware: token/cost accumulation, secret guardrails, and trace waterfall recording (M7).

Implements the M7 operationalization checklist and exercises:
- Token & estimated USD cost accumulator across multiple inner model calls
- Secret guardrail supporting both ``redact`` (mask & continue) and ``block`` (short-circuit)
- Local waterfall ``TraceRecorder`` producing structured nested spans with zero external services
"""

from __future__ import annotations

import re
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from agent_framework import (
    ChatContext,
    ChatResponse,
    Content,
    FunctionInvocationContext,
    Message,
    chat_middleware,
    function_middleware,
)

# Illustrative reference rates per 1M tokens (USD) for cost-management demos.
DEFAULT_INPUT_PRICE_PER_1M = 2.50
DEFAULT_OUTPUT_PRICE_PER_1M = 10.00

SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("openai_key", re.compile(r"\bsk-[A-Za-z0-9_-]{8,}\b")),
    ("bearer_token", re.compile(r"\bBearer\s+[A-Za-z0-9._-]{8,}", re.I)),
    ("password_assignment", re.compile(r"(password|passwd|pwd|secret|api[_-]?key)\s*(?:is|=|:)\s*['\"]?([^\s,'\";]+)", re.I)),
    ("email", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    ("card_number", re.compile(r"\b(?:\d[ -]?){13,16}\b")),
]


@dataclass
class UsageRecord:
    call_index: int
    agent_name: str
    input_tokens: int
    output_tokens: int
    total_tokens: int
    duration_ms: float
    estimated_cost_usd: float


@dataclass
class UsageAccumulator:
    """Accumulates token counts, call counts, latency, and estimated cost across agent runs."""

    input_price_per_1m: float = DEFAULT_INPUT_PRICE_PER_1M
    output_price_per_1m: float = DEFAULT_OUTPUT_PRICE_PER_1M
    records: list[UsageRecord] = field(default_factory=list)

    def add(
        self,
        *,
        agent_name: str,
        input_tokens: int,
        output_tokens: int,
        duration_ms: float = 0.0,
    ) -> UsageRecord:
        total = input_tokens + output_tokens
        cost = (
            (input_tokens / 1_000_000) * self.input_price_per_1m
            + (output_tokens / 1_000_000) * self.output_price_per_1m
        )
        rec = UsageRecord(
            call_index=len(self.records) + 1,
            agent_name=agent_name,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total,
            duration_ms=round(duration_ms, 2),
            estimated_cost_usd=round(cost, 6),
        )
        self.records.append(rec)
        return rec

    def summary(self) -> dict[str, Any]:
        in_tok = sum(r.input_tokens for r in self.records)
        out_tok = sum(r.output_tokens for r in self.records)
        tot_tok = sum(r.total_tokens for r in self.records)
        cost = sum(r.estimated_cost_usd for r in self.records)
        dur = sum(r.duration_ms for r in self.records)
        return {
            "model_calls": len(self.records),
            "input_tokens": in_tok,
            "output_tokens": out_tok,
            "total_tokens": tot_tok,
            "total_duration_ms": round(dur, 2),
            "estimated_cost_usd": round(cost, 6),
            "calls": [r.__dict__ for r in self.records],
        }


@dataclass
class GuardEvent:
    mode: str
    action: str  # "passed" | "redacted" | "blocked"
    findings: list[str]
    original_preview: str
    sanitized_preview: str


@dataclass
class GuardLog:
    events: list[GuardEvent] = field(default_factory=list)

    def to_list(self) -> list[dict[str, Any]]:
        return [e.__dict__ for e in self.events]


@dataclass
class TraceSpan:
    span_id: str
    parent_id: str | None
    name: str
    kind: str  # "workflow" | "agent" | "chat" | "tool" | "guard"
    start_ms: float
    duration_ms: float
    status: str = "ok"
    attributes: dict[str, Any] = field(default_factory=dict)


class TraceRecorder:
    """In-memory waterfall trace collector (works locally with zero external collector)."""

    def __init__(self, trace_name: str = "agent-harness-run") -> None:
        self.trace_name = trace_name
        self.trace_id = uuid.uuid4().hex[:16]
        self._t0 = time.perf_counter()
        self._stack: list[str] = []
        self.spans: list[TraceSpan] = []

    def now_ms(self) -> float:
        return round((time.perf_counter() - self._t0) * 1000.0, 2)

    def start_span(self, name: str, kind: str, attributes: dict[str, Any] | None = None) -> tuple[str, float]:
        sid = uuid.uuid4().hex[:10]
        self._stack.append(sid)
        return sid, self.now_ms()

    def end_span(
        self,
        span_id: str,
        name: str,
        kind: str,
        start_ms: float,
        *,
        status: str = "ok",
        attributes: dict[str, Any] | None = None,
    ) -> TraceSpan:
        parent_id = None
        if span_id in self._stack:
            idx = self._stack.index(span_id)
            if idx > 0:
                parent_id = self._stack[idx - 1]
            self._stack.pop(idx)
        end_ms = self.now_ms()
        span = TraceSpan(
            span_id=span_id,
            parent_id=parent_id,
            name=name,
            kind=kind,
            start_ms=start_ms,
            duration_ms=round(max(end_ms - start_ms, 0.2), 2),
            status=status,
            attributes=attributes or {},
        )
        self.spans.append(span)
        return span

    def add_instant_span(self, name: str, kind: str, attributes: dict[str, Any] | None = None, status: str = "ok") -> TraceSpan:
        sid = uuid.uuid4().hex[:10]
        parent_id = self._stack[-1] if self._stack else None
        span = TraceSpan(
            span_id=sid,
            parent_id=parent_id,
            name=name,
            kind=kind,
            start_ms=self.now_ms(),
            duration_ms=0.5,
            status=status,
            attributes=attributes or {},
        )
        self.spans.append(span)
        return span

    def to_dict(self) -> dict[str, Any]:
        ordered = sorted(self.spans, key=lambda s: (s.start_ms, s.span_id))
        total_ms = max((s.start_ms + s.duration_ms for s in ordered), default=0.0)
        return {
            "trace_id": self.trace_id,
            "trace_name": self.trace_name,
            "total_duration_ms": round(total_ms, 2),
            "span_count": len(ordered),
            "spans": [s.__dict__ for s in ordered],
        }


def scan_and_redact_text(text: str) -> tuple[str, list[str]]:
    """Detect sensitive values in ``text`` and return ``(redacted_text, finding_labels)``."""
    findings: list[str] = []
    sanitized = text
    for label, pattern in SECRET_PATTERNS:
        if pattern.search(sanitized):
            findings.append(label)
            if label == "password_assignment":
                sanitized = pattern.sub(lambda m: f"{m.group(1)}=***", sanitized)
            else:
                sanitized = pattern.sub("***", sanitized)
    # Also catch bare mention of "password" so M7 exercise inputs still trigger cleanly.
    if "password" in text.lower() and "password_assignment" not in findings:
        findings.append("password_keyword")
        sanitized = re.sub(r"password", "***", sanitized, flags=re.I)
    return sanitized, findings


def create_usage_middleware(accumulator: UsageAccumulator, agent_name: str = "Agent"):
    """Build ``@chat_middleware`` that records token usage and cost for every model call."""

    @chat_middleware
    async def usage_tracker(context: ChatContext, call_next: Callable[[], Awaitable[None]]) -> None:
        t0 = time.perf_counter()
        await call_next()
        dt_ms = (time.perf_counter() - t0) * 1000.0
        response = context.result
        if isinstance(response, ChatResponse):
            usage = response.usage_details or {}
            in_tok = int(usage.get("input_token_count") or 0)
            out_tok = int(usage.get("output_token_count") or 0)
            if in_tok == 0 and out_tok == 0:
                # Fallback rough character estimate if a provider omitted usage_details.
                in_chars = sum(len(getattr(m, "text", "") or "") for m in context.messages)
                out_chars = len(response.text or "")
                in_tok = max(in_chars // 4, 1)
                out_tok = max(out_chars // 4, 1)
            accumulator.add(
                agent_name=agent_name,
                input_tokens=in_tok,
                output_tokens=out_tok,
                duration_ms=dt_ms,
            )

    return usage_tracker


def create_secret_guard_middleware(
    mode: Literal["redact", "block"] = "redact",
    guard_log: GuardLog | None = None,
    recorder: TraceRecorder | None = None,
):
    """Build ``@chat_middleware`` that either blocks or redacts sensitive data before the LLM call."""

    @chat_middleware
    async def secret_guard(context: ChatContext, call_next: Callable[[], Awaitable[None]]) -> None:
        combined = " ".join(getattr(m, "text", "") or "" for m in context.messages)
        sanitized, findings = scan_and_redact_text(combined)
        if not findings:
            if guard_log is not None:
                guard_log.events.append(
                    GuardEvent(
                        mode=mode,
                        action="passed",
                        findings=[],
                        original_preview=combined[:140],
                        sanitized_preview=combined[:140],
                    )
                )
            await call_next()
            return

        if mode == "block":
            if guard_log is not None:
                guard_log.events.append(
                    GuardEvent(
                        mode=mode,
                        action="blocked",
                        findings=findings,
                        original_preview=sanitized[:140],
                        sanitized_preview="[BLOCKED BEFORE MODEL CALL]",
                    )
                )
            if recorder is not None:
                recorder.add_instant_span(
                    "guardrail:secret_block",
                    "guard",
                    {"findings": findings, "action": "blocked"},
                    status="blocked",
                )
            context.result = ChatResponse(
                messages=[
                    Message(
                        role="assistant",
                        contents=[
                            Content.from_text(
                                f"[guard] Blocked request before calling the model (detected: {', '.join(findings)})."
                            )
                        ],
                    )
                ]
            )
            return

        # Redact mode: mutate message text contents in place and proceed to the model.
        for msg in context.messages:
            for c in msg.contents or []:
                if getattr(c, "type", None) == "text" and getattr(c, "text", None):
                    new_text, _ = scan_and_redact_text(c.text)
                    c.text = new_text
        if guard_log is not None:
            guard_log.events.append(
                GuardEvent(
                    mode=mode,
                    action="redacted",
                    findings=findings,
                    original_preview=combined[:140],
                    sanitized_preview=sanitized[:140],
                )
            )
        if recorder is not None:
            recorder.add_instant_span(
                "guardrail:secret_redact",
                "guard",
                {"findings": findings, "action": "redacted"},
                status="warn",
            )
        await call_next()

    return secret_guard


def create_tracing_middleware(recorder: TraceRecorder, agent_name: str = "Agent"):
    """Build ``(chat_mw, tool_mw)`` pair that captures nested LLM & tool spans locally."""

    @chat_middleware
    async def trace_chat(context: ChatContext, call_next: Callable[[], Awaitable[None]]) -> None:
        sid, t0 = recorder.start_span(f"llm:{agent_name}", "chat")
        status = "ok"
        attrs: dict[str, Any] = {"agent": agent_name, "messages": len(context.messages)}
        try:
            await call_next()
            resp = context.result
            if isinstance(resp, ChatResponse):
                usage = resp.usage_details or {}
                attrs["input_tokens"] = usage.get("input_token_count")
                attrs["output_tokens"] = usage.get("output_token_count")
                attrs["total_tokens"] = usage.get("total_token_count")
        except Exception as exc:
            status = "error"
            attrs["error"] = type(exc).__name__
            raise
        finally:
            recorder.end_span(sid, f"llm:{agent_name}", "chat", t0, status=status, attributes=attrs)

    @function_middleware
    async def trace_tool(context: FunctionInvocationContext, call_next: Callable[[], Awaitable[None]]) -> None:
        tool_name = getattr(context.function, "name", "tool")
        sid, t0 = recorder.start_span(f"tool:{tool_name}", "tool")
        status = "ok"
        attrs: dict[str, Any] = {"tool": tool_name}
        try:
            await call_next()
        except Exception as exc:
            status = "error"
            attrs["error"] = type(exc).__name__
            raise
        finally:
            recorder.end_span(sid, f"tool:{tool_name}", "tool", t0, status=status, attributes=attrs)

    return trace_chat, trace_tool
