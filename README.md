<p align="center">
  <img src="docs/assets/logo.svg" alt="Agent Harness Engineering Logo" width="84" height="84" />
</p>

<h1 align="center">Agent Harness Engineering</h1>

<p align="center">
  <strong>Engineering the Runtime for Reliable AI Agents</strong><br/>
  Microsoft Agent Framework · MCP · A2A · Multi-Agent Orchestration · Evaluation · Observability
</p>

<p align="center">
  <a href="https://agent-harness-studio.onrender.com"><strong>🚀 Live Production Studio</strong></a> ·
  <a href="http://127.0.0.1:8000"><strong>Local Studio (localhost:8000)</strong></a> ·
  <a href="http://127.0.0.1:8000/.well-known/agent-card.json">A2A Agent Card</a> ·
  <a href="http://127.0.0.1:8000/health">Health Check</a> ·
  <a href="docs/hosting.md">Hosting Guide</a>
</p>

---
Agent Harness Engineering is a project where you learn and implement how to build AI agents that can do tasks reliably, use external tools, remember information, manage context, and coordinate multiple AI agents.
A complete, end-to-end engineering project built on the **Microsoft Agent Framework** (Python), covering every layer required to take an LLM from a single prompt to a reliable, orchestrated, evaluated, observable, and hostable agent runtime.

**Project status:** Complete (70%) · All 8 modules + white & dark green themed, MCP server, A2A endpoint, CI eval gate, and Docker deployment ready.

## Links

| Resource | URL |
|---|---|
| **🚀 Live Production Studio** | https://agent-harness-studio.onrender.com |
| **Production Health Check** | https://agent-harness-studio.onrender.com/health |
| **Production A2A Agent Card** | https://agent-harness-studio.onrender.com/.well-known/agent-card.json |
| **Local Studio** | http://127.0.0.1:8000 *(run `python -m app.server`)* |
| **Local Health Endpoint** | http://127.0.0.1:8000/health |
| **Local A2A Agent Card** | http://127.0.0.1:8000/.well-known/agent-card.json |
| **A2A JSON-RPC Endpoint (local)** | `POST http://127.0.0.1:8000/a2a` |
| **GitHub Repository** | https://github.com/stds9308Rohan/Agent-Harness-Engineering |

<!-- Previous local-only link table replaced by production + local endpoints. -->

<!-- Links -->

<!--
|---|---|
| **Interactive Localhost Studio** | http://127.0.0.1:8000 *(run `python -m app.server`)* |
| **Health Endpoint** | http://127.0.0.1:8000/health |
| **A2A Agent Card** | http://127.0.0.1:8000/.well-known/agent-card.json |
| **A2A JSON-RPC Endpoint** | `POST http://127.0.0.1:8000/a2a` |
| **GitHub Repository** | https://github.com/stds9308Rohan/Agent-Harness-Engineering |

---

## Core Modules (M1 – M8)

| Module | Engineering Focus | Implementation |
|---|---|---|
| **M1** | First Agent — Agent loops & streaming | [`01-first-agent.ipynb`](docs/modules/01-first-agent.ipynb) |
| **M2** | Tools — Function calling, approvals & local MCP server | [`02-tools.ipynb`](docs/modules/02-tools.ipynb) · [`harness_lab/mcp_server.py`](harness_lab/mcp_server.py) |
| **M3** | Context Engineering — Sessions, memory, skills & compaction | [`03-context-engineering.ipynb`](docs/modules/03-context-engineering.ipynb) |
| **M4** | Agent Harness — `create_harness_agent`, todos, modes & loop | [`04-agent-harness.ipynb`](docs/modules/04-agent-harness.ipynb) · [`opening-demo/`](opening-demo/README.md) |
| **M5** | Multi-Agent Orchestration — Sequential, Fan-out/Fan-in, Revision Loop, Typed Graph, Handoff, Group Chat & HITL | [`05-orchestration.ipynb`](docs/modules/05-orchestration.ipynb) · [`harness_lab/orchestration.py`](harness_lab/orchestration.py) |
| **M6** | Evaluation & Optimization — Golden dataset, extended cases (`CR-1090`), vague vs improved & CI gate | [`06-evaluation.ipynb`](docs/modules/06-evaluation.ipynb) · [`harness_lab/evaluation.py`](harness_lab/evaluation.py) · [`scripts/run_eval.py`](scripts/run_eval.py) |
| **M7** | Operationalization & Observability — Token/cost accumulator, secret redact/block guardrails & trace waterfall | [`07-operationalize.ipynb`](docs/modules/07-operationalize.ipynb) · [`harness_lab/middleware.py`](harness_lab/middleware.py) |
| **M8** | Capstone, Hosting & A2A — TripPlanner harness, A2A Agent Card/JSON-RPC, Studio UI & Docker | [`08-capstone.ipynb`](docs/modules/08-capstone.ipynb) · [`harness_lab/capstone.py`](harness_lab/capstone.py) · [`harness_lab/a2a.py`](harness_lab/a2a.py) · [`app/`](app/server.py) |

---

