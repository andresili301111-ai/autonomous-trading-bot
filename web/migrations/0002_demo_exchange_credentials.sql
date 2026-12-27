CREATE TABLE IF NOT EXISTS demo_exchange_credentials (
  owner_key TEXT PRIMARY KEY,
  iv TEXT NOT NULL,
  ciphertext TEXT NOT NULL,
  updated_at INTEGER NOT NULL
);
