#!/bin/bash
set -e

# Run migrations
echo "Running database migrations..."
alembic upgrade head

# Seed data
echo "Seeding database..."
python src/seed.py

# Start the application
echo "Starting application..."
exec python src/main.py