## Quick Start

### 1. Launch the Interactive Studio (zero API keys required)

```bash
python -m app.server
```

Open **http://127.0.0.1:8000** in your browser.

The Studio runs real Microsoft Agent Framework agents, workflows, evaluators, middleware, MCP tools, and A2A endpoints locally. It automatically supports **Local Demo Mode** (via `harness_lab.demo_client.LocalDemoChatClient`) when no cloud API keys are set, and live providers when configured in `.env`.

### 2. Run the automated tests

```bash
python -m unittest tests/test_harness_lab.py -v
```

### 3. Run the Contoso Retail CI quality gate (M6)

```bash
python scripts/run_eval.py --extended --json eval_report.json
```

### 4. Start the local MCP server (M2 / Lab 2)

```bash
python -m harness_lab.mcp_server
```

### 5. Inspect & call the A2A Protocol endpoints (M8 / Lab 4)

- Agent Card: `GET http://127.0.0.1:8000/.well-known/agent-card.json`
- JSON-RPC 2.0: `POST http://127.0.0.1:8000/a2a` (`message/send`, `tasks/get`, `tasks/list`, `tasks/cancel`)

### 6. Build or serve documentation

```bash
mkdocs serve
```

### 7. Docker deployment

```bash
docker compose up --build
```

See [`docs/hosting.md`](docs/hosting.md) for full API and deployment details.

---

## Repository Structure

```text
Agent-Harness-Engineering/
├── app/                     # Interactive localhost Studio (Starlette + Uvicorn)
│   ├── server.py
│   └── web/                 # Dashboard UI (Overview, Race Replay, M5, M6, M7, M8)
├── harness_lab/             # Reusable production Python package
│   ├── tools.py             # 7 shared @tool functions (orders, returns, weather, currency, units, KB, agenda)
│   ├── demo_client.py       # Offline Agent Framework BaseChatClient + live provider resolver
│   ├── orchestration.py     # Sequential, Revision Loop, Fan-out/Fan-in, Typed Graph, Handoff, GroupChat, HITL
│   ├── evaluation.py        # Fact-based evaluators, refusal checks, vague vs improved, CI gate
│   ├── middleware.py        # Usage/cost accumulator, secret redact/block guard, trace waterfall recorder
│   ├── capstone.py          # M8 TripPlanner create_harness_agent + skills & memory inventory
│   ├── mcp_server.py        # Local FastMCP stdio server
│   └── a2a.py               # A2A Agent Card + JSON-RPC 2.0 handler & task store
├── docs/                    # MkDocs site + M1–M8 notebooks + hosting guide
├── eval/                    # Contoso catalog + 6 core golden cases + 3 extended cases (CR-1090+)
├── opening-demo/            # Cypher 2026 live/recorded Plain Agent vs Harness Race
├── scripts/                 # Notebook generators, verifier & scripts/run_eval.py CI gate
├── skills/                  # Open Agent Skills (unit-converter)
├── tests/                   # Unit, integration, A2A, MCP, Studio & tracing tests
├── workshop_utils/          # Provider-agnostic client & optional OTel tracing helpers
├── Dockerfile               # Containerized Studio + A2A service
├── docker-compose.yml       # One-command container launch
└── .github/workflows/       # Docs deployment + CI verification & eval gate
```

---

## Development Roadmap

- [x] Repository setup and GitHub publication
- [x] Initial agent implementation modules (M1)
- [x] Tool integration & local FastMCP server (M2)
- [x] Context engineering modules, skills & durable memory (M3)
- [x] Agent harness module & recorded Cypher 2026 race viewer (M4)
- [x] Advanced multi-agent orchestration — Sequential, Fan-out/Fan-in, Revision Loop, Typed Graph, Handoff, Group Chat & HITL (M5)
- [x] Agent evaluation, extended golden cases (`CR-1090`) & CI quality gate (M6)
- [x] Production-oriented observability — token/cost tracking, secret redact/block guardrails & trace waterfall (M7)
- [x] Capstone integration, A2A protocol, Docker hosting & localhost Studio (M8)

---

## Technology Stack

- **Language:** Python 3.10–3.13
- **Agent Framework:** Microsoft Agent Framework (`agent-framework-core`, `agent-framework-orchestrations`, `agent-framework-foundry`, `agent-framework-openai`)
- **Protocols:** MCP (`mcp` / `FastMCP`), A2A (`/.well-known/agent-card.json` + JSON-RPC 2.0)
- **Web Runtime:** Starlette + Uvicorn (Studio & A2A host)
- **Observability:** OpenTelemetry + local waterfall `TraceRecorder` + middleware
- **Docs & CI:** MkDocs Material, GitHub Actions, Docker

---

## Project Background

Originally started through the **IIT Bombay Agentic AI Workshop 2026** (built on [Cypher Workshop 2026](https://github.com/monuminu/Cypher-workshop26)), extended into a complete, runnable, observable, and hostable Agent Harness Engineering platform.

**Author:** Rohan Naik  
**GitHub:** [@stds9308Rohan](https://github.com/stds9308Rohan)
