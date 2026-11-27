# TRIDENT

### Think. Act. Protect.

A security-first autonomous browser intelligence platform built for the **AgentWare 72-Hour Hackathon — Track 4: Browser Agent**.

## Overview

TRIDENT is an autonomous AI system designed to understand user objectives, generate dynamic execution plans, interact with websites, recover from failures and verify outcomes within independently enforced security boundaries.

Unlike traditional AI assistants that merely provide recommendations, TRIDENT aims to perform actual browser-based tasks on behalf of users.

The system is designed to operate using local language models, without paid APIs or cloud infrastructure.

## System Architecture

TRIDENT consists of four interconnected modules:

| Module | Role | Responsibility |
|---|---|---|
| RESOLVE | The Mind | Autonomous planning, reasoning, memory, orchestration and verification. |
| SENTINEL | The Hands | Autonomous browser navigation, information extraction and task execution. |
| AEGIS | The Shield | Security enforcement, authorization, threat prevention and emergency termination. |
| Web Application | The Command Centre | User interaction, live monitoring, approvals and execution tracing. |

## Key Features

- General-purpose autonomous task planning.
- Dynamic task decomposition and replanning.
- Multi-website browser navigation.
- Automated form filling and document processing.
- Context management and persistent task memory.
- Evidence-based outcome verification.
- Prompt injection defenses.
- Independent security and permission enforcement.
- Human-in-the-loop authorization.
- Emergency kill switch.
- Real-time execution tracing and audit logs.
- Local LLM inference without paid APIs.

## Workflow

1. The user provides an objective through the web application.
2. RESOLVE understands the objective and generates an execution plan.
3. SENTINEL receives browser objectives from RESOLVE.
4. AEGIS validates proposed browser actions.
5. Authorized actions are executed through Playwright.
6. RESOLVE evaluates the returned observations and evidence.
7. The execution plan is revised when failures occur.
8. The final outcome is verified and reported to the user.

## Initial Use Case

TRIDENT's first supported end-to-end workflow focuses on consumer grievance resolution, particularly warranty claims and product replacement requests.

The system aims to autonomously navigate support websites, verify warranty conditions, prepare claim forms, recover from website failures and verify successful claim registration following user authorization.

The underlying planning architecture is designed to support additional domains in the future.

## Technology Stack

| Component | Technology |
|---|---|
| Frontend | Next.js, TypeScript, Tailwind CSS |
| Backend | Python, FastAPI |
| Language Model | Qwen3 4B |
| Model Runtime | Ollama |
| Browser Automation | Playwright, Chromium |
| Agent Configuration | YAML, PyYAML |
| Data Validation | Pydantic |
| Database | SQLite |
| Document Processing | pypdf |
| Testing | Pytest |

## Design Principles

- Local-first intelligence.
- Controlled autonomy.
- Security by architecture.
- Modular and extensible design.
- Evidence-based decision-making.
- Transparent execution.
- Human control over consequential actions.
- Zero dependency on paid APIs.

## Development Status

Under active development for the AgentWare 72-Hour Hackathon.

Installation instructions, demonstration video, evaluation results and technical documentation will be added as development progresses.

---

**TRIDENT — Three systems. One objective.**
