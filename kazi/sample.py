"""Made-up people so a new install has something to look at."""
import random
import secrets
from datetime import datetime, time, timedelta

from werkzeug.security import generate_password_hash

from . import clock
from .db import run

PASSWORD = "sample-pass"

PIN = "2580"

PEOPLE = [
    ("Achieng Odhiambo", "Accountant", "08:00"),
    ("Brian Mutua", "Field technician", "08:00"),
    ("Chebet Langat", "Front desk", "07:30"),
    ("Dennis Kariuki", "Store keeper", "08:00"),
    ("Fatuma Noor", "Customer support", "09:00"),
    ("Kevin Barasa", "Driver", "07:30"),
    ("Mercy Wanjiru", "Procurement", "08:00"),
]

TASKS = [
    ("Reconcile November petty cash", 0, "Receipts are in the blue folder at the front desk.", 1, 1),
    ("Send supplier statements", 0, "", 0, 3),
    ("Replace the router on the second floor", 1, "New one is already in the store.", 1, 0),
    ("Service the generator", 1, "", 0, 4),
    ("Update the visitors' register", 2, "", 0, 0),
    ("Count stock in the back store", 3, "Start with the shelves near the door.", 0, 2),
    ("Call back last week's open tickets", 4, "", 1, 0),
    ("Deliver parcels to the Westlands office", 5, "", 0, 0),
    ("Get three quotes for office chairs", 6, "Budget is the same as last year.", 0, 5),
]


def fill(admin_id, locked=False):
    """Locked samples can be looked at, but nobody can log in as them."""
    dice = random.Random(7)
    today = clock.today()
    now = clock.now()
    password = generate_password_hash(secrets.token_hex() if locked else PASSWORD)
    pin = "" if locked else generate_password_hash(PIN)
    rates = [420, 350, 280, 300, 330, 310, 380]
    ids = []
    for (name, job, starts), rate in zip(PEOPLE, rates):
        email = name.split()[0].lower() + "@example.com"
        ids.append(run("""INSERT INTO users (name, email, password_hash, role, job_title, starts_at, is_sample,
                                             created_at, hourly_rate, pin_hash, works_at)
                          VALUES (?, ?, ?, 'employee', ?, ?, 1, ?, ?, ?, ?)""",
                       name, email, password, job, starts, clock.to_stamp(now), rate, pin,
                       "field" if job in ("Driver", "Field technician") else "site").lastrowid)

    for back in range(21, -1, -1):
        day = today - timedelta(days=back)
        if day.weekday() == 6:
            continue
        for i, user_id in enumerate(ids):
            if dice.random() < 0.07 or (back == 0 and i == 5):
                continue
            starts = datetime.combine(day, time.fromisoformat(PEOPLE[i][2]), clock.zone())
            came = starts + timedelta(minutes=dice.choice([-14, -9, -5, -2, 1, 4, 7, 26, 41]))
            lunch = starts.replace(hour=13, minute=0) + timedelta(minutes=dice.randint(-15, 20))
            back_in = lunch + timedelta(minutes=dice.randint(35, 62))
            left = starts.replace(hour=17, minute=0) + timedelta(minutes=dice.randint(-10, 55))
            if came >= now:
                continue
            shift = run("INSERT INTO shifts (user_id, started_at, ended_at, in_by, out_by) VALUES (?, ?, ?, ?, ?)",
                        user_id, clock.to_stamp(came), clock.to_stamp(left) if left < now else None,
                        user_id, user_id if left < now else None).lastrowid
            if lunch < now:
                run("INSERT INTO breaks (shift_id, started_at, ended_at) VALUES (?, ?, ?)", shift,
                    clock.to_stamp(lunch), clock.to_stamp(back_in) if back_in < now else None)

    for title, who, details, urgent, due in TASKS:
        run("""INSERT INTO tasks (title, details, assigned_to, created_by, urgent, due_on, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""", title, details, ids[who], admin_id, urgent,
            (today + timedelta(days=due)).isoformat(), clock.to_stamp(now))

    kevin, fatuma, mercy, chebet, brian = ids[5], ids[4], ids[6], ids[2], ids[1]
    for user_id, kind, start, length, status in [
        (kevin, "annual", 0, 3, "approved"), (fatuma, "annual", 9, 5, "pending"), (mercy, "sick", 1, 1, "pending"),
    ]:
        first = today + timedelta(days=start)
        run("""INSERT INTO leaves (user_id, kind, first_day, last_day, status, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""", user_id, kind, first.isoformat(),
            (first + timedelta(days=length)).isoformat(), status, clock.to_stamp(now))
    for sender, to, message in [
        (chebet, brian, "Fixed the front desk printer in five minutes flat. Legend!"),
        (mercy, kevin, "Got the parcels to Westlands in that rain. Respect."),
        (brian, fatuma, "Stayed calm with the angriest caller I've ever heard."),
    ]:
        run("INSERT INTO shouts (from_id, to_id, message, created_at) VALUES (?, ?, ?, ?)",
            sender, to, message, clock.to_stamp(now))
    last_monday = today - timedelta(days=today.weekday() + 7)
    for back in range(5):
        for mood in (2, 3, 3, 4, dice.randint(1, 4)):
            run("INSERT INTO vibes VALUES (?, ?, 1) ON CONFLICT (day, mood) DO UPDATE SET total = total + 1",
                (last_monday + timedelta(days=back)).isoformat(), mood)
