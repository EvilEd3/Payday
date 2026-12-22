"""Theme packs: themes the site owner installs, on top of the colour schemes in app/themes.py.

A pack is a .zip (or, for the included ones, a folder in app/theme_packs/) holding:

  theme.json   required: id, label, about, and a "light" and "dark" set of colour tokens (the same names as
               app/themes.py). Optional: "ahead" [light, dark] colours for forecast pays, and "fonts", a list of
               {"family", "file", "weight", "style"} for font files in fonts/.
  theme.css    optional: extra styling. It only applies while the theme is chosen, so write plain rules
               (".panel { border-radius: 4px }"); "&" stands for the page's root element. No @import,
               @font-face or url() other than data: images: fonts come from theme.json.
  fonts/*.woff2  optional font files named in theme.json.

docs/themes.md describes the format for people making one. Installed packs live in the site database (ThemePack),
so a whole-site backup carries them, and any copy of the app serves them.
"""
import base64
import hashlib
import io
import json
import re
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from sqlmodel import Session, select

from . import themes
from .db import ThemePack, User

INCLUDED_DIR = Path(__file__).parent / "theme_packs"
MAX_ZIP = 3 * 1024 * 1024
MAX_CSS = 64 * 1024
MAX_FONT = 600 * 1024
MAX_FONTS = 6
ID_RE = re.compile(r"^[a-z][a-z0-9-]{1,29}$")
HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
FILE_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,60}\.woff2$")
FAMILY_RE = re.compile(r"^[A-Za-z0-9 ]{1,40}$")
WEIGHT_RE = re.compile(r"^[1-9]00( [1-9]00)?$")
TOKENS = tuple(themes.THEMES[themes.DEFAULT]["light"])  # every pack sets all of these, in light and dark
OPTIONAL_TOKENS = ("c2", "c3", "c4", "c5", "c6", "c7", "c8")


class BadPack(ValueError):
    """Why a theme pack can't be installed, in words for the owner."""


def _check_css(css: str) -> str:
    if len(css.encode()) > MAX_CSS:
        raise BadPack("theme.css is over 64 KB.")
    low = re.sub(r"/\*.*?\*/", "", css, flags=re.S).lower()
    for bad, why in (("@import", "@import"), ("@font-face", "@font-face (list fonts in theme.json)"),
                     ("@charset", "@charset"), ("@namespace", "@namespace"), ("expression(", "expression()"),
                     ("javascript:", "javascript: links"), ("behavior:", "behavior"), ("-moz-binding", "-moz-binding"),
                     ("<", "the < character"), ("\\", "backslash escapes")):
        if bad in low:
            raise BadPack(f"theme.css can't use {why}.")
    for m in re.finditer(r"url\(\s*(['\"]?)([^'\")]*)", low):
        if not m.group(2).startswith("data:image/"):
            raise BadPack("theme.css can only use url() for data:image/ pictures, so a theme never loads anything "
                          "from another site.")
    if low.count("{") != low.count("}"):
        raise BadPack("theme.css has unbalanced { and } braces.")
    return css


def _check_colours(name: str, tokens) -> dict:
    if not isinstance(tokens, dict):
        raise BadPack(f'theme.json needs a "{name}" set of colours.')
    missing = [k for k in TOKENS if k not in tokens]
    if missing:
        raise BadPack(f'The "{name}" colours are missing {", ".join(missing)}.')
    out = {}
    for k, v in tokens.items():
        if k not in TOKENS and k not in OPTIONAL_TOKENS:
            continue
        if not isinstance(v, str) or not HEX_RE.match(v):
            raise BadPack(f'"{name}.{k}" should be a colour like #1A2B3C.')
        out[k] = v.upper()
    return out


