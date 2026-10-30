
-- The gallery_app login role must already exist - created by 00-app-role.sh).


-- People : guests and employees.
CREATE TABLE persons (
    id          BIGSERIAL    PRIMARY KEY,
    full_name   VARCHAR(100) NOT NULL CONSTRAINT person_name_length CHECK (char_length(full_name) BETWEEN 1 AND 100),
    kind        VARCHAR(10)  NOT NULL CONSTRAINT person_kind_allowed CHECK (kind IN ('guest', 'employee')),
    created_at  TIMESTAMPTZ  NOT NULL DEFAULT now()
);

-- Login accounts.
CREATE TABLE users (
    id             BIGSERIAL   PRIMARY KEY,
    username       VARCHAR(32) NOT NULL CONSTRAINT username_format CHECK (username ~ '^[A-Za-z0-9_.-]{3,32}$'),  -- SR-9
    password_hash  TEXT        NOT NULL CONSTRAINT password_is_argon2id_hash CHECK (password_hash LIKE '$argon2id$%'),      -- SR-1: never plain text
    role           VARCHAR(10) NOT NULL CONSTRAINT role_allowed CHECK (role IN ('guest', 'employee', 'admin')),
    person_id      BIGINT      CONSTRAINT one_account_per_person UNIQUE REFERENCES persons (id),
    is_active      BOOLEAN     NOT NULL DEFAULT TRUE,
    failed_logins  INT         NOT NULL DEFAULT 0 CONSTRAINT failed_logins_not_negative CHECK (failed_logins >= 0),         -- SR-7
    locked_until   TIMESTAMPTZ,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT guest_has_person CHECK (role <> 'guest' OR person_id IS NOT NULL)                                  -- every guest is linked to a person (SR-4)
);
CREATE UNIQUE INDEX username_unique_ignoring_case ON users (lower(username));                  -- BOB == bob

-- Gallery rooms. Rooms are never deleted - old events keep their rooms
CREATE TABLE rooms (
    id    BIGSERIAL    PRIMARY KEY,
    name  VARCHAR(100) NOT NULL CONSTRAINT room_name_unique UNIQUE CONSTRAINT room_name_length CHECK (char_length(name) BETWEEN 1 AND 100)
);

-- SR-10
-- The CHECK blocks in room but not in gallery
-- room_id column blocks in two rooms at once
CREATE TABLE person_state (
    person_id   BIGINT  PRIMARY KEY REFERENCES persons (id),
    in_gallery  BOOLEAN NOT NULL DEFAULT FALSE,
    room_id     BIGINT  REFERENCES rooms (id),
    CONSTRAINT room_only_while_in_gallery CHECK (room_id IS NULL OR in_gallery)
);

-- Every enter and leave event
CREATE TABLE gallery_events (
    id           BIGSERIAL   PRIMARY KEY,
    person_id    BIGINT      NOT NULL REFERENCES persons (id),
    event_type   VARCHAR(15) NOT NULL
                 CONSTRAINT event_type_allowed CHECK (event_type IN ('enter_gallery', 'leave_gallery', 'enter_room', 'leave_room')),
    room_id      BIGINT      REFERENCES rooms (id),
    occurred_at  TIMESTAMPTZ NOT NULL DEFAULT now(),       -- set by the server
    recorded_by  BIGINT      NOT NULL REFERENCES users (id),
    CONSTRAINT room_matches_event_type CHECK ((event_type IN ('enter_room', 'leave_room')) = (room_id IS NOT NULL))
);
CREATE INDEX gallery_events_person_time ON gallery_events (person_id, occurred_at);

-- Login sessions. Only the SHA-256 hash of the token is stored (SR-5).
CREATE TABLE sessions (
    id            BIGSERIAL   PRIMARY KEY,
    user_id       BIGINT      NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    token_hash    CHAR(64)    NOT NULL CONSTRAINT token_hash_unique UNIQUE CONSTRAINT token_is_sha256_hex CHECK (token_hash ~ '^[0-9a-f]{64}$'),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_seen_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    ip            VARCHAR(45)
);

-- Security audit trail (SR-11).
CREATE TABLE audit_logs (
    id       BIGSERIAL   PRIMARY KEY,
    at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    user_id  BIGINT      REFERENCES users (id),              
    action   VARCHAR(40) NOT NULL,
    target   VARCHAR(200),
    outcome  VARCHAR(10) NOT NULL CONSTRAINT outcome_allowed CHECK (outcome IN ('success', 'failure', 'denied')),
    ip       VARCHAR(45)
);
CREATE INDEX audit_logs_at ON audit_logs (at);

-- Least privilege database account
-- Events and audit rows are append-only
GRANT USAGE ON SCHEMA public TO gallery_app;
GRANT SELECT, INSERT, UPDATE         ON users, persons, rooms, person_state TO gallery_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON sessions TO gallery_app;
GRANT SELECT, INSERT                 ON gallery_events, audit_logs TO gallery_app;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO gallery_app;
