#!/bin/sh
# Runs every test: backend on a real PostgreSQL and Redis, then the frontend.
set -e
docker compose run --rm --build api pytest "$@"
docker run --rm "$(docker build -q --target build frontend)" npm test
