"""Skins for the mobile app. The skin files are the SAME files as the ones of the Windows version
(skins/default.py, dark.py, light.py...: UPPER_CASE variables with "#rrggbb" colors), so a skin can be copied from the PC to the phone.

Skins are loaded by file path (works with .py and with the .pyc files that python-for-android may package),
and a built-in copy of the default skin is used when the skins/ folder is missing or a variable is absent.
The skins imported by the user are data files (.json, see userskins.py): they are read, not executed."""

import importlib.machinery
import importlib.util
import os
import re

import userskins

BUILTIN = {
    "NAME": "Default (Midnight Gold)",
    "BACKGROUND": "#0f1420", "CARD": "#1a2133", "CARD_ALT": "#222c43", "CARD_LOCKED": "#141a29", "CARD_LOCKED_HOVER": "#1c2438",
    "TEXT": "#e8ecf5", "TEXT_MUTED": "#8a94ab", "TEXT_ON_ACCENT": "#1a1300",
    "ACCENT": "#f5b942", "SUCCESS": "#3ddc97", "INFO": "#6ab0ff", "WARNING": "#ff9f43", "DANGER": "#ff6b6b",
    "CONTROL_HOVER": "#34426a", "HOVER_TINT": "#ffffff", "HOVER_STRENGTH": 0.16,
}
DEFAULT_ID = "default"
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def hex_to_rgba(value, alpha=1.0):
    """'#rrggbb' -> (r, g, b, a) with floats between 0 and 1."""
    v = str(value).lstrip("#")
    return (int(v[0:2], 16) / 255.0, int(v[2:4], 16) / 255.0, int(v[4:6], 16) / 255.0, alpha)


def blend(c1, c2, t):
    """Mix two rgba colors: t = 0 gives c1, t = 1 gives c2."""
    return tuple(a + (b - a) * t for a, b in zip(c1, c2))


def read_skin(path):
    """Return the UPPER_CASE variables of a skin file (.py, .pyc or imported .json), or None when the file cannot be read."""
    if path.endswith(".json"):
        return userskins.read(path)
    try:
        name = "ra_skin_" + re.sub(r"\W", "_", os.path.basename(path))
        loader = (importlib.machinery.SourcelessFileLoader if path.endswith(".pyc") else importlib.machinery.SourceFileLoader)(name, path)
        spec = importlib.util.spec_from_loader(name, loader)
        module = importlib.util.module_from_spec(spec)
        loader.exec_module(module)
        return {k: getattr(module, k) for k in dir(module) if k.isupper()}
    except Exception:
        return None


def discover(folder, user_folder=None):
    """List the skins of `folder` and the imported ones of `user_folder`: [{'id', 'name', 'path'}], the default skin first.
    A built-in default is always present."""
    files = {}
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        names = []
    for fname in names:
        base, ext = os.path.splitext(fname)
        if base.startswith("_") or ext not in (".py", ".pyc"):
            continue
        if base in files and ext == ".pyc":
            continue                      # the source file is preferred
        files[base] = os.path.join(folder, fname)
    skins = []
    for base, path in files.items():
        data = read_skin(path)
        if data is not None:
            skins.append({"id": base, "name": str(data.get("NAME") or base), "path": path})
    if not any(s["id"] == DEFAULT_ID for s in skins):
        skins.append({"id": DEFAULT_ID, "name": BUILTIN["NAME"], "path": None})
    for ident, values, path in userskins.listing(user_folder):
        name = userskins.unique_name(values["NAME"], {s["name"] for s in skins})
        skins.append({"id": ident, "name": name, "path": path})
    skins.sort(key=lambda s: (s["id"] != DEFAULT_ID, s["name"].lower()))
    return skins


# ---- glass bubbles (option of the settings, every skin) ------------------------------------------------------------
SHINE_RADIUS = 48                                     # radius of the corners in the picture of the shine, in its pixels
SHINE_SIZE = 2 * SHINE_RADIUS + 4
CARD_SHINE_DEPTH = 23                                 # how far from the edge the shine of a card goes (same pixels)


