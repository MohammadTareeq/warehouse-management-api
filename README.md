# Warehouse Management API

Django REST Framework backend for the Warehouse Management System. It provides session login, role-based access, user administration, warehouse and shuttle reads, stock operations, and occupancy reporting.

Use the [API contract](API.md) for frontend work and the [design notes](https://github.com/MohammadTareeq/warehouse-management-ui/blob/main/DESIGN.md) for the business rules and trade-offs.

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

The seed command owns three evaluation accounts. Rerunning it updates their supplied credentials and roles and reactivates them when needed. It refuses to take over an unrelated username. It inserts sample stock and history only when both are empty, and it preserves stock, movement history, and existing shuttle values on later runs.

The [hosted demo](https://warehouse-management-api-jfe2.onrender.com/login) has three accounts already provisioned.

| Role | Username |
| --- | --- |
| Admin | `demo_admin` |
| Auditor | `demo_auditor` |
| Technician | `demo_technician` |

One inactive synthetic QA account is retained because deleting it would remove its role-membership record. A stored session also references the account. The account has no usable password.

| Environment variable | Purpose |
| --- | --- |
| `SQLITE_PATH` | Local SQLite database file. SQLite defaults to `db.sqlite3` at the repository root when no database is configured. Use a `.sqlite3` extension for local files within the checkout so Git ignores them. Hosted mode rejects this setting. |
| `DATABASE_URL` | Private PostgreSQL connection URL. Outside hosted mode, a nonempty `SQLITE_PATH` overrides it. Hosted mode requires the pooled URL alongside `DATABASE_URL_UNPOOLED`. |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated hostnames. Local defaults are `127.0.0.1`, `localhost` and `[::1]`. Render supplies the hosted default. |
| `DJANGO_DEBUG` | Set to `1` for local debug output. Hosted mode keeps debug off. |
| `DJANGO_SECRET_KEY` | Django signing key. With no value, local Django generates a key per process and a restart requires signing in again. Set a stable, private value for multiple workers, persistent sessions across restarts, or HTTPS. |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | Optional comma-separated scheme and host origins for a trusted proxy that changes the upstream host. Same-origin local Vite requests use the default. |
| `DJANGO_SECURE_COOKIES` | Set to `1` when serving the application over HTTPS to mark session and CSRF cookies secure. This mode requires `DJANGO_SECRET_KEY`. |

## PostgreSQL configuration

SQLite is the evaluator default. Set `SQLITE_PATH` to a separate file for local evaluation. Outside hosted mode this setting takes precedence over PostgreSQL settings. The evaluator installs `requirements.txt`.

For a separate PostgreSQL environment, install the pinned adapter and certificate bundle using `python -m pip install -r requirements-postgres.txt`. Set `DATABASE_URL` through private process or hosting settings and leave `SQLITE_PATH` unset in that environment. The application verifies the server certificate and hostname with `sslmode=verify-full` and the bundled CA roots. It keeps a supplied `channel_binding` parameter.

Use the Neon direct endpoint for migrations and explicit demo setup. The hosted start script selects the direct endpoint with `WAREHOUSE_MIGRATION_CONNECTION=1` for the migration command, then serves web requests through the pooler. Django closes its client connection when the request finishes, and Neon reuses server connections across requests. The app disables named server-side cursors for transaction pooling. Outside hosted mode, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST`, and `POSTGRES_PORT` can configure PostgreSQL without a URL. `POSTGRES_SSLMODE` applies to loopback or Unix-socket settings. Remote hosts use certificate and hostname verification.

For PostgreSQL integration tests, use a dedicated QA PostgreSQL project and set its direct `warehouse_qa` connection URL in an isolated process. Explicitly set `WAREHOUSE_POSTGRES_QA=1`. Django creates its separate `test_warehouse_qa` database on that project. The test runner rejects demo database configurations before running the suite. Use `SQLITE_PATH` for regular evaluator tests.

The stock transaction uses a row lock on PostgreSQL and an immediate write transaction on SQLite. HTTP TLS termination and cookie forwarding are deployment checks. Run `python manage.py check --deploy` with the intended hosted configuration before exposing the service. [Neon connection pooling](https://neon.com/docs/connect/connection-pooling) · [Neon TLS guidance](https://neon.com/docs/connect/connect-securely)

## Render backend deployment

The deployment uses a Render Free Python web service on its included HTTPS hostname and Neon PostgreSQL in Singapore. The [API readiness endpoint](https://warehouse-management-api-jfe2.onrender.com/api/health/) serves a database-backed check. To reproduce the deployment, create a Python **Web Service** from `MohammadTareeq/warehouse-management-api` on `main`, leave the root directory blank, choose the **Free** instance and configure `/api/health/` as the health check path. [Render web services](https://render.com/docs/web-services) · [Render health checks](https://render.com/docs/health-checks)

| Render field | Value |
| --- | --- |
| Build Command | `bash scripts/build-render.sh` |
| Start Command | `bash scripts/start-render.sh` |

Set custom variables under the service's **Environment → Environment Variables**. Add each secret to the API service only. Render supplies the two platform variables automatically. [Render environment settings](https://render.com/docs/configure-environment-variables)

| Variable | Purpose | Sensitive | Supply |
| --- | --- | --- | --- |
| `PYTHON_VERSION` | Pins the Python runtime | No | `3.14.10` |
| `NODE_VERSION` | Optional Render override for the committed `.node-version` | No | Leave unset or match `22.22.0`. |
| `DJANGO_SECRET_KEY` | Stable key used for signed authentication state | Yes | A new random value of at least 50 characters. Keep it across deploys. |
| `DATABASE_URL` | Pooled Neon URL for API requests | Yes | Set through private Render environment settings. |
| `DATABASE_URL_UNPOOLED` | Direct Neon URL for schema migrations | Yes | Set through private Render environment settings. Use the same Neon database as the pooled URL. |
| `RENDER_EXTERNAL_HOSTNAME` | Exact API host used by default for `ALLOWED_HOSTS` | No | Render supplies it. |
| `PORT` | Port assigned to the web service | No | Render supplies it. |
| `DJANGO_ALLOWED_HOSTS` | Optional exact comma-separated hostnames to override the Render default | No | Leave unset for the default `onrender.com` host. |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | Optional exact HTTPS origins for an explicitly configured proxy | No | Leave unset for this deployment. |

The start script enables hosted settings, runs Django's deployment check, applies pending migrations using the direct connection, and then starts one Gunicorn worker with four threads on `0.0.0.0:$PORT`. A check or migration error prevents Gunicorn from starting. Render Free supports this start command and reserves the separate pre-deploy command for paid services. Startup runs migrations once before the worker starts and never seeds accounts or resets records. Keep schema changes compatible with the previous release while Render switches instances. [Render deploys and pre-deploy limits](https://render.com/docs/deploys)

Hosted settings keep debug disabled, require matching pooled and direct Neon endpoints, and verify TLS certificates and hostnames. `SQLITE_PATH` is reserved for local use. Render terminates public HTTPS and supplies `X-Forwarded-Proto`. Django redirects other HTTP paths and leaves the exact internal health probe path available to check the database. Session and CSRF cookies use Secure, HttpOnly and SameSite=Lax. Responses deny framing. HSTS is enabled for the service hostname for one day. The shared-platform host policy leaves subdomain HSTS and preload disabled, so Django's deployment check reports `security.W005` and `security.W021`. SQLite and the evaluator commands use their original local settings. [Render TLS routing](https://render.com/docs/web-services#connect-to-your-web-service) · [Django HTTPS settings](https://docs.djangoproject.com/en/5.2/ref/settings/#secure-proxy-ssl-header)

The build script fetches the full UI commit pinned in `scripts/build-render.sh` from the separate public UI repository, installs the committed lockfile with `npm ci`, and writes the production bundle to ignored `dist/`. npm and Vite run with a restricted environment that omits application credentials. Render's native Python build environment includes Node and npm. The script checks Node against `.node-version` and a failed checkout or build fails the deployment. Building the frontend uses pipeline minutes. The running instance serves built files through Django and Gunicorn. [Render native runtimes](https://render.com/docs/native-runtimes) · [Render build pipeline](https://render.com/docs/build-pipeline)

In hosted mode, Django sends the React HTML for `/`, `/login`, `/warehouse`, `/shuttle`, `/dashboard` and `/users`. HTML uses `no-store` so it points to the current release's files. Fingerprinted Vite files are immutable for one year, and the login image is cached for one hour. Unknown paths and missing assets return HTTP 404. The `/api/` namespace stays with Django, including API errors. The browser uses relative API requests and the same origin for cookies and CSRF. HTML responses report the release commits in `X-Warehouse-UI-Commit` and `X-Warehouse-API-Commit`. The latter uses Render's `RENDER_GIT_COMMIT`. To deploy a new UI release, update the UI SHA in the backend build script and redeploy the API service.

## Backend verification

```sh
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py migrate --check
python manage.py test --noinput -v 2
```

Use the virtual environment's Python when running these commands. The tests cover login and CSRF, role permissions, user administration and session revocation, validation, conflicting writes, rollback, file-backed persistence across processes, history, and repeatable seeding.

Use a separate `SQLITE_PATH` and separate disposable credentials when rehearsing the evaluator. The final backend regression suite recorded **30 passing Django tests**, with zero failures and skips. Repeat seeding and a running API restart were checked with a separate SQLite file. [Verification evidence and commands](https://github.com/MohammadTareeq/warehouse-management-ui/blob/main/docs/verification/README.md)

The backend pins Django 5.2.19 and Django REST Framework 3.18.3 in `requirements.txt`. The DRF pin includes upstream security fixes identified during dependency review. [Django](https://www.djangoproject.com/) · [DRF release notes](https://www.django-rest-framework.org/community/release-notes/#318x-series)
