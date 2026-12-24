import json
import re
from datetime import date, datetime, timezone

import pytest

from kazi import clock, create_app, db, door, holidays, pay, quick, team
from kazi.attendance import Problem
from tests.test_kazi import Browser, ann, app, boss, rows, watch  # noqa: F401


def at(*parts):
    return datetime(*parts, tzinfo=timezone.utc)


def put(app, sql, *args):
    with app.app_context():
        db.run(sql, *args)
        db.get_db().commit()


def shift(app, day, start, end, user_id=2):
    """Times are Nairobi hours."""
    put(app, "INSERT INTO shifts (user_id, started_at, ended_at) VALUES (?, ?, ?)",
        user_id, f"{day} {start - 3:02d}:00:00", f"{day} {end - 3:02d}:00:00")


def test_holidays_in_2027():
    found = holidays.kenyan(2027)
    assert found[date(2027, 3, 26)] == "Good Friday"
    assert found[date(2027, 3, 29)] == "Easter Monday"
    assert found[date(2027, 10, 11)] == "Mazingira Day"   # the 10th is a Sunday
    assert found[date(2027, 12, 13)] == "Jamhuri Day"
    assert found[date(2027, 12, 27)] == "Boxing Day"
    assert date(2027, 5, 1) in found                      # Saturdays don't move
    # Christmas on a Sunday has to jump over Boxing Day
    assert holidays.kenyan(2033)[date(2033, 12, 27)] == "Christmas Day"


def test_overtime_and_holiday_pay(app, watch):
    watch.time = at(2026, 6, 30, 12)
    put(app, "UPDATE users SET hourly_rate = 100, workdays = '123456' WHERE id = 2")
    for day in range(8, 14):                       # Monday to Saturday, 9 hours each
        shift(app, f"2026-06-{day:02d}", 8, 17)
    shift(app, "2026-06-14", 8, 10)                # Sunday, rest day
    shift(app, "2026-06-01", 8, 12)                # Madaraka Day
    with app.app_context():
        person = db.one("SELECT * FROM users WHERE id = 2")
        got = pay.earnings(person, date(2026, 6, 1), date(2026, 6, 30))
    assert [got[k] / 3600 for k in ("normal", "overtime", "double")] == [52, 2, 6]
    assert got["gross"] == 5200 + 300 + 1200


def test_overtime_in_a_week_split_by_month_end(app, watch):
    watch.time = at(2026, 7, 31, 12)
    put(app, "UPDATE users SET hourly_rate = 100 WHERE id = 2")
    for day in ("2026-06-29", "2026-06-30", "2026-07-01", "2026-07-02", "2026-07-03"):
        shift(app, day, 6, 17)
    with app.app_context():
        person = db.one("SELECT * FROM users WHERE id = 2")
        june = pay.earnings(person, date(2026, 6, 1), date(2026, 6, 30))
        july = pay.earnings(person, date(2026, 7, 1), date(2026, 7, 31))
    assert june["overtime"] == 0
    assert july["overtime"] / 3600 == 3


def test_leave_from_request_to_board(app, ann, boss):
    # Monday to Monday with a Sunday in the middle
    assert "request is sent" in ann.post("/me/leave", kind="annual", first_day="2026-03-09", last_day="2026-03-16")
    assert "already have leave" in ann.post("/me/leave", kind="sick", first_day="2026-03-10", last_day="2026-03-10")
    assert "Not at work yet" in boss.get("/admin")
    assert "1 leave request" in boss.get("/admin")
    boss.post("/admin/leave/1/approved")
    assert "On leave" in boss.get("/admin")
    assert "14 annual leave days left" in ann.get("/me/leave")
    assert "can cancel a request only" in ann.post("/me/leave/1/cancel")
    ben = Browser(app, "ben")
    assert "Ann" in ben.get("/team")
    assert "Annual" not in ben.get("/team")
    assert ben.client.get("/admin/leave").status_code == 403


def test_door_code_is_needed_on_site(app, ann, boss, monkeypatch):
    put(app, "INSERT INTO settings VALUES ('door_on', '1')")
    assert "Scan the code at the door" in ann.get("/me")
    ann.post("/me/clock/in")
    assert rows(app, "SELECT * FROM shifts") == []
    assert "This code is old" in ann.get("/d/made-up")
    with app.app_context():
        code, old = door.link_code(), door.link_code(door._step() - 5)
    assert "This code is old" in ann.get(f"/d/{old}")
    assert "code is correct" in ann.get(f"/d/{code}")
    assert "checked in" in ann.post("/me/clock/in")
    assert rows(app, "SELECT in_via FROM shifts") == [{"in_via": "door"}]
    put(app, "UPDATE users SET works_at = 'field' WHERE id = 3")
    assert "checked in" in Browser(app, "ben").post("/me/clock/in")


