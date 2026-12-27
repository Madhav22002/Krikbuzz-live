# Architecture

Krikbuzz Live is a live cricket match centre. Fans watch a ball-by-ball feed, predict overs, chat, and ask questions. Admins control the feed.

## Diagram

```mermaid
flowchart LR
  Fan["Fan or admin browser"] -->|HTTPS| UI["Netlify React UI"]
  Fan -->|REST and WSS| API["FastAPI :8080"]
  UI -->|VITE_API_BASE| API
  API --> DB[("Postgres")]
  API --> Redis[("Redis")]
  Sim["Simulator on primary node"] --> API
  API2["FastAPI :8081 SIMULATOR_ENABLED=false"] --> Redis
  API2 --> DB
  API -->|optional| LLM["Gemini or Groq"]
```

Local Vite proxies `/api` and `/ws` to port 8080. The public site loads static files from Netlify, then calls the public API origin for REST and WebSockets.

## Runtime

- **Frontend:** React, Vite, TypeScript, Tailwind. Netlify hosts the static build when `VITE_API_BASE` points at the public API.
- **API:** FastAPI on port 8080. A second process on port 8081 fans out sockets and does not run the simulator.
- **Postgres:** users, matches, balls, predictions, chat, push subscriptions, innings summaries, app settings.
- **Redis:** chat rate limits and WebSocket pub/sub across API nodes.

Docker Compose starts Postgres, Redis, `backend`, and `backend-b`. Only the primary node runs the ball simulator.

## Data model

| Table | Role |
| --- | --- |
| `users` | Fan or admin accounts, bcrypt hash, ban and timeout flags |
| `matches` | `demo` live match plus IPL knockout fixtures |
| `balls` | One row per delivery, unique `(match_id, seq)`, cycle, innings, crease names, extras, wicket, commentary |
| `predictions` | One pick per user, match, cycle, innings, and over |
| `chat_messages` | Moderated match chat |
| `innings_summaries` | End-of-innings summary and three highlights |
| `push_subscriptions` | Web Push endpoints for wicket alerts |
| `app_settings` | Tournament state and generated VAPID keys |

Score, overs, crease, and scorecards are derived from stored balls. `seq` is monotonic and never resets. A new match loop increments `cycle`.

## Request flow

1. Public reads: health, matches, balls, leaderboard, innings summaries, and `/ws?matchId=&since=`.
2. Signup and login return a JWT. Passwords are bcrypt hashes. Protected routes verify the Bearer token on the server.
3. `POST /api/matches/:id/simulate` is admin-only. Fans receive `403`. Missing tokens receive `401`.
4. Each ball is stored with a monotonic integer `seq`. Overs and run rate use legal balls only.
5. After a ball is committed, the API broadcasts it on the local WebSocket hub and publishes the same event to Redis.
6. Commentary is generated after the ball broadcast, so the live feed is not blocked.
7. When an innings ends, the API stores a summary with three highlights and pushes it to match sockets.

## Realtime

`/ws?matchId=&since=` replays every stored ball with `seq` greater than `since`, then live balls. Per-socket locks, a replay buffer, and `seq` checks prevent gaps and duplicates.

Chat is posted to `POST /api/matches/:id/chat`, rate-limited to 5 messages per 10 seconds, moderated, and fanned out on the match WebSocket room.

Completed bracket matches do not store their own ball rows. The API maps those fixture ids back to the `demo` cycle that played them, so a previous-match scorecard can show batting, bowling, and wickets.

## Auth and roles

- Fans: watch, predict, chat, Ask.
- Admins: the fan match centre plus pause/resume, bowl, advance, user moderation, and chat deletion.
- Banned or timed-out fans cannot use authenticated fan actions.

## Trade-offs

- **FastAPI instead of Spring Boot.** The API contract stayed the same. Alembic replaced Flyway because the runtime is Python.
- **Netlify for UI only.** Static hosting is simple and public, but FastAPI, WebSockets, Postgres, and Redis need a separate always-on host. The live link depends on that API remaining reachable.
- **One live simulator match.** Knockout fixtures share `demo` ball history keyed by cycle. That avoids duplicating every delivery, at the cost of a lookup when opening a previous match.
- **Derived scorecards.** Batting and bowling cards are computed from balls instead of stored as a second source of truth. Historical cycles keep the names recorded at bowl time.
- **LLM is optional.** Commentary, Ask, and moderation work without a key through templates, stored queries, and a local blocklist. A key improves phrasing, but answers still have to come from stored match data.
- **Two API processes, one writer.** Redis shares live events. Only one process bowls, which avoids duplicate `seq` values.
- **JWT in the browser.** Simple Bearer auth matches the brief. Tokens live in local storage, so XSS would be more serious than an HttpOnly cookie design.

## AI

- One-line ball commentary from that ball only, with a template fallback.
- Ask the match answers from stored ball data and refuses unknown stats.
- Voice Ask transcribes in the browser when speech recognition works, otherwise it can send audio to Gemini.
