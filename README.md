# CareWell Clinic: Backend

Django REST Framework modular monolith on PostgreSQL 16. This is **step 1** of the build order
(`Backend-Architecture.md`, section 18): project setup, Docker, CI, accounts with roles and
sign-in, audit, core.

**What works now**

| Area | Done |
|---|---|
| Sign in | Username + password for staff and patients. JWT access + refresh tokens, refresh rotation with reuse detection, logout, "remember me", lock after 10 wrong attempts (15 minutes) |
| Staff sign-up | Request access with an invite code, admin approves or rejects, then the person can sign in. Admin can never be requested |
| Roles | Role and module permissions are data (none / view / edit). Defaults match the Settings screen. Admin can change them through the API |
| Passwords | Staff and patient policies, admin reset gives a temporary password and forces a change at next sign-in |
| Users | List, change role, suspend or disable (ends their sessions). At least one active Admin always remains |
| Invite codes | Create, list, deactivate, limit uses, expire |
| Audit | Append-only (the database refuses UPDATE, DELETE and TRUNCATE). Sign-ins, approvals, role changes, resets are recorded. `GET /api/v1/audit/` for Admins |
| Core | Base model (integer id, branch, timestamps, soft delete), one error format, pagination, permission classes, health check |
| Gate rule | Every endpoint needs a valid token except sign-in, refresh, logout, staff request-access, health and the API docs |
| Ops | Dockerfile, Docker Compose (db, redis, api, worker, beat), GitLab CI (lint, tests on PostgreSQL 16, OpenAPI check, image build), Makefile |

**Not in this step:** patients, scheduling, clinical, pharmacy, billing, notifications, reports
(steps 2 to 7), patient self sign-up (needs the patients app), file storage, KHQR.

## Run it

```bash
cp .env.example .env            # then set DJANGO_SECRET_KEY and BOOTSTRAP_ADMIN_PASSWORD
make up                         # db, redis, api (http://localhost:8000), worker, beat
make bootstrap                  # first branch + Admin (asks for the password, safe to run again)
make test                       # tests inside the container
```

> The shortcuts need a file called `Makefile`. This workspace cannot write that file name, so it is saved as
> `Makefile.txt`: rename it to `Makefile` (or run the `docker compose ...` commands inside it by hand).

API docs: <http://localhost:8000/api/docs/> (Swagger) and `docs/openapi.yaml`.
Health: `GET /health/`.

Without Docker (Python 3.12+, a local PostgreSQL 16):

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements/dev.txt
export DATABASE_URL=postgres://clinic:clinic@localhost:5432/clinic
python manage.py migrate
python manage.py bootstrap --username admin
python manage.py runserver
pytest
```

## First steps with the API

```bash
# sign in
curl -s localhost:8000/api/v1/auth/login/ -H 'Content-Type: application/json' \
  -d '{"username":"admin","password":"..."}'
# -> {"access": "...", "refresh": "...", "user": {...role, permissions...}}

# make an invite code (Admin), then a new staff member asks for access with it
curl -s -X POST localhost:8000/api/v1/invite-codes/ -H "Authorization: Bearer $ACCESS" \
  -H 'Content-Type: application/json' -d '{"max_uses": 5}'
curl -s -X POST localhost:8000/api/v1/auth/staff/request-access/ -H 'Content-Type: application/json' \
  -d '{"full_name":"Chenda Lim","username":"chenda.lim","password":"Str0ng!Pass","requested_role":"nurse","invite_code":"CW-XXXX-XXXX","accept_terms":true}'
