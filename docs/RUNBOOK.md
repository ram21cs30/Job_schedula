# Runbook

How to run, maintain and back up the system on your Windows computer.

## Daily use

| Task | How |
|---|---|
| Start everything | `python run.py all`, then open http://127.0.0.1:8000 (or just log in, if the startup task is installed) |
| Build the screens | `python run.py build` (once, and after changing anything in `frontend/`) |
| Stop | `Ctrl+C` in that window |
| Health summary | `python run.py check` |
| Logs | `logs/app.log` (app), `logs/service.log` (startup task output) |

The computer must be on, and you logged in, when a post is due. A missed post is published at the next
check after the computer is back (the worker checks every minute).

## Start with Windows

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install_startup_task.ps1           # install
powershell -ExecutionPolicy Bypass -File scripts\install_startup_task.ps1 -Remove   # remove
```

Creates two tasks for your user (no admin rights): `JobScheduler-Start` (at logon) and
`JobScheduler-Backup` (daily 02:00). View or edit them in Task Scheduler.

## Backups

- `python run.py backup` copies `data/app.db` to `data/backups/app_<date>.db` and keeps the last 14.
- Dashboard: Settings > Maintenance > "Back up the database now".
- **Restore**: stop the system, copy a backup over `data/app.db`, start again.
- Also copy `.env` somewhere safe (password manager or encrypted drive). It is NOT in git, and without
  `TOKEN_ENCRYPTION_KEY` the saved LinkedIn login cannot be read (you would just log in again).

## Database upkeep

| Task | Where |
|---|---|
| Integrity check | Settings > Maintenance, or `python run.py check` |
| Shrink the file | `VACUUM` is available in `app/services/maintenance.py` (`vacuum(engine)`); run with the worker stopped |
| Delete old logs | Settings > Maintenance (jobs, posts and history are never deleted) |

SQLite is enough for this workload. If you ever need several users or a server, the code uses SQLAlchemy,
so moving to PostgreSQL is a change of `DATABASE_URL` plus a data copy.
Note: new columns on existing tables need a migration tool (Alembic). Tables are only created, never altered, by `init_db`.

## Credentials

| Secret | Where it lives | Notes |
|---|---|---|
| LinkedIn client id and secret | `.env` | From the LinkedIn developer portal. Rotate there if leaked. |
| LinkedIn login tokens | database, encrypted | Never shown in the dashboard or logs. 60-day access token. |
| `TOKEN_ENCRYPTION_KEY` | `.env` | Make one with `python scripts/generate_key.py`. |
| Telegram bot token | `.env` | From @BotFather. |
| Dashboard password | `.env` (`DASHBOARD_PASSWORD`) | Optional. Also protects the write endpoints (header `X-Password`). |

The app and API listen on `127.0.0.1` only, so other computers cannot reach them. With `DASHBOARD_PASSWORD` set, the app asks for it and every data call needs a signed token (12 hours). Scripts can send the password in the `X-Password` header.

## Connect Instagram and Facebook

1. Business Settings > Users > System users > pick (or create) a system user > **Add assets**: your Page and your Instagram account, with full control.
2. **Generate token** for your app with: `instagram_basic`, `instagram_content_publish`, `pages_show_list`, `pages_read_engagement`, `pages_manage_posts`.
3. Put it in `.env` as `META_ACCESS_TOKEN=` and restart the app. If you ever showed the token to anyone, revoke it (System users > Revoke tokens) and make a new one.
4. Settings > Instagram and Facebook > **Find my accounts**, pick the Page and Instagram account, save.
5. For your own accounts Meta's Standard Access is enough (no App Review). Plan for at most 50 Instagram API posts a day.

If `META_APP_SECRET` is set, requests are signed with it (needed only when the app has "Require App Secret" on).

## Connect LinkedIn (needed once, then every ~60 days unless LinkedIn allows refresh)

1. Create a LinkedIn Page (you have one) and a developer app at developer.linkedin.com, linked to that Page.
2. In the app's **Products** tab request **Community Management API**. LinkedIn reviews this and may refuse.
   New apps start in a Development tier (LinkedIn documents 500 calls per day per app).
3. In the app's **Auth** tab add the redirect URL `http://localhost:8000/auth/linkedin/callback`.
4. Put client id and secret in `.env`. Set `LINKEDIN_SCOPES` to the permissions your app was approved for.
5. `python run.py all`, then Settings > LinkedIn > **Log in to LinkedIn**, then pick your Page.
6. Publish ONE test post you approved yourself, and check it on your Page. Only then trust the automation.

You must be an **administrator** of the Page. If posting answers 403, the usual cause is missing approval
or missing admin role.

## If something goes wrong

| Symptom | Likely cause and fix |
|---|---|
| The screens say Ollama is not answering | Start Ollama from the Start menu. |
| The page is blank or shows an old version | Run `python run.py build`, then restart `python run.py all`. |
| Overview says the background worker is not running | The worker writes a heartbeat every minute. Start it with `python run.py all`. |
| Python `CERTIFICATE_VERIFY_FAILED` | Antivirus HTTPS scanning. The app already uses the Windows certificate store (truststore). |
| A post shows "failed", outcome unknown | The post may be live. Open your Page first. If it is there, press "I published it myself". If not, "Try again". |
| Nothing is published at the right time | Worker not running (`python run.py check`), or LinkedIn not connected (posts wait in the queue for manual publishing). |
| LinkedIn login expired | Settings > LinkedIn > Log in again. |
| Instagram says "needs an image" | Create the image card in the post editor first. |
| Meta answers 190 | The Meta token is invalid or expired. Make a new one and update `.env`. |
| Meta answers 200 | A permission is missing or the Page or Instagram account is not assigned to the system user. |

## Free hosting (honest assessment)

Not recommended for this project. Free hosting tiers generally sleep when idle, wipe local files, and have
too little memory for a local AI model, but this system needs an always-running worker, a persistent SQLite
file and Ollama. Check current terms before trying any provider. Options that would work without paying:
keep it on this computer (recommended), or use a small hosted AI free tier instead of Ollama and run only
the worker and dashboard on an always-on machine you already own.

## Test publish and go automatic (Instagram and Facebook)

1. Write a harmless test post. Use "Copy this post to another platform" for Instagram or Facebook.
2. Instagram needs an image: press "Create image card".
3. Approve it, then schedule it for any future time.
4. Open Post Queue, Scheduled tab, press "Publish now" and confirm. The result or the exact error shows in the dialog.
5. Delete the test post on Instagram or Facebook yourself afterwards.
6. For automatic posting keep `python run.py all` running. The worker publishes due posts every minute.
   Keep approval ON until you trust the results.
