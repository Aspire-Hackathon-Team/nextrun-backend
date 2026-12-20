#!/bin/sh
# Starts the API. Free hosting has no separate release step, so migrations run here.
set -e
python manage.py migrate --noinput
python manage.py load_categories
# Demonstration only. Runs beside the API, so the website does not wait for it.
if [ "$LOAD_SAMPLE_DATA" = "true" ]; then
    python manage.py load_sample_data &
fi
# One process with threads: fits 512 MB and keeps rate limits in one place.
exec gunicorn config.wsgi:application \
    --bind "0.0.0.0:${PORT:-8000}" \
    --workers 1 --threads "${GUNICORN_THREADS:-8}" \
    --timeout 60 --access-logfile - --access-logformat '%(m)s %(s)s %(L)ss'
