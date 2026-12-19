#!/usr/bin/env bash
# NFR-8: отдельная тестовая PostgreSQL с автоматической уборкой.
set -euo pipefail
cd "$(dirname "$0")/../backend"
command -v docker >/dev/null
test -x .venv/bin/python

container=$(docker run --rm -d -p 127.0.0.1::5432 \
    -e POSTGRES_DB=cmdb_test -e POSTGRES_USER=cmdb_test \
    -e POSTGRES_PASSWORD=cmdb_test postgres:16-alpine)
trap 'docker stop "$container" >/dev/null' EXIT
for ((attempt=0; attempt<30; attempt++)); do
    if docker exec "$container" pg_isready -h 127.0.0.1 -U cmdb_test -d cmdb_test >/dev/null; then
        break
    fi
    sleep 1
done
docker exec "$container" pg_isready -h 127.0.0.1 -U cmdb_test -d cmdb_test
address=$(docker port "$container" 5432/tcp)
export CMDB_TEST_DATABASE_URL="postgresql+asyncpg://cmdb_test:cmdb_test@$address/cmdb_test"
export CMDB_DATABASE_URL="$CMDB_TEST_DATABASE_URL"
.venv/bin/python -m pytest "$@"
