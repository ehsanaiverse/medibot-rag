"""Guard: the eval may only ever talk to a Postgres on this machine."""

from sqlalchemy.engine import make_url

LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
# libpq lets these query parameters override the host in the URL.
_HOST_OVERRIDES = frozenset({"host", "hostaddr", "service"})


def ensure_local_database_url(url: str) -> str:
    """Return `url` unchanged if it is a local Postgres, else raise ValueError."""
    try:
        parsed = make_url(url)
    except Exception as exc:
        raise ValueError("database URL could not be parsed") from exc
    if not parsed.drivername.startswith("postgresql"):
        raise ValueError(
            f"the eval needs Postgres + pgvector, not {parsed.drivername!r}"
        )
    host = (parsed.host or "").lower()
    if host not in LOCAL_HOSTS:
        raise ValueError(
            f"refusing non-local database host {host or '(none)'!r}; "
            "the eval only runs against Postgres on localhost "
            "(backend/docker-compose.yml)"
        )
    overridden = _HOST_OVERRIDES & {key.lower() for key in parsed.query}
    if overridden:
        raise ValueError(
            f"refusing URL parameter(s) {sorted(overridden)} that can redirect the connection"
        )
    return url


def describe_database_url(url: str) -> str:
    """host:port/database as the eval will see it, never the password."""
    parsed = make_url(url)
    return f"{parsed.host}:{parsed.port or 5432}/{parsed.database}"
