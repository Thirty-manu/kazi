-- All timestamps are UTC, stored as 'YYYY-MM-DD HH:MM:SS'.

CREATE TABLE IF NOT EXISTS settings (
    name  TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY,
    name          TEXT NOT NULL,
    email         TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('admin', 'employee')),
    job_title     TEXT NOT NULL DEFAULT '',
    starts_at     TEXT NOT NULL DEFAULT '08:00',
    active        INTEGER NOT NULL DEFAULT 1,
    must_change_password INTEGER NOT NULL DEFAULT 0,
    session_no    INTEGER NOT NULL DEFAULT 1,
    is_sample     INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS shifts (
    id         INTEGER PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    started_at TEXT NOT NULL,
    ended_at   TEXT,
    in_by      INTEGER REFERENCES users(id) ON DELETE SET NULL,
    out_by     INTEGER REFERENCES users(id) ON DELETE SET NULL,
    in_note    TEXT NOT NULL DEFAULT '',
    out_note   TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS shifts_by_user ON shifts (user_id, started_at);
CREATE UNIQUE INDEX IF NOT EXISTS one_open_shift ON shifts (user_id) WHERE ended_at IS NULL;

CREATE TABLE IF NOT EXISTS breaks (
    id         INTEGER PRIMARY KEY,
    shift_id   INTEGER NOT NULL REFERENCES shifts(id) ON DELETE CASCADE,
    started_at TEXT NOT NULL,
    ended_at   TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS one_open_break ON breaks (shift_id) WHERE ended_at IS NULL;

CREATE TABLE IF NOT EXISTS tasks (
    id          INTEGER PRIMARY KEY,
    title       TEXT NOT NULL,
    details     TEXT NOT NULL DEFAULT '',
    assigned_to INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_by  INTEGER REFERENCES users(id) ON DELETE SET NULL,
    urgent      INTEGER NOT NULL DEFAULT 0,
    due_on      TEXT,
    status      TEXT NOT NULL DEFAULT 'todo' CHECK (status IN ('todo', 'doing', 'done')),
    created_at  TEXT NOT NULL,
    finished_at TEXT
);

CREATE TABLE IF NOT EXISTS work_logs (
    id         INTEGER PRIMARY KEY,
    task_id    INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    started_at TEXT NOT NULL,
    ended_at   TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS one_running_task ON work_logs (user_id) WHERE ended_at IS NULL;

CREATE TABLE IF NOT EXISTS activity (
    id         INTEGER PRIMARY KEY,
    actor_id   INTEGER REFERENCES users(id) ON DELETE CASCADE,
    subject_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
    what       TEXT NOT NULL,
    note       TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS holidays (
    day  TEXT PRIMARY KEY,
    name TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS leaves (
    id         INTEGER PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind       TEXT NOT NULL,
    first_day  TEXT NOT NULL,
    last_day   TEXT NOT NULL,
    note       TEXT NOT NULL DEFAULT '',
    status     TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'declined')),
    decided_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS shouts (
    id         INTEGER PRIMARY KEY,
    from_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    to_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    message    TEXT NOT NULL,
    created_at TEXT NOT NULL
);

-- Moods are kept as running totals so no answer can be traced to a person.
-- vibe_given only remembers who has already answered today.
CREATE TABLE IF NOT EXISTS vibes (
    day   TEXT NOT NULL,
    mood  INTEGER NOT NULL,
    total INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (day, mood)
);
CREATE TABLE IF NOT EXISTS vibe_given (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    day     TEXT NOT NULL,
    PRIMARY KEY (user_id, day)
);

CREATE TABLE IF NOT EXISTS rollcalls (
    id         INTEGER PRIMARY KEY,
    reason     TEXT NOT NULL,
    started_at TEXT NOT NULL,
    ended_at   TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS one_open_rollcall ON rollcalls ((1)) WHERE ended_at IS NULL;
CREATE TABLE IF NOT EXISTS rollcall_people (
    rollcall_id INTEGER NOT NULL REFERENCES rollcalls(id) ON DELETE CASCADE,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    safe_at     TEXT,
    PRIMARY KEY (rollcall_id, user_id)
);
