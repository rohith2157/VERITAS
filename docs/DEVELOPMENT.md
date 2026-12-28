# Development

## Set up

Follow the [quick start](../README.md#quick-start). It installs all packages for development.

For automatic reload of the engine, set `VERITAS_RELOAD=1` and run `python main.py` in `ai-engine`.
Vite reloads the frontend when you save a file.

## Where to make a change

| Change | Start here |
| :-- | :-- |
| Analysis method | `ai-engine/core` |
| Engine endpoint | `ai-engine/routers` |
| Gateway endpoint | `backend/src/main/java/com/veritas/backend/controller` |
| Business rule | `backend/src/main/java/com/veritas/backend/service` |
| Access rule | `backend/src/main/java/com/veritas/backend/auth` |
| Page or tool | `frontend/src/components` |
| Shared interface part | `frontend/src/components/ui` |

## Product rules

All changes must follow these rules:

- **No invented results.** If a method cannot give a result, say so.
- **Evidence, not accusation.** Show the matching text, and leave the decision to a person.
- **Name estimates.** A heuristic must have a clear label.
- **Name demo data.** Sample data must not look like real student work.
- **Keep data private.** Each endpoint needs an access rule.

## Code rules

- Add `@PublicAccess` or `@RequireRole` to each gateway endpoint. Then add it to `AccessMatrixTest`.
- Use `api()` from `frontend/src/config/client.js` for requests. It adds the token and reads the errors.
- Show loading, empty, and error states in each view.
- Do not put a secret in code, tests, or documentation.

## Tests

| Suite | Folder | Command |
| :-- | :-- | :-- |
| Engine | `ai-engine` | `python -m pytest -q tests` |
| Gateway | `backend` | `sh ./mvnw test`, or `.\mvnw.cmd test` on Windows |
| Frontend lint | `frontend` | `npx oxlint src --ignore-pattern "src/veritas-assets/**" --deny-warnings` |
| Frontend build | `frontend` | `npm run build` |

Gateway tests use H2 in memory. They do not touch a local PostgreSQL database.

### Browser tests

The browser suite needs Chrome, the Python package `playwright`, and all three services.

```bash
python scripts/qa/e2e_v2.py                        # all groups
python scripts/qa/e2e_v2.py --only studio,ledger   # some groups
python scripts/qa/e2e_v2.py --engine-only          # without the gateway
```

It adds a classroom and accounts. Run it only against a test server.

### Benchmarks

The `benchmark_*.py` files in `ai-engine/tests` measure fingerprint error rates, evasion handling, group comparison, and extraction.
They use small sample sets, so the results do not show accuracy for real classes.

## Before you open a pull request

1. Run the tests of each service that you changed.
2. Update the related document in `docs`.
3. Write the commit message in the form `type(scope): description`, for example `fix(rubric): correct the upper limit`.
4. State what you tested and what you did not test.

[Continuous integration](../.github/workflows/ci.yml) runs for each pull request and each push to `main`.
