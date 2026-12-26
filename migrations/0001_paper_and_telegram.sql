CREATE TABLE IF NOT EXISTS paper_sessions (
  id TEXT PRIMARY KEY,
  symbol TEXT NOT NULL,
  config_json TEXT NOT NULL,
  state_json TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('running', 'paused', 'stopped')),
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS paper_fills (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id TEXT NOT NULL,
  timestamp TEXT NOT NULL,
  symbol TEXT NOT NULL,
  side TEXT NOT NULL,
  quantity TEXT NOT NULL,
  price TEXT NOT NULL,
  fee TEXT NOT NULL,
  reason TEXT NOT NULL,
  FOREIGN KEY (session_id) REFERENCES paper_sessions(id)
);

CREATE INDEX IF NOT EXISTS idx_paper_fills_session_time
  ON paper_fills(session_id, timestamp);

CREATE TABLE IF NOT EXISTS telegram_updates (
  update_id TEXT PRIMARY KEY,
  processed_at TEXT NOT NULL
);
