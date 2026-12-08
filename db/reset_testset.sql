-- Clears the practice rows so seed_testset.sql can be run again.
-- In pgAdmin: select database csc3170, open this file, press F5,
-- then open seed_testset.sql and press F5 once.

TRUNCATE TABLE
    room_change_request,
    maintenance_request,
    assignment,
    bill,
    account,
    room
RESTART IDENTITY CASCADE;