def test_door_scan_survives_login(app):
    put(app, "INSERT INTO settings VALUES ('door_on', '1')")
    b = Browser(app)
    with app.app_context():
        code = door.link_code()
    b.get(f"/d/{code}")
    b.post("/login", email="ann@x.com", password="ann-password")
    assert "checked in" in b.post("/me/clock/in")


def test_typed_door_code_and_lockout(app, ann):
    put(app, "INSERT INTO settings VALUES ('door_on', '1')")
    with app.app_context():
        right = door.digits()
    wrong = "000000" if right != "000000" else "111111"
    for _ in range(5):
        ann.post("/me/door", code=wrong)
    assert "too many" in ann.post("/me/door", code=right)


@pytest.fixture
def door_link(app):
    with app.app_context():
        return "/door/" + db.secret_setting("door_link")


def test_pin_at_the_door(app, ann, watch, door_link):
    assert "same digit" in ann.post("/account", pin="1111", lang="en", theme="auto")
    ann.post("/account", pin="4821", lang="en", theme="auto")
    screen = Browser(app)
    token = re.search(r'name="csrf" value="([^"]+)"', screen.get(door_link))[1]

    def pin(number, who="2"):
        return screen.client.post(door_link + "/pin", data={"csrf": token, "user_id": who, "pin": number},
                                  follow_redirects=True).text
    assert "Karibu Ann" in pin("4821")
    watch.forward(hours=1)
    assert "Kwaheri Ann" in pin("4821")
    assert "not correct" in pin("", who="3")
    for _ in range(5):
        pin("0000")
    assert "too many" in pin("4821")
    assert screen.client.get("/door/wrong").status_code == 404


def test_ussd(app, ann, boss, watch):
    with app.app_context():
        link = "/ussd/" + db.secret_setting("ussd_link")
    phone = Browser(app).client

    def dial(text, number="+254712345678"):
        return phone.post(link, data={"phoneNumber": number, "text": text}).text
    assert "switched off" in dial("")
    put(app, "INSERT INTO settings VALUES ('ussd_on', '1')")
    assert "does not know" in dial("")
    boss.post("/admin/people/2", name="Ann", email="ann@x.com", starts_at="08:00", workdays="2", phone="0712 345 678")
    ann.post("/account", pin="4821", lang="en", theme="auto")
    assert dial("").startswith("CON")
    assert "PIN" in dial("1")
    assert "is not correct" in dial("1*9999")
    assert dial("1*4821").startswith("END Checked in at 10:00")
    watch.forward(hours=2)
    assert "2h 00m in 1 days" in dial("3*4821")
    assert dial("2*4821").startswith("END Checked out")
    assert phone.post("/ussd/wrong", data={}).status_code == 404


def test_roll_call(app, ann, boss):
    assert "no people at work" in boss.post("/admin/rollcall", reason="Fire")
    ann.post("/me/clock/in")
    assert "1</strong> did not answer" in boss.post("/admin/rollcall", reason="Fire")
    assert ann.client.get("/me/alert").json == {"rollcall": True}
    assert "you are safe" in ann.post("/me/safe")
    assert "0</strong> did not answer" in boss.get("/admin/rollcall")
    boss.post("/admin/rollcall/end")
    assert ann.client.get("/me/alert").json == {"rollcall": False}


def test_mood_counts_once_and_hides_small_groups(app, ann, watch):
    ann.post("/me/vibe/4")
    ann.post("/me/vibe/1")
    assert rows(app, "SELECT * FROM vibes") == [{"day": "2026-03-10", "mood": 4, "total": 1}]
    watch.forward(days=7)
    with app.app_context():
        assert team.mood_last_week() is None
        db.run("UPDATE vibes SET total = 4")
        assert team.mood_last_week()["total"] == 4


def test_streak_skips_sundays_and_leave(app, watch):
    for day in ("05", "06", "07", "09"):           # the 8th is a Sunday
        shift(app, f"2026-03-{day}", 8, 17)
    with app.app_context():
        person = db.one("SELECT * FROM users WHERE id = 2")
        assert team.streak(person) == 4
        shift(app, "2026-03-04", 9, 17)
        assert team.streak(person) == 4


