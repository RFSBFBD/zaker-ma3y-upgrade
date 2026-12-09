#!/bin/sh
# Restore drill: prove that a dump of this database can actually be restored, without touching the database it came from.
#
# A backup nobody has restored is a hope, not a backup. This script takes a real dump of a source database, restores it
# into a throwaway database on the same server, and compares row counts of the tables that matter. It never writes to the
# source and never drops anything on it.
#
# Usage:
#   ./scripts/restore_drill.sh "postgresql://user:pass@host/db"
#   ./scripts/restore_drill.sh "postgresql://user:pass@host/db" /tmp/drill      # keep the dump file
#
# Exit codes: 0 restored and matched, 1 the restore failed, 2 the counts did not match, 3 bad usage.
set -eu

SRC="${1:-}"
WORKDIR="${2:-}"
if [ -z "$SRC" ]; then
  echo "usage: $0 <source-database-url> [workdir]" >&2
  exit 3
fi

# pg_dump must not be older than the server: an old client aborts with "server version mismatch". Point PG_BIN at the
# directory that holds client binaries matching the server (for example a PostgreSQL 16 or 18 install).
if [ -n "${PG_BIN:-}" ]; then
  PATH="$PG_BIN:$PATH"
  export PATH
fi

command -v pg_dump >/dev/null 2>&1 || { echo "pg_dump not found (set PG_BIN to the directory that has it)" >&2; exit 3; }
command -v pg_restore >/dev/null 2>&1 || { echo "pg_restore not found" >&2; exit 3; }
command -v psql >/dev/null 2>&1 || { echo "psql not found" >&2; exit 3; }

WORKDIR="${WORKDIR:-$(mktemp -d)}"
mkdir -p "$WORKDIR"
DUMP="$WORKDIR/drill.dump"
DRILL_DB="restore_drill_$(date +%s)"

# The tables whose contents decide whether the platform still works after a restore.
TABLES="users sessions lectures uploads notes note_images flashcards library_items medical_sources medical_chunks jobs settings audit_log usage_ledger"

echo "== 0/4 client and server versions =="
echo "   pg_dump: $(pg_dump --version)"
SERVER_VER=$(psql "$SRC" -tAc "show server_version" 2>/dev/null | cut -d. -f1 || echo "?")
CLIENT_VER=$(pg_dump --version | sed 's/.* //' | cut -d. -f1)
echo "   server major: $SERVER_VER, pg_dump major: $CLIENT_VER"
if [ "$SERVER_VER" != "?" ] && [ "$CLIENT_VER" -lt "$SERVER_VER" ] 2>/dev/null; then
  echo "pg_dump ($CLIENT_VER) is older than the server ($SERVER_VER): it will refuse. Set PG_BIN to a matching install." >&2
  exit 3
fi

echo "== 1/4 dump from the source (read-only) =="
pg_dump --format=custom --no-owner --no-privileges --file "$DUMP" "$SRC"
echo "   dump size: $(wc -c < "$DUMP") bytes"

echo "== 2/4 create a throwaway database on the same server =="
# Create and drop the scratch database from a connection to the source database itself: CREATE DATABASE is allowed from
# any connection, it just cannot run inside a transaction block, and psql -c does not open one.
# The URL may carry the server location in a query string (pgserver and some managed providers do: ?host=/tmp/sock), so
# swap only the database name in the path and put the query back untouched.
BASE=${SRC%%\?*}
QUERY=""
case "$SRC" in *\?*) QUERY="?${SRC#*\?}" ;; esac
DRILL_URL="${BASE%/*}/$DRILL_DB$QUERY"
psql "$SRC" -v ON_ERROR_STOP=1 -c "DROP DATABASE IF EXISTS \"$DRILL_DB\"" >/dev/null
psql "$SRC" -v ON_ERROR_STOP=1 -c "CREATE DATABASE \"$DRILL_DB\"" >/dev/null

echo "== 3/4 restore into it =="
if ! pg_restore --no-owner --no-privileges --dbname "$DRILL_URL" "$DUMP"; then
  echo "RESTORE FAILED" >&2
  psql "$SRC" -c "DROP DATABASE IF EXISTS \"$DRILL_DB\"" >/dev/null || true
  exit 1
fi

echo "== 4/4 compare row counts =="
fail=0
for t in $TABLES; do
  a=$(psql "$SRC" -tAc "select count(*) from \"$t\"" 2>/dev/null || echo "missing")
  b=$(psql "$DRILL_URL" -tAc "select count(*) from \"$t\"" 2>/dev/null || echo "missing")
  if [ "$a" = "$b" ]; then
    printf '   ok    %-16s %s\n' "$t" "$a"
  else
    printf '   DIFF  %-16s source=%s restored=%s\n' "$t" "$a" "$b"
    fail=1
  fi
done

echo "== cleanup: dropping the throwaway database, the source is untouched =="
psql "$SRC" -v ON_ERROR_STOP=1 -c "DROP DATABASE IF EXISTS \"$DRILL_DB\"" >/dev/null
echo "   dump kept at $DUMP"

if [ "$fail" -ne 0 ]; then
  echo "COUNTS DID NOT MATCH" >&2
  exit 2
fi
echo "RESTORE DRILL PASSED"
