-- Only read-only statements. Run against the marked SYNTHETIC demo database.
PRAGMA user_version;
PRAGMA integrity_check;
PRAGMA foreign_key_check;
SELECT name, sql FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name;
PRAGMA table_info(users);
PRAGMA table_info(orders);
PRAGMA foreign_key_list(sessions);
PRAGMA foreign_key_list(registry);
PRAGMA foreign_key_list(orders);
PRAGMA foreign_key_list(saved_views);
PRAGMA index_list(orders);
-- Hex is an encoding of salt/hash, not a decrypted password.
SELECT email, typeof(salt) AS salt_type, length(salt) AS salt_bytes,
       hex(salt) AS salt_hex, length(password) AS hash_bytes, hex(password) AS scrypt_hash_hex FROM users;
SELECT u.email, r.revision, count(o.number) AS orders_count
FROM users u JOIN registry r ON r.owner=u.email LEFT JOIN orders o ON o.owner=r.owner
GROUP BY u.email,r.revision ORDER BY u.email;
SELECT owner, number, position, updated_at, json_valid(payload) AS valid_json,
       json_extract(payload,'$.date') AS application_date,
       json_extract(payload,'$.customer') AS customer,
       json_extract(payload,'$.trip.stage') AS trip_status,
       json_extract(payload,'$.ledgerMargin') AS manual_margin
FROM orders ORDER BY owner,position;
-- Same application number exists independently under both owners.
SELECT owner, number, json_extract(payload,'$.customer') AS customer
FROM orders WHERE number='DEMO-001' ORDER BY owner;
-- One full document with nested route, participants and ETRN.
SELECT owner, number, payload AS full_order_json FROM orders WHERE number='DEMO-001' ORDER BY owner;
-- Sessions start empty, appear after browser login. Never expose real session material.
SELECT email, length(token) AS sha256_token_chars, length(csrf) AS csrf_chars,
       datetime(expires,'unixepoch') AS expires_utc FROM sessions;
SELECT owner,revision,payload FROM saved_views;
SELECT ip,attempts,datetime(expires,'unixepoch') AS expires_utc FROM login_attempts;
