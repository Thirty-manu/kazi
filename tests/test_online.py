import re

import pytest

from kazi import create_app, limit
from tests.test_kazi import Browser, app, watch  # noqa: F401


@pytest.fixture
def online(tmp_path, monkeypatch):
    limit.misses.clear()
    data = tmp_path / "data"
    data.mkdir()
    (data / "setup_code").write_text("abc123\n")
    (data / "public_address").write_text("https://kazi.vercel.app\n")
    monkeypatch.setenv("KAZI_DATA", str(data))
    monkeypatch.setenv("KAZI_ONLINE", "1")
    return create_app()


def test_setup_needs_the_code_online(online):
    b = Browser(online)
    form = dict(company="Duka", name="Me", email="me@x.com", password="long-enough", sample="on")
    assert "sample employees" not in b.get("/setup")
    assert "not correct" in b.post("/setup", **form)
    assert "not correct" in b.post("/setup", setup_code="wrong", **form)
    page = b.post("/setup", setup_code="abc123", **form)
    assert "There are no employees" in page


def test_links_use_the_public_address(online):
    b = Browser(online)
    b.post("/setup", setup_code="abc123", company="Duka", name="Me", email="me@x.com", password="long-enough")
    page = b.get("/admin/settings")
    assert re.search(r'href="https://kazi\.vercel\.app/door/', page)
    reply = Browser(online).client.get("/")
    assert 'rel="canonical" href="https://kazi.vercel.app/"' in reply.text
    assert reply.headers["Cache-Control"] == "private, no-store"


def test_one_visitor_does_not_lock_out_another(app):
    def attempt(address, password):
        b = Browser(app)
        token = re.search(r'name="csrf" value="([^"]+)"', b.get("/login"))[1]
        return b.client.post("/login", data={"csrf": token, "email": "ann@x.com", "password": password},
                             headers={"X-Forwarded-For": address}, follow_redirects=True).text
    for _ in range(6):
        page = attempt("41.90.1.1", "nope")
    assert "too many" in page
    assert "My tasks" in attempt("41.90.2.2", "ann-password")
    for n in range(30):
        attempt(f"10.0.0.{n}", "nope")
    assert "too many" in attempt("41.90.3.3", "ann-password")