def check(meta: dict, css: str, fonts: dict[str, bytes], included: bool = False) -> dict:
    """A pack's parts -> the checked pack (fonts base64-encoded), or BadPack."""
    if not isinstance(meta, dict):
        raise BadPack("theme.json should be a JSON object.")
    pid = str(meta.get("id", ""))
    if not ID_RE.match(pid):
        raise BadPack('The theme\'s "id" should be 2 to 30 lowercase letters, numbers or dashes, starting with a letter.')
    if pid in themes.THEMES or (not included and (INCLUDED_DIR / pid).is_dir()):
        raise BadPack(f'"{pid}" is the name of a theme that comes with Payday. Give yours another id.')
    label = " ".join(str(meta.get("label", "")).split())[:30]
    if not label:
        raise BadPack('theme.json needs a "label", the name people see.')
    about = " ".join(str(meta.get("about", "")).split())[:120]
    pack = {"id": pid, "label": label, "about": about, "author": " ".join(str(meta.get("author", "")).split())[:60],
            "light": _check_colours("light", meta.get("light")), "dark": _check_colours("dark", meta.get("dark"))}
    ahead = meta.get("ahead")
    if ahead is not None:
        if not (isinstance(ahead, list) and len(ahead) == 2 and all(isinstance(a, str) and HEX_RE.match(a) for a in ahead)):
            raise BadPack('"ahead" should be two colours, for light and dark: ["#2F4F73", "#8FB0DA"].')
        pack["ahead"] = [a.upper() for a in ahead]
    listed = meta.get("fonts") or []
    if not isinstance(listed, list) or len(listed) > MAX_FONTS:
        raise BadPack(f'"fonts" should be a list of at most {MAX_FONTS} fonts.')
    pack["fonts"] = []
    for f in listed:
        if not isinstance(f, dict):
            raise BadPack('Each font in "fonts" should be an object with "family" and "file".')
        family, file = str(f.get("family", "")), str(f.get("file", ""))
        weight, style = str(f.get("weight", "400")), str(f.get("style", "normal"))
        if not FAMILY_RE.match(family):
            raise BadPack(f'The font family "{family[:40]}" should be letters, numbers and spaces.')
        if not FILE_RE.match(file) or file not in fonts:
            raise BadPack(f'The font file "{file[:60]}" should be a .woff2 file in the fonts folder.')
        if not WEIGHT_RE.match(weight) or style not in ("normal", "italic"):
            raise BadPack(f'The font "{family}" needs a weight like 400 or "300 900", and a style of normal or italic.')
        data = fonts[file]
        if len(data) > MAX_FONT or data[:4] != b"wOF2":
            raise BadPack(f'"{file}" isn\'t a WOFF2 font of 600 KB or less.')
        pack["fonts"].append({"family": family, "file": file, "weight": weight, "style": style,
                              "data": base64.b64encode(data).decode()})
    pack["css"] = _check_css(css or "")
    return pack


def read_zip(raw: bytes) -> dict:
    """An uploaded .zip -> the checked pack."""
    if len(raw) > MAX_ZIP:
        raise BadPack("That file is over 3 MB.")
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile:
        raise BadPack("That isn't a .zip file. A theme is a .zip with theme.json inside.") from None
    with z:
        names = {i.filename: i for i in z.infolist() if not i.is_dir()}
        # a pack zipped from its folder has everything one folder down; accept that too
        root = ""
        if "theme.json" not in names:
            tops = {n.split("/")[0] for n in names}
            if len(tops) == 1 and f"{next(iter(tops))}/theme.json" in names:
                root = next(iter(tops)) + "/"
            else:
                raise BadPack("There's no theme.json in that .zip.")
        if sum(i.file_size for i in names.values()) > MAX_ZIP * 2:
            raise BadPack("That theme is too big once unzipped.")

        def get(name: str) -> bytes | None:
            i = names.get(root + name)
            return z.read(i) if i else None
        try:
            meta = json.loads(get("theme.json"))
        except (ValueError, UnicodeDecodeError):
            raise BadPack("theme.json isn't valid JSON.") from None
        css = (get("theme.css") or b"").decode("utf-8", "replace")
        fonts = {n[len(root) + 6:]: z.read(i) for n, i in names.items() if n.startswith(root + "fonts/")}
    return check(meta, css, fonts)


def read_folder(folder: Path) -> dict:
    fonts = {p.name: p.read_bytes() for p in (folder / "fonts").glob("*.woff2")} if (folder / "fonts").is_dir() else {}
    css = (folder / "theme.css").read_text() if (folder / "theme.css").exists() else ""
    return check(json.loads((folder / "theme.json").read_text()), css, fonts, included=True)


