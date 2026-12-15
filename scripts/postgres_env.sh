# Source from backup/restore only. libpq doesn't expand a URI in PGDATABASE.
# Pass individual values to the client without placing passwords in argv.
configure_postgres() {
  local key value
  unset PGHOSTADDR PGSERVICE PGSERVICEFILE PGOPTIONS PGDATABASE PGUSER PGPASSWORD
  while IFS= read -r -d '' key && IFS= read -r -d '' value; do
    case "$key" in
      PGHOST|PGPORT|PGDATABASE|PGUSER|PGPASSWORD|PGSSLMODE|PGCONNECT_TIMEOUT|PGAPPNAME)
        export "$key=$value" ;;
      *) return 2 ;;
    esac
  done < <("${PYTHON_BIN:-python3}" - "$1" "$script_dir" <<'PY'
import os, sys
from urllib.parse import parse_qsl, unquote, urlsplit

sys.path.insert(0, sys.argv[2])
from validate_restore_target import identity

uri = os.environ[sys.argv[1]]
host, database = identity(uri)
parts = urlsplit(uri)
if "-pooler." in host or "=" in database or database.startswith(("postgres://","postgresql://")):
    sys.exit("A direct PostgreSQL endpoint and a plain database name are required")
options = dict(parse_qsl(parts.query))
values = dict(PGHOST=host, PGPORT=str(parts.port or 5432), PGUSER=unquote(parts.username or ""),
              PGPASSWORD=unquote(parts.password or ""), PGSSLMODE=options.get("sslmode","require"),
              PGCONNECT_TIMEOUT=options.get("connect_timeout","10"),
              PGAPPNAME=options.get("application_name","classbridge-backup"), PGDATABASE=database)
if any("\0" in v for v in values.values()):
    sys.exit("Invalid PostgreSQL connection")
sys.stdout.buffer.write(b"".join(k.encode()+b"\0"+v.encode()+b"\0" for k,v in values.items()))
PY
)
  [[ -n "${PGHOST:-}" && -n "${PGDATABASE:-}" ]] || return 2
}
