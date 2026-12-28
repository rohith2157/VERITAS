# API reference

Veritas has two HTTP APIs. Both use JSON, except for file uploads and the CSV export.

| API | Local address | Path | Interactive documentation |
| :-- | :-- | :-- | :-- |
| Gateway | `http://127.0.0.1:8080` | `/api` | None |
| AI engine | `http://127.0.0.1:8000` | `/api/v1` | `/docs` and `/openapi.json` |

## Authentication

The gateway uses bearer tokens. The engine has no authentication.

```bash
curl -X POST http://127.0.0.1:8080/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email": "name@example.edu", "password": "<password>"}'
```

The answer contains `token`, `expiresAt`, and `user`. Send the token with each request:

```http
Authorization: Bearer <token>
```

A token is valid for 12 hours.

In the tables below, **Public** needs no token. **Signed in** needs any account. **Staff** needs a faculty or auditor account.

## Gateway

### Accounts

| Method and path | Access | Purpose |
| :-- | :-- | :-- |
| `POST /api/auth/register` | Public | Make an account. Fields: `name`, `email`, `password`, `role`, `institution`, `facultyCode`. |
| `POST /api/auth/login` | Public | Open a session. Fields: `email`, `password`. |
| `POST /api/auth/demo` | Public | Open a demo session. Field: `type`, with a role name. |
| `GET /api/auth/me` | Signed in | Read the current account. |
| `POST /api/auth/logout` | Public | End the session of the given token. |

A password needs 8 to 200 characters. `facultyCode` is necessary for the faculty and auditor roles.

### Classrooms and assignments

| Method and path | Access | Purpose |
| :-- | :-- | :-- |
| `GET /api/classrooms` | Public | List the classrooms. |
| `POST /api/classrooms` | Staff | Make a classroom. Fields: `name`, `subject`, `teacherName`, `semester`. |
| `GET /api/classrooms/{id}` | Public | Read one classroom. |
| `GET /api/classrooms/{id}/assignments` | Public | List the assignments. |
| `POST /api/classrooms/{id}/assignments` | Staff | Make an assignment. Fields: `title`, `description`, `prompt`, `maxMarks`, `dueDate`. |
| `GET /api/classrooms/assignments/{assignmentId}` | Public | Read the assignment, its rubric, and the submission count. |
| `POST /api/classrooms/assignments/{assignmentId}/rubrics` | Staff | Add a rule. Fields: `minSimilarity`, `maxSimilarity`, `markPenalty`, `isZeroFail`, `description`. |

### Submissions

| Method and path | Access | Purpose |
| :-- | :-- | :-- |
| `POST /api/classrooms/assignments/{assignmentId}/submit` | Public | Add a submission. Fields: `studentName`, `studentEmail`, `filename`, `rawText`. |
| `POST /api/classrooms/assignments/{assignmentId}/bulk` | Staff | Upload a ZIP file in the form field `file`. |
| `GET /api/classrooms/assignments/{assignmentId}/submissions` | Signed in | List the submissions that the caller can read. |
| `POST /api/classrooms/assignments/{assignmentId}/evaluate` | Staff | Compare all submissions and apply the rubric. |
| `GET /api/classrooms/assignments/{assignmentId}/export.csv` | Staff | Download the results. |
| `POST /api/submissions/{id}/reviews` | Staff | Record a decision. Fields: `decision`, `note`. |
| `GET /api/submissions/{id}/reviews` | Signed in | Read the review history. |
| `POST /api/submissions/{id}/erase` | Staff | Erase the content. Field: `reason`. |

`decision` is `CONFIRMED`, `DISMISSED`, or `NEEDS_INFO`. A note can have 2,000 characters.
A submit request with an expired token gives 401. The gateway does not change it into an anonymous request.
A review or a new evaluation can change the marks and the seal, so read the submission again afterwards.

### Ledger

| Method and path | Access | Purpose |
| :-- | :-- | :-- |
| `GET /api/classrooms/ledger/blocks` | Signed in | List the seals that the caller can read. |
| `GET /api/classrooms/submissions/{submissionId}/verify` | Signed in | Check a record against its seal. The path `/ledger` gives the same answer. |
| `GET /api/classrooms/submissions/{submissionId}/merkle` | Signed in | Read the Merkle tree and the proofs. |
| `POST /api/classrooms/ledger/merkle/verify` | Public | Check a proof. Fields: `leafHash`, `proof`, `expectedRoot`. |
| `GET /api/classrooms/assignments/{assignmentId}/submissions/{submissionId}/certificate` | Signed in | Read the integrity report data. |

### Analysis, overview, and status

