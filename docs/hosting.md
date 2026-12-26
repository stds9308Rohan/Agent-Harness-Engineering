# Hosting, MCP Server, A2A Protocol & Studio

This repository ships a complete runnable runtime in `harness_lab/` plus an
interactive localhost studio in `app/` — so every module from **M1 to M8** works
both in Jupyter notebooks and as a deployable Python service.

---

## 1. Interactive Localhost Studio (`app/server.py`)

```bash
python -m app.server
```

Open **http://127.0.0.1:8000** to explore:

- **Overview & Roadmap** — all 8 modules, skills, memory, MCP tools, and runtime status
- **Harness Race Replay (M4)** — real recorded Plain Agent vs Agent Harness race from `opening-demo/recordings/`
- **Multi-Agent Orchestration Lab (M5)** — `SequentialBuilder`, Revision Loop, Fan-out/Fan-in with aggregator editor, checkpointed Typed Graph, `HandoffBuilder` (`triage` → `billing` / `technical` / `refunds`), `GroupChatBuilder`, and HITL approval pause/resume
- **Evaluation & CI Gate (M6)** — Contoso Retail golden set (6 core + 3 extended cases including `CR-1090`), `BEFORE (vague)` vs `AFTER (improved)` comparison, and refusal checks
- **Observability & Guardrails (M7)** — live `redact` / `block` secret guardrails, token/cost accumulator, and nested trace waterfall
- **Capstone, MCP & A2A (M8)** — TripPlanner `create_harness_agent`, direct tool tester, live A2A JSON-RPC client, discovered skills, and file memory snapshot

> **Live vs Demo Mode:** When credentials are present in `.env` (e.g. `MODEL_PROVIDER=openai` + `OPENAI_API_KEY`), live mode is supported; otherwise `harness_lab.demo_client.LocalDemoChatClient` runs the real Microsoft Agent Framework classes locally with zero API keys.

---

## 2. Local MCP Server (`harness_lab/mcp_server.py`)

Expose all shared enterprise tools over stdio using the Model Context Protocol (`FastMCP`):

```bash
python -m harness_lab.mcp_server
```

Exposed tools:
- `mcp_lookup_order`
- `mcp_check_return_eligibility`
- `mcp_get_weather`
- `mcp_convert_currency`
- `mcp_convert_units`
- `mcp_search_knowledge_base`
- `mcp_search_conference_sessions`

---

## 3. A2A (Agent-to-Agent) Protocol

The Studio server automatically serves standard A2A endpoints:

- **Agent Card:** `GET http://127.0.0.1:8000/.well-known/agent-card.json`
- **JSON-RPC 2.0:** `POST http://127.0.0.1:8000/a2a` (`message/send`, `tasks/get`, `tasks/list`, `tasks/cancel`)

Example call:

```bash
curl -X POST http://127.0.0.1:8000/a2a \
  -H "Content-Type: application/json" \
  -d '{
    "jsonrpc": "2.0",
    "id": 1,
    "method": "message/send",
    "params": {
      "message": {
        "role": "user",
        "parts": [{"kind": "text", "text": "My payment failed twice and I was charged anyway."}]
      }
    }
  }'
```

---

## 4. Automated Evaluation Gate (CI)

```bash
python scripts/run_eval.py --extended --json eval_report.json
```

Exits non-zero if any golden case or the `AFTER (improved)` quality check fails.

---

## 5. Docker Deployment

```bash
docker compose up --build
```

The container exposes the Studio, health probe (`/health`), and A2A endpoints on port `8000`.
