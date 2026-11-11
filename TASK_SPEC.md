# Task Specification (`TASK_SPEC.md`)
## Task 3: Enterprise Graph REST Gateway, Live Classroom-Studio Binding, Dynamic Collusion Visualizer & Full E2E Verification

### 1. Task Identification
- **Task ID**: `TASK-003-ENTERPRISE-INTEGRATION`
- **Feature Name**: Full-Stack Dynamic Data Binding, PostgreSQL Graph REST API, Universal Studio Live Forensics, and E2E Verification
- **Assigned 5 Agents**:
  - **Agent 1: Graph Engine & Database Architect** (`com.veritas.backend.controller.GraphController`)
  - **Agent 2: Classroom & Submission Gateway Specialist** (`ClassroomPortal.jsx` dynamic API binding)
  - **Agent 3: Forensics Studio & AI Bridge Engineer** (`UniversalStudio.jsx` live API comparison)
  - **Agent 4: Interactive Workflow & Dynamic Graph Visualizer** (`PortalWorkflowHub.jsx` live CTE graph)
  - **Agent 5: Systems QA & Verification Auditor** (`verify_full_system.ps1` & `VERIFICATION_REPORT.md`)
- **Execution Mode**: Autonomous Agentic Engineering Bounded Loop (`/agentic-engineering`)
- **Iteration Limit**: 3 iterations per wave
- **Verification Commands**:
  - `.\mvnw.cmd compile` (Spring Boot exit code 0)
  - `npm run build` (Vite build SLA < 2.0s)
  - `python -m pytest tests/` (FastAPI test suite exit code 0)
  - `psql` query on `view_collusion_chains`

---

### 2. Five Engineering Roles & Scopes

#### Agent 1: Graph Engine & Database Architect
- Create `backend/src/main/java/com/veritas/backend/controller/GraphController.java`.
- Expose REST endpoints:
  - `GET /api/graph/collusion-chains`: Queries PostgreSQL `view_collusion_chains` and returns multi-hop chains with patient zero, hops, similarity, and time delta.
  - `GET /api/graph/nodes`: Queries `graph_nodes` and `graph_edges` returning nodes and relationships for visual topology.
- Compile cleanly via `./mvnw.cmd compile`.

#### Agent 2: Classroom & Submission Gateway Specialist
- Inspect `frontend/src/components/classroom/ClassroomPortal.jsx`.
- Wire live `useEffect` to fetch classrooms from `/api/classrooms` and submissions from `/api/classrooms/assignments/1/submissions`.
- Ensure new submission form posts to `/api/classrooms/assignments/1/submit`.
- Keep graceful fallback so if the backend is booting, UI renders domain data without crashing.

#### Agent 3: Forensics Studio & AI Bridge Engineer
- Inspect `frontend/src/components/studio/UniversalStudio.jsx`.
- Connect the primary "Run Comparison" button to call `POST /api/studio/compare-1to1` (or `/api/v1/compare/one-to-one`).
- Connect AI Forensics tab to `POST /api/studio/ai-forensics`.
- Ensure client-side winnowing fallback remains seamless when offline.

#### Agent 4: Interactive Workflow & Dynamic Graph Visualizer
- Inspect `frontend/src/components/dashboard/PortalWorkflowHub.jsx`.
- In Step 3 (Collusion Graph), add live data hook fetching `/api/graph/collusion-chains`.
- Render the SVG topology dynamically from the fetched graph data with interactive node selection.

#### Agent 5: Systems QA & Verification Auditor
- Run comprehensive build and test verification:
  - Spring Boot compile: `.\mvnw.cmd compile`
  - React frontend build: `npm run build` (verify SLA < 2.0s)
  - Database connectivity test: verify port 2157
- Log exact timestamped commands, exit codes, and commit hashes in `VERIFICATION_REPORT.md` and `SUMMARY.md`.

---

### 3. Acceptance Criteria
- [x] `GraphController.java` implemented and compiled with exit code 0.
- [x] `ClassroomPortal.jsx` fetches live classroom and submission data.
- [x] `UniversalStudio.jsx` communicates with backend comparison endpoints.
- [x] `PortalWorkflowHub.jsx` SVG graph reflects PostgreSQL collusion chains.
- [x] `npm run build` passes in under 2.0s with zero errors.
- [x] Every minor passing change micro-committed to Git.

---

