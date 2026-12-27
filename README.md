# Krikbuzz Live

Real-time cricket match centre.

**Live UI:** https://krickbuzz-live.netlify.app

Backend is **FastAPI**. Frontend is **React + Vite + TypeScript + Tailwind**.

The public UI is hosted on Netlify. The FastAPI API, WebSocket feed, simulator, Postgres, and Redis run on a separate host. Keep that API host online for the live link to work.

## Test logins

Use these accounts in the UI or with `POST /api/auth/login`.

| Role | Email | Password |
| --- | --- | --- |
| Fan | `fan@krikbuzz.com` | `fan-change-me` |
| Admin | `admin@krikbuzz.com` | `admin-change-me` |

Signup creates a fan. The admin account is seeded from env. `POST /api/matches/:id/simulate` is admin-only on the server: unauthenticated requests get `401`, fans get `403`.

Fans watch, predict, chat, and ask. Admins get the same match centre plus an admin desk: pause or resume the live feed, bowl the next ball, finish the current over, start the next match after a result, see every registered user, timeout a fan for 15 minutes, ban a fan, restore a fan, review every fan pick, and remove chat messages. Admin controls stay hidden unless the signed-in account is an admin. Bowl, next over, and next match stay hidden while the feed is live.

## Setup

1. Copy `.env.example` to `.env` and change secrets. Add `GEMINI_API_KEY` so Ask the match, including voice questions, can answer from the live match data. `GROQ_API_KEY` can still be used for commentary if Gemini is not configured. Never commit `.env`.
2. Start Postgres, Redis, the API, and the second WebSocket node:

```powershell
docker compose up --build
```

The primary API is on port 8080 and runs the simulator. The second node is on port 8081 with `SIMULATOR_ENABLED=false`. Both nodes share Redis pub/sub so a ball stored by one process reaches sockets on the other. See `ARCHITECTURE.md`.

3. Start the UI:

```powershell
cd frontend
npm install
npm run dev
```

- API: http://localhost:8080
- UI: http://localhost:5173

`.env.example` lists every backend variable. `frontend/.env.example` is only for `VITE_API_BASE`. Leave that empty for local Vite, which proxies `/api` and `/ws` to port 8080.

## `.env.example`

Copy the root file and replace placeholder secrets:

```env
POSTGRES_USER=krikbuzz
POSTGRES_PASSWORD=krikbuzz
POSTGRES_DB=krikbuzz
DATABASE_URL=postgresql+psycopg://krikbuzz:krikbuzz@localhost:5432/krikbuzz
JWT_SECRET=change-me-to-a-long-random-string
JWT_EXPIRY_MINUTES=1440
ADMIN_EMAIL=admin@krikbuzz.com
ADMIN_PASSWORD=admin-change-me
ADMIN_NAME=Admin
FAN_EMAIL=fan@krikbuzz.com
FAN_PASSWORD=fan-change-me
FAN_NAME=Fan
CORS_ORIGINS=http://localhost:5173
CORS_ORIGIN_REGEX=https://.*\.netlify\.app
SIMULATOR_ENABLED=true
SIMULATOR_INTERVAL_SECONDS=3
RESULT_HOLD_SECONDS=12
REDIS_URL=redis://localhost:6379/0
LLM_PROVIDER=gemini
GROQ_API_KEY=
GEMINI_API_KEY=
GEMINI_MODEL=gemini-3.5-flash
VAPID_SUBJECT=mailto:admin@krikbuzz.com
```

## Required endpoints

These names and paths are the fixed contract.

| Endpoint | Auth | Purpose |
| --- | --- | --- |
| `GET /api/health` | Public | `{ "status": "ok" }` |
| `POST /api/auth/signup` | Public | `{ email, password, name }` → `{ "token", "user" }` |
| `POST /api/auth/login` | Public | `{ email, password }` → `{ "token", "user" }` |
| `GET /api/matches` | Public | Match list |
| `GET /api/matches/:id/balls?since=<seq>` | Public | `{ "balls": [...] }` with every ball after `seq` |
| `WS /ws?matchId=<id>&since=<seq>` | Public | Live JSON balls with `"type":"ball"` and increasing `seq` |
| `POST /api/matches/:id/predictions` | Bearer | `{ innings, over, bucket }` with bucket `0-5`, `6-10`, or `11+` |
| `GET /api/matches/:id/leaderboard` | Public | Cumulative prediction points |
| `POST /api/matches/:id/chat` | Bearer | `{ text }` |
| `POST /api/matches/:id/ask` | Bearer | `{ question }` → `{ "answer" }` |
| `POST /api/matches/:id/simulate` | Admin | Start the demo simulator |

