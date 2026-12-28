# Veritas

Veritas helps teachers check student work for shared text, shared code, and unusual writing patterns.
It shows the matching passages and the evidence behind each score. A person makes the decision.

## What it does

**Studio**

| Tool | What it does |
| :-- | :-- |
| Compare | Finds shared passages in two documents and marks them side by side. It can leave out quotations and the bibliography. |
| Matrix | Compares each document in a group with all the others. |
| Report | Puts the checks for one document into one report that you can print. |
| Citations | Checks the citations in a text against its reference list. |
| Code | Compares program structure, so renamed variables do not hide a copy. It uses syntax trees for Python and Java, and tokens for JavaScript, C, and C++. |
| Style | Measures writing style and compares it with other text by the same author. |

The engine reads PDF, Word (`.docx`), text, and source code files, up to 15 MB each.
Before a comparison, it replaces look-alike letters and removes invisible characters that can hide a copy.

**Classroom**

- Faculty create classrooms, assignments, and rubrics. Students submit work with or without an account.
- Faculty upload a ZIP file with up to 200 submissions (50 MB in total, 10 MB for each file).
- An evaluation compares up to 300 submissions of one assignment and applies the rubric.
- Faculty confirm or dismiss a result, or ask for more information. A dismissed result removes the deduction.
- Faculty export the results as CSV and erase the content of a submission.

**Hash records**

The gateway seals each submission with a SHA-256 Merkle root when it arrives, and again after an evaluation.
The page shows whether the stored text still matches its seal.

**Overview**

The page shows counts and score ranges. Only faculty and auditors see the closest matches.

## Limits

Read these before you use a result.

- **A match is not proof of misconduct.** It shows that two texts share passages.
- **Paraphrase:** the default comparison finds shared words, not shared meaning. It does not find most paraphrases.
- **AI-writing score:** this is a heuristic with weights that people chose by hand. Nobody has measured its accuracy. Do not use it as proof.
- **Sources:** Veritas compares only the documents that you give it. It does not search the web or a publication database.
- **Hash records:** one server makes and keeps the seals. They can show a change to the text. They cannot stop an administrator who changes the text and the seal together. This is not a blockchain.
- **Scanned pages:** text recognition needs Tesseract, `pytesseract`, and Pillow. Without them, the engine returns status 501.
- **UGC 2018 levels:** these are for reference. The regulation excludes coursework, so classroom results name no penalty.
- **DPDP Act 2023:** the engine has a small helper for consent and erasure records. It does not verify age, identity, or consent. It does not make an installation compliant.
- **AI engine access:** the engine has no login. Do not open its port to the public without a control in front of it.

## How it is built

| Part | Folder | Technology | Port |
| :-- | :-- | :-- | :-- |
| Frontend | `frontend` | React 19, Vite 8 | 5173 |
| Gateway: accounts, classrooms, reviews, hash records | `backend` | Java 21, Spring Boot 4 | 8080 |
| AI engine: comparison and text analysis | `ai-engine` | Python 3.13, FastAPI | 8000 |
| Database | | PostgreSQL, or H2 in memory for development | 2157 by default |

The frontend sends `/api/v1` requests to the engine and other `/api` requests to the gateway.
If the engine does not answer, the gateway uses a simpler word comparison and marks the result as degraded.

The engine finds matches with winnowing, which compares hashes of short word sequences.
Its vector search is exact and runs on the CPU. By default, the vectors count character sequences and do not represent meaning.
Install `sentence-transformers` and set `VERITAS_SBERT_MODEL` to use a real embedding model with 384 dimensions.

## Start it on Windows

You need Python 3.13, Java 21, and Node.js 22.12 or later.

1. Install the packages. Do this one time.

   ```powershell
   git clone https://github.com/rohith2157/VERITAS.git
   cd VERITAS\ai-engine
   python -m venv venv
   venv\Scripts\python -m pip install -r requirements.txt
   cd ..\frontend
   npm ci
   cd ..
   ```

2. Start the services.

   ```powershell
   .\start-services.ps1
   ```

3. Open <http://127.0.0.1:5173>.

4. Stop the services.

   ```powershell
   .\stop-services.ps1
   ```

You can also double-click `start-all.bat`.
If PowerShell blocks the scripts, run `powershell -ExecutionPolicy Bypass -File .\start-services.ps1`.

The start script stops with a message if a port is in use. For another frontend port, add `-FrontendPort 5174`.
Logs go to `data\run`. The stop script stops only the processes that the start script recorded.

## Start each service yourself

Use one terminal for each service. These commands are for Linux and macOS.

```bash
# AI engine. API documentation: http://127.0.0.1:8000/docs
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

## Accounts

- In development, the sign-in window offers demo accounts. They use one demo classroom and cannot change real data.
- Anyone can register as a student. A student reads only their own submissions.
- Faculty and auditor registration needs the code in `VERITAS_FACULTY_CODE`. Without that variable, this registration is off.

## Settings

Set these as environment variables. Do not put their values in a file that git tracks.

| Variable | Purpose |
| :-- | :-- |
| `DATABASE_URL` | PostgreSQL address from a hosting service. It has priority over the `VERITAS_DB_*` variables. |
| `VERITAS_DB_URL` | PostgreSQL address for a local installation. |
| `VERITAS_DB_USER` | Database user. |
| `VERITAS_DB_PASSWORD` | Database password. It has no default. |
| `VERITAS_FACULTY_CODE` | Code that a person needs to register as faculty or auditor. |
| `VERITAS_DEMO_ENABLED` | Turns the demo accounts on in the `prod` profile. They are off there by default. |
| `VERITAS_AI_ENGINE_URL` | Address of the engine, for the gateway. |
| `VERITAS_SBERT_MODEL` | Optional embedding model, for the engine. |
| `CORS_ALLOWED_ORIGINS` | Web addresses that can call the gateway and the engine. Set it in production. |
| `SPRING_PROFILES_ACTIVE` | Set it to `prod` in production. |
| `VITE_AI_ENGINE_URL`, `VITE_BACKEND_URL` | Service addresses for a frontend build that has no proxy. |

**Without a database, the gateway keeps its data in memory. A restart removes all accounts and submissions.**
The `prod` profile does not start without PostgreSQL.

## Tests

```bash
# AI engine, from ai-engine. Some tests draw images with Pillow.
python -m pip install pillow
python -m pytest -q tests

# Gateway, from backend. On Windows, use .\mvnw.cmd test
sh ./mvnw test

# Frontend, from frontend
npm run lint
npm run build
```

`scripts/qa/e2e_v2.py` tests the running application in Chrome. It needs `playwright` and the three services.
It adds a test classroom and test accounts, so do not run it against a production server.

```bash
python scripts/qa/e2e_v2.py
```

`.github/workflows/ci.yml` runs the engine tests, the gateway tests, and the frontend lint and build on GitHub.
It does not run the browser test. `VERIFICATION_REPORT.md` holds the recorded results.

## Deployment

`render.yaml` describes the three services and a PostgreSQL database for Render.
Set `VERITAS_FACULTY_CODE` in the Render dashboard. Without it, nobody can register as faculty.
The file turns the demo accounts on. Set `VERITAS_DEMO_ENABLED` to `false` if you do not want them.

## License

This repository has no license file yet.