## Task 4: Dynamic Operations Dashboard & Zero Simulated Telemetry
### 1. Task Identification
- **Task ID**: `TASK-004-DASHBOARD-ZERO-SIMULATION`
- **Feature Name**: Eliminate static mock metrics and replace with live database KPIs and dynamic Merkle ledger blocks.
- **Scope**:
  - `OperationsDashboard.jsx`: Eliminate static 14,892, 91.6%, 47, 128 KPI numbers. Compute live statistics from database submissions.
  - `OperationsDashboard.jsx`: Fetch real SHA-256 Merkle ledger blocks from `/api/classrooms/ledger/blocks`.
  - `DeveloperWorkstation.jsx`: Replace `SIMULATED` status badges with `STANDALONE BENCHMARK` and `LIVE WIRE`.
  - `ClassroomService.java`: Return real cryptographic blocks constructed from database submissions in `getLedgerBlocks()`.
- **Acceptance Criteria**:
  - [x] Hardcoded KPI metrics replaced with dynamic formulas in `OperationsDashboard.jsx`.
  - [x] Real cryptographic ledger blocks rendered from database submissions.
  - [x] `DeveloperWorkstation.jsx` and `ClassroomPortal.jsx` simulation labels eliminated.
  - [x] `mvnw.cmd test` passes 18/18 tests with exit code 0.
  - [x] `npm run build` passes in < 2.0s with exit code 0.

---

## Task 5: Veritas v2 — Real Platform (No Fabricated Results)
- **Task ID**: `TASK-005-V2-REAL-PLATFORM`
- **Branch**: `feat/v2-real-platform`

### 1. Product rules for all agents
1. Never show, return, or store an invented result. If a service is down, show an error state.
2. Never tell a teacher that a person cheated. Show evidence and let a human decide.
3. Label heuristics as heuristics. Do not claim SBERT, OCR, or consensus nodes that do not run.
4. Seeded demo data must carry a clear "Demo" label.

### 2. Defects to remove
| Defect | Location | Owner |
| :-- | :-- | :-- |
| Java HTTP client sends an h2c upgrade. Uvicorn returns 422. The fallback hides this. | `AiEngineClient` | 1 |
| `verifyIntegrity` accepts any hash that starts with `0x`. | `AuditLedgerService` | 1 |
| Merkle stylometry leaf uses constants. | `AuditLedgerService` | 1 |
| `DataInitializer` runs `deleteAll()` on rubrics and seeds again at each start. | `DataInitializer` | 1 |
| Fallback AI forensics always reports human writing. | `AiEngineClient` | 1 |
| `Classroom` getters return constant counts. | `Classroom` | 1 |
| Login accepts any password. | `AuthContext` | 1, 3 |
| OCR returns fixed text with 98.4 confidence. | `ocr_capture.py` | 6 |
| UGC net similarity subtracts 1.5 for each segment. | `enterprise_architecture.py` | 6 |
| Segment merge ignores the position in document B. | `similarity.py` | 2 |
| ZIP upload ignores the file and adds two invented students. | `ClassroomPortal.jsx` | 5 |
| Offline submission invents scores and hashes. | `ClassroomPortal.jsx` | 5 |
| Studio and workstation show canned results when a service is down. | studio, dev | 4, 5 |
| Ledger shows "6 nodes" consensus and "100% secure". | `CryptographicLedger.jsx` | 6 |

### 3. Gateway API contract (Spring Boot, `/api`)
Errors use RFC 7807 with `detail`. JSON uses camelCase. `*` needs a FACULTY or AUDITOR bearer token. Missing token gives 401. Wrong role gives 403.
- `POST /api/auth/register` `{name,email,password,role,institution,facultyCode?}` → `{token,expiresAt,user}`. Password minimum is 8. Duplicate email gives 409.
- `POST /api/auth/login` `{email,password}` → same body. Wrong credentials give 401.
- `POST /api/auth/demo` `{type:"faculty"|"student"|"auditor"}` → same body. Gives 404 when `veritas.demo.enabled=false`.
- `GET /api/auth/me` → user. `POST /api/auth/logout` → 204.
- `user` = `{id,name,email,role,institution,demo}`. Roles: STUDENT, FACULTY, AUDITOR.
- `GET /api/classrooms`, `GET /api/classrooms/{id}/assignments`, `GET /api/classrooms/assignments/{aid}`, `GET .../{aid}/submissions` keep their current shapes.
- `POST /api/classrooms` *, `POST /api/classrooms/{id}/assignments` *, `POST .../assignments/{aid}/rubrics` *, `POST .../assignments/{aid}/evaluate` *.
- `POST .../assignments/{aid}/submit` stays open. Empty text gives 400. A new submission has `status:"PENDING"` and `similarityScore:null`.
- `POST .../assignments/{aid}/bulk` * multipart `file` (ZIP) → `{created:[Submission],skipped:[{filename,reason}]}`.
- `GET .../assignments/{aid}/export.csv` * → `text/csv`.
- `Submission` adds `reviewDecision` (null, `CONFIRMED`, `DISMISSED`, `NEEDS_INFO`), `demo`, `erased`, `topMatchName`, `topMatchScore`.
- `POST /api/submissions/{id}/reviews` * `{decision,note}` → review. `GET /api/submissions/{id}/reviews` → `[{id,decision,note,reviewerName,createdAt}]`, newest first.
- `POST /api/submissions/{id}/erase` * `{reason}` → `{status:"ERASED",tombstoneHash,erasedAt}`. It removes text, name, and email.
- `GET /api/analytics/overview` → `{totals:{classrooms,assignments,submissions,evaluated,pending,flagged,awaitingReview},meanSimilarity,ugcDistribution:[{level,label,count}],histogram:[{from,to,count}],reviewDecisions:{CONFIRMED,DISMISSED,NEEDS_INFO},byAssignment:[{assignmentId,title,submissions,flagged,meanSimilarity}],recent:[{date,count}],topPairs:[{submissionId,studentName,matchName,score}]}`. Means are null when no submission is evaluated.
- `GET /api/system/status` → `{gateway:"UP",aiEngine:"UP"|"DOWN",database:{status,engine},demoEnabled}`.
- Results from the Java fallback carry `degraded:true` and `degradedReason`. AI forensics has no fallback and gives 503.
- Existing merkle, verify, ledger, and certificate paths stay.

