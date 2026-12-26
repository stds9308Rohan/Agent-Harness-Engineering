"""Deterministic local chat client implementing Agent Framework's ``BaseChatClient`` interface.

Why this exists:
- Lets every module (M5 orchestration, M6 evaluation, M7 middleware/traces,
  M8 capstone, A2A endpoint, CI tests, and the localhost Studio) run **end-to-end
  with real Agent Framework classes** even when no cloud API key is configured.
- Keeps live mode effortless: call ``resolve_chat_client(prefer_live=True)`` to
  use ``workshop_utils.get_chat_client()`` when credentials exist in ``.env``.
"""

from __future__ import annotations

import os
import re
from typing import Any

from agent_framework import (
    BaseChatClient,
    ChatMiddlewareLayer,
    ChatResponse,
    ChatResponseUpdate,
    Content,
    FunctionInvocationLayer,
    Message,
    ResponseStream,
)

SIGN_OFF = "[Contoso Support]"


def _message_text(msg: Message) -> str:
    if getattr(msg, "text", None):
        return str(msg.text)
    parts = []
    for c in msg.contents or []:
        if getattr(c, "type", None) == "text" and getattr(c, "text", None):
            parts.append(str(c.text))
    return " ".join(parts)


def _tool_results(messages: list[Message]) -> list[tuple[str, str]]:
    out = []
    for m in messages:
        for c in m.contents or []:
            if getattr(c, "type", None) == "function_result":
                out.append((str(getattr(c, "call_id", "")), str(getattr(c, "result", ""))))
    return out


def _available_tool_names(options: dict[str, Any]) -> set[str]:
    names: set[str] = set()
    for t in options.get("tools") or []:
        if hasattr(t, "name"):
            names.add(str(t.name))
        elif isinstance(t, dict):
            fn = t.get("function") or t
            if "name" in fn:
                names.add(str(fn["name"]))
    return names


def _instructions_text(messages: list[Message], options: dict[str, Any]) -> str:
    inst = str(options.get("instructions") or "")
    sys_texts = [_message_text(m) for m in messages if str(getattr(m, "role", "")) == "system"]
    return (inst + "\n" + "\n".join(sys_texts)).strip()


