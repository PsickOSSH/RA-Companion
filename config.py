"""Paths, constants and persistent settings (JSON files stored in the user's home directory)."""

import json
import os


# --- RetroAchievements endpoints ---
API = "https://retroachievements.org/API/"
MEDIA = "https://media.retroachievements.org"
# --- Files (all stored in the user's home directory) ---
HOME = os.path.expanduser("~")
CONFIG_FILE = os.path.join(HOME, ".ra_companion.json")
NOTES_FILE = os.path.join(HOME, ".ra_companion_notes.json")
GAMES_FILE = os.path.join(HOME, ".ra_companion_games.json")
GAMES_TTL = 30 * 86400
# --- Links shown in the settings window ---
API_KEY_URL = "https://retroachievements.org/settings?tab=applications"
SITE_URL = "https://retroachievements.org"
REPO_URL = "https://github.com/PsickOSSH/RA-Companion"
BMC_URL = "https://buymeacoffee.com/psickossh"
# Buy Me a Coffee logo (docs/bmc-logo-yellow.png), embedded so that it is shown without any download (PNG, base64):
# 128 px for Android / iOS, 36 px for Windows
BMC_ICON_B64 = (
    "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"
    "Xn6CiXT2AAAAAElFTkSuQmCC"
)
BMC_ICON_SMALL_B64 = (
    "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"
    "AAAASUVORK5CYII="
)


LOGO_URLS = {"github": "https://github.githubassets.com/favicons/favicon-dark.png",
             "ra": "https://commons.wikimedia.org/wiki/Special:FilePath/RetroAchievements_logo_square_color.png?width=64"}


def read_json(path, default):
    """Return the JSON content of `path`, or `default` if the file is missing or invalid."""
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def write_json(path, data):
    """Write `data` as UTF-8 JSON to `path`; failures are silently ignored (non-critical files)."""
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
    except Exception:
        pass


def default_cfg():
    """The settings of a first start."""
    return {"key": "", "user": "", "interval": 30, "alpha": 100, "ontop": False, "auto": True, "game_id": "",
        "translate": False, "ui_lang": "auto", "lang": "auto", "hc_only": False, "friend": "", "group": [],
        "skin": "default", "refresh_key": "Control-Alt-r", "tr_service": "auto", "deepl_key": "", "libre_url": "", "libre_key": "", "libre_insecure": False,
        "ai_url": "", "ai_key": "", "ai_model": "", "tr_order": [], "ai_services": [], "win_geo": "",
        "overlay": False, "overlay_port": 8765, "glass": False, "overlay_glass": False,
        "update_start": False}


def load_cfg():
    """Load the user settings, filling in defaults for every missing key."""
    d = default_cfg()
    d.update(read_json(CONFIG_FILE, {}))
    return d


def save_cfg(d):
    """Persist the settings dictionary to the configuration file."""
    write_json(CONFIG_FILE, d)
