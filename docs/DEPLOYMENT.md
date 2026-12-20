# NexTurn: Free Deployment Guide

NexTurn was deployed with these steps on 2026-12-20. Free limits can change, so look again before you start.
You need no domain. **Render asked for a card** on the Free plan and made a temporary $1 check. Keep the instance type on **Free** and look at the Billing page now and then.

| Part | Provider | Our address |
|---|---|---|
| Website | Cloudflare Workers | https://nexturn.qasimtahir.workers.dev |
| Business console | the same website | https://nexturn.qasimtahir.workers.dev/admin |
| API | Render | https://nextrun-backend.onrender.com/api/v1/ |
| Super Admin panel | Render | https://nextrun-backend.onrender.com/admin/ |
| Database | Neon (Singapore) | - |
| Photos | Cloudinary | - |
| Email | Brevo | not set up yet |

## Publish a new version

- **API:** push to `main`. Render builds and starts it. Migrations and categories run by themselves at every start.
- **Website:** merge into `main` with a pull request. Cloudflare builds and publishes it.

## Before you start

1. The API and the website are in two separate GitHub repositories. Never commit `.env`.
2. Create a secret key and keep it safe:
   `uv run python -c "import secrets; print(secrets.token_urlsafe(64))"`

## 1. Database (Neon)

1. Create a project in the same region as Render (ours is in Singapore). Skip the prompt that Neon offers for coding agents: it is not needed.
2. Open **Connect**, turn **Connection pooling off** and copy the string. It must not contain `-pooler`. It looks like `postgresql://user:password@ep-....neon.tech/neondb?sslmode=require`.

## 2. Email (Brevo)

1. Create an account, add and confirm a sender address, and create an API key.
2. Brevo approves accounts before they can send. Until then emails fail, are recorded as failed, and everything else keeps working. New users cannot confirm their address themselves; a Super Admin can do it in the panel (Users > Mark email as confirmed).
3. Without your own domain, Brevo replaces your sender address with its own and messages may reach spam. Free limit: 300 emails per day.

## 3. Photos (Cloudinary)

Create an account and copy the "API environment variable" value: `cloudinary://KEY:SECRET@CLOUD`.

## 4. API (Render)

1. Sign up with the GitHub account that can open the repository. New > Web Service > connect the repository. For an organization, its owner may have to approve Render first.
2. Leave the root directory empty (the repository *is* the backend). Language **Docker**, instance type **Free**.
3. Health check path: `/api/v1/health/`
4. Environment variables:

| Name | Value |
|---|---|
| `SECRET_KEY` | the key you created |
| `DATABASE_URL` | the Neon string |
| `ALLOWED_HOSTS` | `<name>.onrender.com` |
| `CSRF_TRUSTED_ORIGINS` | `https://<name>.onrender.com` |
| `FRONTEND_BASE_URL` | `https://<name>.<account>.workers.dev` |
| `CORS_ALLOWED_ORIGINS` | `https://<name>.<account>.workers.dev` |
| `BREVO_API_KEY` | the Brevo key |
| `DEFAULT_FROM_EMAIL` | `NexTurn <your-confirmed-address>` |
| `CLOUDINARY_URL` | the Cloudinary value |
| `TRUSTED_PROXY_COUNT` | start with `1`, then check below |

Render chooses the address from the service name and may change it. **Look at the address at the top of the page** and use exactly that in `ALLOWED_HOSTS` (without `https://`) and `CSRF_TRUSTED_ORIGINS` (with `https://`). Renaming the service later does not change the address.

The server prepares the database and the categories each time it starts. It refuses to start if a required value is missing, and the log names it.

**Check the proxy count.** Sign-in protection needs each visitor's real address. Sign in once with a wrong password, then open "Failed sign-ins" in the admin panel. The address shown must be your own public address. If it belongs to a proxy, raise the number by one and try again. Do not set it too high: visitors could then fake their address.

## 5. First Super Admin

Free Render has no shell, so run this on your computer, using the Neon string:

```bash
read -rsp "Neon address: " DATABASE_URL; export DATABASE_URL   # paste it; nothing is shown
uv run python manage.py createsuperuser
unset DATABASE_URL    # important: later commands must not touch the live database
```
Then open `https://<name>.onrender.com/admin/`.

## Sample data (optional, for a demonstration)

**Recommended: let Render load it.** Add two environment variables and deploy:

| Name | Value |
|---|---|
| `LOAD_SAMPLE_DATA` | `true` |
| `SAMPLE_DATA_PASSWORD` | a strong password for all sample accounts |

The data loads in the background while the API already works. The log says "... is ready." for each business. At every later start it adds only what is missing and fills the live queues of the day if the businesses are open. Set `CLOUDINARY_URL` too: without it the businesses have no photos. If you add it later, the photos are uploaded at the next start.

