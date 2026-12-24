import re
from datetime import datetime, timedelta, timezone

import pytest

from kazi import auth, clock, create_app, db, door, limit

# Tuesday, 10:00 in Nairobi
MORNING = datetime(2026, 3, 10, 7, 0, tzinfo=timezone.utc)


@pytest.fixture
def watch(monkeypatch):
    """A clock the test can move."""
    class Watch:
        time = MORNING

        def forward(self, **kw):
            self.time += timedelta(**kw)

    w = Watch()
    monkeypatch.setattr(clock, "now", lambda: w.time)
    return w


@pytest.fixture
def app(tmp_path, watch):
    limit.misses.clear()
    app = create_app(DATABASE=str(tmp_path / "test.db"), SECRET_KEY="test", TESTING=True)
    with app.app_context():
        auth.add_user("Boss", "boss@x.com", "boss-password", "admin")
        auth.add_user("Ann", "ann@x.com", "ann-password", "employee")
        auth.add_user("Ben", "ben@x.com", "ben-password", "employee")
        db.get_db().commit()
    return app


class Browser:
    def __init__(self, app, name=None):
        self.client = app.test_client()
        if name:
            self.post("/login", email=f"{name}@x.com", password=f"{name}-password")

    def get(self, url):
        return self.client.get(url, follow_redirects=True).text

    def post(self, url, **form):
        token = re.search(r'name="csrf" value="([^"]+)"', self.get("/login"))
        return self.client.post(url, data={"csrf": token[1], **form}, follow_redirects=True).text


@pytest.fixture
def ann(app):
    return Browser(app, "ann")


@pytest.fixture
def boss(app):
    return Browser(app, "boss")


def rows(app, sql):
    with app.app_context():
        return [dict(r) for r in db.all_rows(sql)]


def test_a_day_with_a_break(app, ann, watch):
    assert "checked in" in ann.post("/me/clock/in")
    watch.forward(hours=3)
    ann.post("/me/clock/break")
    watch.forward(minutes=45)
    ann.post("/me/clock/resume")
    watch.forward(hours=2)
    assert "5h 00m" in ann.post("/me/clock/out")


def test_cannot_check_in_twice(app, ann):
    ann.post("/me/clock/in")
    assert "already checked in" in ann.post("/me/clock/in")
    assert len(rows(app, "SELECT * FROM shifts")) == 1


def test_late_only_after_grace(app, ann, boss, watch):
    watch.time = datetime(2026, 3, 10, 5, 10, tzinfo=timezone.utc)
    assert "min late" not in ann.post("/me/clock/in")
    watch.time = datetime(2026, 3, 11, 5, 11, tzinfo=timezone.utc)
    ben = Browser(app, "ben")
    assert "11 min late" in ben.post("/me/clock/in")


def test_only_one_task_runs_at_a_time(app, ann, boss, watch):
    boss.post("/admin/tasks", title="First", assigned_to="2")
    boss.post("/admin/tasks", title="Second", assigned_to="2")
    assert "Check in before" in ann.post("/me/tasks/1/start")
    ann.post("/me/clock/in")
    ann.post("/me/tasks/1/start")
    watch.forward(minutes=30)
    assert "0h 30m" in boss.get("/admin/tasks")
    ann.post("/me/tasks/2/start")
    watch.forward(minutes=10)
    ann.post("/me/clock/out")
    logs = rows(app, "SELECT * FROM work_logs ORDER BY id")
    assert [bool(r["ended_at"]) for r in logs] == [True, True]
    assert logs[0]["ended_at"] == logs[1]["started_at"]


def test_cannot_touch_someone_elses_task(app, ann, boss):
    boss.post("/admin/tasks", title="Ben's job", assigned_to="3")
    assert "Ben&#39;s job" not in ann.get("/me")
    ann.post("/me/clock/in")
    for action in ("start", "finish"):
        assert "is not on your list" in ann.post(f"/me/tasks/1/{action}")
    assert rows(app, "SELECT status FROM tasks") == [{"status": "todo"}]


def test_admin_checks_someone_out_with_a_reason(app, ann, boss, watch):
    ann.post("/me/clock/in")
    watch.forward(hours=2)
    assert "Write a reason" in boss.post("/admin/clock/2/out")
    assert "Checked out Ann" in boss.post("/admin/clock/2/out", at="2026-03-10T11:30", note="Child is sick")
    shift = rows(app, "SELECT * FROM shifts")[0]
    assert shift["ended_at"] == "2026-03-10 08:30:00"
    assert (shift["out_by"], shift["out_note"]) == (1, "Child is sick")
    assert "Child is sick" in boss.get("/admin/activity")


def test_admin_times_must_make_sense(app, ann, boss, watch):
    ann.post("/me/clock/in")
    watch.forward(hours=1)
    assert "must be after" in boss.post("/admin/clock/2/out", at="2026-03-10T09:00", note="x")
    assert "in the future" in boss.post("/admin/clock/2/out", at="2026-03-10T15:00", note="x")
    ann.post("/me/clock/out")
    assert "Kazi already has" in boss.post("/admin/clock/2/in", at="2026-03-10T10:30", note="x")


