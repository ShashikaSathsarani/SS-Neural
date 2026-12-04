# Deploying SS Neural on AWS (Lightsail) — step by step

This guide puts the Docker stack from `DEPLOY.md` on one **Amazon Lightsail** server.
You do every step yourself; nothing here was created for you.

**Choices made in this guide** (change them if you prefer):

| Item | Choice | Why |
|---|---|---|
| Service | **Lightsail**, Linux, **4 GB RAM / 2 vCPU / 80 GB** plan (≈ $24/month in most regions) | Fixed monthly price incl. a static IP; simpler than EC2. TensorFlow needs ~1 GB. |
| Region | **Mumbai (ap-south-1)**, fallback **Tokyo (ap-northeast-1)** | Close to Sri Lanka; Binance refuses US servers. Step 5 tests Binance before you install anything. |
| OS | Ubuntu 24.04 LTS | What `DEPLOY.md` was written and tested for. |
| Domain | Your own domain, **or** a free `*.duckdns.org` name | Caddy needs a real name to get the HTTPS certificate. |

Time needed: about 1 hour (the first Docker build alone takes 5–15 min).

---

## 0. Push the code to GitHub first (on your laptop)

The server gets the code with `git clone`, so everything must be on GitHub. Right now the
whole Docker setup (`docker-compose.yml`, the Dockerfiles, `deploy/`, `DEPLOY.md`, login,
PostgreSQL code) is **not committed**.

Your repository is **public**, so first check nothing secret gets in. In a terminal in
`SS Neurel\AI_Trading_Bot`:

```bash
git status                     # .env and backups/ must NOT appear (they are gitignored)
git add -A
git status                     # check the list once more: no .env, no passwords, no *.pem
git commit -m "Docker deployment stack"
git push origin main
```

Note: the repository root **is** the `AI_Trading_Bot` folder, so on the server the code is in
`~/SS-Neural` directly (where `DEPLOY.md` says `<repo>/AI_Trading_Bot`, use `~/SS-Neural`).

## 1. AWS account and a spending alarm

1. Sign in at <https://console.aws.amazon.com> (or create an account; it needs a card).
2. Turn on **MFA** for the root user: top-right account name → *Security credentials* → *Assign MFA device*.
3. Set a budget so a mistake can't surprise you: search **Billing and Cost Management** →
   *Budgets* → *Create budget* → *Use a template* → **Monthly cost budget**, amount **$35**, your email.

## 2. Create the server

1. Open <https://lightsail.aws.amazon.com> → **Create instance**.
2. **Instance location:** *Change AWS Region and Availability Zone* → **Mumbai (ap-south-1)**.
3. **Platform:** Linux/Unix. **Blueprint:** *Operating System (OS) only* → **Ubuntu 24.04 LTS**.
4. **SSH key pair:** keep the default key, and click **Download** to save it
   (`LightsailDefaultKey-ap-south-1.pem`). Keep this file private; you need it for `scp` later.
5. **Network type:** Dual-stack (IPv4 + IPv6).
6. **Plan:** the **4 GB RAM, 2 vCPUs, 80 GB SSD** plan. Check the price shown on the page.
7. **Name:** `ssneural` → **Create instance**. Wait until it shows *Running* (~1 min).

## 3. Give it a fixed IP address

The default public IP changes if the server is stopped. Caddy and your DNS need a fixed one.

1. Lightsail home → **Networking** tab → **Create static IP**.
2. Region Mumbai, attach to `ssneural`, name `ssneural-ip` → **Create**.
3. Write down the IP (e.g. `13.233.x.x`).

A static IP is free while attached to a running instance. If you ever delete the server,
**delete the static IP too**, or it is charged.

## 4. Firewall: open only 22, 80, 443

Instance `ssneural` → **Networking** tab → **IPv4 Firewall**:

| Application | Protocol | Port | Action |
|---|---|---|---|
| SSH | TCP | 22 | keep (optional: *Restrict to IP address* → your home IP + *Allow Lightsail browser SSH*) |
| HTTP | TCP | 80 | keep (Caddy needs it for the certificate and the HTTP→HTTPS redirect) |
| **HTTPS** | TCP | 443 | **+ Add rule** |
| Custom | UDP | 443 | **+ Add rule** (optional: HTTP/3, faster on mobile) |

Do the same under **IPv6 Firewall**. **Never** add 5432, 8000 or 8001.

## 5. Connect and test Binance (before installing anything)

Instance page → **Connect using SSH** (opens a terminal in your browser; you are user `ubuntu`).

```bash
curl -s https://api.binance.com/api/v3/ping; echo
curl -s "https://api.binance.com/api/v3/klines?symbol=BTCUSDT&interval=1h&limit=1"; echo
```

- `{}` and a line of numbers → good, continue.
- `Service unavailable from a restricted location` or a timeout → Binance blocks this region.
  Delete the instance **and** the static IP, and redo steps 2–5 in **Tokyo (ap-northeast-1)**.

## 6. Point a domain at the server

**Option A: your own domain.** At your DNS provider add an **A record**:
`ssneural` → the static IP (TTL 300). Your site will be `ssneural.yourdomain.com`.

