# CLAUDE.md — SERIMA (Governance Platform)

## Project Overview

NIS2 incident notification and governance platform for NC3-LU. Django monolith with four apps:
- `governanceplatform/` — core: users, auth, regulated entities, sectors, regulations
- `incidents/` — incident workflow, notifications, PDF reports
- `securityobjectives/` — operator declarations against a regulator's framework, and the review cycle
- `reporting/` — report projects, MONARC risk-analysis import, DOCX/PDF report generation

Every module, `incidents/` included, is gated by the `Functionality` model, and having the app installed is not enough. The functionality must be active (`Functionality.is_active`, the on/off switch that keeps roles and regulators), then:

1. **By role.** `Functionality.roles` lists the groups that may use the module, chosen by the platform administrator from `FUNCTIONALITY_ELIGIBLE_ROLES` in `governanceplatform/globals.py`. A new functionality has no roles.
2. **By regulator.** Regulator users also need the functionality on their regulator (`Regulator.functionalities`), except for `INSTANCE_WIDE_FUNCTIONALITIES` (incident notification), which are on or off for the whole instance. Operators need only their role. Observers can use incident notification only.

`User.get_module_permissions()` implements both steps, and the middleware (`CheckFunctionalityAccessMiddleware`), the admin (`FunctionalityMixin`), the menu (`context_processors.user_modules`) and the API (`User.get_api_modules()`) all call it. The middleware gates every module listed in `FUNCTIONALITIES`, so a module whose row is missing stays closed. The `incidents` row is created by migration `0077_functionality_activation`. `RestrictViewsMiddleware` also blocks each role-module pair left out of `FUNCTIONALITY_ELIGIBLE_ROLES`, so the two must change together.

## Tech Stack

| Layer | Technology | Version |
|-------|-----------|---------|
| Language | Python | >=3.14,<4 |
| Framework | Django | >=6.0,<7 |
| Database | PostgreSQL | 18 (CI) |
| Package manager | Poetry | — |
| Translations | django-parler | >=2.4,<3 |
| Auth | django-otp + two-factor-auth | >=1.1.6,<2 / >=1.15.5,<2 |
| API | Django REST Framework + drf-spectacular | 3.17 (transitive) / >=0.30.0,<0.31 |
| Async tasks | Celery + Redis | >=5.5.1,<6 / >=8.0.0,<9 |
| PDF generation | WeasyPrint | >=70.0,<71 |
| Charts | Plotly + Kaleido | >=7.0.0,<8 / >=1.2.0,<2 |
| DOCX generation | docxtpl + python-docx | >=0.20.2,<0.21 / >=1.2.0,<2 |
| Admin import/export | django-import-export-extensions | >=1.10.0,<2 |
| Colour fields | django-colorfield | >=0.14.0,<0.15 |
| Frontend | Bootstrap 5 + bootstrap-icons | ^5.3.8 / ^1.13.1 |
| JS build | Node.js + npm | 24.x / 11.x |
| Lint & format | ruff | ^0.17.5 |
| Type checking | mypy | ^2.4.1 |
| Testing | pytest-django | ^4.14.0 |

Kaleido renders Plotly charts to static images for the generated reports. Kaleido 1.x does not bundle a browser: it drives a Chrome that must be installed separately, with `plotly_get_chrome -y` (run as the user the Celery worker runs as; the Docker image does it at build time), plus Chrome's system libraries. It is the heaviest runtime dependency, and the reason `KALEIDO_CONCURRENCY_PER_WORKER` exists to cap how many renders a Celery worker runs at once.

## Build & Run

```bash
# Install dependencies
poetry install

# Dev server (requires config.py — copy from config_dev.py as starting point)
python manage.py runserver

# Or use the Makefile shortcuts
make run          # dev server
make migrate      # apply migrations
make migration    # create new migrations
make superuser    # create admin user
make permissions  # update_group_permissions — sync GROUP_PERMISSIONS to the groups
make update       # install deps + collectstatic + compilemessages + migrate + update_group_permissions
```

## Configuration

Config is loaded from `governanceplatform/config.py` (not in repo).
In CI and dev, `governanceplatform/config_dev.py` is used as fallback.

