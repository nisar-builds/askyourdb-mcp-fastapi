#!/bin/sh
# Bring the schema up to date, load the demo data on first start, then serve.
set -e

alembic upgrade head
if [ "${SEED_DEMO_DATA:-true}" = "true" ]; then
    askyourdb-seed --if-empty
fi
exec askyourdb
