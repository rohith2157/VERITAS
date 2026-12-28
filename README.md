# Veritas

**Document originality and academic review platform**

Veritas helps institutions review student essays and source code. It compares documents, marks the passages that match, and shows the evidence behind each score. A person makes every decision.

[Features](#features) · [Architecture](#architecture) · [Quick start](#quick-start) · [Configuration](#configuration) · [Testing](#testing) · [Documentation](#documentation) · [Limits](#limits-and-responsible-use)

## Features

| Area | Capability |
| :-- | :-- |
| **Studio** | Compares two documents, a whole group, or source code. Checks citations and writing style, and prints a full report. |
| **Classroom** | Manages classrooms, assignments, rubrics, submissions, ZIP upload, cohort evaluation, and CSV export. |
| **Faculty review** | Records a decision and a note for each finding. A dismissed finding removes the deduction. |
| **Ledger** | Seals each submission with a SHA-256 Merkle root, and shows if the stored record changed. |
| **Overview** | Shows counts, score ranges, review decisions, and activity from stored data. |
| **Access control** | Separates student, faculty, and auditor accounts. A student reads only their own submissions. |
| **Developer tools** | Provides an API playground and a health panel for each service. |

### Studio tools

| Tool | Method |
| :-- | :-- |
| Compare | Finds shared passages with Karp-Rabin winnowing. It can leave out quotations and the bibliography. |
| Matrix | Compares each document in a group with all the others. |
| Code | Compares program structure, so renamed variables do not hide a copy. It uses syntax trees for Python and Java, and tokens for JavaScript, TypeScript, C, and C++. |
| Citations | Checks each citation in the text against the reference list. |
| Style | Measures writing style, and compares it with other text by the same author. |
| Report | Puts the checks for one document into one report. |

Before a comparison, the engine replaces look-alike letters and removes invisible characters that can hide a copy.

## Architecture

```mermaid
flowchart LR
    U[Browser] --> F[Frontend<br/>React 19, Vite 8]
    F -->|/api| G[Gateway<br/>Java 21, Spring Boot 4]
    F -->|/api/v1| E[AI engine<br/>Python 3.13, FastAPI]
    G -->|HTTP| E
    G --> D[(PostgreSQL<br/>or H2 in memory)]
```

| Service | Folder | Responsibility | Local port |
| :-- | :-- | :-- | :-- |
| Frontend | [frontend](frontend) | User interface | 5173 |
| Gateway | [backend](backend) | Accounts, classrooms, evaluation, reviews, ledger | 8080 |
| AI engine | [ai-engine](ai-engine) | Text extraction, comparison, and analysis | 8000 |
| Database | | Accounts, submissions, reviews, and seals | 2157 |

If the engine does not answer, the gateway compares words with a simpler method and marks the result as degraded.
See [Architecture](docs/ARCHITECTURE.md) for the data flow and the data model.

## Quick start

### Requirements

- Python 3.13
- Java 21
- Node.js 22.12 or later
- Optional: PostgreSQL, for data that stays after a restart
- Optional: Tesseract, for text in scanned pages and images

### Windows

1. Install the packages one time.

   ```powershell
   git clone https://github.com/rohith2157/VERITAS.git
   cd VERITAS\ai-engine
   python -m venv venv
   venv\Scripts\python -m pip install -r requirements.txt
   cd ..\frontend
   npm ci
   cd ..
   ```

2. Start all services.

   ```powershell
   .\start-services.ps1
   ```

3. Open <http://127.0.0.1:5173>.

4. Stop all services.

   ```powershell
   .\stop-services.ps1
   ```

If PowerShell blocks the scripts, run `powershell -ExecutionPolicy Bypass -File .\start-services.ps1`.
If another program uses port 5173, add `-FrontendPort 5174`. Logs go to `data\run`.

### Linux and macOS

Use one terminal for each service.

```bash
# AI engine
cd ai-engine
python3 -m venv venv
venv/bin/python -m pip install -r requirements.txt
venv/bin/python -m uvicorn main:app --host 127.0.0.1 --port 8000

# Gateway
cd backend
sh ./mvnw spring-boot:run

# Frontend
cd frontend
npm ci
npm run dev
```

### First use

In development, open the sign-in window and choose a demo account. The demo classroom contains five sample submissions.
Demo accounts are shared and can change demo data only. The [User guide](docs/USER_GUIDE.md) explains each task.

## Configuration

Set these as environment variables. Never put a real value in a file that git tracks.

| Variable | Service | Purpose |
| :-- | :-- | :-- |
| `DATABASE_URL` | Gateway | PostgreSQL address from a hosting service. It has priority over the next three variables. |
| `VERITAS_DB_URL` | Gateway | PostgreSQL address for a local installation. |
| `VERITAS_DB_USER` | Gateway | Database user. |
| `VERITAS_DB_PASSWORD` | Gateway | Database password. It has no default. |
| `VERITAS_FACULTY_CODE` | Gateway | Code that faculty and auditors need to register. Without it, this registration is off. |
| `VERITAS_DEMO_ENABLED` | Gateway | Turns on demo accounts in the `prod` profile. |
| `VERITAS_AI_ENGINE_URL` | Gateway | Address of the AI engine. |
| `SPRING_PROFILES_ACTIVE` | Gateway | Set to `prod` in production. |
| `CORS_ALLOWED_ORIGINS` | Gateway, engine | Web addresses that can call the services. Set it in production. |
| `VERITAS_SBERT_MODEL` | Engine | Optional sentence embedding model. |
| `VITE_BACKEND_URL`, `VITE_AI_ENGINE_URL` | Frontend build | Service addresses when there is no proxy. |

> **Data loss:** without PostgreSQL, the gateway keeps its data in memory. A restart removes all accounts and submissions.
> The `prod` profile does not start without PostgreSQL.

See [Deployment](docs/DEPLOYMENT.md) for the database, Render, and production steps.

## Testing

| Suite | Folder | Command |
| :-- | :-- | :-- |
| AI engine | `ai-engine` | `python -m pytest -q tests` |
| Gateway | `backend` | `sh ./mvnw test`, or `.\mvnw.cmd test` on Windows |
| Frontend | `frontend` | `npm run lint` and `npm run build` |
| Browser, all services | repository root | `python scripts/qa/e2e_v2.py` |

[GitHub Actions](.github/workflows/ci.yml) runs the first three suites. It does not run the browser suite.
The browser suite adds test data, so do not run it against a production server.
[VERIFICATION_REPORT.md](VERIFICATION_REPORT.md) holds the recorded results.

## Repository structure

```text
ai-engine/        AI engine: core algorithms, API routers, tests, and benchmarks
backend/          Gateway: accounts, classrooms, reviews, ledger, and tests
frontend/         React application and landing page
docs/             Product and technical documentation
data/             Sample documents
scripts/qa/       Browser and API test scripts
.github/          Continuous integration
render.yaml       Render deployment description
```

## Documentation

| Document | Audience | Content |
| :-- | :-- | :-- |
| [User guide](docs/USER_GUIDE.md) | Students, faculty, auditors | Tasks, scores, and decisions |
| [Architecture](docs/ARCHITECTURE.md) | Engineers | Services, evaluation flow, data model, and algorithms |
| [API reference](docs/API.md) | Integrators | Endpoints, access rules, limits, and errors |
| [Security and privacy](docs/SECURITY.md) | Administrators, reviewers | Accounts, access rules, erasure, and known risks |
| [Deployment](docs/DEPLOYMENT.md) | Operators | Database, Render, production checklist, and problems |
| [Development](docs/DEVELOPMENT.md) | Contributors | Setup, code structure, tests, and conventions |

## Limits and responsible use

Read these before you act on a result.

- **A match is not proof of misconduct.** It shows that two texts share passages.
- **Paraphrase:** the default comparison finds shared words, not shared meaning. It does not find most paraphrases.
- **AI-writing score:** this is a heuristic with weights that people chose by hand. Nobody has measured its accuracy. Do not use it as proof.
- **Sources:** Veritas compares only the documents that you give it. It does not search the web or a publication database.
- **Ledger:** one server makes and keeps the seals. An administrator who changes a record and its seal together can hide the change. This is not a blockchain.
- **UGC 2018 levels:** these are for reference. The regulation excludes coursework, so classroom results name no penalty.
- **DPDP Act 2023:** the engine has a small helper for consent and erasure records. It does not make an installation compliant.
- **AI engine access:** the engine has no login. Put a control in front of it before you open its port to the public.

## License

This repository has no license file yet. Until the owner adds one, all rights stay with the owner.
