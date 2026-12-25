#!/bin/sh
# Runs every test: backend on a real PostgreSQL and Redis, then the frontend.
set -e
docker compose run --rm --build api pytest "$@"
docker build --quiet --target build --tag ticketing-web-test frontend
docker run --rm ticketing-web-test npm test
