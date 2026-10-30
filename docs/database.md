# Database Design (ERD)

[Back to README](../README.md)

The app stores its data in PostgreSQL. The tables are defined in [schema.sql](../database/schema.sql).

```mermaid
erDiagram
    persons |o--o| users : "linked to"
    persons ||--|| person_state : "has"
    rooms |o--o{ person_state : "holds"
    persons ||--o{ gallery_events : "takes part in"
    rooms |o--o{ gallery_events : "happens in"
    users ||--o{ gallery_events : "records"
    users ||--o{ sessions : "has"
    users |o--o{ audit_logs : "appears in"

    users {
        bigint id PK
        varchar username UK
        text password_hash
        varchar role
        bigint person_id FK, UK
        boolean is_active
        int failed_logins
        timestamptz locked_until
        timestamptz created_at
    }
    persons {
        bigint id PK
        varchar full_name
        varchar kind
        timestamptz created_at
    }
    rooms {
        bigint id PK
        varchar name UK
    }
    person_state {
        bigint person_id PK, FK
        boolean in_gallery
        bigint room_id FK
    }
    gallery_events {
        bigint id PK
        bigint person_id FK
        varchar event_type
        bigint room_id FK
        timestamptz occurred_at
        bigint recorded_by FK
    }
    sessions {
        bigint id PK
        bigint user_id FK
        char token_hash UK
        timestamptz created_at
        timestamptz last_seen_at
        varchar ip
    }
    audit_logs {
        bigint id PK
        timestamptz at
        bigint user_id FK
        varchar action
        varchar target
        varchar outcome
        varchar ip
    }
```

## Tables

| Table | Contents |
| --- | --- |
| users | Login accounts: username, password hash, role, lockout |
| persons | Guests and employees the gallery tracks |
| rooms | Gallery rooms |
| person_state | Where each person is right now |
| gallery_events | Every enter and leave event |
| sessions | Active logins (token hashes only) |
| audit_logs | Security log of logins, changes and denied requests |

## Security rules in the database

1. **No impossible states:** A person can't be in a room unless they are in the gallery, can only be in one room at a time.
2. **Valid events only:** Event types come from a fixed list, and room events must name a room.
3. **No plain-text passwords:** The password column - only accepts hashes.
4. **No raw session tokens:** Only hashes of tokens are stored.
5. **Unique usernames:**
6. **Guests are linked:** Every guest account is linked to a person.
7. **Append-only history:** Can add events and audit records but can't change or delete them.
8. **Limited app account:** Can't create, change or drop tables.

All eight rules are tested by [schema_checks.sql](../tests/security/schema_checks.sql): 15 of 15 checks passed.