**Access rules (change after review of Agent 1 report)**
- Without a token, submissions, reviews, verify, ledger, merkle, certificate, and graph paths give 401.
- A STUDENT reads only rows with the same `submitterUserId`. Another row gives 404. Email is not proof of identity.
- Analytics stay open and give counts only. `topPairs` is empty unless the caller is FACULTY or AUDITOR.
- A demo account reads and writes demo data only. Other writes give 403.
- `DISMISSED` removes the deduction. A later decision restores the rubric result.

### 4. AI engine API contract (FastAPI, `/api/v1`)
Existing paths stay. New paths:
- `POST /report/full` `{text,title?,language?}` → `{title,stats:{words,sentences,characters,readingMinutes},readability:{fleschReadingEase,gradeLevel,label},evasion:{...sanitize audit},ai_forensics:{...},stylometry:{...writeprint},notes:[string]}` (Agent 2).
- `POST /detect/citations` `{text}` → `{style,references:[{index,raw,key,cited,issues:[string]}],in_text:[{raw,key,start_char,end_char,matched}],summary:{references,citations,orphan_references,missing_references,score}}` (Agent 6).
- `POST /ocr/extract` gives 501 with `detail` when no OCR engine is installed (Agent 6).
- `POST /extract-text` rejects files above 15 MB with 413 and unknown binary types with 415 (Agent 2).

### 5. File ownership
| Agent | Files |
| :-- | :-- |
| 1 Backend | `backend/**` |
| 2 Algorithms | `ai-engine/main.py`, `routers/compare.py`, `core/*` except Agent 6 files, `tests/test_v2_engine.py` |
| 3 Shell | `App.jsx`, `CommandPalette.jsx`, `components/auth/**`, `components/analytics/**`, `context/**`, `index.css`, `variables.css`, `styles/shell.css` |
| 4 Studio | `components/studio/**` |
| 5 Classroom, Dev | `components/classroom/ClassroomPortal.jsx`, other new classroom files, `components/dev/**` |
| 6 Compliance, Ledger | `core/compliance_*.py`, `core/ocr_capture.py`, `core/citations.py`, `routers/enterprise_architecture.py`, `tests/test_v2_compliance.py`, `components/ledger/**`, `ForensicCertificateModal.jsx` |
| 7 QA | `scripts/qa/**`, `.github/**`, `start-services.ps1`, `README.md`, reports |
| Lead | `components/ui/**`, `styles/portal.css`, `config/**`, `TASK_SPEC.md`, git |

### 6. Design direction
- Keep the black canvas, PPNeueMontreal, and the teal palette. Do not add purple.
- One gradient button per view. It marks the main action.
- Use sentence case. Do not use small uppercase labels above headings.
- Use `components/ui` and `vx-` classes. Do not write large inline style objects.
- Color shows meaning: similarity level, state, or error.
- No horizontal page scroll at 375 px. Touch targets are 40 px or more.

### 7. Acceptance criteria
- [ ] All pytest and Maven suites pass. New behavior has tests.
- [ ] `npm run build` and `npx oxlint` pass.
- [ ] Browser E2E passes against the three live services with no console errors.
- [ ] No fabricated result remains in the product.
