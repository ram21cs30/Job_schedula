# Job LinkedIn Automation

A personal tool that finds job openings, writes recruitment posts with a local AI model, and
publishes them to your LinkedIn Company Page after you approve them. Free and open-source tools only.

## What it does

| Area | Features |
|---|---|
| Jobs | Manual form and CSV import. Automatic discovery from Greenhouse and Lever career boards and RSS feeds you choose. Duplicate detection, link checks, expiry. |
| Posts | Local AI (Ollama) writes posts in 7 styles plus roundups. A fact check flags anything not in the job data. Image cards for each post. |
| Control | You review, edit, approve or reject every post. Nothing goes out without approval unless you switch that on yourself. |
| Schedule | Posting times, days, daily limit, minimum gap and timezone are all settings. Duplicate publishing is blocked. |
| Publish | **Instagram** and **Facebook Page** through Meta's official Graph API. LinkedIn Page through its official API (needs LinkedIn approval). Telegram channel. Copy boxes for WhatsApp. |
| Learn | Real LinkedIn numbers where the API allows, weekly report, no invented data. |

## The screens (React)

Open **http://127.0.0.1:8000** after `python run.py all`.

| Page | What you do there |
|---|---|
| Overview | Counts, warnings (worker off, AI off, LinkedIn expiring), upcoming posts, system status |
| Job Finder | Filter jobs, open one to edit or delete it, review possible duplicates, run discovery |
| Add Job | One job by form, or many from a CSV file |
| AI Content | Write a post (7 styles), or a roundup of several jobs. Edit, fact-check, approve, reject, rewrite, image card, copy |
| Post Queue | Needs approval, ready to schedule (next free slot or your own time), scheduled, needs attention |
| Published | What went out, how, and numbers you typed in |
| Analytics | Real numbers, bar chart, weekly reports |
| Settings | Job discovery, schedule, automation switches, AI model, LinkedIn, **Instagram and Facebook**, maintenance |

Built with React 19, TypeScript, Vite, **React Query** (server data), **Redux Toolkit** (screen state: filters,
open job, unsaved post edits, messages), **Context API** (theme, login, timezone) and Framer Motion.
Light and dark theme, keyboard friendly, works on a phone.

## Requirements

Windows 11, Python 3.12, Node.js 20+, Git, [Ollama](https://ollama.com) with a model (`ollama pull qwen2.5:3b`).

## Setup

```powershell
py -3.12 -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m playwright install chromium     # for image cards
copy .env.example .env                    # then edit .env
python scripts/generate_key.py            # paste the line into .env
python scripts/init_db.py                 # creates data/app.db (safe to repeat)
python run.py build                       # builds the React screens (first time about a minute)
python run.py check                       # health summary
```

## Run

```powershell
python run.py all          # API + React screens (8000) and the worker
```

Then open http://127.0.0.1:8000. Without the worker, nothing is discovered or published on time
(the Overview page warns you). Other commands: `python run.py api`, `worker`, `build`, `dev`, `backup`, `check`.

To start automatically when you log in to Windows: `scripts\install_startup_task.ps1` (see `docs/RUNBOOK.md`).

Working on the screens? `python run.py dev` starts the API and the Vite dev server with live reload on http://localhost:5173.
The older Streamlit dashboard still exists (`python run.py dashboard`, port 8501) and uses the same database.

## Instagram and Facebook

1. In Business Settings, make a **system user** token with these permissions: `instagram_basic`, `instagram_content_publish`,
   `pages_show_list`, `pages_read_engagement`, `pages_manage_posts`. Assign your Page and Instagram account to that system user.
2. Put the token in `.env` as `META_ACCESS_TOKEN=...` and restart `python run.py all`. Never paste it into a chat or screenshot.
3. Open **Settings > Instagram and Facebook > Find my accounts**. It shows the Pages, Instagram accounts and which permissions the token
   has, then you pick one and save. You do not need to look up any ids.
4. Write a post, press **Copy this post to another platform** (Instagram or Facebook) in the post editor, approve, schedule.

Instagram needs an image (the image card), has no clickable links in captions, and allows 2200 characters and 30 hashtags.
Instagram downloads its image from a public address, so the card is uploaded to your Page as a hidden helper photo, used,
and deleted again. No tunnel or hosting is needed.

## First steps

1. **Settings > Job discovery**: add Greenhouse or Lever board names of companies hiring in India.
2. **Settings > AI model**: pick the model and press "Test the model".
3. **Add Job**, or **Job Finder > Find new jobs**, then **AI Content > Generate post**.
4. Review, approve, then schedule on **Post Queue**.
5. Connect LinkedIn in **Settings > LinkedIn** when your API access is approved. Until then, copy approved posts by hand
   (Post Queue > Needs attention shows posts that are due).

## Test

```powershell
python -m pytest -q                      # Python: unit tests, API tests, and real-browser tests (about 10 minutes)
python -m pytest -q --ignore=tests/e2e   # Python without the browser tests (about 40 seconds)
cd frontend; npm test                    # React: 88 tests
cd frontend; npm run typecheck           # TypeScript
```

Tests use temporary databases and fake HTTP. The browser tests start their own server in a temporary folder with a
fake Ollama. They never touch `data/app.db`, your `.env` or the internet.

## Layout

| Path | Purpose |
|---|---|
| `app/main.py` | API, LinkedIn login pages, serves the built React app |
| `app/api/` | JSON endpoints (`/api/...`) |
| `app/worker.py` | Background scheduler (APScheduler) |
| `app/services/` | Discovery, processing, AI content, media, scheduling, LinkedIn, publishers, analytics |
| `frontend/src/` | React app: `api/` (React Query), `store/` (Redux Toolkit), `context/`, `pages/`, `features/`, `components/` |
| `app/dashboard/` | Older Streamlit dashboard (optional) |
| `tests/`, `tests/e2e/` | Python tests, real-browser tests |
| `docs/` | `PROGRESS.md`, `RUNBOOK.md` |

## Safety defaults

- `AUTO_PUBLISH_ENABLED=false`, `REQUIRE_APPROVAL=true`
- Secrets only in `.env` (never committed). LinkedIn tokens are stored encrypted.
- Optional `DASHBOARD_PASSWORD` protects the whole app and API.
- The server listens on `127.0.0.1` only.
- LinkedIn, Naukri and Indeed are never scraped.