def to_zip(pack: dict) -> bytes:
    """A pack back into the .zip it installs from: a starting point for making your own."""
    meta = {k: v for k, v in pack.items() if k not in ("css", "fonts", "included")}
    meta["fonts"] = [{k: v for k, v in f.items() if k != "data"} for f in pack.get("fonts", [])]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("theme.json", json.dumps(meta, indent=2, ensure_ascii=False) + "\n")
        if pack.get("css"):
            z.writestr("theme.css", pack["css"])
        for f in pack.get("fonts", []):
            z.writestr(f"fonts/{f['file']}", base64.b64decode(f["data"]))
    return buf.getvalue()


# ---------- what's available, and the stylesheet ----------
_included: dict[str, dict] = {}
_installed: dict[str, dict] = {}
_state = {"css": themes.CSS, "version": themes.VERSION}


def _load_included() -> None:
    _included.clear()
    if INCLUDED_DIR.is_dir():
        for folder in sorted(INCLUDED_DIR.iterdir()):
            if (folder / "theme.json").exists():
                pack = read_folder(folder)
                pack["included"] = True
                _included[pack["id"]] = pack


def packs() -> dict[str, dict]:
    """Included packs, then installed ones, by id."""
    return {**_included, **_installed}


def _font_url(pid: str, f: dict) -> str:
    return f"/theme-fonts/{pid}/{f['file']}?v={hashlib.sha256(f['data'].encode()).hexdigest()[:8]}"


def _pack_css(p: dict) -> str:
    out = []
    for f in p.get("fonts", []):
        out.append(f'@font-face {{ font-family: "{f["family"]}"; font-style: {f["style"]}; font-weight: {f["weight"]}; '
                   f'font-display: swap; src: url("{_font_url(p["id"], f)}") format("woff2"); }}')
    if p.get("css", "").strip():
        out.append(f"/* {p['label']} */\n:root[data-theme={p['id']}] {{\n{p['css'].strip()}\n}}")
    return "\n".join(out)


def rebuild() -> None:
    """Work out the theme stylesheet again: call after a pack is installed or removed."""
    every = packs()
    css = themes.stylesheet(every) + "\n".join(_pack_css(p) for p in every.values()) + "\n"
    _state["css"], _state["version"] = css, hashlib.sha256(css.encode()).hexdigest()[:10]


def load(s: Session) -> None:
    """Read the included and installed packs (at start-up)."""
    if not _included:
        _load_included()
    _installed.clear()
    for row in s.exec(select(ThemePack).order_by(ThemePack.label)):
        try:
            pack = json.loads(row.body)
        except ValueError:
            continue
        if pack.get("id") == row.id and row.id not in _included:
            _installed[row.id] = pack
    rebuild()


def css() -> str:
    return _state["css"]


def version() -> str:
    return _state["version"]


def choices() -> dict[str, dict]:
    """Every theme a person can pick: the colour schemes, then the packs."""
    return {**themes.THEMES, **packs()}


def valid(theme: str) -> str:
    return theme if theme in themes.THEMES or theme in packs() else themes.DEFAULT


def font_file(pid: str, file: str) -> bytes | None:
    p = packs().get(pid)
    f = next((f for f in (p or {}).get("fonts", []) if f["file"] == file), None)
    return base64.b64decode(f["data"]) if f else None


def install(s: Session, pack: dict, by: str) -> bool:
    """Save a checked pack. True if it replaced an installed one with the same id."""
    row = s.get(ThemePack, pack["id"])
    replaced = row is not None
    row = row or ThemePack(id=pack["id"])
    row.label, row.body = pack["label"], json.dumps(pack)
    row.installed_at, row.installed_by = datetime.now(timezone.utc), by
    s.add(row)
    s.commit()
    load(s)
    return replaced


def remove(s: Session, pid: str) -> int:
    """Uninstall a pack; people using it go back to the default theme. Returns how many people that was."""
    row = s.get(ThemePack, pid)
    if not row:
        return 0
    users = s.exec(select(User).where(User.theme == pid)).all()
    for u in users:
        u.theme = themes.DEFAULT
        s.add(u)
    s.delete(row)
    s.commit()
    load(s)
    return len(users)


_load_included()
rebuild()
