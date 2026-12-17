# Agent Harness Engineering

### Engineering the Runtime for Reliable AI Agents

An engineering-focused project exploring how to build, structure, evaluate, and operationalize reliable AI agents using the **Microsoft Agent Framework** and Python.

This repository contains hands-on implementations, experiments, and learning modules developed through the IIT Bombay Agentic AI workshop (2026), with ongoing independent development and extensions.

**Project status:** In active development · Approximately 40% complete

---

## Overview

Building an AI agent involves more than connecting an LLM to a prompt. Reliable agent systems require structured execution, tool integration, context management, memory, orchestration, evaluation, and observability.

This project explores the engineering foundations behind those systems, progressing from basic agent execution to more advanced agent architectures.

## Core Learning Areas

| Module | Engineering Focus |
|---|---|
| 01 | First Agent — Agent loops and streaming |
| 02 | Tools — Function calling and MCP |
| 03 | Context Engineering — Sessions and memory |
| 04 | Agent Harness — Structured agent execution |
| 05 | Multi-Agent Orchestration |
| 06 | Agent Evaluation and Optimization |
| 07 | Operationalization and Observability |
| 08 | Capstone and Hosting |

## Technology Stack

- **Language:** Python 3.12
- **Agent Framework:** Microsoft Agent Framework
- **AI Providers:** Azure AI Foundry, OpenAI, Azure OpenAI, Anthropic, Ollama, AWS Bedrock, Google Gemini
- **Development:** Jupyter Notebook
- **Agent Integration:** MCP
- **Documentation:** MkDocs
- **Evaluation:** Custom evaluation workflows
- **CI/CD:** GitHub Actions

## Architecture

The project explores a modular agent-engineering workflow:

1. Model connectivity and configuration
2. Agent initialization and execution
3. Tool integration and function calling
4. Context and memory management
5. Agent orchestration
6. Evaluation and optimization
7. Observability and deployment

The provider configuration is designed to support multiple model backends without requiring the entire application to be rewritten.

## Repository Structure

```text
Agent-Harness-Engineering/
│
├── docs/
│   └── modules/
│       ├── 01-first-agent.ipynb
│       ├── 02-tools.ipynb
│       ├── 03-context-engineering.ipynb
│       ├── 04-agent-harness.ipynb
│       └── agent-file-memory/
│
├── eval/
├── opening-demo/
├── scripts/
├── skills/
├── slides/
├── tests/
├── workshop_utils/
│
├── .github/
├── .env.example
├── pyproject.toml
├── mkdocs.yml
└── README.md
```

## Getting Started

### 1. Clone the repository

```bash
git clone https://github.com/stds9308Rohan/Agent-Harness-Engineering.git
cd Agent-Harness-Engineering
```

### 2. Create a Python environment

```bash
uv venv --python 3.12 .venv
```

Activate on Windows PowerShell:

```powershell
.venv\Scripts\Activate.ps1
```

### 3. Install dependencies

```bash
uv pip install -e ".[docs]"
```

### 4. Configure environment variables

```powershell
Copy-Item .env.example .env
```

Configure the required model provider and credentials in `.env`.

**Important:** Never commit API keys, credentials, or private environment files.

### 5. Launch the documentation site

```bash
mkdocs serve
```

Open `http://127.0.0.1:8000` in your browser.

For notebook-based development, open the relevant notebook inside `docs/modules/`.

Refer to the repository's setup documentation for provider-specific configuration.

## Development Roadmap

- [x] Repository setup and GitHub publication
- [x] Initial agent implementation modules
- [x] Tool integration learning modules
- [x] Context engineering modules
- [x] Initial agent harness module
- [ ] Advanced multi-agent orchestration
- [ ] Agent evaluation and optimization
- [ ] Production-oriented observability
- [ ] Capstone integration and deployment

*Roadmap reflects the current development plan and will be updated as implementation progresses.*

## Project Background

Developed as part of the **IIT Bombay Agentic AI Workshop 2026**, with continued independent exploration of agent harness engineering, reliable AI systems, and multi-agent architectures.

The original workshop material and its authors are acknowledged as the foundation of this project.

**Original workshop:** [Cypher Workshop 2026](https://github.com/monuminu/Cypher-workshop26)

---

**Author:** Rohan Naik  
**GitHub:** [@stds9308Rohan](https://github.com/stds9308Rohan)