**Required config values** (the app exits or fails to import without them): `SECRET_KEY`, `HASH_KEY`, `DEBUG`, `LOGGING`, `LOG_DIRECTORY`, `DATABASES`, `ALLOWED_HOSTS`, `PUBLIC_URL`, `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_SENDER`, `REGULATOR_CONTACT`, `SITE_NAME`, `COOKIEBANNER`, `MAX_PRELIMINARY_NOTIFICATION_PER_DAY_PER_USER`, `SESSION_COOKIE_AGE`, `LANGUAGE_CODE`, `TIME_ZONE`, `LANGUAGES`, `PARLER_LANGUAGES`, `PARLER_DEFAULT_LANGUAGE_CODE`.

**Optional values.** `settings.py` catches `AttributeError` for each of these and applies a default, so an older `config.py` still boots: `PRIVATE_FILES_ROOT` (where generated reports, admin import/export files and background-task working files are written; its former name `PATH_FOR_REPORTING_PDF` is still read, with a deprecation warning, by `tools.get_private_files_root`), `SECURITY_OBJECTIVE_RETENTION_TIME_IN_DAY` (1825), `KALEIDO_CONCURRENCY_PER_WORKER` (1), `INCIDENT_RETENTION_TIME_IN_DAY` (1825), `TERMS_ACCEPTANCE_TIME_IN_DAYS` (365), `LOG_RETENTION_TIME_IN_DAY` (365), `CELERY_BROKER_URL` / `CELERY_RESULT_BACKEND` (`redis://localhost:6379/0` and `/1`), `API_ENABLED` (False).

## Testing

```bash
# Run all tests
poetry run pytest

# Run with output
poetry run pytest -v

# Run specific app
poetry run pytest governanceplatform/tests/
poetry run pytest incidents/tests/
poetry run pytest securityobjectives/tests/
poetry run pytest reporting/tests/

# Run with HTML report
poetry run pytest --html=../report.html --self-contained-html
```

Test configuration lives in `pytest.ini` (not `pyproject.toml`). Its `addopts` are always applied:

```ini
addopts = --create-db --cov=governanceplatform --cov=incidents --cov=securityobjectives --cov=reporting --cov-report=term-missing
```

So every run recreates the test database and writes a `.coverage` file into the repo root. Set `COVERAGE_FILE` to a path outside the repo, or delete `.coverage` afterwards, to keep the working tree clean.

Tests require a running PostgreSQL instance matching the config. In CI, `DJANGO_CI=True` env var triggers `config_dev.py` automatically.

Test files: `<app>/tests/test_*.py` in each of the four apps.
Root `conftest.py` provides: `client`, `otp_client` fixtures, and `import_from_json` / `get_or_create_related` helpers used across tests.

### Testing philosophy

- Write tests before or alongside new code; don't leave coverage as an afterthought.
- Target 80 %+ line coverage on new code paths.
- Test **behaviours**, not implementation details — assert what the system does, not how.
- Avoid mocking the database. Integration tests that hit a real PostgreSQL instance catch regressions that pure mock-based tests miss.
- One test per logical scenario. Prefer many focused tests over one large test with multiple assertions.
- Use `pytest.mark.django_db` and the provided fixtures (`client`, `otp_client`) rather than rolling your own setup.

## Project Structure

```
governanceplatform/   Core app — users, auth, settings, admin site
  models.py           TranslatableModel subclasses (Sector, Regulator, Regulation…)
  settings.py         Main Django settings (reads from config.py)
  config_dev.py       Dev/CI fallback configuration
  admin.py            Custom admin site registration
  views.py            Auth + account views
  middleware.py       OTP enforcement, terms acceptance
  migrations/         65 database migrations

incidents/            Incident app — forms, workflow, PDF, email
  models.py           TranslatableModel subclasses (Impact, Question, Workflow…)
  views.py            Incident CRUD and notification workflows
  admin.py            Admin configuration for incident models
  migrations/

securityobjectives/   Security objectives app — declarations and regulator review
  models.py           Standard, Domain, SecurityObjective, SecurityMeasure, StandardAnswer…
  views.py            Declaration workflow, submit/review, Excel import, PDF download
  globals.py          Review statuses, `SO_` reference prefix, sortable fields
  tasks.py            Celery tasks
  migrations/         43 migrations

reporting/            Reporting app — report projects and document generation
  models.py           Project, RiskData, Observation, Template, GeneratedReport…
  views.py            Project CRUD, dashboard, generation status, recommendations
  import_risk_analysis.py  MONARC JSON validation and import
  tasks.py            Celery report generation
  migrations/         23 migrations

docker/               Docker + docker-compose files
docs/                 Sphinx documentation
locale/               .po translation files (fr, nl, de — en is the source language)
templates/            HTML templates (base, registration, incidents…)
theme/                Separate git clone, gitignored from this repo — see below
```

