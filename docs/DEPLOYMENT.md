# Deployment

## Database

The gateway chooses its database when it starts:

1. It uses `DATABASE_URL`, if this variable has a value.
2. If not, it uses `VERITAS_DB_URL`, `VERITAS_DB_USER`, and `VERITAS_DB_PASSWORD`, when the password is set and the server answers.
3. If not, it uses H2 in memory. A restart removes all data.

The default for `VERITAS_DB_URL` is `jdbc:postgresql://localhost:2157/veritasdb`. The default user is `postgres`.
With the `prod` profile, the gateway stops with an error if step 1 or 2 does not give a database.

Hibernate makes and updates the tables. Back up the database before you install a new version.

## Render

[render.yaml](../render.yaml) describes three services and one PostgreSQL database.

| Service | Type | Health check |
| :-- | :-- | :-- |
| `veritas-ai-engine` | Python web service | `/health` |
| `veritas-backend` | Docker web service | `/api/studio/health` |
| `veritas-frontend` | Static site | |
| `veritas-db` | PostgreSQL | |

1. Connect the repository to Render as a Blueprint.
2. Set `VERITAS_FACULTY_CODE` for `veritas-backend` in the Render dashboard. Without it, nobody can register as faculty.
3. Set `VERITAS_DEMO_ENABLED` to `false` if the server will hold real student work.
4. Change `CORS_ALLOWED_ORIGINS` if you use your own domain.
5. Deploy, then open `/api/system/status` on the gateway. Make sure that the engine and the database are up.

Render uses Python 3.11.9 for the engine. Local development and continuous integration use Python 3.13.
The free plan has little memory, and a service can sleep. The first request after that is slow.

## Other hosts

**Engine**

```bash
cd ai-engine
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8000
```

**Gateway**

```bash
cd backend
docker build -t veritas-backend .
docker run -p 10000:10000 \
  -e SPRING_PROFILES_ACTIVE=prod \
  -e DATABASE_URL \
  -e VERITAS_FACULTY_CODE \
  -e VERITAS_AI_ENGINE_URL \
  -e CORS_ALLOWED_ORIGINS \
  veritas-backend
```

Docker takes the values of these variables from your shell.

**Frontend**

```bash
cd frontend
npm ci
VITE_BACKEND_URL=https://api.example.edu VITE_AI_ENGINE_URL=https://engine.example.edu npm run build
```

Serve `frontend/dist` as a static site. Send unknown paths to `index.html`.

## Production checklist

- [ ] `SPRING_PROFILES_ACTIVE` is `prod`.
- [ ] PostgreSQL has a strong password and regular backups.
- [ ] `VERITAS_FACULTY_CODE` is long, random, and known only to staff.
- [ ] Demo accounts are off, if the server holds real work.
- [ ] `CORS_ALLOWED_ORIGINS` lists only your web addresses.
- [ ] All services use HTTPS.
- [ ] A control protects the AI engine. See [Security](SECURITY.md#known-risks).
- [ ] Someone reads the logs and checks `/api/system/status`.

## Optional functions

| Function | Requirement |
| :-- | :-- |
| Text from scans and images | The Tesseract program on the engine host. `requirements.txt` installs the Python packages. |
| Sentence embeddings | The package `sentence-transformers`, and a model with 384 dimensions in `VERITAS_SBERT_MODEL`. This needs much more memory. |

## Solve problems

| Problem | Action |
| :-- | :-- |
| The start script reports a port in use. | Stop that program, or choose another frontend port with `-FrontendPort`. |
| The gateway does not start with `prod`. | Read the last log lines. Then check the database variables. |
| Data is gone after a restart. | The gateway used H2. Set the PostgreSQL variables. |
| Results say "degraded". | The engine did not answer. Check its `/health` path, then evaluate again. |
| The browser reports a CORS error. | Add the frontend address to `CORS_ALLOWED_ORIGINS` on both services. |
| OCR gives status 501. | Install Tesseract on the engine host. |
| Faculty cannot register. | Set `VERITAS_FACULTY_CODE` and start the gateway again. |
| Sign-in gives status 429. | Wait 5 minutes after too many failed attempts. |