| Method and path | Access | Purpose |
| :-- | :-- | :-- |
| `POST /api/studio/compare-1to1` | Public | Compare two texts. Fields: `text_a`, `text_b`, `title_a`, `title_b`, `exclude_quotes`, `exclude_bibliography`. |
| `POST /api/studio/cohort-matrix` | Public | Compare a group. Fields: `documents`, `collusion_threshold`. |
| `POST /api/studio/code-ast` | Public | Compare source code. Fields: `code_a`, `code_b`, `language`. |
| `POST /api/studio/ai-forensics` | Public | Get AI-writing signals. Field: `text`. |
| `POST /api/classrooms/ugc2018/evaluate` | Public | Get the reference level. Field: `similarityScore`. |
| `GET /api/analytics/overview` | Public | Read the counts. Only staff get the closest pairs. |
| `GET /api/graph/nodes` | Signed in | Read the similarity graph. |
| `GET /api/graph/collusion-chains` | Signed in | Read chains of similar submissions. |
| `GET /api/system/status` | Public | Read the state of the gateway, engine, and database. |
| `GET /api/studio/health` | Public | Health check. |
| `GET /api/studio/system-metrics` | Public | Read runtime information. |

A studio, matrix, or code result can contain `degraded: true` and `degradedReason`. See [Architecture](ARCHITECTURE.md#when-the-engine-is-down).

### Access to rows

- Staff read all submissions. Demo staff read demo submissions only.
- A student reads only the submissions that their account sent.
- A submission of another person gives 404, so the answer does not confirm that it exists.
- For students, the closest match fields are `null`.

### Errors

The gateway sends errors as [RFC 7807](https://www.rfc-editor.org/rfc/rfc7807) problem details. Read the text in `detail`.

| Status | Meaning |
| :-- | :-- |
| 400 | A field is missing or not valid. |
| 401 | The token is missing, expired, or not valid. |
| 403 | The role does not permit the function, or a demo account tried to change real data. |
| 404 | The item does not exist, or the caller cannot read it. |
| 409 | The email exists already, or the state of the record blocks the change. |
| 410 | The submission is erased. |
| 413 | The upload is too large. |
| 422 | The assignment is too large for one evaluation. |
| 429 | Too many failed sign-in or registration code attempts. |
| 502, 503 | The engine sent a bad answer, or did not answer. |

## AI engine

### Comparison

| Method and path | Purpose |
| :-- | :-- |
| `POST /api/v1/compare/one-to-one` | Compare two texts. |
| `POST /api/v1/compare/upload-one-to-one` | Compare two files. Form fields: `file_a`, `file_b`. |
| `POST /api/v1/compare/many-to-many` | Compare each document in a group with all the others. |
| `POST /api/v1/compare/one-to-many` | Compare one document with a set. |
| `POST /api/v1/compare/many-to-one` | Compare a set with one reference document. |
| `POST /api/v1/detect/code-ast` | Compare two source files. |

```bash
curl -X POST http://127.0.0.1:8000/api/v1/compare/one-to-one \
  -H "Content-Type: application/json" \
  -d '{"text_a": "First text", "text_b": "Second text", "exclude_quotes": true}'
```

### Document analysis

| Method and path | Purpose |
| :-- | :-- |
| `POST /api/v1/extract-text` | Read the text of a file. Form field: `file`. |
| `POST /api/v1/report/full` | Get the full report for one text. |
| `POST /api/v1/detect/citations` | Check citations against the reference list. |
| `POST /api/v1/detect/ai-forensics` | Get AI-writing signals. |
| `POST /api/v1/stylometry/analyze` | Measure writing style. `/api/v1/forensics/stylometry` is the same. |
| `POST /api/v1/sanitize/homoglyphs` | Replace look-alike and invisible characters. |
| `POST /api/v1/ast/normalize` | Normalise source code. |
| `POST /api/v1/ocr/extract` | Read text from an image or a scan. It gives 501 without Tesseract. |

### Vectors

| Method and path | Purpose |
| :-- | :-- |
| `POST /api/v1/semantic/vectorize` | Make sentence vectors. |
| `POST /api/v1/semantic/compare` | Compare the vectors of two texts. |
| `POST /api/v1/vector/index` | Add a document to the index. |
| `POST /api/v1/vector/search` | Search the index. `/api/v1/vector/ivf-sdma/search` is an older name for the same exact search. |
| `DELETE /api/v1/vector/document/{doc_id}` | Remove a document from the index. |

### Compliance helpers and health

| Method and path | Purpose |
| :-- | :-- |
| `POST /api/v1/compliance/ugc-2018` | Apply the UGC 2018 exclusions and reference level. |
| `POST /api/v1/compliance/dpdp/consent` | Record consent. `/api/v1/compliance/dpdp-2023/verify` is the same. |
| `POST /api/v1/compliance/dpdp/erasure` | Remove a document from the index and record the erasure. |
| `GET /health` | Health check. `/` and `/api/v1/health` are the same. |

### Limits

| Item | Limit |
| :-- | :-- |
| One text | 500,000 characters |
| One source file as text | 200,000 characters |
| Documents in one group | 300 |
| All texts in one group | 6,000,000 characters |
| One uploaded file | 15 MB |
| One request | 32 MB |

The engine sends errors as `{"detail": ...}`. A field that is not valid gives 422. A request that is too large gives 413.