def test_quick_tasks():
    people = [{"id": 1, "name": "Brian Mutua"}, {"id": 2, "name": "Mercy Wanjiru"}, {"id": 3, "name": "Mercy Auma"}]
    tuesday = date(2026, 3, 10)

    def read(text):
        who, title, due, urgent = quick.read(text, people, tuesday)
        return who["id"], title, due, urgent
    assert read("Brian fix the printer by Friday urgent") == (1, "Fix the printer", date(2026, 3, 13), True)
    assert read("brian: peleka barua kesho") == (1, "Peleka barua", date(2026, 3, 11), False)
    assert read("Mercy Auma call the bank") == (3, "Call the bank", None, False)
    for bad in ("Mercy call the bank", "fix it", "Brian"):
        with pytest.raises(Problem):
            read(bad)


def test_offline_times_arrive_later(app, ann, watch):
    start = int(watch.time.timestamp())
    watch.forward(hours=3)
    punches = json.dumps([{"kind": "out", "at": start + 7200}, {"kind": "in", "at": start}])
    ann.post("/me/sync", punches=punches)
    got = rows(app, "SELECT started_at, ended_at, in_via FROM shifts")
    assert got == [{"started_at": "2026-03-10 07:00:00", "ended_at": "2026-03-10 09:00:00", "in_via": "offline"}]
    old = json.dumps([{"kind": "in", "at": start - 86400 * 3}])
    ann.post("/me/sync", punches=old)
    for junk in ("nope", '[{"at": "x"}]', '{"a": 1}', '[{"at": 1e99, "kind": "in"}]'):
        ann.post("/me/sync", punches=junk)
    assert len(rows(app, "SELECT * FROM shifts")) == 1


def test_my_data_leaves_out_secrets(app, ann):
    data = ann.client.get("/me/data.json").json
    assert data["account"]["name"] == "Ann"
    assert not {"password_hash", "pin_hash"} & set(data["account"])


def test_languages(app, ann):
    ann.post("/account", lang="sheng", theme="dark")
    page = ann.get("/me")
    assert "Ingia job" in page and 'data-theme="dark"' in page
    assert "Umeingia" in ann.post("/me/clock/in")


def test_shout_outs(app, ann, boss):
    assert "to yourself" in ann.post("/team", to_id="2", message="Me!")
    ann.post("/team", to_id="3", message="<b>Asante</b>")
    page = boss.get("/team")
    assert "&lt;b&gt;Asante" in page


def test_every_page_opens_with_sample_people(tmp_path, watch):
    fresh = create_app(DATABASE=str(tmp_path / "s.db"), SECRET_KEY="test")
    b = Browser(fresh)
    b.post("/setup", company="Duka", name="Me", email="me@x.com", password="long-enough", sample="on")
    for url in ("/admin", "/admin?day=2026-03-08", "/admin/tasks", "/admin/people", "/admin/people/2", "/admin/leave",
                "/admin/pay", "/admin/pay?month=2026-02", "/admin/pay/month.csv", "/admin/reports", "/admin/settings",
                "/admin/rollcall", "/admin/activity", "/team", "/account", "/privacy", "/offline", "/sw.js", "/app.webmanifest"):
        assert b.client.get(url).status_code == 200, url
    e = Browser(fresh)
    e.post("/login", email="brian@example.com", password="sample-pass")
    for lang in ("en", "sw", "sheng"):
        e.get(f"/language/{lang}")
        for url in ("/me", "/me/history", "/me/leave", "/team", "/account", "/me/data.json"):
            assert e.client.get(url).status_code == 200, url


def test_upgrade_from_the_first_version(tmp_path):
    import sqlite3
    old = sqlite3.connect(tmp_path / "old.db")
    old.executescript("""
        CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT, email TEXT UNIQUE, password_hash TEXT, role TEXT,
          job_title TEXT DEFAULT '', starts_at TEXT DEFAULT '08:00', active INTEGER DEFAULT 1,
          must_change_password INTEGER DEFAULT 0, session_no INTEGER DEFAULT 1, is_sample INTEGER DEFAULT 0, created_at TEXT);
        CREATE TABLE shifts (id INTEGER PRIMARY KEY, user_id INTEGER, started_at TEXT, ended_at TEXT,
          in_by INTEGER, out_by INTEGER, in_note TEXT DEFAULT '', out_note TEXT DEFAULT '');
        INSERT INTO users (name, email, role, password_hash) VALUES ('Old hand', 'old@x.com', 'employee', 'x');
    """)
    old.close()
    app = create_app(DATABASE=str(tmp_path / "old.db"), SECRET_KEY="test")
    assert rows(app, "SELECT name, workdays, lang FROM users") == [{"name": "Old hand", "workdays": "123456", "lang": "en"}]


def test_nobody_is_late_on_a_holiday(app, ann, watch):
    watch.time = at(2026, 6, 1, 9)
    page = ann.post("/me/clock/in")
    assert "Madaraka Day" in page and "min late" not in page
