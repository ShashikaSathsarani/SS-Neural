# Deploying SS Neural with Docker

The whole app runs as one Docker Compose stack on a single Linux server:

| Container | What it is | Reachable from the internet? |
|---|---|---|
| `web` | Caddy: serves the built React app over **HTTPS** (automatic free certificate) and forwards `/api` and `/ws` to the backend | **Yes** (ports 80 and 443 only) |
| `backend` | FastAPI: strategy engine, paper-trading bot, login, ML evaluation | No |
| `predictor` | TensorFlow LSTM (CPU) serving `/predict` | No (it has no login) |
| `db` | PostgreSQL 16; data in the `pgdata` Docker volume | No |
| `backup` | Daily `pg_dump` into `./backups`, keeps 14 days | No |
| `retrain` | Monthly model retrain, run on a schedule (not always on) | No |

Networks: **`external`** connects `web` and `backend`; **`internal`** connects `backend`,
`predictor`, `db`, `backup` and `retrain`. The backend is the only container on both, so
`web` (the public-facing one) cannot reach the database or the predictor.

Files: `docker-compose.yml`, `.env.example`, `deploy/Caddyfile`, `deploy/backup.sh`,
`backend/Dockerfile`, `ML_Model/api/Dockerfile` (+ `requirements.txt`), `frontend/Dockerfile`.

---

## 1. Get a server and a domain

- **Server:** Ubuntu 24.04 LTS, **2 vCPU / 4 GB RAM** recommended (TensorFlow alone uses ~1 GB; 2 GB is the bare minimum), 25 GB disk.
- **Region: outside the US** (e.g. Singapore or Mumbai). Binance blocks US addresses; the app would get no market data.
- **Firewall:** allow only **22** (SSH), **80** and **443**. Never open 5432, 8000 or 8001.
  Set this in the **cloud provider's firewall** (security group). On Linux, ports published by
  Docker bypass `ufw`, so `ufw` rules alone do not block them; that is why `docker-compose.yml`
  publishes only 80/443.
- **Domain:** create a DNS **A record** (e.g. `ssneural.yourdomain.com`) pointing to the server's public IP. Caddy needs this to get the HTTPS certificate.

## 2. Install Docker on the server

```bash
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker $USER      # then log out and back in
docker compose version             # check it works
```

## 3. Get the code and configure

```bash
git clone https://github.com/<you>/<repo>.git
cd <repo>/AI_Trading_Bot
cp .env.example .env
nano .env
```

Fill in `.env`:

- `DOMAIN` = your domain from step 1.
- `POSTGRES_PASSWORD` = `python3 -c "import secrets; print(secrets.token_hex(24))"` (letters and digits only).
- `JWT_SECRET` = `python3 -c "import secrets; print(secrets.token_urlsafe(48))"`.
- `SIGNUP_CODE` = leave **empty** (only the accounts you create can sign in).
- `HOST_UID` / `HOST_GID` = output of `id -u` and `id -g` (only if not 1000).

`.env` is gitignored. Never commit it, never reuse your local test passwords.

## 4. Start everything

```bash
docker compose up -d --build       # first build takes ~5-15 minutes (TensorFlow is large)
docker compose ps                  # wait until backend/predictor/db show "healthy"
docker compose logs -f web         # watch Caddy get the certificate, Ctrl+C to stop
```

## 5. Create your accounts

```bash
docker compose exec backend python scripts/manage_users.py add you@example.com "Your Name"
docker compose exec backend python scripts/manage_users.py list
```

The password is typed in (hidden). Repeat for each of your 2–3 people. Then open
`https://<your domain>` and sign in. Each person can change their password later
on the Settings page.

Check **Settings → Paper bot**: it should say "Running · last market check …s ago".

## 6. Schedule the monthly model retrain

```bash
crontab -e
```

Add (adjust the path):

```cron
0 3 1 * * cd /home/<user>/<repo>/AI_Trading_Bot && docker compose run --rm retrain && docker compose restart predictor >> retrain-cron.log 2>&1
```

It retrains on the latest data at 03:00 UTC on the 1st of each month. The new model is only
used if it validates at least as well as the current one (see `src/14_rolling_retrain.py`).

## 7. Backups

- The `backup` container writes `./backups/ssneural_<date>.sql.gz` every 24 h and keeps 14 days.
- **Copy them off the server** too (a server failure would take the local copies with it), e.g. from your laptop:
  `scp <user>@<server>:<repo>/AI_Trading_Bot/backups/*.sql.gz ./ssneural-backups/`
- **Restore** a backup (replaces the current data):
  ```bash
  docker compose stop backend
  gunzip -c backups/ssneural_<date>.sql.gz | docker compose exec -T db psql -U ssneural -d ssneural
  docker compose start backend
  ```

## 8. Everyday operations

| Task | Command |
|---|---|
| Status / health | `docker compose ps` |
| Logs of one service | `docker compose logs -f backend` (or `web`, `predictor`, `db`, `backup`) |
| Restart one service | `docker compose restart backend` |
| Stop everything | `docker compose down` (data is kept in volumes) |
| Update to new code | `git pull --autostash` then `docker compose up -d --build` |
| Disable an account | `docker compose exec backend python scripts/manage_users.py disable <email>` |

Notes:
- Containers restart automatically after a crash or a server reboot (`restart: unless-stopped`).
- Logs are rotated automatically (5 × 10 MB per service).
- The retrain updates files under `ML_Model/api/models` and `ML_Model/api/data/live` on the server.
  That is expected; `git pull --autostash` keeps them.
- **Never** run `docker compose down -v`: `-v` deletes the database volume.

## 9. Monitoring

- **Settings → Paper bot** shows when the bot last checked the market and its last error.
- Add a free external uptime check (e.g. UptimeRobot) on `https://<your domain>/` to get an email if the site goes down.

## 10. Optional: try it locally first

With Docker Desktop on your computer, set `DOMAIN=localhost` in `.env` and run
`docker compose up -d --build`, then open `https://localhost` (accept the browser's
certificate warning: Caddy uses a local certificate for `localhost`).

## Starting fresh vs moving your local data

The recommended start is a **fresh database**, so the Portfolio page shows only the
hosted bot's trades. To bring your local data anyway: on your computer
`pg_dump -U <user> -d <db> --no-owner | gzip > local.sql.gz`, copy it to the server
and restore it as in step 7 **before** the bot has made any trades.

## Production settings (already applied by docker-compose.yml)

- `APP_ENV=production`: API documentation pages (`/docs`, `/redoc`, `/openapi.json`) are off,
  login cookies are `Secure` (HTTPS only), `HttpOnly`, `SameSite=Strict`.
- One backend process (the paper bot, login lockout and caches live in it).
- Database, backend and predictor are only reachable inside Docker's network.
