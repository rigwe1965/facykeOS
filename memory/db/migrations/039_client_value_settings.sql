-- Proof of value: per-client assumptions used to turn finished work into an ESTIMATE of time saved, shown in the client report.
-- One new table, nothing existing is changed. Dropping it removes the feature.
CREATE TABLE IF NOT EXISTS client_value_settings (
    namespace           TEXT PRIMARY KEY,
    enabled             INTEGER NOT NULL DEFAULT 0,   -- 0 until an admin sets the assumptions for this client
    minutes_per_task    INTEGER NOT NULL DEFAULT 15,  -- minutes a person would have spent on one finished agent task
    minutes_per_routine INTEGER NOT NULL DEFAULT 10,  -- minutes a person would have spent on one finished scheduled routine run
    hourly_rate         INTEGER NOT NULL DEFAULT 0,   -- whole currency units per hour; 0 = show hours only, no money value
    currency            TEXT NOT NULL DEFAULT 'EUR',  -- three capital letters
    updated_by          TEXT NOT NULL DEFAULT '',
    updated_at          TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
