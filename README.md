# Bulk Image Downloader

[বাংলা](README.bn.md)

Enter a website URL. The app visits its pages, finds every public image, shows them in a gallery, and gives you the ones you choose in a single ZIP. It runs entirely on your own device, including **an Android phone with Termux**.

<img src="docs/phone.png" alt="Dashboard, gallery and downloads on a phone" width="720">

> Only scan websites you own or have permission to use. The app always follows `robots.txt` and never tries to get past logins, CAPTCHAs or paywalls.

## Install on Android (Termux)

No computer, Docker or root needed. You need Android 7 or later, about 1 GB of free space, and Termux from [F-Droid](https://f-droid.org/packages/com.termux/) or [GitHub](https://github.com/termux/termux-app/releases).

Paste this into Termux and wait until it says "Installed!":

```
curl -fsSL https://raw.githubusercontent.com/spasxz/bulk-image-downloader/main/get.sh | bash
```

| Command | What it does |
|---|---|
| `imgdl` | Starts the app and opens `http://localhost:8080` |
| `imgdl js` | Adds Chromium for websites built with JavaScript (optional, about 350 MB to download, 1.5 GB on disk) |
| `imgdl update` | Installs the latest version and keeps your scans |

Press `CTRL` + `C` in Termux to stop. If Android closes the app during a scan, set Termux to **Unrestricted** under Settings → Apps → Termux → Battery.

The ready-made package is for 64-bit ARM phones, which is nearly all recent ones. Other phones compile one library during the install, which takes longer.

## Run on a computer (Docker)

```bash
git clone https://github.com/spasxz/bulk-image-downloader.git
cd bulk-image-downloader
docker compose up -d --build
```

Open http://localhost:8080.

There are no user accounts. The app is reachable only from your own computer until you change that. Before putting it on a public server, set `AUTH_MODE=on` and a password in `.env`; `.env.example` explains each value.

## Features

- Finds images in `img`, `srcset`, `picture`, lazy-loading attributes, CSS backgrounds, Open Graph, JSON-LD, sitemaps, and pages built with JavaScript
- JPG, PNG, WEBP, GIF, SVG and AVIF
- Live progress, and a safe stop that keeps what was found
- Duplicate detection by URL and content, with optional detection of resized copies
- Automatic categories that you can change
- ZIP by selection, category or format, with a `manifest.csv` of sources and details
- Retry for failed images, scan history, dark and light themes

Not collected: inline `<svg>` and `data:` images, which have no URL of their own.

## Development

Python 3.12+ and Node.js 22+.

```bash
# backend
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
playwright install --with-deps chromium
uvicorn app.main:app --port 8000
pytest -n 4                    # scans a local test website, no internet needed

# frontend, in a second terminal
cd frontend
npm ci
npm run dev                    # http://localhost:3000
```

Phones install straight from the `main` branch and use the ready-made interface in `termux/web`. After changing `frontend/`, run `bash termux/build-web.sh` and commit the result.

**How it is built:** FastAPI, SQLAlchemy and SQLite; Next.js and Tailwind CSS; Playwright for JavaScript pages. Every connection, including those made by Chromium, goes through one HTTP client that checks the resolved IP address, so scans cannot reach private networks.

Bug reports and pull requests are welcome.

## License

[MIT](LICENSE). See [THIRD_PARTY.md](THIRD_PARTY.md) for bundled files.
