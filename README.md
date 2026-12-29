<p align="center">
  <img src="docs/assets/logo.svg" alt="Agent Harness Engineering Logo" width="84" height="84" />
</p>

<h1 align="center">Agent Harness Engineering</h1>

<p align="center">
  <strong>Engineering the Runtime for Reliable AI Agents</strong><br/>
  Microsoft Agent Framework · MCP · A2A · Multi-Agent Orchestration · Evaluation · Observability
</p>

<p align="center">
  <a href="https://agent-harness-studio.onrender.com"><strong>🚀 OPEN LIVE STUDIO</strong></a>
</p>

---

## What is this project?

Agent Harness Engineering explores how to move beyond a basic LLM prompt and build AI agents that can operate reliably: use tools, manage context, follow workflows, coordinate with other agents, handle approvals, protect sensitive information, and be evaluated and observed.

The repository combines an eight-module engineering curriculum (M1–M8) with a runnable Python backend and an interactive web Studio. It is built primarily with the **Microsoft Agent Framework** and includes practical implementations of agent harnesses, multi-agent workflows, MCP tools, A2A interoperability, evaluation gates, middleware, and a capstone application.

**Project status:** The core M1–M8 implementation is complete. The interactive Studio is deployed and available online. Further improvements and new AI capabilities are planned; see [Upcoming Development](#upcoming-development).

## Live Studio

**Production:** https://agent-harness-studio.onrender.com

The Studio provides a role-based entry experience for Users and Developers, a personalized assistant, and interactive engineering labs. Assistant model tiers include **PSLV** (fast), **GSLV** (balanced technical), and **GSLV Turbo** (deep reasoning). In demo mode, the application can run without a configured cloud model provider; live provider support can be configured through environment variables.

> Hosting note: the current public deployment uses Render's free service tier. It may take a short while to wake after a period of inactivity.

---

## Core Modules (M1–M8)

| Module | Engineering focus | Implementation |
|---|---|---|
| **M1 — First Agent** | Agent loops, streaming, provider-agnostic clients | [Notebook](docs/modules/01-first-agent.ipynb) |
| **M2 — Tools & MCP** | Function calling, approvals, shared tools, local FastMCP server | [Notebook](docs/modules/02-tools.ipynb) · [MCP server](harness_lab/mcp_server.py) |
| **M3 — Context Engineering** | Sessions, context providers, skills, memory and compaction concepts | [Notebook](docs/modules/03-context-engineering.ipynb) |
| **M4 — Agent Harness** | Harness construction, todos, modes, memory and agent execution loop | [Notebook](docs/modules/04-agent-harness.ipynb) · [Race demo](opening-demo/README.md) |
| **M5 — Multi-Agent Orchestration** | Sequential, revision loop, fan-out/fan-in, typed graph, handoff, group chat and human-in-the-loop approval | [Notebook](docs/modules/05-orchestration.ipynb) · [Implementation](harness_lab/orchestration.py) |
| **M6 — Evaluation & Optimization** | Golden datasets, extended evaluation cases, refusal checks and CI quality gate | [Notebook](docs/modules/06-evaluation.ipynb) · [Evaluator](harness_lab/evaluation.py) |
| **M7 — Operationalization & Observability** | Usage/cost tracking, secret redaction or blocking, and trace waterfall | [Notebook](docs/modules/07-operationalize.ipynb) · [Middleware](harness_lab/middleware.py) |
| **M8 — Capstone, Hosting & A2A** | TripPlanner harness, skills, memory, MCP catalog, A2A Agent Card/JSON-RPC and hosted Studio | [Notebook](docs/modules/08-capstone.ipynb) · [Capstone](harness_lab/capstone.py) · [A2A](harness_lab/a2a.py) |

---

## What the Studio includes

- **User and Developer experiences:** role-based entry and tailored Studio views.
- **Personalized AI assistant:** three selectable response tiers—PSLV, GSLV and GSLV Turbo—with demo and configured-provider modes.
- **Developer labs:** orchestration patterns, Contoso evaluation, guardrail demonstrations, tool testing, capstone workflow and A2A integration.
- **Agent harness capabilities:** tools, skills, context and memory components, todo management, compaction strategy and middleware.
- **Operational visibility:** usage summaries, secret-guard events and trace waterfall data.
- **Interoperability:** a local MCP server and an A2A-compatible Agent Card and JSON-RPC endpoint.

The exact live capabilities depend on the configured model provider and deployment environment. Demo mode is intended to make the Studio usable without cloud API credentials; it should not be confused with a production-connected external LLM.

---

## Architecture

The project is organized into four main layers:

1. **Interactive application — `app/`**  
   A Starlette application served by Uvicorn. It serves the Studio web interface, exposes JSON API routes, provides the health endpoint, and hosts the A2A routes.

2. **Agent engineering package — `harness_lab/`**  
   Reusable Python implementations for the assistant, provider selection, tools, orchestration, evaluation, middleware, MCP, capstone workflow and A2A protocol handling.

3. **Learning and evaluation assets — `docs/`, `eval/`, `opening-demo/`, `skills/`**  
   M1–M8 notebooks and documentation, Contoso evaluation data, recorded baseline-versus-harness runs, and Agent Skills.

4. **Delivery and quality — `Dockerfile`, `docker-compose.yml`, `.github/workflows/`, `tests/`**  
   Container packaging, local container startup, automated tests, evaluation gate and documentation build.

### Request and execution flow

```text
Browser / Studio UI
        |
        v
Starlette + Uvicorn (app/server.py)
        |
        +---- Studio APIs: overview, chat, tools, evaluation
        |
        +---- Agent assistant / provider resolver
        |
        +---- Harness components
        |       |-- Tools and MCP
        |       |-- Context, skills, memory and todos
        |       |-- Multi-agent orchestration and HITL
        |       |-- Evaluation and quality checks
        |       |-- Guardrails, usage and tracing
        |
        +---- A2A Agent Card + JSON-RPC endpoint
        |
        v
Configured model provider OR local demo mode
```

### Repository structure

```text
Agent-Harness-Engineering/
├── app/
│   ├── server.py             # Starlette routes, APIs, health check and A2A host
│   └── web/                  # Interactive Studio frontend
├── harness_lab/
│   ├── assistant.py          # User-facing assistant and model tiers
│   ├── demo_client.py        # Demo client and live provider resolution
│   ├── tools.py              # Shared agent tools
│   ├── mcp_server.py         # Local FastMCP server and tool catalog
│   ├── orchestration.py      # Multi-agent workflow patterns
│   ├── evaluation.py         # Evaluators and Contoso quality gate
│   ├── middleware.py         # Guardrails, usage tracking and trace recording
│   ├── capstone.py           # M8 TripPlanner harness
│   └── a2a.py                # A2A Agent Card and JSON-RPC task handling
├── docs/
│   ├── modules/              # M1–M8 notebooks and supporting material
│   └── hosting.md            # Hosting and API documentation
├── eval/                     # Contoso catalog and golden evaluation cases
├── opening-demo/             # Baseline vs harness demo and recordings
├── skills/                   # Agent Skills
├── scripts/                  # Evaluation and project utility scripts
├── tests/                    # Unit, integration, protocol and Studio tests
├── workshop_utils/           # Shared workshop and tracing utilities
├── Dockerfile
├── docker-compose.yml
├── pyproject.toml            # Dependencies and optional install groups
└── .github/workflows/        # CI verification and documentation build
```

---

## Quick Start

### Prerequisites

- Python **3.10–3.13** (Python 3.12 is used by the Docker image and CI workflow).
- Git.
- Optional: Docker and Docker Compose for container-based startup.
- Optional: credentials for a supported live model provider. Demo mode does not require cloud API keys.

### 1. Get the source

```bash
git clone https://github.com/stds9308Rohan/Agent-Harness-Engineering.git
cd Agent-Harness-Engineering
```

### 2. Create and activate a virtual environment

**Windows PowerShell:**

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

**macOS / Linux:**

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install the application

```bash
python -m pip install --upgrade pip
python -m pip install -e ".[studio]"
```

This installs the project dependencies and the Starlette/Uvicorn Studio extras.

### 4. Start the Studio

```bash
python -m app.server
```

Open **http://127.0.0.1:8000** in your browser. The server defaults to `127.0.0.1:8000`; the `HOST` and `PORT` environment variables can override those values.

### 5. Configure a live model provider (optional)

The Studio can start in demo mode without cloud credentials. To use a live provider, configure the provider-specific environment variables and optional model overrides supported by `harness_lab/demo_client.py` in a local `.env` file. Keep API keys private and never commit `.env` to Git.

### 6. Run tests

```bash
python -m unittest tests/test_harness_lab.py -v
```

### 7. Run the extended Contoso evaluation gate

```bash
python scripts/run_eval.py --extended --json eval_report.json
```

### 8. Start the local MCP server (optional)

In a separate terminal with the virtual environment activated:

```bash
python -m harness_lab.mcp_server
```

The MCP server is a local server intended for MCP-compatible clients; the Studio also exposes its tool catalog.

### 9. Build or serve the documentation (optional)

Install the documentation extras, then run MkDocs:

```bash
python -m pip install -e ".[docs]"
mkdocs serve
```

### 10. Run with Docker (alternative)

```bash
docker compose up --build
```

Open **http://127.0.0.1:8000**. Docker Compose maps the Studio port to the host and starts the containerized application.

---

## API and protocol endpoints

When the Studio is running locally on its default address:

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/` | Studio frontend |
| `GET` | `/health` | Deployment health check |
| `GET` | `/api/overview` | Modules, assistant models, skills, memory, MCP catalog and A2A metadata |
| `GET` | `/api/models` | Available assistant tiers |
| `POST` | `/api/chat` | Assistant chat |
| `POST` | `/api/tools/run` | Execute a registered tool |
| `POST` | `/api/orchestration/{pattern}` | Run a supported orchestration pattern |
| `POST` | `/api/eval` | Run the Contoso evaluation workflow |
| `POST` | `/api/observability/guard` | Demonstrate secret redaction or blocking |
| `POST` | `/api/capstone` | Run the TripPlanner capstone |
| `GET` | `/.well-known/agent-card.json` | Discover the A2A Agent Card |
| `POST` | `/a2a` | A2A JSON-RPC 2.0 endpoint |

The A2A handler supports `message/send`, `tasks/get`, `tasks/list` and `tasks/cancel`. See [hosting and API documentation](docs/hosting.md) for more detail.

---

## Technology Stack

| Area | Technologies |
|---|---|
| Language | Python 3.10–3.13 |
| Agent runtime | Microsoft Agent Framework |
| Model integrations | Agent Framework provider packages; optional provider extras are defined in `pyproject.toml` |
| Agent protocols | Model Context Protocol (MCP), FastMCP, Agent-to-Agent (A2A), JSON-RPC 2.0 |
| Web application | Starlette, Uvicorn, HTML, CSS and JavaScript frontend |
| Evaluation | Golden datasets, local evaluators and CI quality gate |
| Observability | Project middleware, usage accumulator, trace recorder and optional OpenTelemetry utilities |
| Packaging & deployment | Docker, Docker Compose, Render |
| Documentation & CI | MkDocs Material, Jupyter notebooks, GitHub Actions |

---

## Development Roadmap

- [x] M1 — First agent and agent execution loop
- [x] M2 — Tool calling and local MCP server
- [x] M3 — Context engineering, skills and memory concepts
- [x] M4 — Agent harness and baseline-versus-harness demonstration
- [x] M5 — Multi-agent orchestration patterns and human-in-the-loop workflow
- [x] M6 — Golden-dataset evaluation and CI quality gate
- [x] M7 — Usage tracking, secret guardrails and trace waterfall
- [x] M8 — Capstone harness, MCP/A2A integration and deployable Studio

---

## Upcoming Development

The core platform is in place. The next phase is focused on making the Studio more capable, extensible and production-oriented. These are **planned directions, not features currently being advertised as shipped**:

- **Next-generation model support:** expand provider options and evaluate newer reasoning and multimodal models, with configurable model routing.
- **Persistent agent memory:** add a durable storage layer so user-approved context and agent state can survive restarts and deployments.
- **Richer retrieval and knowledge tools:** strengthen RAG workflows with document ingestion, indexing, citations and source-aware responses.
- **Streaming and real-time execution:** improve live token streaming, tool progress updates and multi-agent run visibility.
- **Advanced agent observability:** richer traces, run comparisons, latency and token-cost analytics, and debugging views.
- **Evaluation expansion:** broader benchmark suites, regression tracking and configurable quality thresholds.
- **Security and deployment hardening:** stronger session and access controls, secrets management, and more robust production configuration.
- **Multimodal agent workflows:** explore image, document and voice inputs where provider capabilities and practical use cases justify them.

The direction is simple: evolve this from a learning-focused agent engineering Studio into a more complete environment for building, testing, evaluating and operating modern AI agent systems. Priorities may change as the project develops.

---

## Project Background

This project began during the **IIT Bombay Agentic AI Workshop 2026**, building on the [Cypher Workshop 2026](https://github.com/monuminu/Cypher-workshop26). It has since been expanded into an independently developed, runnable and hosted Agent Harness Engineering project.

**Author:** Rohan Naik  
**GitHub:** [@stds9308Rohan](https://github.com/stds9308Rohan)