**Option B: free DuckDNS name.** Sign in at <https://www.duckdns.org>, add a subdomain
(e.g. `ssneural-shashika`), paste the static IP into *current ip* → *update ip*.
Your site will be `ssneural-shashika.duckdns.org`.

Check it from the server (it must print your static IP; can take a few minutes):

```bash
getent hosts YOUR.DOMAIN.HERE
```

## 7. Prepare the server

Still in the SSH window:

```bash
# updates
sudo apt update && sudo apt -y upgrade

# 2 GB swap: protects the first TensorFlow build and the monthly retrain from running out of memory
sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile
sudo mkswap /swapfile && sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab

# Docker
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker ubuntu
exit
```

Click **Connect using SSH** again (so the `docker` group applies), then:

```bash
docker compose version          # prints a version = OK
free -h                         # shows ~3.8G Mem and 2.0G Swap
```

If `sudo apt upgrade` said a restart is needed: instance page → **Reboot**, then reconnect.

## 8. Get the code and fill in `.env`

```bash
cd ~
git clone https://github.com/ShashikaSathsarani/SS-Neural.git
cd SS-Neural
cp .env.example .env

# generate the two secrets; copy each output
python3 -c "import secrets; print(secrets.token_hex(24))"      # -> POSTGRES_PASSWORD
python3 -c "import secrets; print(secrets.token_urlsafe(48))"  # -> JWT_SECRET

nano .env
```

In `nano` set:

- `DOMAIN=` your domain from step 6 (no `https://`)
- `POSTGRES_PASSWORD=` first output
- `JWT_SECRET=` second output
- `SIGNUP_CODE=` leave empty
- `HOST_UID` / `HOST_GID`: leave commented (user `ubuntu` is already 1000/1000; check with `id`)

Save: `Ctrl+O`, `Enter`, `Ctrl+X`. Then: `chmod 600 .env`.

## 9. Start the app

```bash
docker compose up -d --build     # first time: 5-15 minutes
docker compose ps                # repeat until backend, predictor, db show "healthy"
docker compose logs web | grep -i -E "certificate obtained|error"
```

You want to see **certificate obtained successfully**. Then open `https://YOUR.DOMAIN` in your
browser: the login page should load with a padlock.

## 10. Create the accounts

```bash
docker compose exec backend python scripts/manage_users.py add you@example.com "Your Name"
docker compose exec backend python scripts/manage_users.py list
```

Repeat `add` for each person. Sign in, then check **Settings → Paper bot**: it should say
*Running · last market check …s ago*, and the ML Insights page should show a prediction.

## 11. Monthly model retrain (cron)

```bash
crontab -e        # choose nano (1) if asked
```

Add this one line at the bottom:

```cron
0 3 1 * * cd /home/ubuntu/SS-Neural && { docker compose run --rm retrain && docker compose restart predictor; } >> retrain-cron.log 2>&1
```

(03:00 UTC on the 1st of each month. The braces send the output of *both* commands to the log.)

## 12. Backups

The `backup` container already writes a daily dump to `~/SS-Neural/backups` (14 days kept).
Those copies live on the same disk, so add at least one of:

- **Lightsail automatic snapshots** (whole-server copy, small extra charge per GB):
  instance → **Snapshots** tab → **Automatic snapshots: On**.
- **Copy the dumps to your laptop** (Windows PowerShell, in the folder with the `.pem` key):

  ```powershell
  # once: make the key private, or ssh refuses it
  icacls .\LightsailDefaultKey-ap-south-1.pem /inheritance:r /grant:r "$($env:USERNAME):(R)"
  scp -i .\LightsailDefaultKey-ap-south-1.pem "ubuntu@STATIC_IP:SS-Neural/backups/*.sql.gz" .\ssneural-backups\
  ```

Restore steps: `DEPLOY.md` section 7.

## 13. Updating the app later

On your laptop: commit and `git push`. On the server:

```bash
cd ~/SS-Neural
git pull --autostash
docker compose up -d --build
```

Never run `docker compose down -v` (it deletes the database).

## 14. Monitoring and costs

- Free uptime check: <https://uptimerobot.com> → HTTP(s) monitor on `https://YOUR.DOMAIN/`.
- Lightsail instance → **Metrics** tab: CPU and network; you can add an alarm there.
- A **stopped** Lightsail instance is still billed. To stop paying, take a snapshot if wanted,
  then **delete** the instance and release the static IP.

## Troubleshooting

| Symptom | Likely cause / fix |
|---|---|
| No certificate, browser says "not secure" or can't connect | DNS not pointing at the static IP yet (`getent hosts YOUR.DOMAIN`), or port 443 not open in step 4. Fix, then `docker compose restart web`. |
| `docker compose up --build` stops with "Killed" | Out of memory: check swap from step 7 (`free -h`). |
| ML card says predictor offline | It needs ~1 min to load TensorFlow after start; then `docker compose logs predictor`. |
| Bot shows Binance errors | Re-run the step 5 test; if restricted, move to Tokyo (restore a backup there). |
| `permission denied ... docker.sock` | You didn't reconnect after `usermod` in step 7. |
