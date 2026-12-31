# Bulk Image Downloader

[English](README.md)

একটি website-এর URL দিলে এই app ভেতরের page-গুলো ঘুরে সব public image খুঁজে বের করে, gallery-তে দেখায় এবং একটি ZIP ফাইলে download করতে দেয়।

> শুধু নিজের website বা যেটি ব্যবহারের অনুমতি আছে সেটিই scan করুন। App সবসময় `robots.txt` মানে এবং login, CAPTCHA বা paywall এড়ানোর চেষ্টা করে না।

## Android ফোনে (PC ছাড়া)

[Termux](https://f-droid.org/packages/com.termux/) install করে এই লাইনটি দিন:

```
curl -fsSL https://raw.githubusercontent.com/spasxz/bulk-image-downloader/main/get.sh | bash
```

তারপর app চালাতে লিখুন `imgdl`। বিস্তারিত: [termux/README.md](termux/README.md)

## ১. Computer-এ সবচেয়ে সহজ উপায়: Docker

Docker Desktop (Windows/macOS) বা Docker Engine (Linux) লাগবে।

```bash
git clone https://github.com/spasxz/bulk-image-downloader.git
cd bulk-image-downloader
docker compose up -d --build
```

Browser-এ খুলুন: **http://localhost:8080**

প্রথম build-এ Chromium-সহ image নামে (disk-এ প্রায় ৪ GB), তাই একটু সময় লাগবে।

| কাজ | Command |
|---|---|
| বন্ধ করা | `docker compose down` |
| Log দেখা | `docker compose logs -f backend` |
| নতুন code দিয়ে আবার চালানো | `docker compose up -d --build` |
| সব data-সহ মুছে ফেলা | `docker compose down -v` |

## ২. Docker ছাড়া চালানো

লাগবে Python 3.12+ এবং Node.js 22+। দুটি আলাদা terminal ব্যবহার করুন।

**Backend**

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
playwright install --with-deps chromium
uvicorn app.main:app --port 8000
```

**Frontend**

```bash
cd frontend
npm ci
npm run build
npm start                          # development-এর জন্য: npm run dev
```

খুলুন: **http://localhost:3000** (API docs: http://localhost:8000/api/docs)

Backend অন্য ঠিকানায় চললে build-এর সময় `BACKEND_URL=http://host:port npm run build` দিন।

## ৩. Linux VPS-এ deploy

Ubuntu/Debian, কমপক্ষে 2 GB RAM ও 15 GB disk ধরে নিন (আনুমানিক)।

1. Docker install করুন: `curl -fsSL https://get.docker.com | sh`
2. Server-এ code আনুন: `git clone https://github.com/spasxz/bulk-image-downloader.git && cd bulk-image-downloader`
3. Domain-এর DNS-এ server-এর IP দিয়ে একটি `A` record দিন।
4. Password-এর hash তৈরি করুন:
   ```bash
   docker run --rm caddy:2-alpine caddy hash-password --plaintext 'আপনার password'
   ```
5. `cp .env.example .env` করে এই মানগুলো বসান:
   ```ini
   BIND_ADDRESS=0.0.0.0
   HTTP_PORT=80
   HTTPS_PORT=443
   SITE_ADDRESS=images.example.com
   AUTH_MODE=on
   AUTH_USER=admin
   AUTH_HASH='$2a$14$...'
   ```
   Hash-এর চারপাশের single quote রাখতেই হবে।
6. Firewall ও start:
   ```bash
   sudo ufw allow OpenSSH && sudo ufw allow 80,443/tcp && sudo ufw enable
   docker compose up -d --build
   ```

Caddy নিজে থেকেই HTTPS certificate নেয় ও নবায়ন করে।

**App-এ আলাদা user account নেই।** যে ঢুকতে পারে সে সব scan ও ZIP দেখতে পারে। তাই internet-এ খোলার আগে `AUTH_MODE=on` করা জরুরি। Default-এ app শুধু নিজের computer থেকে খোলে।

Backup: `docker compose cp backend:/data ./backup`

## ৪. কীভাবে কাজ করে

```
URL → robots.txt + sitemap → page crawl → image URL বের করা → image নামানো
    → SHA-256, dimensions, category → gallery → ZIP
```

- **কোথায় image খোঁজে:** `img`, `srcset`, `picture`, lazy-load attribute, inline ও external CSS background, Open Graph, JSON-LD, script-এর ভেতরের URL, image sitemap এবং সরাসরি image link।
- **JavaScript page:** "Only when a page needs it" mode-এ static HTML-এ image না পেলে Chromium দিয়ে page খোলে। কোনো site-এ image কম পেলে Scan options থেকে "Every page" দিন।
- **Responsive image:** এক ছবির অনেক size থাকলে default-এ শুধু সবচেয়ে বড়টি নেয়।
- **Duplicate:** একই URL একবারই ধরা হয়; একই file SHA-256 দিয়ে ধরা পড়ে; "Find similar images" চালু করলে ছোট-বড় করা copy-ও ধরা পড়ে।
- **Category:** file name, CSS class, page URL ও মাপ দেখে অনুমান করা হয়। ভুল হলে gallery থেকে বদলানো যায়।
- **Cache:** scan-এর সময় নামানো original রাখা হয়, তাই ZIP দ্রুত হয়। Cache মুছে গেলে ZIP বানানোর সময় আবার নামানো হয়।

### Security

- প্রতিটি connection ও redirect-এ DNS resolve করে IP যাচাই হয় এবং ঠিক সেই IP-তেই connect করা হয়, ফলে DNS rebinding দিয়ে private network-এ ঢোকা যায় না।
- Chromium নিজে network-এ যায় না; তার প্রতিটি request একই যাচাইয়ের মধ্য দিয়ে যায়।
- File size, redirect, port ও API rate limit আছে। Filename sanitize হয়, CSV formula neutralize হয়।

### সীমাবদ্ধতা

- Inline `<svg>` ও `data:` image (যেগুলোর আলাদা URL নেই) নেওয়া হয় না।
- JavaScript render-এর সময় শুধু GET request চলে। যে site `POST` দিয়ে image list আনে, সেখানে কিছু image বাদ পড়তে পারে।
- কোনো website bot আটকালে app তা এড়ানোর চেষ্টা করে না, শুধু error দেখায়।
- Backend একটি process-এ চলে; `--workers` বাড়াবেন না।

## ৫. Configuration

Scan, download, storage ও theme-এর setting app-এর Settings page থেকে বদলান; এগুলো database-এ থাকে। Server-level মান `.env`-এ থাকে, তালিকা `.env.example`-এ।

Local development server scan করতে চাইলে: `SSRF_ALLOWLIST=127.0.0.1:3001`

## ৬. Database

SQLite, file: `DATA_DIR/app.db`। Backend চালু হলেই Alembic migration নিজে চলে, আলাদা কিছু করতে হয় না। Model বদলালে:

```bash
cd backend && alembic revision --autogenerate -m "কী বদলালেন"
```

## ৭. Test

```bash
cd backend
pip install -r requirements-dev.txt
pytest -n 4
ruff check .
cd ../frontend && npm run typecheck
```

Test-গুলো `backend/tests/site.py`-এর local website scan করে, internet লাগে না। হাতে চালিয়ে দেখতে:

```bash
python -m tests.site 8099
SSRF_ALLOWLIST=127.0.0.1:8099 uvicorn app.main:app --port 8000
# তারপর app-এ http://127.0.0.1:8099 scan করুন
```

## ৮. সমস্যা হলে

| সমস্যা | সমাধান |
|---|---|
| "Can't reach the server" | Backend চলছে কি না দেখুন: `docker compose ps`, `docker compose logs backend` |
| JavaScript rendering "Unavailable" | Docker ছাড়া চালালে `playwright install --with-deps chromium` দিন, তারপর backend restart |
| "robots.txt does not allow" | Website-টি scan নিষেধ করেছে। নিজের site হলে সেটির `robots.txt` বদলান |
| "Access denied (HTTP 403)" | Website bot আটকাচ্ছে। Concurrent requests কমান, Crawl delay বাড়ান; তবু না হলে site-এর মালিকের অনুমতি লাগবে |
| Image কম পাওয়া যাচ্ছে | JavaScript rendering "Every page" করুন, Maximum pages ও depth বাড়ান |
| "Private and local network addresses are blocked" | ইচ্ছাকৃত security। নিজের local site হলে `SSRF_ALLOWLIST` ব্যবহার করুন |
| "Port ... is not allowed" | `ALLOWED_PORTS=80,443,8080,8443,PORT` environment variable দিন |
| Port 8080 ব্যস্ত | `.env`-এ `HTTP_PORT=8090` দিন |
| ZIP-এ কিছু image failed | Downloads page-এ "Retry failed" চাপুন; কারণ `manifest.csv`-এও থাকে |
| Disk ভরে গেছে | Settings → "Clean up now", অথবা Image cache limit কমান |

## ৯. Project structure

```
backend/app/
  api/         endpoint
  crawler/     engine, extractor, renderer, robots, sitemap, media, categorize
  workers/     scan, download ও cleanup background job
  services/    storage, ZIP
  security/    URL/IP যাচাই, HTTP client, rate limit
  models/ schemas/ database/ utils/
backend/migrations/   database migration
backend/tests/        test ও local test website
frontend/src/         app (page), components, hooks, services, types, lib, styles
termux/               Android ফোনে install ও চালানোর script
deploy/               Caddyfile, Chromium seccomp profile
```
