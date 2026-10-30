--  Database security checks for database/schema.sql. Each block tries something the schema must reject and prints PASS or FAIL.
--
--
--   docker run --rm -d --name pgtest -e POSTGRES_PASSWORD=scratch postgres:16-alpine
--   docker exec pgtest psql -U postgres -c "CREATE ROLE gallery_app LOGIN PASSWORD 'scratch'"
--   docker cp database/schema.sql pgtest:/tmp/schema.sql
--   docker cp tests/security/schema_checks.sql pgtest:/tmp/checks.sql
--   docker exec pgtest psql -U postgres -v ON_ERROR_STOP=1 -q -f /tmp/schema.sql
--   docker exec pgtest psql -U postgres -q -f /tmp/checks.sql
--   docker stop pgtest

\set QUIET on
INSERT INTO persons (full_name, kind) VALUES ('Test Guest', 'guest');
INSERT INTO users (username, password_hash, role) VALUES ('admin1', '$argon2id$v=19$m=65536,t=3,p=4$c2FsdA$aGFzaA', 'admin');
INSERT INTO person_state (person_id, in_gallery, room_id) VALUES (1, true, NULL);
INSERT INTO gallery_events (person_id, event_type, recorded_by) VALUES (1, 'enter_gallery', 1);

DO $$ BEGIN
  BEGIN
    INSERT INTO persons (full_name, kind) VALUES ('Second Guest', 'guest');
    INSERT INTO person_state (person_id, in_gallery, room_id) VALUES (2, false, 1);
    RAISE NOTICE 'FAIL: in a room but not in the gallery was accepted';
  EXCEPTION WHEN check_violation THEN RAISE NOTICE 'PASS: in a room but not in the gallery is rejected'; END;

  BEGIN
    INSERT INTO gallery_events (person_id, event_type, room_id, recorded_by) VALUES (1, 'enter_room', NULL, 1);
    RAISE NOTICE 'FAIL: enter_room without a room was accepted';
  EXCEPTION WHEN check_violation THEN RAISE NOTICE 'PASS: enter_room without a room is rejected'; END;

  BEGIN
    INSERT INTO gallery_events (person_id, event_type, room_id, recorded_by) VALUES (1, 'teleport', NULL, 1);
    RAISE NOTICE 'FAIL: unknown event type was accepted';
  EXCEPTION WHEN check_violation THEN RAISE NOTICE 'PASS: unknown event type is rejected'; END;

  BEGIN
    INSERT INTO users (username, password_hash, role) VALUES ('bob', 'hunter2hunter2', 'employee');
    RAISE NOTICE 'FAIL: plain-text password was accepted';
  EXCEPTION WHEN check_violation THEN RAISE NOTICE 'PASS: plain-text password is rejected'; END;

  BEGIN
    INSERT INTO users (username, password_hash, role) VALUES ('guest9', '$argon2id$x', 'guest');
    RAISE NOTICE 'FAIL: guest without a person was accepted';
  EXCEPTION WHEN check_violation THEN RAISE NOTICE 'PASS: guest without a person is rejected'; END;

  BEGIN
    INSERT INTO users (username, password_hash, role) VALUES ('ADMIN1', '$argon2id$x', 'admin');
    RAISE NOTICE 'FAIL: duplicate username in another case was accepted';
  EXCEPTION WHEN unique_violation THEN RAISE NOTICE 'PASS: duplicate username (ADMIN1 vs admin1) is rejected'; END;

  BEGIN
    INSERT INTO users (username, password_hash, role) VALUES ('x''; DROP TABLE users;--', '$argon2id$x', 'admin');
    RAISE NOTICE 'FAIL: username with SQL characters was accepted';
  EXCEPTION WHEN check_violation THEN RAISE NOTICE 'PASS: username with SQL characters is rejected'; END;

  BEGIN
    INSERT INTO sessions (user_id, token_hash) VALUES (1, 'q3Xy8f2Lr9vT0bN4cK7mW1pZ5sD6hJ8gA2eR4tY7uI0');
    RAISE NOTICE 'FAIL: raw session token was accepted';
  EXCEPTION WHEN check_violation THEN RAISE NOTICE 'PASS: raw session token (not a SHA-256 hex hash) is rejected'; END;
END $$;

SET ROLE gallery_app;
DO $$ BEGIN
  INSERT INTO audit_logs (user_id, action, outcome) VALUES (1, 'test', 'success');
  RAISE NOTICE 'PASS: app account can add audit records';

  BEGIN UPDATE audit_logs SET outcome = 'success'; RAISE NOTICE 'FAIL: app account changed audit records';
  EXCEPTION WHEN insufficient_privilege THEN RAISE NOTICE 'PASS: app account cannot change audit records'; END;

  BEGIN DELETE FROM audit_logs; RAISE NOTICE 'FAIL: app account deleted audit records';
  EXCEPTION WHEN insufficient_privilege THEN RAISE NOTICE 'PASS: app account cannot delete audit records'; END;

  BEGIN UPDATE gallery_events SET person_id = 1; RAISE NOTICE 'FAIL: app account changed gallery events';
  EXCEPTION WHEN insufficient_privilege THEN RAISE NOTICE 'PASS: app account cannot change gallery events'; END;

  BEGIN DELETE FROM gallery_events; RAISE NOTICE 'FAIL: app account deleted gallery events';
  EXCEPTION WHEN insufficient_privilege THEN RAISE NOTICE 'PASS: app account cannot delete gallery events'; END;

  BEGIN DROP TABLE users; RAISE NOTICE 'FAIL: app account dropped a table';
  EXCEPTION WHEN insufficient_privilege THEN RAISE NOTICE 'PASS: app account cannot drop tables'; END;

  BEGIN CREATE TABLE evil (id int); RAISE NOTICE 'FAIL: app account created a table';
  EXCEPTION WHEN insufficient_privilege THEN RAISE NOTICE 'PASS: app account cannot create tables'; END;
END $$;
RESET ROLE;
