"""Secure libpq PGPASSFILE credential handling for pg_dump and pg_restore."""
import contextlib
import os
import tempfile
from pathlib import Path
from typing import Dict, Iterator, List, Tuple
from urllib.parse import parse_qs, unquote, urlparse


def _escape_pgpass(val: str) -> str:
    return val.replace("\\", "\\\\").replace(":", "\\:")


@contextlib.contextmanager
def pg_subprocess_env(pg_url: str) -> Iterator[Tuple[Dict[str, str], List[str]]]:
    """Yield (env, conn_args) using a temporary 0600 PGPASSFILE.

    Never places the database password in process command-line arguments.
    """
    parsed = urlparse(pg_url)
    host = parsed.hostname or "localhost"
    port = str(parsed.port or 5432)
    dbname = unquote((parsed.path or "").lstrip("/"))
    user = unquote(parsed.username or "")
    password = unquote(parsed.password or "")

    if not dbname:
        raise ValueError("PostgreSQL URL must include a database name.")

    conn_args = [f"--host={host}", f"--port={port}", f"--dbname={dbname}"]
    if user:
        conn_args.append(f"--username={user}")

    env = os.environ.copy()
    env.pop("PGPASSWORD", None)
    qs = parse_qs(parsed.query)
    _pg_param_env = {
        "sslmode": "PGSSLMODE",
        "sslrootcert": "PGSSLROOTCERT",
        "sslcert": "PGSSLCERT",
        "sslkey": "PGSSLKEY",
        "connect_timeout": "PGCONNECT_TIMEOUT",
    }
    for param, env_key in _pg_param_env.items():
        if param in qs and qs[param]:
            env[env_key] = qs[param][0]
    pgpass_path = None
    try:
        fd, tmp_name = tempfile.mkstemp(prefix="rr_pgpass_", suffix=".conf")
        pgpass_path = Path(tmp_name)
        line = f"{_escape_pgpass(host)}:{_escape_pgpass(port)}:{_escape_pgpass(dbname)}:{_escape_pgpass(user or '*')}:{_escape_pgpass(password)}\n"
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(line)
        if os.name == "posix":
            os.chmod(pgpass_path, 0o600)
        env["PGPASSFILE"] = str(pgpass_path)
        yield env, conn_args
    finally:
        if pgpass_path is not None and pgpass_path.exists():
            pgpass_path.unlink(missing_ok=True)
