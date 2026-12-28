# Architecture

Veritas has three services and one database. Each service has its own folder, runtime, and tests.

## Services

```mermaid
flowchart TB
    subgraph Client
        L[Landing page] --> P[Portal: Overview, Studio, Classroom, Ledger]
    end
    subgraph Gateway["Gateway, port 8080"]
        A[Auth interceptor] --> C[Controllers]
        C --> S[Services]
        S --> R[Repositories]
        S --> K[Ledger service]
        S --> X[AI engine client]
    end
    subgraph Engine["AI engine, port 8000"]
        Q[Routers] --> M[Core modules]
    end
    P -->|/api| A
    P -->|/api/v1| Q
    X --> Q
    R --> DB[(PostgreSQL or H2)]
```

| Service | Technology | State |
| :-- | :-- | :-- |
| Frontend | React 19, Vite 8, Three.js on the landing page | Session token and theme in browser storage |
| Gateway | Java 21, Spring Boot 4, Spring Data JPA | All lasting data |
| AI engine | Python 3.13, FastAPI, FAISS, NumPy | Vector index and consent records, in memory only |

The browser calls the engine directly for Studio checks. The gateway calls the engine for classroom evaluations.
In development, Vite sends `/api/v1` to the engine and other `/api` paths to the gateway.
In production, `VITE_AI_ENGINE_URL` and `VITE_BACKEND_URL` set the addresses.

## Evaluation flow

```mermaid
sequenceDiagram
    actor Faculty
    participant G as Gateway
    participant E as AI engine
    participant D as Database
    Faculty->>G: Evaluate the assignment
    G->>D: Read the submissions
    G->>G: Leave out blank, erased, and tampered records
    G->>E: Compare all submissions
    E-->>G: Matrix, pairs, and evidence strength
    G->>D: Lock and read the rows again
    G->>G: Apply the rubric and the latest review
    G->>D: Store the scores and the new seals
    G-->>Faculty: Results and skipped records
```

Design rules in this flow:

- The engine call runs outside the database transaction, because it can take a minute.
- The gateway skips a submission that changed while the engine worked.
- Weak evidence never costs marks. It asks for a review instead.
- A text that is too short gets no score. A score of 0 would look like original work.
- A record that does not match its seal gets no new seal. A new seal would hide the change.
- An incomplete matrix stores nothing.

### When the engine is down

The gateway waits 3 seconds for a connection and 60 seconds for an answer.
Then it uses a word-overlap comparison and sets `degraded` to `true`. The interface shows this.
AI-writing analysis has no fallback. It answers 503.

## Analysis methods

| Module in `ai-engine/core` | Purpose |
| :-- | :-- |
| `extractor.py` | Reads PDF, `.docx`, text, and code. It reports a scan that has no text. |
| `evasion.py` | Replaces look-alike letters and removes invisible characters. It keeps the original positions. |
| `winnowing.py` | Makes Karp-Rabin fingerprints from word sequences. The defaults are `k = 5` and `w = 4`. |
| `similarity.py` | Compares two documents, and marks the shared passages and the evidence strength. |
| `matrix.py` | Compares a group of documents. |
| `code_tokens.py`, `ast_code.py` | Normalise names in source code and compare its structure. |
| `citations.py` | Links citations to entries in the reference list. |
| `stylometry.py` | Measures writing style. |
| `ai_forensics.py` | Gives heuristic AI-writing signals for English text. |
| `semantic_vector.py`, `vector_index.py` | Make sentence vectors and search them with exact FAISS search on the CPU. |
| `compliance_ugc.py` | Applies the UGC 2018 exclusions and reference levels. |
| `compliance_dpdp.py` | Keeps consent and erasure records for one process. |
| `ocr_capture.py` | Reads text from images and scans with Tesseract. |
| `report.py` | Combines the checks for one document. |

By default, the vectors count character sequences and do not represent meaning.
To use an embedding model, install `sentence-transformers` and set `VERITAS_SBERT_MODEL`. The model needs 384 dimensions.

## Data model

```mermaid
erDiagram
    CLASSROOM ||--o{ ASSIGNMENT : has
    ASSIGNMENT ||--o{ RUBRIC_RULE : has
    ASSIGNMENT ||--o{ SUBMISSION : receives
    SUBMISSION ||--o{ SUBMISSION_REVIEW : has
    USER ||--o{ USER_SESSION : opens
    USER |o--o{ SUBMISSION : submits
    USER ||--o{ SUBMISSION_REVIEW : writes
```

| Table | Content |
| :-- | :-- |
| `classrooms` | Name, subject, teacher, join code, and semester |
| `assignments` | Title, instructions, maximum marks, due date, and status |
| `rubric_rules` | Similarity range, deduction, and zero-mark flag |
| `submissions` | Text, student, score, marks, closest match, decision, and seal |
| `submission_reviews` | Decision, note, reviewer, and time |
| `veritas_users` | Name, email, password hash, role, and institution |
| `veritas_sessions` | Token hash, user, and expiry time |

Hibernate makes and updates these tables. The links use identifiers, without foreign keys in the database.
[schema-postgresql.sql](../backend/src/main/resources/schema-postgresql.sql) adds optional graph tables. The application does not need them.

A submission has one of these states: `PENDING`, `EVALUATED`, `FLAGGED_FOR_REVIEW`, or `ERASED`.

## Ledger

Each submission has a SHA-256 Merkle tree with four leaves.

| Leaf | Input |
| :-- | :-- |
| 0 | The original text |
| 1 | The text without whitespace |
| 2 | The writing-style measures |
| 3 | Record data: identifiers, name, email, file name, score, marks, and time |

```mermaid
flowchart BT
    H0[Leaf 0] --> H01[Hash 0-1]
    H1[Leaf 1] --> H01
    H2[Leaf 2] --> H23[Hash 2-3]
    H3[Leaf 3] --> H23
    H01 --> ROOT[Merkle root, stored as the seal]
    H23 --> ROOT
```

A check rebuilds the tree from the stored fields and compares the root with the seal.
The gateway makes the seal when the submission arrives, after an evaluation, and when a review changes the marks.
An erasure replaces the seal with a tombstone hash.

The seal does not cover the review decision or the reason text. One gateway makes and keeps all seals.

## Frontend structure

| Folder in `frontend/src` | Content |
| :-- | :-- |
| `components/shell` | Header, navigation, theme, and service status |
| `components/studio` | Studio tools |
| `components/classroom` | Classroom, submissions, reviews, and dialogs |
| `components/ledger` | Seals, proofs, and the integrity report |
| `components/analytics` | Overview page and charts |
| `components/dev` | API playground and health panel |
| `components/ui` | Shared interface parts |
| `config/client.js` | API client and error handling |
| `context` | Session and notifications |
