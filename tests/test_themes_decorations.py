"""Themes the site owner installs (theme packs) and holiday and season decorations."""
import io
import json
import zipfile
from datetime import date

import pytest
from sqlmodel import Session

from app import decorations, themepacks, themes
from app.db import User, site_engine
from test_security import _signed_in, _user


# ---------- decorations ----------
@pytest.mark.parametrize("day,key", [
    (date(2026, 12, 23), "christmas"), (date(2026, 12, 1), "christmas"), (date(2026, 12, 27), "summer"),
    (date(2026, 12, 31), "newyear"), (date(2027, 1, 2), "newyear"), (date(2027, 1, 3), "summer"),
    (date(2027, 2, 6), "waitangi"), (date(2027, 3, 26), "easter"), (date(2027, 3, 29), "easter"),
    (date(2027, 3, 30), "autumn"), (date(2027, 4, 25), "anzac"), (date(2026, 7, 10), "matariki"),
    (date(2026, 7, 6), "matariki"), (date(2026, 7, 12), "matariki"), (date(2026, 7, 13), "winter"),
    (date(2026, 11, 5), "guyfawkes"), (date(2026, 10, 1), "spring"), (date(2026, 8, 31), "winter"),
])
def test_decoration_follows_the_nz_calendar(day, key):
    assert decorations.for_day(day)["key"] == key


def test_easter_dates():
    assert decorations.easter(2024) == date(2024, 3, 31)
    assert decorations.easter(2025) == date(2025, 4, 20)
    assert decorations.easter(2026) == date(2026, 4, 5)


def test_every_decoration_has_a_drawing():
    from app.main import STATIC
    for key in decorations.LABELS:
        assert (STATIC / "deco" / f"{key}.svg").exists(), key
        assert f".deco-{key} " in (STATIC / "app.css").read_text()


def test_decorations_show_until_turned_off(client):
    user = _user(client, "decouser")
    _signed_in(client, user)
    assert 'class="deco deco-' in client.get("/").text
    client.post("/me", data={"appearance": "1", "theme": "bush"}, follow_redirects=False)  # box unticked
    assert 'class="deco deco-' not in client.get("/").text
    client.post("/me", data={"appearance": "1", "decorations": "1"}, follow_redirects=False)
    assert 'class="deco deco-' in client.get("/").text
    client.post("/me", data={"text_size": "normal"}, follow_redirects=False)  # another form leaves it alone
    with Session(site_engine) as s:
        assert s.get(User, user.id).decorations


# ---------- theme packs ----------
def _pack(pid="sunset", css=".panel { border-radius: 2px; }", **extra) -> dict:
    meta = {"id": pid, "label": "Sunset", "about": "Orange", "light": dict(themes.THEMES["bush"]["light"]),
            "dark": dict(themes.THEMES["bush"]["dark"]), **extra}
    return meta, css


def _zip(meta, css="", fonts=None) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("theme.json", json.dumps(meta))
        if css:
            z.writestr("theme.css", css)
        for name, data in (fonts or {}).items():
            z.writestr(f"fonts/{name}", data)
    return buf.getvalue()


def test_included_packs_load():
    packs = themepacks.packs()
    assert {"riso", "seventies"} <= set(packs)
    css = themepacks.css()
    for pid in ("riso", "seventies"):
        assert f":root[data-theme={pid}]" in css
        assert f"/theme-fonts/{pid}/" in css


@pytest.mark.parametrize("css,why", [
    ("@import url(x.css);", "@import"), ("body { background: url(https://evil.example/x.png) }", "url()"),
    ("@font-face { font-family: X }", "@font-face"), ("a { b: c", "braces"), ("x { content: '\\41' }", "backslash"),
])
def test_unsafe_css_is_refused(css, why):
    meta, _ = _pack()
    with pytest.raises(themepacks.BadPack, match=why.replace("(", r"\(").replace(")", r"\)")):
        themepacks.read_zip(_zip(meta, css))


def test_data_images_are_allowed():
    meta, _ = _pack()
    pack = themepacks.read_zip(_zip(meta, 'body { background-image: url("data:image/svg+xml,%3Csvg%3E") }'))
    assert "data:image" in pack["css"]