### Observer connectors

`governanceplatform/connectors/` holds the observer connectors (RT, webhook, GPG-encrypted JSON), merged into `dev` on 2026-11-06 (`ab436189`). Each connector class registers itself in `registry.py`; `ObserverConnector` (`governanceplatform/models.py`) stores its type, config and Fernet-encrypted secret. `incidents/email.py` → `dispatch_observer_notifications` creates a `ConnectorDelivery` per active connector, and the Celery task `incidents/scripts/connector_delivery.py` sends it, with retries on `TransientDeliveryError`. A connector with `transmits_incident_payload = True` (webhook, GPG JSON) sends the full incident payload (`payload.py`), and each successful delivery writes `TRANSMIT` entries to the incident's `LogReportRead`, hidden from operators.

`reporting/` and `securityobjectives/` merged into `dev` on 2026-09-18 (PR #880); no module lives off `dev` any more.

## Frontend (theme repo)

**All frontend code (templates, static assets, CSS/JS, theme-level translations) lives in a separate repo checked out at `theme/`.** It is a standalone git clone (not a submodule) and is gitignored from the main `serima` repo — changes made inside `theme/` must be committed and pushed from within that directory, not from `serima`.

- Remotes: `origin` → `informed-governance-project/default-theme` (upstream default theme), `serimabe-theme` → `informed-governance-project/serimabe-theme` (NC3/SERIMA-specific fork)
- Working branch there is typically `dev`
- Contains its own `templates/`, `static/`, `locale/`, `docker/`, and `globals.py`
- **CI pins a theme branch.** `.github/workflows/pytest.yml` checks out `default-theme` at a fixed `ref:`, and each serima branch points at its counterpart — `dev` → theme `dev`, `reporting` → theme `reporting`. A frontend change lands in two repos, and merging a serima branch without fixing that `ref:` silently leaves CI building against the wrong theme.

When a task touches UI/frontend (templates, CSS, JS, static assets), check `theme/` first — it likely overrides or supplies the actual rendered templates rather than `serima/templates/`.

## Translations (django-parler)

Almost all domain models inherit from `parler.models.TranslatableModel` with a `translations = TranslatedFields(...)` attribute. Supported languages: `en`, `fr`, `nl`, `de`.

```python
from parler.models import TranslatableModel, TranslatedFields


class MyModel(TranslatableModel):
    translations = TranslatedFields(name=models.CharField(max_length=100))
```

When writing fixtures or test data, always call `obj.set_current_language("en")` before setting translated fields. The `import_from_json` helper in `conftest.py` handles this automatically.

To regenerate `.po` files:
```bash
make generatepot   # runs makemessages -a --keep-pot
python manage.py compilemessages
```

## API

The opt-in read-only API lives in `governanceplatform/api/` and uses DRF and drf-spectacular.
`API_ENABLED` defaults to False. When enabled, `/api/v1/` exposes the key owner, incidents,
latest security-objective declarations and reporting projects; `/api/openapi.yaml` and
`/api/docs/` serve public documentation. See `docs/technical/api.rst` for fields and scope.

`API_ENABLED` is only the master switch. Per module, `APIModuleAccess` (admin: **API access**) lists
the roles allowed to read it through the API, chosen from `API_ELIGIBLE_ROLES` in
`governanceplatform/globals.py`. `User.get_api_modules()` returns the granted modules the user also
reaches on the web (incidents, plus `get_module_permissions()`), so the API never widens web access.
Each viewset declares its `module`; `ReadOnlyAPIUser` checks it against `get_api_modules()`.

Authentication accepts personal bearer keys only. `APIKey` stores SHA-256 digests of
256-bit random secrets, expiry and revocation. Users manage their own keys through
`/account/api-keys/` after login/OTP and password confirmation. Never expose stored digests
or full keys outside the one-time creation response. API requests enforce account/terms,
module and organization/sector permissions themselves, without browser interstitials.
No API endpoint may write application records. Project API references are opaque UUIDs;
incidents and declarations use their existing references. Review comments are not serialized,
and operator declaration statuses must continue hiding in-progress regulator verdicts.

```bash
poetry run python manage.py spectacular --file /tmp/openapi.yaml --validate
poetry run pytest governanceplatform/tests/test_api.py
```

## Conventions

- **Commit style**: `type: description` (feat, fix, refactor, docs, test, chore) or `[APP]Message`, optionally with a sub-level tag: `[APP][sub-area]Message` (e.g. `[NI][views]`, `[NI][forms]`)
  - `[NI]` — incident notification changes (`incidents/` folder)
  - `[GOV]` — governance changes (`governanceplatform/` folder)
  - `[SO]` — security objectives changes (`securityobjectives/` folder)
  - `[RG]` — reporting changes (`reporting/` folder)
  - `[Observer]` — observer connector changes (`governanceplatform/connectors/`); `[GOV][Connectors]` is also used
- **Branch naming**: `feat/`, `fix/`, `test/`, `review/`, descriptive kebab-case
- **Main branch**: `main`
- **Target branch for PRs**: `dev` — open all pull requests against `dev`, not `main`. `main` is updated only via releases.
- **Python style**: ruff format (`[tool.ruff]` in pyproject.toml — line length 140, target `py314`, `migrations/` excluded)
- **Linting**: ruff (`[tool.ruff.lint]` — includes import sorting via `I`, so no separate isort step). `ICN` enforces conventional import aliases: write `import datetime as dt`, not `import datetime`

```bash
poetry run ruff check --fix .   # lint + autofix, includes import sorting
poetry run ruff format .        # format
```

Both run automatically via pre-commit (`.pre-commit-config.yaml`) and are enforced in CI by `codeql.yml`, which runs `ruff check .` and `ruff format --check .`.

```bash
poetry run pre-commit run --all-files
```

### Code style principles

- **No speculative code.** Don't add features, fallbacks, or abstractions beyond what the task requires. A bug fix doesn't need surrounding cleanup.
- **No defensive validation for impossibilities.** Only validate at system boundaries (user input, external APIs). Trust Django's ORM and framework guarantees internally.
- **Comments explain WHY, never WHAT.** Well-named identifiers already document what the code does. Add a comment only when there is a hidden constraint, a subtle invariant, or a known bug workaround. Remove any comment that restates the code.
- **Prefer editing existing files** to creating new ones. Don't duplicate logic; extend what already exists.
- **Errors must surface.** Never swallow exceptions silently (`except: pass`). Let Django's error handling and Celery's retry mechanisms propagate failures where they can be logged and acted upon.
- **Type hints on new public functions.** Python 3.14 supports full PEP 604 union types (`X | Y`). Use them.

## Database & ORM

- **Always use the ORM** over raw SQL. Raw `cursor.execute` is only acceptable in migrations where the ORM is not yet available — and even there, prefer `RunPython` with ORM calls when possible.
- **Avoid N+1 queries.** Use `select_related` for ForeignKey/OneToOne traversals and `prefetch_related` for ManyToMany/reverse FK sets.
- **Add database indexes** for any field used in `filter()`, `order_by()`, or a JOIN predicate that isn't already indexed.
- **Migrations are append-only.** Never edit a committed migration. Create a new one.
- **Data migrations** must be reversible where feasible. Provide both `forwards` and `backwards` functions.
- **Check the screenshot fixture with every new migration.** `make screenshots-fixture` runs the migrations on an empty database and loads `docs/screenshots/fixture.json` afterwards, so a data migration's backfill never reaches the fixture's records. If the migration adds a field that code relies on (a filter, a required value) or populates existing rows, set that field on the affected records of `fixture.json` too. Otherwise the screens come up empty and the screenshot capture fails. Example: `securityobjectives` 0052 filled `LogStandardAnswer.group`, but the fixture's log entries loaded without it, and every access log showed "No entries".

```python
# Good — ORM, avoids N+1
incidents = Incident.objects.select_related("company").prefetch_related("impacts")

# Avoid — raw SQL in application code
cursor.execute("SELECT * FROM incidents_incident WHERE company_id = %s", [cid])
```

## Security

This application handles sensitive incident data subject to NIS2 regulations. Security is not optional.

- **Input validation at every boundary.** Forms, API serializers, and management commands all receive untrusted data. Validate and sanitize before use.
- **Never expose internal identifiers** (primary keys, session tokens) in URLs or responses unless explicitly required. Use opaque slugs or UUIDs where possible.
- **CSRF, XSS, SQL injection** — rely on Django's built-in protections; don't bypass them. Never mark user-supplied content `safe` in templates without sanitisation.
- **No secrets in code or logs.** `SECRET_KEY`, credentials, and API tokens live in `config.py` only. If a secret appears in a diff, rotate it immediately.
- **Least-privilege queries.** Views should fetch only the objects the authenticated user is permitted to see. Always scope querysets by the request user's organisation/role.
- **2FA enforcement** is handled by `middleware.py`. Do not add views that bypass `OTPRequiredMixin` or the OTP middleware without an explicit sign-off.

## Performance

- Measure before optimising.
- Prefer database-level aggregation (`annotate`, `aggregate`) over Python-level loops on large querysets.
- Celery tasks exist for anything slow: PDF generation (WeasyPrint), email dispatch, heavy report queries. Don't do these synchronously in a request/response cycle.
- Cache translated strings and expensive lookups at the view layer; `django-parler` translations hit the DB per language per object if not batched.

## Accessibility

Templates use Bootstrap 5. When adding or modifying UI components:

- Use semantic HTML elements (`<button>`, `<nav>`, `<main>`, `<section>`) rather than `<div>` with click handlers.
- Every interactive element must be keyboard-reachable and have a visible focus style.
- Form inputs must have associated `<label>` elements (not just placeholders).
- Error messages must be programmatically associated with their field (`aria-describedby` or Django form error rendering).
- Images require descriptive `alt` text; decorative images use `alt=""`.

## Common Tasks

| I want to… | Look at… |
|------------|---------|
| Add a translatable model | `governanceplatform/models.py` — mirror existing `TranslatableModel` pattern |
| Add an admin view | the `admin.py` of the app concerned |
| Add an API endpoint | `governanceplatform/api/` — keep it read-only and scope every queryset |
| Add a test | Mirror the files in `<app>/tests/` |
| Update config defaults | `governanceplatform/config_dev.py` |
| Change middleware order | `governanceplatform/settings.py` → `MIDDLEWARE` list |
| Add a Celery task | the `tasks.py` of the app concerned |
| Gate a feature per role and regulator | `governanceplatform/globals.py` → `FUNCTIONALITIES` and `FUNCTIONALITY_ELIGIBLE_ROLES`, checked by `User.get_module_permissions()`; keep `RestrictViewsMiddleware` in step |
| Change group permissions | `governanceplatform/permissions.py` → `GROUP_PERMISSIONS`, then run `make permissions` (`manage.py update_group_permissions`) |
| Generate model diagram | `make models` |

## Changelog

`CHANGELOG.md` lives at the repo root and follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) format.

