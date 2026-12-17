-- Two-step sign-in (authenticator app codes). Two new tables, nothing existing is changed. Neither is part of the cloud sync.
CREATE TABLE IF NOT EXISTS user_two_step (
    user_id        TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    secret         TEXT,                          -- encrypted; NULL until the first code was confirmed
    pending_secret TEXT,                          -- encrypted; a set-up that has not been confirmed yet
    last_step      INTEGER NOT NULL DEFAULT 0,    -- newest 30-second step already used, so a code works once
    enabled_at     TEXT
);
CREATE TABLE IF NOT EXISTS user_backup_codes (
    user_id   TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    code_hash TEXT NOT NULL,                      -- SHA-256; the codes themselves are shown once and never stored
    PRIMARY KEY (user_id, code_hash)
);
