import json
import re

from tests.test_kazi import Browser, app, ann, watch  # noqa: F401


def test_front_page_is_ready_for_search(app):
    page = Browser(app).get("/")
    assert page.count("<h1>") == 1
    assert "noindex" not in page
    assert 120 <= len(re.search(r'name="description" content="([^"]+)"', page)[1]) <= 165
    assert len(re.search(r"<title>(.+)</title>", page)[1]) <= 60
    assert json.loads(re.search(r'ld\+json">(.+?)</script>', page, re.S)[1])["name"] == "Kazi"
    images = re.findall(r"<img [^>]+>", page)
    assert images and all('alt="' in i and "width=" in i for i in images)
    client = app.test_client()
    for src in re.findall(r'<img src="([^"]+)"', page):
        assert client.get(src).status_code == 200


def test_private_pages_stay_out_of_search(app, ann):
    assert "noindex" in Browser(app).get("/login")
    assert "noindex" in ann.get("/me")
    robots = Browser(app).get("/robots.txt")
    assert "Disallow: /door/" in robots and "/sitemap.xml" in robots


def test_whatsapp_button_needs_a_number(app):
    boss = Browser(app, "boss")
    settings = dict(company="Duka", grace_minutes="10", week_hours="52", annual_leave="21")
    assert "wa.me" not in Browser(app).get("/")
    assert "not a Kenyan phone number" in boss.post("/admin/settings", contact_phone="12", **settings)
    boss.post("/admin/settings", contact_phone="0712 345 678", **settings)
    assert "wa.me/254712345678" in Browser(app).get("/")


def test_no_emojis_anywhere(app):
    from pathlib import Path
    for path in Path("kazi").rglob("*"):
        if path.suffix in (".html", ".py", ".js", ".css"):
            assert not re.search("[\U0001F000-\U0001FAFF\u2600-\u27BF]", path.read_text()), path
