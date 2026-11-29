# Warehouse Management API

Django REST Framework backend for the Warehouse Management System. It provides session login, role-based access, user administration, warehouse and shuttle reads, stock operations, and occupancy reporting.

Use the [API contract](API.md) for frontend work and the [design notes](../warehouse-management-ui/DESIGN.md) for the business rules and trade-offs.

## Local setup

Use Python 3.14. The local evaluator rehearsal uses Python 3.14.10. Run these commands from the API repository root. On Windows PowerShell, call the virtual environment's Python directly.

Set the six demo environment variables before running `seed_demo`. The evaluator supplies them. For a manual run, replace the placeholders in the example below with disposable local values in the same terminal. `.env.example` lists the variables for shells or runners that load environment files. Django reads the exported values.

```powershell
$env:EVAL_ADMIN_USERNAME = '<admin-username>'
$env:EVAL_ADMIN_PASSWORD = '<disposable-admin-password>'
$env:EVAL_AUDITOR_USERNAME = '<auditor-username>'
$env:EVAL_AUDITOR_PASSWORD = '<disposable-auditor-password>'
$env:EVAL_TECHNICIAN_USERNAME = '<technician-username>'
$env:EVAL_TECHNICIAN_PASSWORD = '<disposable-technician-password>'
```

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe manage.py migrate --noinput
.\.venv\Scripts\python.exe manage.py seed_demo
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000 --noreload
```

If PowerShell still resolves `python` to the Windows app alias after installing Python, create the environment with `& "$env:LOCALAPPDATA\Programs\Python\Python314\python.exe" -m venv .venv` for the standard per-user install. Use the actual installer location if you chose a different one.

On Linux or macOS, use `.venv/bin/python` for the same commands. With the virtual environment active, use `python manage.py migrate --noinput`, `python manage.py seed_demo`, and `python manage.py runserver 127.0.0.1:8000 --noreload`.

Once the server starts, `GET http://127.0.0.1:8000/api/health/` should return `{"status":"ok"}`. The evaluator runs `seed_demo` after migrations and uses that readiness route.

The seed command owns three demo accounts. Rerunning it updates their supplied credentials and roles and reactivates them when needed. It refuses to take over an unrelated username. It inserts sample stock and history only when both are empty, and it preserves stock, movement history, and existing shuttle values on later runs. The hosted demo usernames will be `demo_admin`, `demo_auditor`, and `demo_technician`.

| Environment variable | Purpose |
| --- | --- |
| `SQLITE_PATH` | SQLite database file path. Defaults to `db.sqlite3` at the repository root. Use a `.sqlite3` extension for a local file within the checkout so Git ignores it. |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated hostnames. Defaults to `127.0.0.1`, `localhost` and `[::1]`. |
| `DJANGO_DEBUG` | Set to `1` for local debug output. Defaults to off. |
| `DJANGO_SECRET_KEY` | Django signing key. With no value, local Django generates a key per process and a restart requires signing in again. Set a stable, private value for multiple workers, persistent sessions across restarts, or HTTPS. |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | Optional comma-separated scheme and host origins for a trusted proxy that changes the upstream host. Same-origin local Vite requests use the default. |
| `DJANGO_SECURE_COOKIES` | Set to `1` when serving the application over HTTPS to mark session and CSRF cookies secure. This mode requires `DJANGO_SECRET_KEY`. |

## PostgreSQL configuration

For a separate PostgreSQL environment, install the Psycopg 3 adapter and set `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, and `POSTGRES_HOST`. `POSTGRES_PORT` and `POSTGRES_SSLMODE` are optional. Set the SSL mode according to the provider. `SQLITE_PATH` takes precedence for evaluation.

The stock transaction uses a row lock on PostgreSQL and an immediate write transaction on SQLite. Evaluation uses SQLite. Hosted PostgreSQL migrations, concurrency, TLS termination, and cookie forwarding remain for deployment. Run `python manage.py check --deploy` with the intended hosted configuration before exposing the service.

## Backend verification

```sh
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py migrate --check
python manage.py test --noinput -v 2
```

Use the virtual environment's Python when running these commands. The tests cover login and CSRF, role permissions, user administration and session revocation, validation, conflicting writes, rollback, file-backed persistence across processes, history, and repeatable seeding.

Use a separate `SQLITE_PATH` and separate disposable credentials when rehearsing the evaluator. Phase 5 recorded 22 passing tests with zero failures and skips. Repeat seeding and a running API restart were checked with a separate SQLite file.

The backend pins Django 5.2.19 and Django REST Framework 3.18.3 in `requirements.txt`. The DRF pin includes the upstream security fixes identified during Phase 5. [Django](https://www.djangoproject.com/) · [DRF release notes](https://www.django-rest-framework.org/community/release-notes/#318x-series)
