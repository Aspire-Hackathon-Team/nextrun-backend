FROM python:3.13-slim

COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /bin/uv

ENV PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PATH="/app/.venv/bin:$PATH" \
    DJANGO_SETTINGS_MODULE=config.settings.production

WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

COPY . .

# Base settings for this step only: production settings need real values, which must never be
# stored in the image.
RUN DJANGO_SETTINGS_MODULE=config.settings.base SECRET_KEY=build-only \
       python manage.py collectstatic --noinput \
    && useradd --system --no-create-home app \
    && mkdir -p media && chown app media

USER app
EXPOSE 8000
CMD ["sh", "start.sh"]