Additive routes used by the UI, without changing the contract above: `GET /api/auth/me`, `GET /api/matches/:id/predictions`, `GET /api/matches/:id/chat`, `GET /api/matches/:id/innings-summaries`, `POST /api/matches/:id/ask/voice`, `/api/admin/*`, and `/api/push/*`.

## Feature status

| Feature | Status |
| --- | --- |
| Health, signup, login, JWT Bearer roles | Done |
| Demo T20 simulator, stored balls, never-reset `seq`, cycle | Done |
| Ball-accurate runs, wickets, legal-ball overs, run rate | Done |
| WebSocket fan-out, `since` replay, heartbeat, reconnect | Done |
| Live scoreboard, ball feed, crease, previous-match scorecards | Done |
| Predictions, server lock, leaderboard | Done |
| Chat, 5 messages / 10 seconds, moderation `422` | Done |
| Async ball commentary with template fallback | Done |
| Ask the match from stored queries, refuse unknown stats | Done |
| Two API nodes with Redis pub/sub, one simulator | Done |
| Innings summary with 3 highlights | Done |
| PWA offline scorecard, wicket push alerts, voice Ask | Done |
| Netlify UI + separate public API | Done |

## Assumptions

- JWT Bearer tokens. Auth responses are `{"token","user"}`.
- Signup always creates a fan. Admin is seeded from env.
- Public reads: `GET /api/health`, `GET /api/matches`, `GET /api/matches/:id/balls`, `GET /api/matches/:id/leaderboard`, `GET /api/matches/:id/innings-summaries`, and WebSocket `/ws?matchId=&since=`.
- Predictions, chat, and Ask require a Bearer token. WebSocket uses `matchId` and `since`.
- Adjacent prediction buckets: `0-5` with `6-10`, `6-10` with both, `11+` with `6-10`.
- Prediction points: 10 for the exact bucket, 3 for an adjacent bucket, and −5 for an incorrect bucket.
- The live match is an IPL knockout on match id `demo`. Completed bracket matches reuse that stored ball history for scorecards.
- If `GEMINI_API_KEY` is set, Ask the match can use Gemini. If no LLM key is set, commentary uses a template, moderation uses a local blocklist, and Ask uses keyword routing over stored queries.

## Netlify UI

1. Deploy the API stack on a host that can run Docker Compose, then give it a public HTTPS URL.
2. On that API host, keep `CORS_ORIGINS` for local UI and set `CORS_ORIGIN_REGEX=https://.*\.netlify\.app`.
3. In Netlify, use the repo root so `netlify.toml` applies. Build command `npm run build`, publish directory `frontend/dist`, base directory `frontend`.
4. Set Netlify `VITE_API_BASE` to the public API origin, with no trailing slash. Do not put `GEMINI_API_KEY` or `JWT_SECRET` in Netlify.
5. Redeploy the UI after changing `VITE_API_BASE`.

## Checks

```powershell
curl.exe http://localhost:8080/api/health
curl.exe http://localhost:8080/api/matches
curl.exe "http://localhost:8080/api/matches/demo/balls?since=0"
curl.exe http://localhost:8080/api/matches/demo/leaderboard
curl.exe http://localhost:8080/api/auth/login -H "Content-Type: application/json" -d "{\"email\":\"fan@krikbuzz.com\",\"password\":\"fan-change-me\"}"
curl.exe -X POST http://localhost:8080/api/matches/demo/simulate -H "Authorization: Bearer <admin-token>"
```

WebSocket resume:

```powershell
ws://localhost:8080/ws?matchId=demo&since=0
```

Each live ball is JSON with `"type":"ball"` and an increasing `seq`. After a disconnect, reconnect with the last received `seq`.

## Tests

Postgres and Redis must be running. Tests use a separate `krikbuzz_test` database.

```powershell
docker compose exec postgres psql -U krikbuzz -d postgres -c "CREATE DATABASE krikbuzz_test;"
cd backend
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pytest -q
```

## AI usage log

AI usage stayed low and was limited to the main build, security, and deployment work. Keys were never committed.

| Area | AI used | What it did |
| --- | --- | --- |
| Main app build | Cursor agent, low volume | Scaffolded stages, kept the fixed endpoints, and added scorecards, crease, and admin controls |
| Security | Cursor agent, review only | JWT Bearer roles, bcrypt, server-side prediction lock, chat rate limit, moderation fallback, CORS |
| Deployment | Cursor agent | Netlify UI hosting, public API wiring, CORS for `*.netlify.app` |
| In-product commentary, Ask, moderation, summaries | Gemini or Groq only when a key is set | One-line commentary, grounded Ask, chat check, innings summary |
| Fallback with no key | None | Template commentary, local blocklist, keyword Ask |

The coding assistant did not receive permission to print or commit `GEMINI_API_KEY`, `GROQ_API_KEY`, `JWT_SECRET`, or `.env`.
