from django.core.exceptions import ImproperlyConfigured


def database_settings(base_dir, environment):
    sqlite_path = environment.get("SQLITE_PATH")
    database_url = environment.get("DATABASE_URL")
    database_name = environment.get("POSTGRES_DB")

    if sqlite_path or not (database_url or database_name):
        return {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": sqlite_path or base_dir / "db.sqlite3",
            "OPTIONS": {"transaction_mode": "IMMEDIATE", "timeout": 5},
        }

    if database_url:
        return hosted_postgres_settings(database_url)

    # The separate settings are still useful for a local PostgreSQL server.
    host = environment.get("POSTGRES_HOST", "")
    sslmode = environment.get("POSTGRES_SSLMODE", "prefer")
    options = {"sslmode": sslmode}
    if host not in ("", "localhost", "127.0.0.1", "::1"):
        options = verified_tls_options()
    return {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": database_name,
        "USER": environment.get("POSTGRES_USER", ""),
        "PASSWORD": environment.get("POSTGRES_PASSWORD", ""),
        "HOST": host,
        "PORT": environment.get("POSTGRES_PORT", ""),
        "OPTIONS": options,
    }


def verified_tls_options():
    try:
        from certifi import where
    except ImportError:
        raise ImproperlyConfigured("Install requirements-postgres.txt for PostgreSQL TLS support.") from None
    return {"sslmode": "verify-full", "sslrootcert": where(), "connect_timeout": 10}


def hosted_postgres_settings(database_url):
    if not database_url.startswith(("postgresql://", "postgres://")):
        raise ImproperlyConfigured("DATABASE_URL must be a PostgreSQL connection URL.")
    try:
        from psycopg import ProgrammingError
        from psycopg.conninfo import conninfo_to_dict
    except ImportError:
        raise ImproperlyConfigured("Install requirements-postgres.txt to use DATABASE_URL.") from None

    try:
        params = conninfo_to_dict(database_url)
    except (ProgrammingError, ValueError):
        raise ImproperlyConfigured("DATABASE_URL is not a valid PostgreSQL connection URL.") from None
    if not all(params.get(key) for key in ("dbname", "user", "password", "host")):
        raise ImproperlyConfigured("DATABASE_URL requires a database, user, password, and host.")

    options = verified_tls_options()
    if binding := params.get("channel_binding"):
        options["channel_binding"] = binding

    return {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": params["dbname"],
        "USER": params["user"],
        "PASSWORD": params["password"],
        "HOST": params["host"],
        "PORT": params.get("port", ""),
        "OPTIONS": options,
        "CONN_MAX_AGE": 0,
        "DISABLE_SERVER_SIDE_CURSORS": True,
    }
