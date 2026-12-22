# Architecture

```mermaid
flowchart LR
  Patient[Patient React dashboard]
  Pharmacy[Pharmacy React dashboard]
  Admin[Admin React dashboard]
  Gateway[Nginx / Vite proxy]
  API[FastAPI service]
  Mongo[(MongoDB)]
  Maps[OpenStreetMap tiles]
  SMTP[Optional SMTP provider]

  Patient --> Gateway
  Pharmacy --> Gateway
  Admin --> Gateway
  Gateway -->|HTTPS REST + WebSocket| API
  API --> Mongo
  API -->|Map tile requests from browser| Maps
  API -. optional email .-> SMTP
```

## Persistence Model

MongoDB collections: `users`, `pharmacies`, `medicines`, `inventory`, `reservations`, `transfers`, `notifications`, `issues`, and `activity`. Inventory uses one document per pharmacy/medicine pair with a unique compound index. `quantity` is physical stock and `reserved` is the pending quantity held for patients or transfers; public availability is `max(quantity - reserved, 0)`, except expired batches are not available.

Startup ensures a unique user-email index, normalized medicine name/generic/strength prefix indexes, a unique pharmacy/medicine inventory index, and a pharmacy GeoJSON `2dsphere` index. Existing records missing normalized search fields or GeoJSON points are backfilled before indexes are ensured. Pharmacy coordinates are stored as `[longitude, latitude]` in GeoJSON.

## Request And Event Flow

1. The browser sends REST requests with an HttpOnly JWT cookie. FastAPI validates the user and role on protected operations.
2. The API validates stock, reserves inventory atomically in MongoDB, writes the related workflow record, and records audit activity.
3. WebSocket subscribers receive a refresh-only event scoped to the medicine they follow, their own pharmacy channel, or the administrator feed. Clients then reload only the records their session is authorized to see.
4. Notification documents are persisted. SMTP delivery is attempted only when configured and does not replace the in-app inbox.

## API Groups

- `/api/auth/*`: registration, sign-in and sign-out.
- `/api/data`, `/api/notifications/*`: role-scoped dashboard data and inbox.
- `/api/reservations/*`, `/api/transfers/*`, `/api/inventory`: patient and pharmacy workflows.
- `/api/issues`, `/api/admin/issues/*`: report submission and administrator triage.
- `/api/admin/*`: verification, account status, reports and CSV export.
- `/api/ws`: live invalidation events; `/docs` exposes the REST OpenAPI schema.

## Release Gates

- Unit, API-contract and Mongo-backed workflow tests pass.
- WebSocket authentication, trusted origins, medicine subscriptions, cookie security, CORS, stock reservation races and retry/idempotency behavior are reviewed.
- Use a shared Redis Pub/Sub adapter before deploying more than one FastAPI instance; the included connection manager is process-local.
- MongoDB backup/restore and retention policies are tested.
- Pharmacy verification and inventory-source integration are approved by operations and legal/compliance reviewers.