def test_bad_packs_are_refused():
    meta, css = _pack()
    for bad, words in ((dict(meta, id="bush"), "comes with Payday"), (dict(meta, id="riso"), "comes with Payday"),
                       (dict(meta, id="Bad Id"), "lowercase"), (dict(meta, label=""), "label")):
        with pytest.raises(themepacks.BadPack, match=words):
            themepacks.read_zip(_zip(bad, css))
    no_ink = dict(meta, light={k: v for k, v in meta["light"].items() if k != "ink"})
    with pytest.raises(themepacks.BadPack, match="missing ink"):
        themepacks.read_zip(_zip(no_ink, css))
    with pytest.raises(themepacks.BadPack, match="WOFF2"):
        themepacks.read_zip(_zip(dict(meta, fonts=[{"family": "X", "file": "x.woff2"}]), css, {"x.woff2": b"nope"}))
    with pytest.raises(themepacks.BadPack, match="zip"):
        themepacks.read_zip(b"not a zip")


def test_download_installs_again():
    riso = themepacks.packs()["riso"]
    raw = themepacks.to_zip(riso)
    meta = json.loads(zipfile.ZipFile(io.BytesIO(raw)).read("theme.json"))
    meta["id"] = "riso-copy"
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        fonts = {n[6:]: z.read(n) for n in z.namelist() if n.startswith("fonts/")}
        css = z.read("theme.css").decode()
    pack = themepacks.read_zip(_zip(meta, css, fonts))
    assert pack["id"] == "riso-copy" and len(pack["fonts"]) == 3


def test_owner_installs_people_choose_owner_removes(client):
    owner = _user(client, "themeowner", owner=True)
    _signed_in(client, owner)
    meta, css = _pack(fonts=[{"family": "Sunset Sans", "file": "sunset.woff2", "weight": "400 700"}])
    font = b"wOF2" + b"\0" * 100
    r = client.post("/site/themes", files={"file": ("sunset.zip", _zip(meta, css, {"sunset.woff2": font}), "application/zip")},
                    follow_redirects=False)
    assert "themeinstalled" in r.headers["location"]
    assert "Sunset" in client.get("/site").text
    sheet = client.get("/theme.css").text
    assert ":root[data-theme=sunset]" in sheet and "Sunset Sans" in sheet
    assert client.get("/theme-fonts/sunset/sunset.woff2").content == font
    assert client.get("/theme-fonts/sunset/other.woff2").status_code == 404

    person = _user(client, "themeperson")
    _signed_in(client, person)
    assert 'value="sunset"' in client.get("/settings?tab=you").text
    client.post("/me", data={"appearance": "1", "theme": "sunset", "decorations": "1"}, follow_redirects=False)
    assert 'data-theme="sunset"' in client.get("/").text
    client.post("/me", data={"theme": "nonsense"}, follow_redirects=False)
    with Session(site_engine) as s:
        assert s.get(User, person.id).theme == "sunset"
    r = client.post("/site/themes", files={"file": ("x.zip", _zip(meta, css), "application/zip")}, follow_redirects=False)
    assert r.status_code in (303, 403) and "themeinstalled" not in r.headers.get("location", "")  # owners only

    _signed_in(client, owner)
    r = client.post("/site/themes", files={"file": ("bad.zip", b"junk", "application/zip")}, follow_redirects=False)
    assert "badtheme" in r.headers["location"]
    client.post("/site/themes/riso/remove", follow_redirects=False)
    assert "riso" in themepacks.packs()  # included ones stay
    r = client.post("/site/themes/sunset/remove", follow_redirects=False)
    assert "themeremoved" in r.headers["location"]
    assert "sunset" not in themepacks.packs()
    with Session(site_engine) as s:
        assert s.get(User, person.id).theme == themes.DEFAULT
    assert ":root[data-theme=sunset]" not in client.get("/theme.css").text


def test_owner_downloads_a_theme(client):
    owner = _user(client, "themeowner2", owner=True)
    _signed_in(client, owner)
    r = client.get("/site/themes/seventies.zip")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    assert "theme.json" in zipfile.ZipFile(io.BytesIO(r.content)).namelist()
