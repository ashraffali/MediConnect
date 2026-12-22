# MediConnect

MediConnect connects patients, verified pharmacies, and administrators around pharmacy-reported medicine availability. The React client uses a FastAPI REST API for workflow operations and WebSockets for live refresh events; MongoDB stores accounts, pharmacy profiles, inventory, reservations, notifications, issues, and activity.

## Problem And Objectives

Patients may have to visit several pharmacies because they cannot see which locations report a medicine in stock or when that information was last updated. Pharmacies also need a dependable way to manage inventory and communicate availability.

MediConnect is intended to reduce unnecessary pharmacy visits, improve availability discovery, give pharmacies digital stock tools, make inventory updates timely, coordinate patient requests, and give administrators network monitoring and reporting tools.

## Current Capabilities

- Patient registration and sign-in; brand/generic medicine search, price and distance comparison, map, stock freshness, reservations, notifications, and issue reports.
- Pharmacy registration and admin verification; inventory quantities, prices and expiry dates; reservation decisions; low-stock alerts; pharmacy-to-pharmacy stock transfers.
- Admin pharmacy and patient account management, medicine catalog management, inventory activity, reservation monitoring, demand counts, issue triage, and CSV export.
- Argon2 password hashes, signed JWTs in HttpOnly cookies, role checks, expiring-stock exclusion, and MongoDB atomic stock reservations.
- In-app notifications and WebSocket invalidation events. Optional SMTP delivery is configured through environment variables.
- The documented `/api` REST surface includes auth/me, normalized medicine search, nearby pharmacies, pharmacy details, inventory CRUD, requests, admin statistics, and sanitized user listing.

## Run In VS Code (Windows)

Prerequisites: Node.js 22+, Python 3.13+, and Docker Desktop with Compose.

1. Create a virtual environment and install backend dependencies:

   ```powershell
   py -3.13 -m venv .venv
   .venv\Scripts\Activate.ps1
   python -m pip install -r requirements.txt
   ```

2. Copy `.env.example` to `.env`. Set a private random `JWT_SECRET` before sharing the environment.

3. Start MongoDB:

   ```powershell
   docker compose up -d mongodb
   ```

4. Start the API and frontend together:

   ```powershell
   npm install
   npm run dev
   ```

5. Open <http://127.0.0.1:5173/>. FastAPI's Swagger UI is at <http://127.0.0.1:8000/docs>.

See [docs/API.md](docs/API.md) for request/response behavior and indexes, and [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for data and event flow.

Set `PYTHON` to an interpreter path if `python` does not refer to the project virtual environment. The standalone API can be started with `npm run dev:api`; the frontend alone is `npm run dev:web`.

## Demo Accounts

Demo data is seeded into an empty database when `SEED_DEMO_DATA=true`:

| Role | Email | Password |
| --- | --- | --- |
| Patient | `patient@mediconnect.test` | `Patient!2026` |
| Pharmacy | `citycare@mediconnect.test` | `Pharmacy!2026` |
| Administrator | `admin@mediconnect.test` | `MediConnect!2026` |

The seeded pharmacies, users, coordinates, stock, and prices are sample data. Do not treat them as real pharmacy availability.

## Docker

Copy `.env.example` to `.env`, set a unique `JWT_SECRET`, then run:

```powershell
docker compose up --build
```

The web app is served at <http://127.0.0.1:5173/>; Compose routes `/api` and WebSocket upgrades through Nginx to FastAPI. Stop with `docker compose down`; the named MongoDB volume persists. `docker compose down -v` deletes that database volume.

## Vercel

Vercel cannot reach the local MongoDB process or `127.0.0.1:27017`. Set these Project Environment Variables before deploying:

- `MONGO_URI=mongodb+srv://<user>:<password>@<cluster>/<database>?retryWrites=true&w=majority`
- `MONGO_DATABASE=mediconnect`
- `JWT_SECRET=<a-random-secret-of-at-least-32-characters>`
- `APP_ENV=production`
- `COOKIE_SECURE=true`
- `CORS_ORIGINS=https://<your-vercel-domain>.vercel.app`
- `SEED_DEMO_DATA=true`

Allow network access from Vercel in MongoDB Atlas. Redeploy after changing environment variables. For local development, use `MONGO_URI=mongodb://127.0.0.1:27017/mediconnect`.

## Tests

```powershell
npm test
npm run build
```

`npm test` runs Python unit and API-contract tests. The MongoDB workflow test is skipped unless `MONGO_TEST_URI` is set. Start a test MongoDB instance, then run:

```powershell
$env:MONGO_TEST_URI = "mongodb://127.0.0.1:27017"
npm test
```

The integration test creates a uniquely named temporary database and removes it afterward.

## Development Stages

1. **Foundation:** local MongoDB, configuration, account security, role authorization, and API contract. This repository now provides the initial implementation of these foundations.
2. **Core workflows:** medicine catalog, pharmacy onboarding/verification, inventory, patient search, reservations, and pharmacy decisions.
3. **Coordination:** WebSocket updates, notifications, expiry safeguards, issue reporting, and stock transfers.
4. **Hardening and release:** replica-set transactions or equivalent idempotent workflows, audit retention, rate limits, email provider, observability, backups, CI, and production deployment review.

## Security And Production Notes

- Set `APP_ENV=production`, a random `JWT_SECRET`, and `COOKIE_SECURE=true` behind HTTPS. Configure the exact trusted origins in `CORS_ORIGINS`.
- Use authenticated MongoDB connections, network restrictions, encrypted backups, managed secrets, and a replica set for production. The included Compose database is intentionally for local development.
- Pharmacy licenses and stock entries are demonstration records. Production onboarding requires jurisdiction-specific verification, and pharmacy inventory must be reconciled with each pharmacy's source-of-truth system.
- WebSocket messages contain only refresh signals; clients reload their own authorized data through the REST API.
- SMTP notifications are opt-in. Without SMTP settings, in-app notifications still work.

## Team Responsibilities

| Responsibility | Suggested owner |
| --- | --- |
| React roles, accessibility, map and API client | Frontend developer |
| FastAPI routes, validation, JWT and WebSockets | Backend developer |
| MongoDB indexes, seed data, backup and retention | Data engineer |
| Auth, authorization, stock consistency and release checks | QA/security owner |
| Pharmacy verification policy, inventory agreements and deployment sign-off | Product/operations owner |