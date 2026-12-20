# NexTurn API

Smart appointments and live queues for clinics, salons and other service businesses. This is the backend: a Django REST API and a Super Admin panel. The website is a separate React + Vite project (`Nexturn-react`) that talks to this API.

## What it does

- **Customers** find businesses, book, reschedule, cancel, follow their place in line, get alerts and rate visits.
- **Reception and owners** check customers in, add walk-ins, run the live queue and see reports. Owners also manage services, staff, hours and settings.
- **Staff** run their own line and see only what they need.
- **Super Admin** approves businesses and watches over the platform.

## Run it on your computer

You need [uv](https://docs.astral.sh/uv/) and Docker (or your own PostgreSQL 14 or newer).

```bash
cp .env.example .env              # works as it is for local use
docker compose up -d              # PostgreSQL on port 5433
uv sync
uv run python manage.py migrate
uv run python manage.py load_categories
uv run python manage.py createsuperuser
uv run python manage.py runserver
```

| Address | What |
|---|---|
| http://127.0.0.1:8000/api/docs/ | API documentation (Swagger) |
| http://127.0.0.1:8000/admin/ | Super Admin panel |
| http://127.0.0.1:8000/api/v1/health/ | Health check |

Emails are printed in the terminal, including confirmation links.

Then start the website: in its folder run `npm install` and `npm run dev`, and open http://localhost:3000.

With your own PostgreSQL, set `DATABASE_URL` in `.env`. The database user must be allowed to create the `btree_gist` extension, and to create databases if you want to run the tests.

## First business

1. Create an account on the website and open the confirmation link printed in the terminal.
2. Choose **Register your business** and send the form.
3. In the Super Admin panel, open **Businesses** and approve it.
4. Sign in to the console at http://localhost:3000/admin and add services, staff with working hours, and opening hours. Without these three, customers see no free times.

## Sample data for a demonstration

```bash
uv run python manage.py load_sample_data
```
Adds four invented businesses with staff, customers, five weeks of visits, ratings and a live queue for today, and prints the sign-ins. Run it again on another day, during opening hours, to fill that day's queue. Do not use it on a database with real customers.

## Built with

Python 3.13, Django 5.2, Django REST Framework, PostgreSQL, JWT sign-in, Django Unfold, Gunicorn and Docker. No Redis, Celery or WebSockets: the website asks for changes every 10 seconds.

## Settings

All settings are environment variables, explained in [.env.example](.env.example). **Never commit `.env`.**

## Tests and code checks

```bash
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run python manage.py makemigrations --check
```
The tests need PostgreSQL: they check real simultaneous requests and database rules.

## Documents

| File | Content |
|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | How it is built and why |
| [docs/API_DOCUMENTATION.md](docs/API_DOCUMENTATION.md) | Everything the frontend developer needs |
| [docs/DATABASE_DESIGN.md](docs/DATABASE_DESIGN.md) | Tables and rules |
| [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) | Free hosting step by step |
| [docs/ASSUMPTIONS.md](docs/ASSUMPTIONS.md) | Decisions, assumptions, what is not included |
| [docs/PROJECT_REQUIREMENTS.md](docs/PROJECT_REQUIREMENTS.md), [UI_ANALYSIS.md](docs/UI_ANALYSIS.md), [FEATURE_MATRIX.md](docs/FEATURE_MATRIX.md) | Analysis of the PDF and video |