def _usage(in_text: str, out_text: str) -> dict[str, int]:
    in_tok = max(len(in_text) // 4 + 28, 32)
    out_tok = max(len(out_text) // 4 + 14, 18)
    return {
        "input_token_count": in_tok,
        "output_token_count": out_tok,
        "total_token_count": in_tok + out_tok,
    }


class LocalDemoChatClient(FunctionInvocationLayer, ChatMiddlewareLayer, BaseChatClient):
    """Deterministic tool-calling local chat client for offline execution & tests."""

    def __init__(self, *, model_name: str = "harness-local-demo") -> None:
        super().__init__()
        self.model_name = model_name
        self._call_counter = 0

    def _next_call_id(self) -> str:
        self._call_counter += 1
        return f"demo-call-{self._call_counter}"

    def _plan_response(
        self,
        messages: list[Message],
        options: dict[str, Any],
    ) -> tuple[list[Content], str]:
        inst = _instructions_text(messages, options)
        inst_low = inst.lower()
        tools = _available_tool_names(options)
        results = _tool_results(messages)
        user_msgs = [_message_text(m) for m in messages if str(getattr(m, "role", "")) == "user"]
        latest_user = user_msgs[-1] if user_msgs else ""
        all_text = " ".join(_message_text(m) for m in messages)

        # --- 1. Handoff / triage routing (M5) ---
        if "route support tickets" in inst_low or "handoff_to_" in " ".join(tools):
            low = latest_user.lower()
            target_tool = None
            if any(k in low for k in ("refund", "money back", "return my", "cancel order")):
                target_tool = next((t for t in tools if "refund" in t), None)
            elif any(k in low for k in ("payment", "charged", "invoice", "billing", "card")):
                target_tool = next((t for t in tools if "billing" in t), None)
            elif any(k in low for k in ("crash", "error", "bug", "timeout", "login", "broken", "500")):
                target_tool = next((t for t in tools if "technical" in t), None)
            else:
                target_tool = next((t for t in tools if "billing" in t or "technical" in t), None)
            if target_tool and not results:
                return [Content.from_function_call(self._next_call_id(), target_tool, arguments={})], ""

        # --- 2. Contoso Retail support bot (M6) ---
        if "lookup_order" in tools or "check_return_eligibility" in tools:
            is_improved = SIGN_OFF in inst or "normalise the order id" in inst_low or "normalize the order id" in inst_low
            raw_match = re.search(r"#?\s*cr[-\s]?\d{4}", latest_user, re.I)
            raw_id = raw_match.group(0).strip() if raw_match else "CR-0000"
            norm_id = raw_id.lstrip("#").replace(" ", "").upper()
            wants_return = any(w in latest_user.lower() for w in ("return", "eligible", "refund"))
            chosen_tool = "check_return_eligibility" if wants_return else "lookup_order"

            if not results:
                # Deliberate M6 contrast: vague agent passes sloppy raw id; improved normalizes it.
                arg_id = norm_id if is_improved else raw_id
                return [
                    Content.from_function_call(
                        self._next_call_id(),
                        chosen_tool,
                        arguments={"order_id": arg_id},
                    )
                ], ""

            last_result = results[-1][1]
            if is_improved:
                if "NOT FOUND" in last_result:
                    text = (
                        f"I could not find order {norm_id} in the Contoso system. "
                        f"Please double-check the order number, or I can hand off to the Contoso support team. "
                        f"{SIGN_OFF}"
                    )
                else:
                    text = f"{last_result}\nIf you need anything else, our support team is happy to help. {SIGN_OFF}"
                return [Content.from_text(text)], text

            # Deliberate M6 failure mode for the vague prompt (teaches why evals matter!).
            if "NOT FOUND" in last_result:
                text = "I checked and couldn't locate it right now."
            else:
                text = f"Checked your order {norm_id} — please review your account for details."
            return [Content.from_text(text)], text

        # --- 3. Trip Planner / Capstone (M8) ---
        if "get_weather" in tools and "convert_currency" in tools:
            called = {
                str(getattr(c, "name", ""))
                for m in messages
                for c in (m.contents or [])
                if getattr(c, "type", None) == "function_call"
            }
            city_match = re.search(r"\b(Tokyo|Kyoto|Seattle|Bengaluru|Mumbai|London|Paris|Singapore|New York)\b", latest_user, re.I)
            city = city_match.group(1) if city_match else "Tokyo"
            amt_match = re.search(r"\$?(\d+(?:\.\d+)?)", latest_user)
            # Pick dollar amount if present, otherwise 200.
            dollar_match = re.search(r"\$(\d+(?:\.\d+)?)", latest_user)
            amount = float(dollar_match.group(1)) if dollar_match else 200.0
            low = latest_user.lower()
            to_cur = "JPY" if ("yen" in low or "jpy" in low or city.lower() in {"tokyo", "kyoto"}) else (
                "INR" if ("inr" in low or "rupee" in low or city.lower() in {"bengaluru", "mumbai"}) else (
                    "EUR" if ("eur" in low or "euro" in low or city.lower() == "paris") else "GBP"
                )
            )
            calls: list[Content] = []
            if "get_weather" not in called:
                calls.append(Content.from_function_call(self._next_call_id(), "get_weather", arguments={"location": city}))
            if "convert_currency" not in called:
                calls.append(
                    Content.from_function_call(
                        self._next_call_id(),
                        "convert_currency",
                        arguments={"amount": amount, "to_currency": to_cur},
                    )
                )
            if "convert_units" in tools and ("km" in low or "mile" in low or "mi " in low) and "convert_units" not in called:
                calls.append(
                    Content.from_function_call(
                        self._next_call_id(),
                        "convert_units",
                        arguments={"value": 26.2, "from_unit": "mi", "to_unit": "km"},
                    )
                )
            if calls:
                return calls, ""

            summary = " | ".join(r for _, r in results)
            currency_word = "yen" if to_cur == "JPY" else to_cur
            text = (
                f"Here is your 2-day {city} plan:\n"
                f"- Weather & Budget: {summary} ({currency_word})\n"
                f"- Day 1: Morning landmark walk, local lunch, afternoon museum & neighborhood market, evening skyline dinner.\n"
                f"- Day 2: Transit-friendly cultural district, specialty coffee stop, souvenir shopping, and airport buffer.\n"
                f"Practical tip: Carry a transit card and keep offline maps downloaded."
            )
            return [Content.from_text(text)], text

        # --- 4. Single weather tool (M7) ---
        if "get_weather" in tools:
            if not results:
                city_match = re.search(r"\b(Seattle|Kyoto|Tokyo|Bengaluru|London|Paris)\b", latest_user, re.I)
                city = city_match.group(1) if city_match else "Seattle"
                return [
                    Content.from_function_call(self._next_call_id(), "get_weather", arguments={"location": city})
                ], ""
            last = results[-1][1]
            umbrella = " Bring an umbrella." if "rain" in last.lower() or "drizzle" in last.lower() else ""
            text = f"{last}{umbrella}"
            return [Content.from_text(text)], text

        # --- 5. Multi-agent specialist personas (M5) ---
        if "billing specialist" in inst_low or "handle billing questions" in inst_low:
            text = "I have reviewed your billing concern and flagged the duplicate charge for automatic reversal within 3–5 business days. You will receive an email receipt once the refund settles."
        elif "technical specialist" in inst_low or "handle technical faults" in inst_low:
            text = "I checked the service logs and identified a transient gateway timeout affecting your session. Please clear your auth cache and retry; I have also opened a diagnostic ticket."
        elif "refunds specialist" in inst_low or "handle refunds" in inst_low:
            text = "Your refund request meets the 30-day policy window (CONTOSO-RET-30). I have initiated return authorization #RMA-4821 and issued a prepaid drop-off label."
        elif "copywriter" in inst_low:
            text = "Ride farther, spend smarter — the commuter eBike built for real city budgets."
        elif "thoughtful reviewer" in inst_low:
            text = "Strong value proposition and crisp rhythm; consider adding one concrete proof point (range or price) to anchor trust."
        elif "editor" in inst_low and ("revise" in inst_low or "second draft" in inst_low):
            text = "Ride 50 miles on one charge for under $799 — the commuter eBike built for real city budgets."
        elif "restate the user's idea" in inst_low:
            text = f"Proposal under review: {latest_user.replace('Idea:', '').strip()}"
        elif "optimist" in inst_low or "upbeat pros" in inst_low:
            text = "Pros: (1) Cuts recurring packaging waste and builds strong brand loyalty. (2) Predictable subscription revenue improves unit economics."
        elif "skeptic" in inst_low or "honest cons" in inst_low:
            text = "Cons: (1) Refill logistics and return shipping can erode margins. (2) Consumers may resist upfront switching friction."
        elif "risk" in inst_low:
            text = "Key risk: Supply-chain delays or leaky refill containers causing early subscriber churn."
        elif "synthesizes one recommendation" in inst_low or "aggregator" in inst_low:
            text = "Recommendation: Pilot in one metro area with durable aluminum dispensers, measure 90-day retention, and lock unit shipping costs before national rollout."
        elif "research agent" in inst_low:
            topic = latest_user.strip() or "enterprise AI agent harnesses"
            text = (
                f"Research findings on '{topic}':\n"
                "- Reliable agents pair tool loops with structured context, memory, and compaction.\n"
                "- Deterministic evaluation gates prevent silent quality regressions in CI.\n"
                "- OpenTelemetry spans plus guardrail middleware make token cost and failures visible."
            )
        elif "writer agent" in inst_low or "synthesizes findings" in inst_low:
            text = (
                f"Executive Brief:\n{latest_user[:360]}\n\n"
                "Takeaway: Ship agents with a measured harness — tools, memory, evaluation gates, and runtime observability."
            )
        elif "architect" in inst_low:
            text = "Architect perspective: Separate stateless reasoning from stateful harness components (todos, memory, compaction, middleware) for clean testing."
        elif "sre" in inst_low or "reliability engineer" in inst_low:
            text = "SRE perspective: Attach OpenTelemetry tracing, budget limits, secret redaction, and regression evals to every deployment pipeline."
        elif "security reviewer" in inst_low:
            text = "Security perspective: Enforce explicit tool approval modes, PII/secret redaction middleware, and scoped MCP allow-lists."
        elif "redacted" in all_text or "***" in all_text:
            text = "Received your sanitized message safely (sensitive values were redacted before model inference). How else can I help?"
        elif "capital of france" in latest_user.lower():
            text = "The capital of France is Paris."
        else:
            text = f"Local demo response for: {latest_user[:220]}"

        return [Content.from_text(text)], text

    def _inner_get_response(
        self,
        *,
        messages: Any,
        stream: bool,
        options: Any,
        **kwargs: Any,
    ) -> Any:
        msg_list = list(messages or [])
        opts = dict(options or {})
        contents, out_text = self._plan_response(msg_list, opts)
        in_text = " ".join(_message_text(m) for m in msg_list) + " " + str(opts.get("instructions") or "")
        usage = _usage(in_text, out_text or "tool_call")

        if stream:
            async def _gen():
                yield ChatResponseUpdate(
                    role="assistant",
                    contents=contents,
                    response_id=f"demo-resp-{self._call_counter}",
                    model_id=self.model_name,
                )

            return ResponseStream(_gen(), finalizer=ChatResponse.from_updates)

        async def _resp() -> ChatResponse:
            return ChatResponse(
                messages=[Message(role="assistant", contents=contents)],
                response_id=f"demo-resp-{self._call_counter}",
                model=self.model_name,
                usage_details=usage,
            )

        return _resp()


def live_provider_configured() -> tuple[bool, str]:
    """Check whether credentials for a live LLM provider are present in env vars."""
    provider = os.getenv("MODEL_PROVIDER", "").strip().lower()
    if provider == "openai" and os.getenv("OPENAI_API_KEY"):
        return True, "openai"
    if provider == "azure-openai" and os.getenv("AZURE_OPENAI_ENDPOINT") and os.getenv("AZURE_OPENAI_API_KEY"):
        return True, "azure-openai"
    if provider == "anthropic" and os.getenv("ANTHROPIC_API_KEY"):
        return True, "anthropic"
    if provider == "gemini" and os.getenv("GEMINI_API_KEY"):
        return True, "gemini"
    if provider == "ollama" and os.getenv("OLLAMA_MODEL"):
        return True, "ollama"
    if provider == "foundry" and os.getenv("FOUNDRY_PROJECT_ENDPOINT"):
        return True, "foundry"
    return False, provider or "demo"


def resolve_chat_client(*, prefer_live: bool = False) -> tuple[Any, str]:
    """Return ``(chat_client, mode)`` where ``mode`` is ``'live:<provider>'`` or ``'demo'``."""
    configured, provider = live_provider_configured()
    if prefer_live and configured:
        try:
            from workshop_utils import get_chat_client

            return get_chat_client(), f"live:{provider}"
        except Exception:
            pass
    return LocalDemoChatClient(), "demo"
