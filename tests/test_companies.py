import re

import pytest

from kazi import companies, db, door, limit
from tests.test_kazi import Browser, watch  # noqa: F401
from tests.test_online import online  # noqa: F401


def register(app, name, sample=False, address="1.1.1.1"):
    b = Browser(app)
    b.client.environ_base["HTTP_X_FORWARDED_FOR"] = address
    token = re.search(r'name="csrf" value="([^"]+)"', b.get("/login"))[1]
    form = dict(csrf=token, company=f"{name} Ltd", name=name, email=f"{name}@x.com", password="long-enough")
    if sample:
        form["sample"] = "on"
    b.page = b.client.post("/signup", data=form, follow_redirects=True).text
    return b


@pytest.fixture
def site(online):
    Browser(online).post("/setup", setup_code="abc123", company="Owner Ltd", name="Owner", email="owner@x.com",
                         password="long-enough")
    return online


def hire(boss, name):
    page = boss.post("/admin/people", name=name, email=f"{name}@staff.com", starts_at="08:00", workdays="2")
    return re.search(r"first password is (\S+)", page)[1]


def enter(app, name, password):
    b = Browser(app)
    b.post("/login", email=f"{name}@staff.com", password=password)
    b.post("/password", current=password, new="my-own-password")
    return b


def test_register_and_look_around(site):
    asha = register(site, "asha", sample=True)
    assert "Your account is ready" in asha.page and "Asha Ltd".lower() in asha.page.lower()
    assert "Brian Mutua" in asha.get("/admin/people")
    for url in ("/admin", "/admin/tasks", "/admin/leave", "/admin/pay", "/admin/reports", "/admin/settings", "/team"):
        assert asha.client.get(url).status_code == 200


def test_businesses_never_see_each_other(site):
    asha, omar = register(site, "asha"), register(site, "omar")
    hire(asha, "wanja")
    hire(omar, "kip")
    owner = Browser(site)
    owner.post("/login", email="owner@x.com", password="long-enough")
    for who, mine, others in ((asha, "wanja", ("kip",)), (omar, "kip", ("wanja",)), (owner, None, ("wanja", "kip"))):
        pages = "".join(who.get(u) for u in ("/admin", "/admin/people", "/admin/reports", "/admin/pay",
                                             "/admin/activity", "/team", "/admin/people/2"))
        assert not mine or mine in pages
        assert not any(o in pages for o in others)


def test_one_email_one_business(site):
    asha, omar = register(site, "asha"), register(site, "omar")
    assert "has an account" in register(site, "asha").page
    hire(asha, "wanja")
    assert "A different person has this email" in omar.post(
        "/admin/people", name="W", email="WANJA@staff.com", starts_at="08:00", workdays="2")
    # after a change of email the old one is free again
    asha.post("/admin/people/2", name="wanja", email="new@staff.com", starts_at="08:00", workdays="2")
    assert "first password is" in omar.post(
        "/admin/people", name="W", email="wanja@staff.com", starts_at="08:00", workdays="2")


def test_door_only_opens_its_own_business(site, watch):
    asha, omar = register(site, "asha"), register(site, "omar")
    staff = {}
    for boss, name in ((asha, "wanja"), (omar, "kip")):
        staff[name] = enter(site, name, hire(boss, name))
        boss.post("/admin/settings", company="Co", grace_minutes="10", week_hours="52", annual_leave="21", door_on="on")
    links = {n: re.search(r'href="https://[^/]+(/door/[^"]+)"', b.get("/admin/settings"))[1]
             for n, b in (("wanja", asha), ("kip", omar))}
    assert links["wanja"].startswith("/door/2.") and links["kip"].startswith("/door/3.")
    with site.test_request_context():
        db.use(2)
        code = door.link_code()
    kip = staff["kip"]
    kip.get(f"/d/{code}")
    assert "Scan the code at the door before" in kip.post("/me/clock/in")
    wanja = staff["wanja"]
    wanja.get(f"/d/{code}")
    assert "You are checked in" in wanja.post("/me/clock/in")
    # a link with the number swapped, or nonsense, opens nothing
    guest = Browser(site)
    for bad in (links["wanja"].replace("2.", "3.", 1), "/door/99.x", "/door/x.y", "/door/-1.x", "/d/99.x", "/door/2."):
        assert guest.client.get(bad).status_code == 404, bad


def test_failed_login_hides_the_business(site):
    register(site, "asha")
    page = Browser(site).post("/login", email="asha@x.com", password="wrong")
    assert "not correct" in page and "asha ltd" not in page.lower()


def test_sample_people_cannot_log_in(site):
    asha = register(site, "asha", sample=True)
    assert "not correct" in Browser(site).post("/login", email="brian@example.com", password="sample-pass")
    brian = re.search(r'/admin/people/(\d+)">Brian', asha.get("/admin/people"))[1]
    assert "sample employee" in asha.post(f"/admin/people/{brian}/password")
    asha.post(f"/admin/people/{brian}", name="Brian", email="b@real.com", starts_at="08:00", workdays="2")
    assert "New password for Brian" in asha.post(f"/admin/people/{brian}/password")


def test_delete_business(site):
    asha = register(site, "asha")
    second = Browser(site)
    second.post("/login", email="asha@x.com", password="long-enough")
    assert "not deleted" in asha.post("/admin/settings/delete-business", password="nope")
    assert "are deleted" in asha.post("/admin/settings/delete-business", password="long-enough")
    assert "Log in" in second.get("/admin")
    with site.app_context():
        assert not companies.path(2).exists()
        assert companies.of("asha@x.com") is None
    # numbers aren't reused, so an old session can't land in a new business
    register(site, "omar")
    assert "Log in" in second.get("/admin")


def test_owner_business_cannot_be_deleted(site):
    owner = Browser(site)
    owner.post("/login", email="owner@x.com", password="long-enough")
    assert "Delete this business" not in owner.get("/admin/settings")
    owner.post("/admin/settings/delete-business", password="long-enough")
    assert "Owner Ltd" in owner.get("/admin")


def test_limits(site, monkeypatch):
    for n in range(5):
        assert "ready" in register(site, f"a{n}").page
    assert "too many new accounts" in register(site, "a6").page
    monkeypatch.setattr(companies, "MOST_COMPANIES", 6)
    assert "cannot accept more" in register(site, "b", address="2.2.2.2").page


def test_signup_can_be_closed(site):
    from pathlib import Path
    assert "Create an account" in Browser(site).get("/")
    Path(site.instance_path, "signup_off").touch()
    assert "/signup" not in Browser(site).get("/") + Browser(site).get("/login")
    assert "ready" not in register(site, "asha").page


def test_old_sessions_and_links_still_work(site):
    """Before sign-up existed there was one business and no numbers in links."""
    with site.test_request_context():
        db.use(1)
        db.save_setting("door_link", "oldkey")
        db.get_db().commit()
    assert Browser(site).client.get("/door/oldkey").status_code == 200
    owner = Browser(site)
    owner.post("/login", email="owner@x.com", password="long-enough")
    with owner.client.session_transaction() as s:
        s.pop("company")
    assert "Owner Ltd" in owner.get("/admin")
