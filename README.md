# ◤PG◢ E-SPORTS — PG Glory

A private, single-operator cockpit for deploying and monitoring **P-number** bot squads in Free Fire guilds. One password, one operator — no accounts, no payments, no multi-user system. Launch parallel guest-bot squads into a guild, watch the live fleet, and track guild glory from one dashboard.

![PG E-SPORTS crest](assets/pg-logo.svg)

## Features

- **Deploy Squad** — pick a region and Guild/Clan ID, choose 1–4 bots, and launch guest bots in parallel with a live progress stream (Mission Control).
- **Overview** — bots connected (with per-status breakdown), active matches, weekly glory, matches/XP pacing, cockpit uptime, Fleet Pulse, and recent telemetry at a glance.
- **Squads** — every guild cluster with bot rosters, glory totals, and pause / restart / remove controls.
- **Live Fleet** — every deployed bot with search and status filtering, plus per-bot pause, profile sync, restart, and removal.
- **Telemetry** — the live engine log stream with level filters, text search, copy, and clear.
- **Settings** — match-engine tuning (concurrency, idle/search timeouts, token TTL), an optional rotating proxy pool (direct-IP parallel mode when empty), access-password management, and fleet-wide bulk actions.

## Quick start

Requires Python 3.11+.

```bash
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

Open <http://localhost:20000> and unlock the cockpit.

- **Default password:** `admin` — change it immediately under **Settings → Access Password**.
- To pin the password from the environment instead (the UI field is then disabled), set `PG_PASSWORD` before starting:
  ```bash
  PG_PASSWORD='your-secret' python app.py
  ```
- The server listens on `0.0.0.0:$PORT` (default port `20000`). It is meant for a **trusted network only** — do not expose it directly to the public internet.

## How it fits together

| Path | What it is |
|---|---|
| `app.py` | aiohttp backend: single-password session auth, operator APIs, squad lifecycle |
| `guest_generator.py` | Parallel guest-account generation (direct-IP or proxy egress) |
| `br_engine.py` | Encrypted match engine (JXE-CRYPT). Do not edit. |
| `templates/login.html` | Single-password operator gate |
| `templates/dashboard.html` | The cockpit UI (vanilla HTML/CSS/JS, no build step) |
| `assets/pg-logo.svg` | ◤PG◢ E-SPORTS crest |
| `*_pb2.py`, `message_ids.py` | Protobuf definitions for the game protocol |

Runtime state is kept out of git: `settings.json` (engine settings + password hash), `teams/` (saved squads — contains bot credentials, treat as secret), and `data/` (clan history).

## Notes

- There is no sign-up, billing, or user management by design. Access is one password for one operator, stored as a salted hash (or pinned via `PG_PASSWORD`).
- The `Procfile` (`web: python app.py`) supports PaaS deploys that inject `$PORT`.
- Private project — all rights reserved.
