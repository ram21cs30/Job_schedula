# Progress

Last updated: 2026-11-30. Tests: 437 Python (unit and API), 46 real-browser, 88 React. See the README for the commands.

## Implemented

| Phase | What exists | How it was checked |
|---|---|---|
| 1 Setup | Structure, git, venv (Python 3.12), settings, logging, `/health` | tests, run |
| 2 Local AI | Ollama, `qwen2.5:3b`, provider interface, settings override from dashboard | live run, about 20 to 40 s per post on this PC (no GPU) |
| 3 Database | SQLite via SQLAlchemy. Tables: jobs, job_sources, execution_logs, system_settings, generated_posts, scheduled_posts, published_posts, post_analytics, oauth_credentials | tests |
| 4 Manual jobs | Validation, add, edit, safe delete, CSV import, REST endpoints | tests |
| 5 Discovery | Greenhouse, Lever and RSS adapters. Filters, duplicate detection (link, company+title+location, repost, updated listing), expiry, link check (public addresses only), retry, rate limit, per-source isolation, duplicate review | tests plus **live** read of real Greenhouse boards |
| 6 AI content | 7 styles plus roundup, rotating CTAs, hashtags, fact check, regenerate, edit, approve, reject, one live post per job and platform | tests plus live runs with the real model |
| 6b Images | 5 themes, drawn straight to PNG with Pillow (no browser, low memory), alt text, rotation | tests plus viewed output |
| 7 Dashboard | Overview, Job Finder, Add Job, AI Content, Post Queue, Published, Analytics, Settings. Optional password | Streamlit AppTest (not yet looked at in a real browser) |
| 8 Scheduler | Slots, days, timezone, daily limit, minimum gap, queue, reschedule, cancel, atomic claim, retry with backoff, crash recovery, manual publish | tests |
| 9 LinkedIn | OAuth, encrypted tokens, Page lookup, text and image posts, error classification, little-text escaping | tests with **mocked HTTP only** |
| 9b Telegram | Bot API publisher | tests with mocked HTTP only |
| 10 Analytics | Share statistics fetch, manual numbers, weekly report that says what is missing | tests with mocked HTTP only |
| 11 Automation | Worker (6 tasks), full cycle, approval rules, auto-publish gates | tests including an end-to-end journey, plus a live cycle |
| 13 REST API | `/api/...` endpoints for every screen: overview, jobs, posts, queue, published, analytics, settings, maintenance, login. Clear JSON errors with a code, optional password (signed 12-hour token), CORS for the dev server, serves the built React app | 47 API tests |
| 14 React app | 8 pages (Overview, Job Finder, Add Job, AI Content, Post Queue, Published, Analytics, Settings) plus login. React 19, TypeScript, Vite. React Query (server data), Redux Toolkit (filters, open job, unsaved post edits, messages), Context API (theme, login, timezone), Framer Motion. Light and dark theme, phone layout, keyboard and screen-reader support | 80 React tests, 41 real-browser tests, screenshots reviewed (light, dark, phone) |
| 15 Instagram and Facebook | Meta Graph API client, account discovery (read-only), Facebook Page text and photo posts, Instagram posts (helper photo for a public address, container, wait, publish, cleanup), image to JPEG, platform limits, Instagram needs an image, Settings > Instagram and Facebook, copy a post to either platform | 55 Python tests, 8 React tests, 5 browser tests including the real worker, all against a **pretend** Meta |
| 12 Operations | `run.py` (api, worker, dashboard, all, backup, check), Windows startup task, daily backup, runbook | `check` run; startup task script **not run** |

## NOT verified against the real service (important)

- **No real post has been published to LinkedIn.** Code follows LinkedIn's current docs (Posts API version
  header, Images API, little-text escaping, OAuth) but runs only against mocked responses.
  The first real test needs your approved LinkedIn app. The analytics response shape
  (`totalShareStatistics`) and the image-ready polling are the least certain parts.
- Telegram publishing: tested with mocked HTTP only.
- **Instagram and Facebook publishing has not been tried against the real Meta.** The request shapes follow Meta's current docs, but the helper-photo trick for a public image address is a widely used workaround, not a documented feature. Use Settings > Find my accounts first (it only reads), then publish one test post you approved yourself.
- The React app is tested in a real Chromium against a real server with a fake AI, but not in your own browser and not against a real Ollama model or real LinkedIn. The old Streamlit dashboard was only tested with Streamlit's test runner.
- `scripts/install_startup_task.ps1` was written but not executed.

## Not built

| Item | Reason |
|---|---|
| Video posts | Optional in the plan. Images only for now |
| Threads, X | Need their own developer apps |
| WhatsApp groups | No official posting API for groups. Copy boxes are provided |
| Remotive, Adzuna, Arbeitnow sources | Their terms forbid or restrict this use (see decisions) |
| Alembic migrations | Not needed yet. Needed before changing columns of existing tables |
| Comment suggestions | Not requested to start. Nothing automated comments or likes |

## Technical limitations

- Local AI on this CPU is slow, and a 3B model writes generic text and sometimes praises the company. The fact check flags this and the post waits for you. A 7B model is better but slower.
- LinkedIn `w_organization_social` needs approval and may be refused. Development tier is documented as 500 calls per day per app. Access tokens last 60 days. Refresh tokens are for approved partners only.
- LinkedIn analytics need an extra approved permission, so numbers may not be available.
- Free job sources cover fewer jobs than Naukri or LinkedIn. India coverage comes from the career boards you list.
- The computer must be on and you logged in at post time.
- Disk: about 27 GB free after models and Chromium.

## Important decisions

| Decision | Reason |
|---|---|
| SQLite, not the SQL server already installed | Built into Python, no server, enough for this size |
| Python 3.12, not 3.14 | Library support |
| AI writes text only. Links, emails, CTA, hashtags and roundup lists come from code | The AI cannot invent contact details |
| Fact check on every post. Errors block approval unless you override | Small models invent details |
| Auto-publish needs 4 conditions at once and is off by default | Safety |
| Unknown publish outcome is never retried automatically | A retry could post twice. You check the Page first |
| One published row per post and platform (database rule) | Hard guarantee against double posting |
| Only Greenhouse, Lever and chosen RSS feeds | Remotive terms forbid submitting jobs to LinkedIn Jobs and similar sites. Adzuna free tier is evaluation only. Arbeitnow needs a fee for commercial use |
| System certificate store (truststore) for HTTPS | Antivirus HTTPS scanning broke Python's default certificates |
| React app is the main screen. Streamlit stays as an optional older dashboard | You asked for React. Both use the same database and services |
| React Query for server data, Redux Toolkit for screen state, Context for theme, login and timezone | Each tool has one clear job, so nothing is stored twice |
| Mutation callbacks never wait for the list refetch | Waiting made the success message disappear when the changed row left its list (found by the browser tests) |
| TypeScript 5.9, not 7 | TypeScript 7 ships a native tsc.exe that the antivirus on this computer quarantined |
| Unsaved post edits live in Redux | Moving between pages never loses your edits |
| Dialogs make the page behind them inert and only the top dialog answers Esc | Keyboard and screen-reader users cannot reach hidden content |
| Never scrape LinkedIn, Naukri, Indeed | Terms of service |