def test_backdated_checkout_trims_breaks_and_tasks(app, ann, boss, watch):
    boss.post("/admin/tasks", title="Job", assigned_to="2")
    ann.post("/me/clock/in")
    watch.forward(hours=1)
    ann.post("/me/tasks/1/start")
    watch.forward(hours=1)
    ann.post("/me/clock/break")
    watch.forward(hours=1)
    boss.post("/admin/clock/2/out", at="2026-03-10T11:30", note="Left early")
    assert rows(app, "SELECT * FROM breaks") == []
    assert rows(app, "SELECT ended_at FROM work_logs") == [{"ended_at": "2026-03-10 08:30:00"}]


def test_forgotten_checkout(app, ann, boss, watch):
    ann.post("/me/clock/in")
    watch.forward(hours=22)
    assert "You did not check out" in ann.get("/me")
    assert "Did not check out" in boss.get("/admin")
    assert "Write the time" in ann.post("/me/clock/out")
    ann.post("/me/clock/forgot", at="2026-03-10T17:00")
    assert rows(app, "SELECT ended_at FROM shifts") == [{"ended_at": "2026-03-10 14:00:00"}]
    assert "added this time later" in boss.get("/admin/people/2")


def test_night_shift_carries_over_midnight(app, ann, boss, watch):
    watch.time = datetime(2026, 3, 10, 17, 0, tzinfo=timezone.utc)
    ann.post("/me/clock/in")
    watch.forward(hours=6)
    assert "6h 00m" in ann.get("/me")
    assert "6h 00m" in boss.get("/admin")


def test_everyone_out(app, ann, boss, watch):
    ann.post("/me/clock/in")
    Browser(app, "ben").post("/me/clock/in")
    watch.forward(minutes=5)
    assert "Checked out 2 people" in boss.post("/admin/clock/everyone-out", note="Fire alarm")


def test_employees_stay_out_of_admin(app, ann):
    for url in ("/admin", "/admin/tasks", "/admin/people", "/admin/people/3", "/admin/reports",
                "/admin/reports.csv", "/admin/activity", "/admin/settings"):
        assert ann.client.get(url).status_code == 403
        assert Browser(app).client.get(url).status_code == 302
    ann.post("/admin/clock/3/in", note="x")
    ann.post("/admin/settings/remove-samples")
    assert rows(app, "SELECT * FROM shifts") == []


def test_posts_need_the_token(app, ann):
    ann.client.post("/me/clock/in")
    assert rows(app, "SELECT * FROM shifts") == []


def test_login_locks_after_five_misses(app):
    b = Browser(app)
    for _ in range(5):
        assert "is not correct" in b.post("/login", email="ann@x.com", password="nope")
    assert "too many" in b.post("/login", email="ann@x.com", password="ann-password")


def test_new_person_must_change_password(app, boss):
    page = boss.post("/admin/people", name="Cate", email="cate@x.com", starts_at="08:00", workdays="1")
    password = re.search(r"first password is (\S+)", page)[1]
    cate = Browser(app)
    assert "Set your own password" in cate.post("/login", email="cate@x.com", password=password)
    assert "Set your own password" in cate.get("/me")
    cate.post("/password", current=password, new="my-own-password")
    assert "My tasks" in cate.get("/me")


def test_reset_and_switch_off_sign_people_out(app, ann, boss):
    boss.post("/admin/people/2/password")
    assert "Log in" in ann.get("/me")
    ben = Browser(app, "ben")
    boss.post("/admin/people/3/active")
    assert "Log in" in ben.get("/me")


def test_csv_export(app, ann, boss, watch):
    boss.post("/admin/people/2", name="=cmd()", email="ann@x.com", starts_at="08:00", workdays="1")
    ann.post("/me/clock/in")
    watch.forward(hours=1, minutes=30)
    ann.post("/me/clock/out")
    text = boss.get("/admin/reports.csv?from=2026-03-01&to=2026-03-31")
    assert "'=cmd(),2026-03-10,10:00,11:30,0,1.5," in text


def test_setup_closes_after_first_admin(app, tmp_path):
    fresh = create_app(DATABASE=str(tmp_path / "fresh.db"), SECRET_KEY="test")
    b = Browser(fresh)
    assert "at work now" in b.post("/setup", company="Duka", name="Me", email="me@x.com",
                                password="long-enough", sample="on")
    assert "first admin account" not in Browser(fresh).get("/setup")
    for url in ("/admin/tasks", "/admin/people", "/admin/people/2", "/admin/reports", "/admin/activity",
                "/admin/settings", "/admin?day=2026-03-09", "/admin/tasks/1", "/admin/tasks?show=done"):
        assert b.client.get(url).status_code == 200, url
    b.post("/admin/settings/remove-samples")
    assert "Add the first employee" in b.get("/admin")
