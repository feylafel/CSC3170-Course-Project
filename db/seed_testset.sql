INSERT INTO account (username, password, full_name, role) VALUES
    ('zhen001', 'Zhen12345', 'Xuesheng Zhen', 'student'),
    ('jia001',  'Jia12345',  'Laoshi Jia',    'admin'),
    ('stu201b', 'Seed12345', 'Alex Morgan',    'student'),
    ('stu201c', 'Seed12345', 'Sam Parker',     'student'),
    ('stu201d', 'Seed12345', 'Riley Brooks',   'student'),
    ('stu202a', 'Seed12345', 'Casey Reed',     'student'),
    ('stu202b', 'Seed12345', 'Taylor Bennett', 'student'),
    ('stu202c', 'Seed12345', 'Drew Coleman',   'student'),
    ('stu203a', 'Seed12345', 'Jamie Foster',   'student'),
    ('stu203b', 'Seed12345', 'Avery Powell',   'student'),
    ('stu203c', 'Seed12345', 'Quinn Murphy',   'student'),
    ('stu203d', 'Seed12345', 'Rowan Hayes',    'student');

INSERT INTO room (room_id, building_no, floor_no, door_no, capacity) VALUES
    ('201', 'A', 2, '01', 4),
    ('202', 'A', 2, '02', 4),
    ('203', 'A', 2, '03', 4);

-- Room 201 is full and includes zhen001. Room 202 has one free bed. Room 203 is full.
INSERT INTO assignment (account_id, room_id)
SELECT account_id, '201' FROM account WHERE username IN ('zhen001', 'stu201b', 'stu201c', 'stu201d');

INSERT INTO assignment (account_id, room_id)
SELECT account_id, '202' FROM account WHERE username IN ('stu202a', 'stu202b', 'stu202c');

INSERT INTO assignment (account_id, room_id)
SELECT account_id, '203' FROM account WHERE username IN ('stu203a', 'stu203b', 'stu203c', 'stu203d');

-- request_id 501 is repair R501. No room-change request is inserted.
INSERT INTO maintenance_request (request_id, account_id, room_id, issue, status)
OVERRIDING SYSTEM VALUE
SELECT 501, account_id, '201', 'Ceiling light does not work', 'pending'
FROM account
WHERE username = 'zhen001';

SELECT setval(pg_get_serial_sequence('maintenance_request', 'request_id'), 501);