def shine_bytes(limit=None):
    """RGBA pixels (white, first line at the bottom) of the shine of a glass bubble: a thin rim, brighter in the top left
    and bottom right corners, a soft glow inside the edge and a reflection in those two corners. Its corners are kept and
    its sides stretched to any size. With `limit`, nothing is left beyond that distance from the edge: the middle of a
    card stays of one plain color, so that no rectangle shows around its content."""
    size, radius = SHINE_SIZE, SHINE_RADIUS
    half = size / 2
    pixels = bytearray()
    for row in range(size):
        for col in range(size):
            px, py = col + 0.5 - half, row + 0.5 - half
            qx, qy = abs(px) - (half - radius), abs(py) - (half - radius)
            if qx > 0 and qy > 0:                                       # in a corner
                length = (qx * qx + qy * qy) ** 0.5
                depth = radius - length
                nx, ny = qx / length, qy / length
            else:                                                       # along a side
                depth = radius - max(qx, qy)
                nx, ny = (1.0, 0.0) if qx > qy else (0.0, 1.0)
            nx, ny = (nx if px > 0 else -nx), (ny if py > 0 else -ny)
            lit = (ny - nx) * 0.7071                                    # 1 = facing the light (top left), -1 = opposite
            d = max(0.0, depth)
            rim = 2.718 ** -((d / 2.6) ** 2) * (0.22 + 0.78 * abs(lit) ** 3)
            glow = 2.718 ** -(d / 11.0) * (0.05 + 0.34 * max(0.0, lit) ** 2 + 0.24 * max(0.0, -lit) ** 2)
            spot = 2.718 ** -(((d - 9.0) / 3.2) ** 2) * (0.85 * max(0.0, lit) ** 14 + 0.5 * max(0.0, -lit) ** 22)
            alpha = min(1.0, rim + glow + spot) * max(0.0, min(1.0, depth + 0.5))
            if limit:                                                   # smooth fade over the second half of the way
                fade = max(0.0, min(1.0, 2.0 - 2.0 * d / limit))
                alpha *= fade * fade * (3 - 2 * fade)
            pixels.extend((255, 255, 255, int(round(255 * alpha))))
    return bytes(pixels)


def shine_tint(background):
    """Color (rgba, 0 to 1) given to the shine on the rgba `background`: white on a dark skin, a blue grey on a light
    one, where a white shine would not be seen."""
    r, g, b = background[:3]
    if 0.299 * r + 0.587 * g + 0.114 * b > 0.6:
        return (0.27, 0.35, 0.50, 0.6)
    return (1.0, 1.0, 1.0, 1.0)


def palette(skin_vars):
    """Colors used by the interface, as rgba tuples, from the variables of a skin (missing or invalid ones use the default skin)."""
    s = dict(BUILTIN)
    for key, value in (skin_vars or {}).items():
        if key in BUILTIN and (key == "NAME" or (key == "HOVER_STRENGTH" and isinstance(value, (int, float)))
                               or (isinstance(value, str) and _HEX.match(value))):
            s[key] = value
    c = lambda key: hex_to_rgba(s[key])
    strength = max(0.0, min(0.6, float(s["HOVER_STRENGTH"]) * 1.8))
    return {
        "bg": c("BACKGROUND"), "card": c("CARD"), "alt": c("CARD_ALT"), "locked": c("CARD_LOCKED"),
        "press": blend(c("CARD_ALT"), c("HOVER_TINT"), strength),
        "text": c("TEXT"), "muted": c("TEXT_MUTED"), "accent": c("ACCENT"), "on_accent": c("TEXT_ON_ACCENT"),
        "success": c("SUCCESS"), "info": c("INFO"), "warning": c("WARNING"), "danger": c("DANGER"),
        "info_hex": s["INFO"].lstrip("#"), "muted_hex": s["TEXT_MUTED"].lstrip("#"),
    }