**Every PR that ships user-facing changes must include a `CHANGELOG.md` update.**

Rules:
- Add entries under `## [Unreleased]` — never edit a released version's section.
- Use the correct category: `Added` (new feature), `Changed` (behaviour change), `Fixed` (bug fix).
- Reference the GitHub issue number where one exists, e.g. `Fixed: foo bar (#123)`.
- When a version is released, rename `[Unreleased]` to `[X.Y.Z] - YYYY-MM-DD` and add a fresh empty `[Unreleased]` block above it. Also add the comparison link at the bottom of the file.
- Omit pure chore entries (dependency bumps, translation updates, theme submodule bumps) unless they affect end-users.

## Documentation

The user guide lives in `docs/` (Sphinx, reStructuredText), one folder per module: `getting-started/`, `incident-notification/`, `security-objectives/`, `reporting/`, `administration/`, `technical/`.

**For every new feature or behaviour change, check the docs.** Search `docs/` for the pages that describe the behaviour you touched (statuses, who sees what, buttons, filters, emails, settings) and update them in the same PR as the code. A page that now states something false is worse than a missing one. Look at both roles' pages: a change to what operators see is usually also described in the regulator's guide, and the reverse.

```bash
poetry run sphinx-build -q -b html docs /tmp/docs-build   # must build without warnings
```

Screenshots are not edited by hand: `docs/screenshots/shots.toml` defines them and `make screenshots` regenerates them (see `docs/screenshots/README.md`). When a change alters a screen shown in the docs, say which shots need regenerating.

## CI/CD

GitHub Actions workflows:
- `pytest.yml` — runs tests on push/PR against PostgreSQL service container
- `docker-ghcr.yml` — builds and pushes Docker image to ghcr.io
- `codeql.yml` — static security analysis (Python + JavaScript), plus Django deploy checks, pip-audit, `ruff check`, `ruff format --check` and mypy
- `pythonapp.yml` — additional Python checks

**Never bypass CI.** If a check fails, fix the root cause — don't skip hooks (`--no-verify`) or force-push over a failing status. A green CI pipeline is the minimum bar for merging.
