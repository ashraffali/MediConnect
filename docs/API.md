# API Contract

Base URL in local development: `http://127.0.0.1:8000`. Interactive OpenAPI docs: `/docs`. Browser requests use the Vite/Nginx `/api` proxy, which also forwards WebSocket upgrades.

Authenticated REST requests use the `gm_session` HttpOnly JWT cookie. FastAPI returns `{ "detail": "..." }` for errors; validation failures use HTTP 422. Public discovery routes return only verified pharmacies. Pharmacy mutations require an active, verified pharmacy account; administrators can manage catalog, accounts, registrations, issues, and reports.

## Routes

| Method | Path | Access | Purpose |
| --- | --- | --- | --- |
| POST | `/api/auth/register` | Public | Register a patient or pharmacy |
| POST | `/api/auth/login` | Public | Authenticate and set the HttpOnly JWT cookie |
| GET | `/api/auth/me` | Signed in | Return the current authorized user |
| POST | `/api/auth/logout` | Public | Clear the session cookie |
| GET | `/api/medicines?search=` | Public | Search catalog and pharmacy availability by normalized name, generic name, or strength |
| GET | `/api/medicines/{medicine_id}` | Public | Medicine details and current pharmacy stock |
| POST | `/api/medicines` | Admin | Add a catalog medicine (also available at `/api/admin/medicines`) |
| GET | `/api/pharmacies` | Public | List verified pharmacies |
| GET | `/api/pharmacies/nearby?lat=&lng=` | Public | Geo-indexed nearby pharmacy discovery |
| GET | `/api/pharmacies/{pharmacy_id}` | Public/owner/admin | Pharmacy details and a fresh inventory read |
| GET | `/api/inventory?medicineId=&pharmacyId=` | Public/role scoped | View verified stock or a pharmacy's own inventory |
| POST | `/api/inventory` | Verified pharmacy | Add or upsert a pharmacy/medicine stock listing |
| PATCH | `/api/inventory/{inventory_id}` | Owning pharmacy | Update quantity, price, or expiry |
| DELETE | `/api/inventory/{inventory_id}` | Owning pharmacy | Remove an unreserved listing |
| POST | `/api/requests` | Patient | Submit a reservation/availability request (alias: `/api/reservations`) |
| PATCH | `/api/reservations/{id}/status` | Owning pharmacy | Accept or reject a patient request |
| GET | `/api/admin/statistics` | Admin | Counts, demand, stock activity, and platform summary |
| GET | `/api/admin/users?role=` | Admin | List sanitized user accounts |
| PATCH | `/api/admin/pharmacies/{id}/verify` | Admin | Verify or revoke a pharmacy |
| GET | `/api/admin/report.csv` | Admin | Download inventory activity report |
| POST | `/api/issues` | Signed in | Submit a platform issue |
| GET/PATCH | `/api/admin/issues/*` | Admin | Review and update issue status |

The existing dashboard endpoint `/api/data` returns the role-scoped dashboard bootstrap payload. `/api/admin/summary` remains an alias for the admin dashboard summary.

## Medicine Search

`GET /api/medicines?search=paracetamol` uses lowercase normalized prefix indexes on medicine name, generic name, and strength; it does not scan with a case-insensitive regular expression. `include_unavailable=true` includes out-of-stock records. `sort_by=price` compares prices; the default is nearest first. `lat` and `lng` define the distance origin. The response includes both `results` (pharmacy availability rows) and `medicines` (matching catalog records).

Example result (illustrative shape; data in the local database is seeded demo data):

```json
{
  "results": [
    {
      "medicine_name": "Paracetamol",
      "strength": "500 mg",
      "pharmacy_name": "HealthPlus Pharmacy",
      "quantity": 120,
      "price": 20,
      "availability": "available",
      "last_updated": "2026-12-19T10:00:00+00:00"
    }
  ]
}
```

Each result also includes IDs, generic name, contact/address, and distance. Pharmacy detail reads query MongoDB again, so a previously displayed quantity is not treated as a reservation guarantee.

## MongoDB Indexes

Indexes are created idempotently at FastAPI startup. Existing medicine documents missing normalized fields and existing pharmacies missing GeoJSON locations are backfilled before the corresponding indexes are ensured.

| Collection | Index | Purpose |
| --- | --- | --- |
| `users` | Unique `{ email: 1 }` | Prevent duplicate account emails |
| `medicines` | `{ name_normalized: 1 }` | Name prefix lookup |
| `medicines` | `{ generic_name_normalized: 1 }` | Generic-name prefix lookup |
| `medicines` | `{ strength_normalized: 1 }` | Strength prefix lookup |
| `inventory` | Unique `{ pharmacy_id: 1, medicine_id: 1 }` | One listing per pharmacy/medicine |
| `inventory` | `{ medicine_id: 1, quantity: 1 }` | Availability filtering |
| `pharmacies` | `{ location: "2dsphere" }` | `$near` discovery with GeoJSON `[longitude, latitude]` |

## Stock Integrity And Events

`quantity` is physical stock and `reserved` is stock held by pending requests/transfers. Available stock is `max(quantity - reserved, 0)`, and expired inventory is unavailable. Reservation and transfer holds use atomic MongoDB updates. The database is the source of truth; clients must re-read authorized REST data after opening pharmacy details and after receiving an event.

WebSocket: `/api/ws`. The handshake requires a valid JWT cookie and a trusted `Origin`. Patients subscribe to medicine IDs; pharmacy sessions automatically receive their own pharmacy channel; admins receive all inventory events. Unrelated patients do not receive inventory events. Example client message:

```json
{"type":"subscribe","medicineIds":["ibuprofen"]}
```

Inventory refresh event:

```json
{"type":"data_changed","event":"inventory","medicineId":"ibuprofen","pharmacyId":"citycare","updatedAt":"2026-12-19T10:00:00+00:00"}
```

Events contain identifiers and a server timestamp, not stock as an authoritative snapshot. Clients re-fetch through REST. The current connection manager is process-local; use Redis Pub/Sub or another shared broker when running multiple FastAPI instances. The React client reconnects with bounded exponential backoff and subscribes again after reconnecting.