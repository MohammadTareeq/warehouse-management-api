# Warehouse API contract

Send JSON with `Content-Type: application/json` for requests with a body. Use the trailing slash on each URL. Browser requests use relative `/api/` paths. Vite proxies them in development, and Django serves them directly from the frontend's HTTPS origin in production.

## Sessions and CSRF

1. Fetch `GET /api/auth/csrf/`. It returns `{"csrf_token":"…"}` and sets a CSRF cookie. The cookie is HttpOnly, so keep the returned token in memory.
2. Submit `POST /api/auth/login/` with `{"username":"…","password":"…"}` and send the token as the `X-CSRFToken` header. The browser sends the cookie and receives a session cookie.
3. On success, login returns `{"user":{…},"csrf_token":"…"}`. Use this new token for subsequent `POST` and `PATCH` requests. Django rotates the token at login.
4. After a page reload, request `GET /api/auth/me/` to restore the signed-in user and `GET /api/auth/csrf/` to obtain a token. If another tab signs in and rotates the token, fetch a fresh one before retrying a rejected request.
5. Send `POST /api/auth/logout/` with the CSRF header. A successful logout returns `204` and invalidates that browser session.

With same-origin requests the browser includes cookies by default. Password resets invalidate the affected user's existing sessions. Deactivation takes effect on the next protected request. Role changes apply on the next request. Local server restarts require signing in again when Django uses a generated process key. Account and inventory records remain in the database.

## Routes

| Method and path | Roles | Success response |
| --- | --- | --- |
| `GET /api/health/` | Public | `200` with `{"status":"ok"}` after a successful database query |
| `GET /api/auth/csrf/` | Public | `200` with a masked CSRF token |
| `POST /api/auth/login/` | Public with CSRF | `200` with the user and new CSRF token |
| `GET /api/auth/me/` | All roles | `200` with the current user |
| `POST /api/auth/logout/` | All roles | `204` |
| `GET /api/warehouse/map/` | All roles | `200` with `locations` and `occupancy` |
| `GET /api/warehouse/locations/{code}/` | All roles | `200` with one location |
| `GET /api/warehouse/pallets/{id}/` | All roles | `200` with an active pallet |
| `POST /api/warehouse/load/` | Admin, Technician | `201` with the loaded pallet |
| `POST /api/warehouse/unload/` | Admin, Technician | `204` |
| `GET /api/warehouse/shuttle/` | All roles | `200` with `identifier`, `status`, `battery_percentage` |
| `GET /api/warehouse/dashboard/` | Admin, Auditor | `200` with `occupancy`, `timezone`, `history`, `pallets` |
| `GET /api/users/` | Admin | `200` with warehouse accounts |
| `POST /api/users/` | Admin | `201` with the new account. Send `username`, `password`, and `role`. |
| `PATCH /api/users/{id}/role/` | Admin | `200` with the updated account. Send `role`. |
| `POST /api/users/{id}/password/` | Admin | `204`. Send `password`. |
| `POST /api/users/{id}/deactivate/` | Admin | `200` with the disabled account |

## Response fields and stock requests

- **User** has `id`, `username`, `role`, and `is_active`. Role values are `admin`, `auditor`, and `technician`. The create and role-change endpoints accept `auditor` or `technician`. Passwords are write-only and Django validates new passwords set through the API.
- **Pallet** has `id`, `pallet_number`, `barcode`, `product_name`, `quantity`, and `location`. IDs identify a specific load. A pallet number may be reused after its original load leaves active stock.
- **Location** has `code`, `kind`, `state`, and `pallet`. Kind is `transfer` or `storage`. State is `transfer`, `free`, or `occupied`. For a free cell or A1, `pallet` is `null`. The map returns all 25 cells in row order.
- **Occupancy** has `capacity`, `occupied`, and `free`. Capacity is 24. Each `history` item adds an ISO calendar `date`. The dashboard returns the previous seven completed days, oldest first, in UTC.
- **Load** takes `pallet_number`, `barcode`, `product_name`, `quantity`, and `destination`. The first three fields are trimmed, nonblank strings limited to 64, 128, and 200 characters respectively. Keep barcodes as strings to preserve leading zeroes. Quantity must be a JSON integer from 1 to 2,147,483,647. Active pallet numbers are case-sensitive. Destination codes are normalized to uppercase and must be existing storage cells.
- **Unload** takes `location` and the integer `pallet_id` shown on the selected cell. The ID prevents a stale selection from removing a newer pallet. Refresh the map after a successful operation or a conflict.

## Errors

| Status | Meaning |
| --- | --- |
| `400` | Missing or invalid fields, non-integer quantities, malformed JSON, A1 selection, or nonexistent storage destination |
| `401` | Invalid login credentials or a user without one active warehouse role |
| `403` | Protected request without a valid session, insufficient role, or failed CSRF verification |
| `404` | Missing detail resource or unknown managed user |
| `409` | Occupied cell, duplicate active pallet number or username, free or changed unload target, protected administrator, or a temporary competing database write |
| `503` | Database connection unavailable on the readiness route |

Field validation normally returns an object such as `{"quantity":["A valid integer is required."]}`. Other documented failures use `{"detail":"…"}`. DRF session authentication returns `403` for protected routes without a valid session. An invalid login attempt returns `401`.
