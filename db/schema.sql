-- Togin data for both roles. Students and administrators share this table.
CREATE TABLE account (
    account_id  INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    username    VARCHAR(50)  NOT NULL UNIQUE,
    password    VARCHAR(50)  NOT NULL,
    full_name   VARCHAR(100) NOT NULL,
    role        VARCHAR(20)  NOT NULL CHECK (role IN ('student', 'admin')),
    tel         VARCHAR(20)
);

-- One row is one room. Occupancy is counted later from assignment.
CREATE TABLE room (
    room_id     VARCHAR(20) PRIMARY KEY,
    building_no VARCHAR(20) NOT NULL,
    floor_no    INTEGER     NOT NULL CHECK (floor_no >= 0),
    door_no     VARCHAR(20) NOT NULL,
    capacity    INTEGER     NOT NULL CHECK (capacity >= 1)
);

-- end_date NULL means the student still lives in their room.
CREATE TABLE assignment (
    assignment_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    account_id    INTEGER     NOT NULL REFERENCES account (account_id),
    room_id       VARCHAR(20) NOT NULL REFERENCES room (room_id),
    start_date    DATE        NOT NULL DEFAULT CURRENT_DATE,
    end_date      DATE,
    CHECK (end_date IS NULL OR end_date >= start_date)
);

-- A student can have only one current room.
CREATE UNIQUE INDEX one_current_room
    ON assignment (account_id)
    WHERE end_date IS NULL;

-- Used by the occupancy query and by EXPLAIN in demo
CREATE INDEX open_assignment_by_room
    ON assignment (room_id)
    WHERE end_date IS NULL;

CREATE TABLE room_change_request (
    request_id   INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    account_id   INTEGER     NOT NULL REFERENCES account (account_id),
    from_room_id VARCHAR(20) NOT NULL REFERENCES room (room_id),
    to_room_id   VARCHAR(20) NOT NULL REFERENCES room (room_id),
    status       VARCHAR(20) NOT NULL DEFAULT 'pending'
                 CHECK (status IN ('pending', 'approved', 'rejected')),
    requested_at TIMESTAMP   NOT NULL DEFAULT CURRENT_TIMESTAMP,
    decided_at   TIMESTAMP,
    CHECK (from_room_id <> to_room_id)
);

-- A student can have only one move waiting. A second click does not create another row.
CREATE UNIQUE INDEX one_pending_room_change
    ON room_change_request (account_id)
    WHERE status = 'pending';

-- room_id stays as the room where the fault was reported.
CREATE TABLE maintenance_request (
    request_id  INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    account_id  INTEGER     NOT NULL REFERENCES account (account_id),
    room_id     VARCHAR(20) NOT NULL REFERENCES room (room_id),
    issue       TEXT        NOT NULL,
    status      VARCHAR(20) NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending', 'in_progress', 'completed')),
    reported_at TIMESTAMP   NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- The same open fault cannot have dupes
CREATE UNIQUE INDEX one_open_maintenance
    ON maintenance_request (account_id, room_id, issue)
    WHERE status <> 'completed';

CREATE TABLE bill (
    bill_id          INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    account_id       INTEGER        NOT NULL REFERENCES account (account_id),
    room_id          VARCHAR(20)    NOT NULL REFERENCES room (room_id),
    period           CHAR(7)        NOT NULL,
    water_cny        NUMERIC(10, 2) NOT NULL CHECK (water_cny >= 0),
    electricity_cny  NUMERIC(10, 2) NOT NULL CHECK (electricity_cny >= 0),
    total_cny        NUMERIC(10, 2) NOT NULL CHECK (total_cny >= 0),
    status           VARCHAR(20)    NOT NULL DEFAULT 'unpaid'
                     CHECK (status IN ('unpaid', 'paid')),
    UNIQUE (account_id, period)
);

-- Only a student can live in a room, file a request, or receive bills.
CREATE FUNCTION reject_non_student()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    person_role VARCHAR(20);
BEGIN
    SELECT role INTO person_role
    FROM account
    WHERE account_id = NEW.account_id;

    IF person_role IS DISTINCT FROM 'student' THEN
        RAISE EXCEPTION 'Only a student can have this record';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER assignment_student
    BEFORE INSERT ON assignment
    FOR EACH ROW EXECUTE FUNCTION reject_non_student();

CREATE TRIGGER room_change_student
    BEFORE INSERT ON room_change_request
    FOR EACH ROW EXECUTE FUNCTION reject_non_student();

CREATE TRIGGER maintenance_student
    BEFORE INSERT ON maintenance_request
    FOR EACH ROW EXECUTE FUNCTION reject_non_student();

CREATE TRIGGER bill_student
    BEFORE INSERT ON bill
    FOR EACH ROW EXECUTE FUNCTION reject_non_student();

-- A new current assignment is refused when the room is full.
CREATE FUNCTION reject_over_capacity()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    occupant_count INTEGER;
    room_capacity  INTEGER;
BEGIN
    IF NEW.end_date IS NOT NULL THEN
        RETURN NEW;
    END IF;

    SELECT capacity INTO room_capacity
    FROM room
    WHERE room_id = NEW.room_id;

    SELECT COUNT(*) INTO occupant_count
    FROM assignment
    WHERE room_id = NEW.room_id
      AND end_date IS NULL;

    IF occupant_count >= room_capacity THEN
        RAISE EXCEPTION 'Room % is full (% / %)',
            NEW.room_id, occupant_count, room_capacity;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER assignment_capacity
    BEFORE INSERT ON assignment
    FOR EACH ROW EXECUTE FUNCTION reject_over_capacity();

-- Requesting the current room or a full room inserts no row.
CREATE FUNCTION reject_invalid_room_change()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    current_room   VARCHAR(20);
    occupant_count INTEGER;
    room_capacity  INTEGER;
BEGIN
    SELECT room_id INTO current_room
    FROM assignment
    WHERE account_id = NEW.account_id
      AND end_date IS NULL;

    IF current_room IS NULL THEN
        RAISE EXCEPTION 'Student has no current room';
    END IF;

    IF NEW.to_room_id = current_room THEN
        RAISE EXCEPTION 'Student already occupies room %', current_room;
    END IF;

    IF NEW.from_room_id IS DISTINCT FROM current_room THEN
        RAISE EXCEPTION 'Request must start from current room %', current_room;
    END IF;

    SELECT capacity INTO room_capacity
    FROM room
    WHERE room_id = NEW.to_room_id;

    SELECT COUNT(*) INTO occupant_count
    FROM assignment
    WHERE room_id = NEW.to_room_id
      AND end_date IS NULL;

    IF occupant_count >= room_capacity THEN
        RAISE EXCEPTION 'Room % is full', NEW.to_room_id;
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER room_change_rules
    BEFORE INSERT ON room_change_request
    FOR EACH ROW EXECUTE FUNCTION reject_invalid_room_change();

-- A request can be decided only once. A second approval never reaches the assignment table.
CREATE FUNCTION reject_repeat_decision()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    IF OLD.status IS DISTINCT FROM 'pending' THEN
        RAISE EXCEPTION 'Request A% is already %', OLD.request_id, OLD.status;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER room_change_one_decision
    BEFORE UPDATE ON room_change_request
    FOR EACH ROW EXECUTE FUNCTION reject_repeat_decision();