"""Comprehensive offline tests for harness_lab, MCP server, A2A protocol, and the Studio server."""

from __future__ import annotations

import unittest
import warnings

from starlette.testclient import TestClient

from app.server import app
from harness_lab.a2a import A2ATaskStore, build_agent_card, handle_a2a_request
from harness_lab.capstone import get_memory_snapshot, get_skills_inventory, run_capstone_trip_planner
from harness_lab.evaluation import run_contoso_evaluation
from harness_lab.mcp_server import build_mcp_server, get_mcp_tool_catalog
from harness_lab.middleware import scan_and_redact_text
from harness_lab.orchestration import (
    run_fan_out_fan_in,
    run_group_chat,
    run_handoff_support,
    run_hitl_approval_workflow,
    run_revision_loop,
    run_sequential_pipeline,
    run_typed_graph,
)
from harness_lab.tools import (
    check_return_eligibility,
    convert_currency,
    convert_units,
    lookup_order,
    search_conference_sessions,
    search_knowledge_base,
)

warnings.filterwarnings("ignore")


class ToolsTests(unittest.TestCase):
    def test_order_lookup_and_canonical_id(self):
        self.assertIn("CR-1044", lookup_order.func("#cr-1044"))
        self.assertIn("NOT FOUND", lookup_order.func("CR-9999"))

    def test_return_eligibility_cases(self):
        self.assertIn("IS eligible", check_return_eligibility.func("CR-1133"))
        self.assertIn("NOT eligible", check_return_eligibility.func("CR-1077"))
        self.assertIn("gift card", check_return_eligibility.func("CR-1102"))
        self.assertIn("processing", check_return_eligibility.func("CR-1090"))

    def test_currency_units_kb_and_sessions(self):
        self.assertIn("31,400.00 JPY", convert_currency.func(200, "JPY"))
        self.assertIn("42.16 km", convert_units.func(26.2, "mi", "km"))
        self.assertIn("CONTOSO-RET-30", search_knowledge_base.func("return policy"))
        self.assertIn("Agent Harness", search_conference_sessions.func("Agent Harness"))

    def test_secret_scanner_redacts(self):
        redacted, findings = scan_and_redact_text("password is hunter2, key sk-abcd12345678, mail a@b.com")
        self.assertNotIn("hunter2", redacted)
        self.assertNotIn("sk-abcd12345678", redacted)
        self.assertNotIn("a@b.com", redacted)
        self.assertTrue(len(findings) >= 3)


class OrchestrationAndCapstoneTests(unittest.IsolatedAsyncioTestCase):
    async def test_sequential_and_revision(self):
        seq = await run_sequential_pipeline()
        self.assertEqual(len(seq["steps"]), 2)
        rev = await run_revision_loop()
        self.assertEqual(len(rev["steps"]), 3)

    async def test_fan_out_fan_in_and_typed_graph(self):
        fan = await run_fan_out_fan_in()
        self.assertEqual(len(fan["steps"]), 5)
        graph = await run_typed_graph("hello world")
        self.assertEqual(graph["output"], "!!!DLROW OLLEH")
        self.assertGreaterEqual(graph["checkpoints_saved"], 1)

    async def test_handoff_routes_all_specialists(self):
        billing = await run_handoff_support("My payment failed twice and I was charged anyway.")
        self.assertEqual(billing["routed_to"], "billing")
        refunds = await run_handoff_support("I want a refund for my order.")
        self.assertEqual(refunds["routed_to"], "refunds")
        tech = await run_handoff_support("My login throws a 500 error and crashes.")
        self.assertEqual(tech["routed_to"], "technical")

    async def test_group_chat_and_hitl(self):
        gc = await run_group_chat(max_rounds=3)
        self.assertGreaterEqual(len(gc["steps"]), 3)
        ok = await run_hitl_approval_workflow(approved=True)
        self.assertEqual(ok["final_state"], "COMPLETED_AFTER_APPROVAL")
        paused = await run_hitl_approval_workflow(approved=False)
        self.assertEqual(paused["final_state"], "PAUSED_AWAITING_REVISION")

    async def test_evaluation_gate(self):
        res = await run_contoso_evaluation(include_extended=True)
        self.assertTrue(res["ci_gate_passed"])
        self.assertEqual(res["golden"]["passed"], 9)
        self.assertEqual(res["comparison"]["before_vague"]["passed"], 0)
        self.assertEqual(res["comparison"]["after_improved"]["passed"], 4)
        self.assertEqual(res["refusal_case"]["status"], "pass")

    async def test_capstone_mcp_and_a2a(self):
        cap = await run_capstone_trip_planner()
        self.assertEqual(cap["quality_gate"]["status"], "PASS")
        self.assertGreater(cap["usage"]["total_tokens"], 0)
        self.assertGreaterEqual(len(get_skills_inventory()), 1)
        self.assertGreaterEqual(len(get_memory_snapshot()), 1)

        self.assertEqual(len(get_mcp_tool_catalog()), 7)
        self.assertEqual(build_mcp_server().name, "agent-harness-engineering")

        store = A2ATaskStore()
        card = build_agent_card("http://127.0.0.1:8000")
        self.assertEqual(card["protocolVersion"], "0.2.1")
        resp = await handle_a2a_request(
            {
                "jsonrpc": "2.0",
                "id": 42,
                "method": "message/send",
                "params": {"message": {"parts": [{"kind": "text", "text": "Plan a 2-day Tokyo trip"}]}},
            },
            store,
        )
        tid = resp["result"]["id"]
        self.assertEqual(resp["result"]["status"]["state"], "completed")
        fetched = await handle_a2a_request({"jsonrpc": "2.0", "id": 43, "method": "tasks/get", "params": {"id": tid}}, store)
        self.assertEqual(fetched["result"]["id"], tid)


class StudioApiTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_pages_and_health(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        h = self.client.get("/health").json()
        self.assertEqual(h["status"], "ok")
        self.assertEqual(h["completion_pct"], 100)

    def test_overview_and_a2a_endpoints(self):
        ov = self.client.get("/api/overview").json()
        self.assertEqual(len(ov["modules"]), 8)
        self.assertEqual(len(ov["mcp_tools"]), 7)
        self.assertEqual([m["id"] for m in ov["assistant_models"]], ["pslv", "gslv", "gslv-turbo"])
        card = self.client.get("/.well-known/agent-card.json").json()
        self.assertEqual(card["name"], "Agent Harness Engineering Capstone")

    def test_orchestration_guard_and_eval_endpoints(self):
        r = self.client.post("/api/orchestration/typed_graph", json={"prompt": "abc"}).json()
        self.assertEqual(r["output"], "!!!CBA")
        g = self.client.post("/api/observability/guard", json={"message": "my password is secret", "guard_mode": "block"}).json()
        self.assertEqual(g["guard_events"][0]["action"], "blocked")
        c = self.client.post("/api/chat", json={"message": "Where is my order CR-1001?", "role": "user"}).json()
        self.assertEqual(c["route"], "contoso-support")
        self.assertIn("CR-1001", c["answer"])
        self.assertIn("response_time_ms", c)
        m = self.client.post("/api/chat", json={"message": "15% of 2400"}).json()
        self.assertIn("360", m["answer"])
        u = self.client.post("/api/chat", json={"message": "26.2 mi to km"}).json()
        self.assertIn("42.16 km", u["answer"])
        q = self.client.post("/api/chat", json={"message": "Explain RAG", "model": "gslv"}).json()
        self.assertIn("RAG", q["answer"])
        self.assertEqual(q["model_label"], "GSLV")
        ms = self.client.get("/api/models").json()
        self.assertEqual([m["id"] for m in ms["models"]], ["pslv", "gslv", "gslv-turbo"])
        pslv = self.client.post("/api/chat", json={"message": "25 * 48", "model": "pslv"}).json()
        self.assertEqual(pslv["model_label"], "PSLV")
        self.assertIn("1,200", pslv["answer"])
        quad = self.client.post("/api/chat", json={"message": "Solve x^2 - 5x + 6 = 0", "model": "gslv"}).json()
        self.assertIn("x₁ = 3", quad["answer"])
        self.assertIn("x₂ = 2", quad["answer"])
        turbo = self.client.post("/api/chat", json={"message": "Explain dynamic programming with knapsack", "model": "gslv-turbo"}).json()
        self.assertEqual(turbo["model_label"], "GSLV Turbo")
        self.assertIn("Deep Analysis (GSLV Turbo)", turbo["answer"])
        self.assertGreaterEqual(turbo["response_time_ms"], 700)
        n = self.client.post(
            "/api/chat",
            json={"message": "What is my name?", "user_name": "Rohan Naik"},
        ).json()
        self.assertIn("Rohan Naik", n["answer"])
        ev = self.client.post("/api/eval", json={"include_extended": True}).json()
        self.assertTrue(ev["ci_gate_passed"])


if __name__ == "__main__":
    unittest.main()
