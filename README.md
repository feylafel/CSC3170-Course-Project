# CSC3170 dormitory system

A student and a staff member sign in through the same page. After sign-in, a student sees only their own room. A staff account sees the overview. The browser never connects to PostgreSQL. The Python server is the only program that does.

## Folder

```text
README.md                 this file
requirements.txt          Python libraries
Demo.mp4                  the demo video
db/schema.sql             tables, keys, triggers, and the index
db/seed_testset.sql       rooms 201–203, the two logins, and repair 501
db/reset_testset.sql      empties the tables so the seed can be loaded again
server/app.py             the server
server/static/desk.css    page styling
server/templates/         the HTML pages
```

## Install Python

Skip this section if `python --version` already prints Python 3.11 or newer.

1. Download the Windows installer from https://www.python.org/downloads/
2. On the first screen, tick **Add python.exe to PATH**.
3. Finish the installer, close any open terminal, and open a new one.
4. Run `python --version`. It should print a version of 3.11 or newer.

On macOS, install Python 3 from the same website, then use `python3` in place of `python` in the commands below.

## Install PostgreSQL and pgAdmin

Skip this section if PostgreSQL is already running and pgAdmin can connect.

1. Download the Windows installer from https://www.postgresql.org/download/windows/
2. Keep PostgreSQL Server and Command Line Tools selected.
3. When asked for a password, choose one for the database user `postgres` and write it down. This password is for your computer only. It is not `Zhen12345`.
4. Leave the port at **5432**.
5. Download pgAdmin for Windows from https://www.pgadmin.org/download/pgadmin-4-windows/ and install it if the PostgreSQL installer did not include it.
6. Open pgAdmin and connect with username `postgres` and the password from step 3.

On macOS, use the PostgreSQL installer from the same download page and install pgAdmin from https://www.pgadmin.org/download/

## Setup

Open a terminal in this folder. This folder is the one that contains `README.md`.

```powershell
python -m pip install -r requirements.txt
```

In pgAdmin, right-click **Databases**, choose Create, then Database, and name it `csc3170`. Right-click `csc3170`, choose Query Tool, open `db/schema.sql`, and press F5. Then open `db/seed_testset.sql` and press F5 once.

## Your own database password file

The server has to log in to PostgreSQL. It does not use the student password. Create the file yourself. Do not expect one in the zip.

1. In this same folder, the one that contains `README.md`, create a new text file.
2. Name the file exactly `db.password`. If Windows hides extensions, the real name must be `db.password`, not `db.password.txt`. In File Explorer, open View and turn on **File name extensions** before you rename it.
3. The file has one line: the `postgres` password you chose while installing PostgreSQL. No quotes, no spaces before or after it, and no second line.
4. Save the file.

Example of the whole file, if the password you chose was `MyDbPass`:

```text
MyDbPass
```

You can instead set the environment variable `PGPASSWORD` to that same password and skip the file. The server uses the variable when it is set.

## Run

From this folder:

```powershell
python server/app.py
```

Leave the window open. It prints the SQL for each action. Open http://127.0.0.1:5000 in a browser. Stop the server with Ctrl+C.

## Accounts

| Person | Username | Password | After sign-in |
|---|---|---|---|
| Xuesheng Zhen, student | `zhen001` | `Zhen12345` | Your room |
| Laoshi Jia, staff | `jia001` | `Jia12345` | Overview |

Passwords in the `account` table are plain text, because the published test accounts use these exact values. A production system would store a hash.

Register creates another student. It does not create a staff account, and it does not assign a room. A new student's phone number is optional and is saved later from Profile.

## Pages

- Sign in and Register are separate pages.
- Your room shows that student's room, the people they live with, a request for a different room, and a repair report. Other rooms' occupancy is not shown.
- Overview shows rooms 201, 202, and 203, who lives in each, move requests such as A1, and repairs such as R501. Search boxes filter those lists. View all shows every row again.
- Profile holds the signed-in person's phone number.
- Check student information opens one student's name, room, and phone.

A move request id is the letter A plus the database id. The first saved request is A1. Repair 501 is shown as R501.

## Load the starting data again

Approving a move changes the rows. To return to the start, in the `csc3170` Query Tool press F5 on `db/reset_testset.sql`, then press F5 once on `db/seed_testset.sql`. Sign out of the site and sign in again. Room 201 is 4/4, room 202 is 3/4, and room 203 is 4/4. There is no pending move. Repair R501 is pending.