# Admin approves
curl -s -X POST localhost:8000/api/v1/staff-requests/$ID/approve/ -H "Authorization: Bearer $ACCESS" -d '{}'
```

## Languages (English and Khmer)

Error messages come back in English or Khmer. The language is, in order: the signed-in user's
`locale` (`PATCH /api/v1/auth/me/` with `{"locale": "km"}`), `?lang=km`, the `Accept-Language`
header, then English. Error `code` values never change, so a frontend can also translate by code.
Roles and branches carry `name_en` and `name_km`. Translations live in `apps/core/i18n.py`;
a message missing there is returned in English. Add new messages to that file.

## Endpoints (all under `/api/v1/`)

| Method and path | Who | Purpose |
|---|---|---|
| `POST auth/login/` | anyone | username + password (+ `remember`) |
| `POST auth/refresh/` | anyone with a refresh token | new tokens, old refresh token is revoked |
| `POST auth/logout/` | anyone | revoke a refresh token |
| `GET, PATCH auth/me/` | signed in | profile, role, permissions, `must_change_password`; `locale` can be changed |
| `POST auth/password/change/` | signed in | needs the old password, returns new tokens |
| `POST auth/staff/request-access/` | anyone | staff sign-up with invite code |
| `GET staff-requests/?status=` | Settings view | list sign-up requests |
| `POST staff-requests/{id}/approve/` `/reject/` | Settings edit | approve (optionally with another role) or reject |
| `GET users/`, `GET, PATCH users/{id}/` | Settings view / edit | list, change role or status |
| `POST users/{id}/reset-password/` | Settings edit | temporary password, shown once |
| `GET roles/`, `GET, PUT roles/{code}/permissions/` | Settings view / edit | read and change the permission matrix |
| `GET, POST invite-codes/`, `PATCH invite-codes/{id}/` | Settings view / edit | invite codes |
| `GET audit/` | Settings view | audit trail (filters: action, object_type, object_id, actor, patient, from, to) |
| `GET /health/` | anyone | liveness and database check |

Errors always look like `{"error": {"code": "...", "message": "...", "details": {...}}}`.

## How it is organised

```
config/            settings (base, local, production, test), urls, celery, wsgi/asgi
apps/core/         Branch, BaseModel (integer id, branch, timestamps, soft delete), errors, pagination, permissions
apps/accounts/     models, services (business rules), serializers, views, selectors, password policy
apps/audit/        AuditLog model, record() service, read-only API, append-only trigger migration
docker/            Dockerfile, entrypoint
docs/openapi.yaml  exported API description (make schema)
```

Each app follows the same shape: thin views call `services.py` (writes and rules) and
`selectors.py` (reads). Add the next module (for example `patients`) the same way.

**Permissions in code**

```python
from apps.core.permissions import module_permission


class PatientListView(generics.ListAPIView):
    permission_classes = [module_permission("patient_records")]  # view for GET, edit for the rest
```

Views that set their own `permission_classes` use `module_permission`, which keeps the
"change your temporary password first" gate. Views that keep the default are also gated.

**Auditing**: call `audit.services.record("patient.view", request=request, obj=patient,
patient_id=patient.id)` in the same transaction as the change. Never put passwords, tokens
or national IDs in `changes`.

## Differences from `ERD/schema.sql`

`schema.sql` is the design reference. The Django models create the same tables and rules, with
these deliberate differences:

* **Username and email are stored lowercase** (a check constraint enforces it) instead of using
  the `citext` type, because `CIText` fields are deprecated in Django 5.2.
* **`role_permission` has its own `id`** (plus a unique `(role, module)`) because Django models
  want a single-column primary key.
* Only the accounts, audit and core tables exist so far. The other tables come with their apps.
* `staff_profile.photo_file_id` and the file storage table come with the files module.

## Decisions to know about

* **Sign-in errors do not reveal whether a username exists** (same message, same timing work).
* **`ServiceError` does not roll the request back**, so a failed sign-in still saves the failed
  attempt counter. Services validate before they write.
* **Refresh reuse = theft:** using an already-used refresh token revokes every session of
  that user.
* **Rate limits:** 5 sign-in attempts per minute and 5 sign-ups per hour per IP. In production
  nginx must pass `X-Forwarded-For` (`NUM_PROXIES = 1`).
* **Password reset is done by people** (no OTP, SMS or email in this first step).

## Not checked yet

* The Docker image and the Compose stack were **not built or run** (no Docker daemon was
  available when this was written). The same code was run under gunicorn with the production
  settings against PostgreSQL 16, and the YAML files were parsed, but run `make up` once on
  your machine and tell me if anything fails.
* The GitLab pipeline has not run on your GitLab. Check that the runner can use `docker:dind`.
* Tests were run on Python 3.13; the Docker image and CI use Python 3.12.
