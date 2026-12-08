# Use a specific version of python for reproducible builds
FROM python:3.12-slim as builder

# Set environment variables
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    POETRY_VERSION=2.0.1 \
    POETRY_HOME="/opt/poetry" \
    POETRY_VIRTUALENVS_IN_PROJECT=true \
    POETRY_NO_INTERACTION=1

# Install system dependencies required for building python packages
# git is often needed for git dependencies
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
    curl \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# Install Poetry
RUN curl -sSL https://install.python-poetry.org | python3 -
ENV PATH="$POETRY_HOME/bin:$PATH"

# Set working directory
WORKDIR /app

# Copy configuration files
COPY pyproject.toml poetry.lock ./

# Ensure lock file is up to date
RUN poetry lock

# Install dependencies
RUN poetry install --no-root --only main

# Final stage
FROM python:3.12-slim as runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

# DejaVu covers U+02BB, the modifier apostrophe in Uzbek oʻ/gʻ. Without it the
# PDF receipts fall back to Helvetica, which cannot render those characters.
# The ru_RU/uz_UZ locale generation that used to live here is gone: the
# calendar now hardcodes Uzbek month names instead of depending on locales.
RUN apt-get update \
    && apt-get install -y --no-install-recommends fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*
ENV LANG="C.UTF-8" \
    LC_ALL="C.UTF-8"

# Copy virtual environment from builder
COPY --from=builder /app/.venv ./.venv

# Copy application code
COPY . .

# Copy entrypoint script
COPY entrypoint.sh .
RUN chmod +x entrypoint.sh

# Create a non-root user for security.
# media_cache and logs are created here on purpose: Docker seeds a fresh named
# volume from the image directory, ownership included. Without them the volumes
# would mount as root and the non-root process could not write — the media
# proxy would silently never cache and re-fetch every photo from Telegram.
RUN adduser --disabled-password --gecos "" bot \
    && mkdir -p /app/media_cache /app/logs \
    && chown -R bot:bot /app
USER bot

# Add both /app and /app/src to PYTHONPATH to support mixed imports
ENV PYTHONPATH="${PYTHONPATH}:/app:/app/src"

# Run the application via entrypoint
ENTRYPOINT ["./entrypoint.sh"]
