# StrikeDesk (Breeze NFO Options Terminal — Python backend + static frontend)

Options trading UI + API proxy for **ICICIdirect Breeze** (NSE FNO equity options).
Backend keeps `secret_key` server-side and signs every Breeze request. Frontend never touches Breeze directly.

**Stack:** Python FastAPI (`backend/`) + static HTML/JS (`frontend/`). Deploy: backend on **DigitalOcean Droplet**, frontend on **Cloudflare Pages**, source in **git/GitHub**.

## 1. Repo layout

```
backend/
  main.py            # FastAPI app (import from breeze_client)
  breeze_client.py   # checksum auth + all Breeze REST calls
  requirements.txt
  Dockerfile
  env.example        # RENAME to .env on server (see below; dotfiles stripped here)
frontend/
  index.html
  app.js
  styles.css
docker-compose.yml
```

> This zip is git-ready as-is: `.gitignore` and `backend/.env.example` already have their final names - no renaming needed.

## 2. Breeze setup (ICICI)

1. Register app at Breeze portal: App Name + Redirect URL (use `https://127.0.0.1` for local, your Cloudflare URL for prod).
2. Get **AppKey** + **secret_key**.
3. **Reserve a static IP first.** Orders are accepted ONLY from the IP registered with ICICI. On DigitalOcean: create a **Reserved IP** and attach to your Droplet, then register that IP with ICICI. Changing IP later is allowed only once/week.
4. Note Breeze limits: 100 calls/min, 5000/day, max 10 order ops/sec. **Limit/stoploss only — market orders rejected.** Margin/Plus orders blocked via API.

Daily login flow (session expires daily):
- Open `https://api.icicidirect.com/apiuser/login?api_key=YOUR_APPKEY` in browser, login.
- Copy `API_Session` from redirect URL.
- `POST backend/api/session/exchange {"api_session":"..."}` returns `session_token`. Save as `BREEZE_SESSION_TOKEN` in backend `.env` (and restart).

## 3. Run locally

```bash
cd backend
cp env.example .env   # fill BREEZE_APP_KEY, BREEZE_SECRET_KEY
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
# frontend: open frontend/index.html, or serve: npx serve frontend
# In UI set backend URL to http://localhost:8000, uncheck mock for live.
```

Mock mode (`?mock=1`) shows a fake NIFTY chain with no keys.

## 4. Git + GitHub

```bash
cd strike-desk   # the folder you get after unzipping
cp backend/.env.example backend/.env  # fill keys locally, never commit .env
git init -b main
git add .
git commit -m "Breeze options app"
gh repo create strike-desk --private --source=. --push
# or: git remote add origin git@github.com:YOU/strike-desk.git && git push -u origin main
```

## 5. DigitalOcean backend (Droplet + Reserved IP + Docker)

Why Droplet (not App Platform): App Platform outbound IPs are dynamic. Breeze needs a **fixed registered IP**, so use a **Droplet + Reserved IP**.

```bash
# 1. Create Droplet (Ubuntu 24.04, 2GB+), then Reserved IP -> assign to Droplet. Note the IP, register with ICICI.
# 2. SSH in:
apt update && apt install -y docker.io docker-compose-plugin ufw
ufw allow OpenSSH && ufw allow 8000/tcp && ufw enable
git clone https://github.com/YOU/strike-desk.git && cd strike-desk
cp backend/.env.example backend/.env && nano backend/.env  # fill keys + FRONTEND_ORIGIN=https://options.example.com
docker compose up -d --build
curl http://localhost:8000/health
```

TLS: easiest is Cloudflare in front (below) with Full/Strict + Origin cert on Droplet, or Caddy. Minimal: run Caddy on Droplet proxying api.yourdomain.com to localhost:8000 with auto-HTTPS.

Daily session refresh: `curl -X POST https://api.yourdomain.com/api/session/exchange -H 'Content-Type: application/json' -d '{"api_session":"..."}'`, then update `backend/.env` `BREEZE_SESSION_TOKEN` and `docker compose restart api`.

## 6. Cloudflare (frontend + DNS + TLS)

- **Pages:** Cloudflare Dashboard -> Pages -> Upload `frontend/` folder (or connect GitHub repo, root `frontend/`). Custom domain `options.example.com`.
- **DNS:** `api.example.com` A-record -> Droplet Reserved IP (use **DNS-only / grey cloud** if you want Breeze to see a clean direct path; proxied orange-cloud also works for inbound but keep outbound direct from Droplet).
- **In Pages env / app.js:** backend URL `https://api.example.com` (or `?api=` param).
- Cloudflare caching: static frontend caches well; backend `/api/*` set Cache-Control no-store (already dynamic). Rate-limit `/api/orders` in Cloudflare WAF if exposed.

## 7. Security checklist

- `.env` never committed; `secret_key` only on Droplet.
- CORS `FRONTEND_ORIGIN` set to your Pages domain (not `*`) in prod.
- Backend validates limit-only, quantity/price present.
- Chain cached 20s to stay under 100/min.
- UFW only 22 + 443/8000; prefer Cloudflare Tunnel or allowlist if single-user.

## 8. API map (backend -> Breeze)

`GET /health`, `GET /api/login-url`, `POST /api/session/exchange`, `GET /api/funds`, `GET /api/positions`, `GET /api/holdings`, `POST /api/option-chain`, `POST /api/quotes`, `POST /api/orders`, `GET /api/orders?exchange_code&from_date&to_date`, `DELETE /api/orders?exchange_code&order_id`, `POST /api/squareoff`, `GET /api/trades?from_date&to_date`.

Breeze docs: https://api.icicidirect.com/breezeapi/documents/index.html