Do not run `load_sample_data` from your computer against Neon: it makes about 50,000 small queries, which is very slow over the internet.

**Or copy your local database** into a new, empty Neon database, before Render starts for the first time. This copies everything, including your own accounts:

```bash
pg_dump "<local DATABASE_URL>" --format=custom --no-owner --no-acl --file=nexturn-local.dump
pg_restore --no-owner --no-acl --dbname="<neon string>" nexturn-local.dump
```
Photos are not inside a dump. Set `LOAD_SAMPLE_DATA=true` and `CLOUDINARY_URL` once to upload those of the sample businesses. Never commit a dump: it contains personal data and password hashes.

**Before real customers arrive**, remove `LOAD_SAMPLE_DATA` on Render, then run on your computer:

```bash
DATABASE_URL="<neon string>" CLOUDINARY_URL="<cloudinary value>" uv run python manage.py load_sample_data --remove
```

## 6. Website (Cloudflare Workers)

In **Workers & Pages**, create an application from the website's Git repository.

| Field | Value |
|---|---|
| Project name | `nexturn` (the same as `name` in `wrangler.jsonc`) |
| Production branch | `main` |
| Build command | `npm run build` |
| Deploy command | `npx wrangler deploy` |
| **Build** variable `VITE_API_URL` | `https://<name>.onrender.com/api/v1` |

`VITE_API_URL` is built into the files, so it must be a *build* variable (Settings > Build), and after changing it you must deploy again. `wrangler.jsonc` makes links such as `/track/...` open directly.
The middle part of the address is the account's workers.dev subdomain. You can change it in **Workers & Pages > Account details > Subdomain**. The old address then stops, and the new one gives an HTTPS error for some minutes until Cloudflare has made its certificate.
When you know the final address, put it in `FRONTEND_BASE_URL` and `CORS_ALLOWED_ORIGINS` on Render, without a slash at the end.

Cloudflare gives HTTPS automatically. Each preview address is a different origin and works only if you add it to `CORS_ALLOWED_ORIGINS`.

## 7. Check after deployment

- `/api/v1/health/` answers `{"status": "ok"}`
- `/api/docs/` opens and `/admin/` accepts your sign-in
- Registration email arrives (look in spam too)
- A photo upload is still there after a manual redeploy
- The website shows no CORS errors in the browser console

## If something goes wrong

| What you see | Reason and solution |
|---|---|
| `Invalid HTTP_HOST header` in the log | `ALLOWED_HOSTS` is not exactly the address of the service |
| `password authentication failed` | The password in `DATABASE_URL` is wrong. Copy the string again from Neon |
| `Set the ... environment variable` | That variable is missing on Render |
| The website opens without data | `VITE_API_URL` was missing during the build, or the website is not in `CORS_ALLOWED_ORIGINS` |
| The first page is very slow | The free server sleeps when nobody uses it. Open it some minutes before a demonstration |
| `Not Found: /` | Normal. The API has no home page |
| `Control server error: Permission denied` | Harmless. It is an optional part of Gunicorn |
| No photos | `CLOUDINARY_URL` is missing |
| No emails | `BREVO_API_KEY` is missing. Confirm users in the panel and share invitation links by hand |

## Backups

Neon's free plan keeps 6 hours of history and makes no scheduled backups. Run this regularly and store the file somewhere safe and private, because it contains personal data:

```bash
pg_dump "<neon string>" --format=custom --file="nexturn-$(date +%F).dump"
pg_restore --no-owner --dbname="<empty database>" nexturn-2027-01-04.dump   # test this once
```
Your `pg_dump` must be the same version as the Neon database or newer.

## Occasional commands

Run them on your computer with `DATABASE_URL` set as above:

| Command | Use |
|---|---|
| `manage.py close_stale_queues` | Settle queues left open on earlier days |
| `manage.py resend_failed_emails` | Retry emails from the last day. Also set `BREVO_API_KEY`, `DEFAULT_FROM_EMAIL` and `FRONTEND_BASE_URL` |

## Limits to know

- The API sleeps after 15 quiet minutes; the next visit takes about a minute.
- Render includes 750 hours and 5 GB of outgoing data a month; Neon 1 GB of storage, about 400 active hours and 5 GB of transfer. Reaching a limit stops the service.
- Do not use a ping service to keep the API awake: it would use up Neon's hours.
- Render may suspend a free service with unusually high traffic to outside services, and a Neon database counts as one. Normal small use should be fine.
- Good for demos and small pilots. Before daily use by a real business, move the API to a paid server first, then the database.

## Another host

The Docker image runs anywhere that provides a `PORT` and HTTPS. Keep it at **one** running copy: rate limits are kept in that process's memory.
