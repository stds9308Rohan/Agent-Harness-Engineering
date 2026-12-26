"""A2A (Agent-to-Agent) Protocol support — Agent Card, JSON-RPC 2.0 handler, and task store (M8 & Lab 4).

Exposes the project's harness agents over the open A2A protocol specification:
- ``GET /.well-known/agent-card.json`` returns the discoverable Agent Card
- ``POST /a2a`` accepts JSON-RPC 2.0 methods: ``message/send``, ``tasks/get``, ``tasks/list``, ``tasks/cancel``
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from .capstone import run_capstone_trip_planner
from .orchestration import run_handoff_support


def build_agent_card(base_url: str = "http://127.0.0.1:8000") -> dict[str, Any]:
    """Return a standard A2A Agent Card advertising this harness runtime."""
    base = base_url.rstrip("/")
    return {
        "name": "Agent Harness Engineering Capstone",
        "description": (
            "Multi-capability Microsoft Agent Framework harness runtime exposing trip planning, "
            "Contoso order support triage, and enterprise tool orchestration over A2A."
        ),
        "url": f"{base}/a2a",
        "version": "1.0.0",
        "protocolVersion": "0.2.1",
        "provider": {
            "organization": "stds9308Rohan / Agent-Harness-Engineering",
            "url": "https://github.com/stds9308Rohan/Agent-Harness-Engineering",
        },
        "capabilities": {
            "streaming": False,
            "pushNotifications": False,
            "stateTransitionHistory": True,
        },
        "defaultInputModes": ["text/plain"],
        "defaultOutputModes": ["text/plain"],
        "skills": [
            {
                "id": "trip-planner",
                "name": "Harness Trip Planner",
                "description": "Plans itineraries using weather, currency, skills, and durable memory.",
                "tags": ["travel", "harness", "tools"],
                "examples": ["Plan a 2-day Tokyo trip with weather and $200 in yen."],
            },
            {
                "id": "support-triage",
                "name": "Contoso Multi-Agent Support Triage",
                "description": "Routes billing, technical, and refund tickets to specialist agents via HandoffBuilder.",
                "tags": ["support", "handoff", "multi-agent"],
                "examples": ["My payment failed twice and I was charged anyway."],
            },
        ],
    }


@dataclass
class A2ATaskStore:
    tasks: dict[str, dict[str, Any]] = field(default_factory=dict)

    def create(self, text: str, *, context_id: str | None = None) -> dict[str, Any]:
        tid = f"task-{uuid.uuid4().hex[:10]}"
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        task = {
            "id": tid,
            "contextId": context_id or f"ctx-{uuid.uuid4().hex[:8]}",
            "status": {"state": "submitted", "timestamp": now},
            "history": [
                {
                    "role": "user",
                    "parts": [{"kind": "text", "text": text}],
                }
            ],
            "artifacts": [],
        }
        self.tasks[tid] = task
        return task

    def complete(self, task_id: str, output_text: str, metadata: dict[str, Any] | None = None) -> dict[str, Any]:
        task = self.tasks[task_id]
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        task["status"] = {"state": "completed", "timestamp": now}
        task["history"].append(
            {
                "role": "agent",
                "parts": [{"kind": "text", "text": output_text}],
            }
        )
        task["artifacts"] = [
            {
                "artifactId": f"art-{uuid.uuid4().hex[:8]}",
                "name": "agent-response",
                "parts": [{"kind": "text", "text": output_text}],
                "metadata": metadata or {},
            }
        ]
        return task

    def cancel(self, task_id: str) -> dict[str, Any] | None:
        task = self.tasks.get(task_id)
        if not task:
            return None
        task["status"] = {
            "state": "canceled",
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        return task


def _extract_user_text(params: dict[str, Any]) -> str:
    msg = params.get("message") or {}
    parts = msg.get("parts") or []
    texts = [str(p.get("text", "")) for p in parts if isinstance(p, dict) and p.get("text")]
    return " ".join(texts).strip()


async def handle_a2a_request(payload: dict[str, Any], store: A2ATaskStore) -> dict[str, Any]:
    """Handle one A2A JSON-RPC 2.0 request and return a JSON-RPC response dict."""
    req_id = payload.get("id", 1)
    method = payload.get("method", "")
    params = payload.get("params") or {}

    if method == "message/send":
        text = _extract_user_text(params)
        if not text:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32602, "message": "Missing message.parts[].text"},
            }
        task = store.create(text, context_id=params.get("contextId"))
        low = text.lower()
        if any(k in low for k in ("payment", "charged", "refund", "billing", "error", "crash", "ticket", "order")):
            res = await run_handoff_support(text)
            reply = res["steps"][-1]["text"] if res["steps"] else "Routed to support."
            meta = {"skill": "support-triage", "routed_to": res["routed_to"], "mode": res["mode"]}
        else:
            res = await run_capstone_trip_planner(text)
            reply = res["answer"]
            meta = {"skill": "trip-planner", "mode": res["mode"], "usage": res["usage"]}
        store.complete(task["id"], reply, meta)
        return {"jsonrpc": "2.0", "id": req_id, "result": task}

    if method == "tasks/get":
        tid = str(params.get("id", ""))
        task = store.tasks.get(tid)
        if not task:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32001, "message": f"Task not found: {tid}"},
            }
        return {"jsonrpc": "2.0", "id": req_id, "result": task}

    if method == "tasks/list":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"tasks": list(store.tasks.values())},
        }

    if method == "tasks/cancel":
        tid = str(params.get("id", ""))
        task = store.cancel(tid)
        if not task:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32001, "message": f"Task not found: {tid}"},
            }
        return {"jsonrpc": "2.0", "id": req_id, "result": task}

    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }
