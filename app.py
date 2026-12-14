"""Main window of RA Companion."""

import base64
import os
import platform
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from tkinter import filedialog, ttk

from skins import active as skin
import i18n
import skins
from config import API_KEY_URL, BMC_ICON_SMALL_B64, GAMES_FILE, GAMES_TTL, HOME, LOGO_URLS, MEDIA, NOTES_FILE, REPO_URL, SITE_URL, BMC_URL, default_cfg, load_cfg, read_json, save_cfg, write_json
from i18n import LANGS, REFRESH_LABELS, SORT_ICONS, SORT_IDS, T, UI_LANGS, resolve_ui, sort_label, tr_lang
from ra_api import call_api, http_get
from hotkey import GlobalHotkey
import medians
import imgcache
from utils import (DEFAULT_REFRESH_KEY, Session, achievement_url, date_of, filter_games, fmt_date, fmt_duration, fmt_int,
                   game_url, is_any, is_counted, is_hc, is_missable, median_master, norm, recent_games, shortcut_from_key,
                   shortcut_label, sort_achievements, split_links, user_url, want_games)
import widgets
from widgets import (Bar, Card, RoundBtn, SLabel, SYMF, TRANSPARENT_KEY, Tip, color_title_bar, has_sym, is_sym, screen_bounds,
                     setup_ttk_styles)
import appinfo
import backup_io
import updater
from symbols import sym
import desktop_texts  # noqa: F401  (adds the texts of the new settings to i18n)
from desktop_texts import friendly_error
import notes_io
import overlay
import settings_io
import translator
import userskins

# Translation shared with the Android app: several free endpoints, cache file, readable errors.
TRANSLATOR = translator.Translator(os.path.join(HOME, ".ra_companion_translations.json"))


PATCH_NOTES_WINDOW = "480x560"    # window of the patch notes (opened from the settings): width x height


def _is_light(color):
    """True for a light background colour '#rrggbb'."""
    try:
        r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
        return 0.299 * r + 0.587 * g + 0.114 * b > 140
    except Exception:
        return False


def _darken_light_pixels(im):
    """White logo on a light skin: turn its light pixels dark (a Tk image cannot be tinted any other way)."""
    try:
        for x in range(im.width()):
            for y in range(im.height()):
                if im.transparency_get(x, y):
                    continue
                r, g, b = im.get(x, y)
                if r + g + b > 600:
                    im.put("#24292f", (x, y))
    except Exception:
        pass


def _fit(im, size):
    """Scale a Tk image to about `size` pixels (up or down) with whole-number zoom / subsample factors (no third-party library)."""
    try:
        from fractions import Fraction
        ratio = Fraction(size, im.width()).limit_denominator(8)
        if ratio.numerator > 1:
            im = im.zoom(ratio.numerator)
        if ratio.denominator > 1:
            im = im.subsample(ratio.denominator)
    except Exception:
        pass
    return im


# ---------------------------------------------------------------------------
# Sizes you can change (pixels). Every number below is used by the whole application.
# ---------------------------------------------------------------------------
if os.name != "nt" and not os.environ.get("RA_KEEP_IM"):
    # Linux: Tk asks the input method of the desktop (IBus, Fcitx...) for one "input context" per widget, and each request
    # waits for the answer: with the hundreds of widgets of the achievement list this took tens of seconds. The program
    # does not use an external input method (the keyboard layout, dead keys and Compose still work). RA_KEEP_IM=1 keeps it.
    os.environ["XMODIFIERS"] = "@im=none"


def clean_env():
    """Environment for the programs started from the app. In a PyInstaller / AppImage build, LD_LIBRARY_PATH points to the
    libraries of the app, which can break the system programs (browser, file manager): the original value is restored."""
    env = dict(os.environ)
    orig = env.get("LD_LIBRARY_PATH_ORIG")
    if orig is not None:
        env["LD_LIBRARY_PATH"] = orig
    elif getattr(sys, "frozen", False):
        env.pop("LD_LIBRARY_PATH", None)
    return env


def is_wsl():
    return os.name != "nt" and ("WSL_DISTRO_NAME" in os.environ or "microsoft" in platform.release().lower())


def open_url(url):
    """Open a link in the browser. On Linux webbrowser / gio can fail ("Operation not supported", WSL without a Linux
    browser): the tools of the system are tried first, and under WSL the browser of Windows is used."""
    if os.name != "nt":
        commands = ([["wslview", url], ["explorer.exe", url]] if is_wsl() else []) + [["xdg-open", url], ["gio", "open", url]]
        for cmd in commands:
            if shutil.which(cmd[0]):
                try:
                    subprocess.Popen(cmd, env=clean_env(), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL, start_new_session=True)
                    return True
                except OSError:
                    continue
    return webbrowser.open(url)


PACKAGE_EXT = ".exe" if os.name == "nt" else ".AppImage"      # file looked for by the update check
MIN_WINDOW = (500, 310)         # smallest size of the main window: width, height
MAIN_WINDOW = "580x760"        # main window when it opens: width x height
TRANSLATION_KEYS_WINDOW = "430x780"   # window of the translation keys (opened from the settings): width x starting height
SETTINGS_WINDOW = "430x865"  # settings window: width x starting height (then reduced to what its content needs)
LIST_BATCH = 12                # achievement and duel lists: cards built at a time, as the list is scrolled
TAB_BTN = (14, 6)              # Achievements / Duel / Group tabs: (horizontal padding, vertical padding)
FILTER_BTN = (10, 4)           # All / Locked / Unlocked / Missable buttons
ICON_BTN = (12, 5)             # buttons with an icon and a text (Refresh, Last played game)
SETTINGS_BTN = (12, 6)         # small buttons of the settings (export, import, update, test notification)
SETTINGS_BTN_FONT = 10         # font size of those buttons
SAVE_BTN = (11, 9)             # Save button of the settings: (font size, vertical padding)
NOTE_HEIGHT = 95               # personal note of an achievement: height when first opened (pixels, then remembered)
NOTE_MIN = 60                  # smallest height of the note area when it is resized with its corner handle
NOTE_ROOM = 200               # height that is always kept for the comments below the note when it is enlarged


class App(tk.Tk):
    """Main window: profile header, game card, achievement list, duel / group views, settings and notifications."""

    def __init__(self):
        """Load the settings, create the window and start the background polling loops."""
        if os.name == "nt":
            try:
                import ctypes
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("RACompanion.App")
            except Exception:
                pass
        super().__init__()
        self.cfg = load_cfg()
        self.skin_loaded = self.cfg.get("skin", "default")        # skin of the colors on screen (a change needs a restart)
        widgets.set_glass(self.cfg.get("glass"))                  # before the first card is made
        TRANSLATOR.configure_from(self.cfg)
        i18n.set_language(resolve_ui(self.cfg["ui_lang"]))
        self.notes = notes_io.clean(read_json(NOTES_FILE, {}))
        self.title("RA Companion")
        try:
            base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
            if os.name == "nt":
                self.iconbitmap(default=os.path.join(base, "logo.ico"))
            else:
                png = os.path.join(base, "icon.png")
                self.icon_img = tk.PhotoImage(file=png if os.path.exists(png) else os.path.join(base, "docs", "icon.png"))
                self.iconphoto(True, self.icon_img)
        except Exception:
            pass
        self.configure(bg=skin.BACKGROUND)
        for cls in (self.winfo_class(), "Toplevel"):               # every title bar takes the colors of the skin (Windows)
            self.bind_class(cls, "<Map>", lambda e: color_title_bar(e.widget), add="+")
        self.geometry(self.saved_geometry() or MAIN_WINDOW)
        self.minsize(*MIN_WINDOW)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.wide = None                                           # layout in use: True = horizontal (two columns)
        self.head_folded = False                                   # profile + game cards hidden (vertical layout only)
        self.layout_job = None
        self.bind("<Configure>", self.on_resize)
        for cls in ("Entry", "TEntry", "Text"):                    # right click in a text field: Cut / Copy / Paste / Select all
            self.bind_class(cls, "<Button-3>", self.edit_menu)
        # Messages from worker threads to the UI thread (Tk widgets must only be touched from the main thread).
        self.q = queue.Queue()
        self.imgs = {}
        self.raw = {}
        # State used to detect new unlocks between two refreshes, and to skip redundant re-renders.
        self.known = None
        self.sig = None
        self.game = None
        self.payload = None
        self.fgame = None
        self.f_known = None
        self.f_key = None
        self.group_data = {}
        self.filter = tk.StringVar(value="all")
        self.view = "ach"
        self.countdown = 0
        self.busy = False
        self.last_game_id = None
        self.desc_labels = []
        self.desc_items = []
        self.duel_items = []
        self.lazy = {}                  # "ach" / "duel" -> list shown, with the cards that are not built yet (fill_list)
        self.more_jobs = {}
        self.sigs = {"duel": None, "group": None}
        self.search_win = None
        self.session_win = None
        self.session = Session()                                   # achievements unlocked since the program was started
        self.overlay = overlay.Overlay()                           # web page for OBS (off unless enabled in the settings)
        self.gdb = None
        setup_ttk_styles(self)
        self.build()
        self.apply_window()
        self.apply_refresh_key()
        self.after(500, self.apply_overlay)
        self.after(150, self.pump)
        self.after(1000, self.tick)
        if self.cfg.get("update_start"):
            self.after(800, self.check_at_start)
        if self.cfg["key"] and self.cfg["user"]:
            self.refresh()
        else:
            self.after(300, self.settings)

    # ----------------------------------------------------------------------
    # Application lifecycle
    # ----------------------------------------------------------------------
    def saved_geometry(self):
        """Size and position of the main window when it was closed ("WxH+X+Y"), or None when there is none or when it would
        not be visible any more (screen unplugged, resolution changed)."""
        m = re.fullmatch(r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)", str(self.cfg.get("win_geo") or ""))
        if not m:
            return None
        w, h, x, y = (int(n) for n in m.groups())
        if w < 500 or h < 310:
            return None
        area = screen_bounds(x + w // 2, y + 20)                   # the title bar must be on a screen
        if area:
            left, top, right, bottom = area
            if not (left - w + 100 <= x <= right - 100 and top <= y <= bottom - 40):
                return None
        return f"{w}x{h}+{x}+{y}"

    def close(self):
        """Remember where the window is, then quit."""
        try:
            if self.state() == "normal":
                self.cfg["win_geo"] = self.geometry()
                save_cfg(self.cfg)
        except tk.TclError:
            pass
        self.overlay.stop()
        self.destroy()

    def restart(self):
        """Relaunch the program (required to apply a new skin)."""
        try:
            if self.state() == "normal":
                self.cfg["win_geo"] = self.geometry()
                save_cfg(self.cfg)
        except tk.TclError:
            pass
        self.overlay.stop()                                  # the new program needs the same port
        env = clean_env()
        if os.environ.get("APPIMAGE"):
            # AppImage: the folder the program runs from is unmounted when this process ends, so the new process
            # must be started through the .AppImage file itself (it mounts its own copy)
            args = [os.environ["APPIMAGE"]]
            for name in ("APPDIR", "APPIMAGE", "ARGV0", "OWD"):
                env.pop(name, None)
            env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
        elif getattr(sys, "frozen", False):
            # PyInstaller onefile: the child must unpack its own temp folder instead of reusing ours
            env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
            args = [sys.executable]
        else:
            args = [sys.executable, os.path.abspath(sys.argv[0])]
        self.hotkey.unregister()                  # free the global shortcut for the new process
        subprocess.Popen(args + sys.argv[1:], env=env, close_fds=True, start_new_session=(os.name != "nt"))
        self.destroy()

    def rebuild_ui(self):
        """Destroy and rebuild every widget (used after a language change) and re-render the last data."""
        for w in self.winfo_children():
            w.destroy()
        self.sig = None
        self.sigs = {"duel": None, "group": None}
        self.desc_labels = []
        self.desc_items = []
        self.duel_items = []
        self.lazy = {}
        self.build()
        self.apply_window()
        if self.payload:
            self.on_data(self.payload)

    # ----------------------------------------------------------------------
    # UI building blocks
    # ----------------------------------------------------------------------
    def lbl(self, parent, text="", size=10, color=skin.TEXT, bold=False, bg=None, sym=False, **kw):
        """Create a label; text containing symbols/emoji automatically becomes an SLabel (mixed fonts)."""
        if sym or has_sym(text):
            return SLabel(parent, text, size, color, bold, bg or parent["bg"], **kw)
        return tk.Label(parent, text=text, bg=bg or parent["bg"], fg=color,
            font=(skin.FONT, size, "bold" if bold else "normal"), **kw)

    def link(self, parent, text, url, size=9, bg=None):
        """Clickable link opening `url` in the browser, underlined on hover."""
        l = self.lbl(parent, text, size, skin.INFO, bg=bg, cursor="hand2")
        l.bind("<Button-1>", lambda e: open_url(url))
        l.bind("<Enter>", lambda e: l.config(font=(skin.FONT, size, "underline")))
        l.bind("<Leave>", lambda e: l.config(font=(skin.FONT, size)))
        return l

    def logo_link(self, parent, key, url, fallback):
        """Clickable logo (downloaded once, then cached on disk); falls back to a text link until it is available."""
        lab = self.link(parent, fallback, url, 9)
        Tip(lab, lambda: url)
        lab.bind("<Enter>", lambda e: lab.config(bg=skin.CARD_ALT), add="+")
        lab.bind("<Leave>", lambda e: lab.config(bg=skin.BACKGROUND), add="+")
        cache = os.path.join(HOME, ".ra_companion_cache")
        os.makedirs(cache, exist_ok=True)
        f = os.path.join(cache, f"logo_{key}.png")
        embedded = {"bmc": BMC_ICON_SMALL_B64}.get(key)

        def show(data):
            try:
                im = tk.PhotoImage(data=data)
                if im.width() > 36:
                    im = im.subsample(max(1, round(im.width() / 36)))
                elif im.width() < 24:
                    im = im.zoom(max(1, round(32 / im.width())))
                if key == "github" and _is_light(skin.BACKGROUND):
                    _darken_light_pixels(im)
            except Exception:
                return
            if lab.winfo_exists():
                lab.config(image=im, text="", padx=6, pady=6)
                lab.image = im

        def job():
            try:
                if os.path.exists(f):
                    with open(f, "rb") as fh:
                        data = fh.read()
                else:
                    data = http_get(LOGO_URLS[key], binary=True)
                    with open(f, "wb") as fh:
                        fh.write(data)
            except Exception:
                return
            self.q.put(("call", lambda: show(data)))
        if embedded:                                 # icon embedded in config.py: no download
            show(base64.b64decode(embedded))
        else:
            threading.Thread(target=job, daemon=True).start()
        return lab

    def icon_btn(self, parent, icon, text, cmd):
        """Rounded button with an icon (symbol font) followed by a text."""
        b = RoundBtn(parent, text=text, icon=icon, bg=skin.CARD_ALT, padx=ICON_BTN[0], pady=ICON_BTN[1])
        b.bind("<Button-1>", lambda e: cmd())
        return b

    def row_hover(self, row):
        """Lighten a whole card (shape + texts) while the pointer is over it."""
        card = getattr(row, "_card", None)
        hov = {skin.CARD: skin.CARD_ALT, skin.CARD_LOCKED: skin.CARD_LOCKED_HOVER}
        rev = {v: k for k, v in hov.items()}

        def walk(w):
            yield w
            for c in w.winfo_children():
                yield from walk(c)

        def paint(m):
            if card is not None:
                new = m.get(card.fill)
                if new:
                    card.set_fill(new)
            for w in walk(row):
                try:
                    new = m.get(w.cget("bg"))
                    if new:
                        w.config(bg=new)
                except Exception:
                    pass

        def leave(e):
            try:
                x, y = e.widget.winfo_pointerxy()
                p = e.widget.winfo_containing(x, y)
            except Exception:
                p = None
            while p is not None:
                if p is row or p is card:
                    return
                p = getattr(p, "master", None)
            paint(rev)
        for w in list(walk(row)) + ([card, card.cv] if card is not None else []):
            w.bind("<Enter>", lambda e: paint(hov), add="+")
            w.bind("<Leave>", leave, add="+")

    def btn(self, parent, text, cmd, tip=None, bg=skin.CARD_ALT, font=None, **kw):
        """Rounded button. Symbol-only texts automatically use the symbol font; `tip` is an optional tooltip callable."""
        chars = kw.pop("width", None)
        if font is None and text and all((is_sym(c) or c == " " for c in text)):
            font = SYMF
            chars = chars or 3
        b = RoundBtn(parent, text=text, bg=bg, font=font, chars=chars, **kw)
        b.bind("<Button-1>", lambda e: cmd())
        if tip:
            Tip(b, tip)
        return b

    def entry(self, parent, var, **kw):
        """Single-line text entry styled with the skin (gold focus ring)."""
        return tk.Entry(parent, textvariable=var, bg=skin.CARD, fg=skin.TEXT, insertbackground=skin.TEXT, relief="flat",
            font=(skin.FONT, 11), highlightthickness=1, highlightbackground=skin.CARD_ALT, highlightcolor=skin.ACCENT,
            **kw)

    def combo(self, parent, var, values):
        """Drop-down list of the settings. Windows: the ttk Combobox. Linux: the box of the Combobox is not always redrawn
        after a choice (the old text stays visible), so a drop-down made of a label and a pop-up menu is used: the text is
        updated by the program itself."""
        if os.name == "nt":
            return ttk.Combobox(parent, textvariable=var, values=values, state="readonly")
        box = tk.Frame(parent, bg=skin.CARD, highlightthickness=1, highlightbackground=skin.CARD_ALT, cursor="hand2")
        shown = tk.Label(box, textvariable=var, bg=skin.CARD, fg=skin.TEXT, font=(skin.FONT, 10), anchor="w", padx=8, pady=5,
                         cursor="hand2")
        shown.pack(side="left", fill="x", expand=True)
        arrow = tk.Label(box, text="▾", bg=skin.CARD_ALT, fg=skin.TEXT, font=(skin.FONT, 10), width=3, cursor="hand2")
        arrow.pack(side="right", fill="y")

        def open_list(_e=None):
            m = tk.Menu(box, tearoff=0, bg=skin.CARD, fg=skin.TEXT, activebackground=skin.ACCENT,
                        activeforeground=skin.TEXT_ON_ACCENT, font=(skin.FONT, 10), bd=0)
            for v in values:
                m.add_command(label=v, command=lambda v=v: var.set(v))
            self.popup_menu(m, box.winfo_rootx(), box.winfo_rooty() + box.winfo_height(), box)
        for wdg in (box, shown, arrow):
            wdg.bind("<Button-1>", open_list)
        return box

    def make_scroll(self, parent, name):
        """Create a scrollable area. Layout updates are debounced and hidden while resizing, which keeps long lists smooth."""
        wrap = tk.Frame(parent, bg=skin.BACKGROUND)
        cv = tk.Canvas(wrap, bg=skin.BACKGROUND, highlightthickness=0)
        sb = ttk.Scrollbar(wrap, orient="vertical", command=cv.yview, style="App.Vertical.TScrollbar")

        def scrolled(first, last):
            sb.set(first, last)
            self.check_more(name)
        cv.configure(yscrollcommand=scrolled)
        sb.pack(side="right", fill="y", padx=(8, 0))
        cv.pack(side="left", fill="both", expand=True)
        sb.update_idletasks()
        self.sbw = sb.winfo_reqwidth() + 8
        inner = tk.Frame(cv, bg=skin.BACKGROUND)
        win = cv.create_window((0, 0), window=inner, anchor="nw")
        inner.bind("<Configure>", lambda e: cv.configure(scrollregion=cv.bbox("all")))
        # While the window is being resized the list is hidden, then laid out once at the final width
        # (re-laying out hundreds of rounded cards on every pixel makes the window lag).
        job = {"id": None, "w": 0}

        def apply_width():
            job["id"] = None
            cv.itemconfig(win, width=job["w"], state="normal")
            self.rewrap(job["w"])
            self.check_more(name)                          # a taller window shows more cards

        def on_cfg(e):
            if e.width == job["w"] and job["id"] is None:
                return
            job["w"] = e.width
            cv.itemconfig(win, state="hidden")
            if job["id"]:
                cv.after_cancel(job["id"])
            job["id"] = cv.after(120, apply_width)
        cv.bind("<Configure>", on_cfg)
        self.cvs[name] = cv
        self.inners[name] = inner
        return wrap

    # ----------------------------------------------------------------------
    # Window layout and view switching
    # ----------------------------------------------------------------------
    def build(self):
        """Build the whole window: header, game card, tabs, the three views and the footer."""
        self.cvs = {}
        self.inners = {}
        # Two areas: `left` (profile + game cards) and `right` (tabs + lists). Stacked in a narrow window, side by side in a
        # wide one (see `relayout`).
        self.left = tk.Frame(self, bg=skin.BACKGROUND)
        self.right = tk.Frame(self, bg=skin.BACKGROUND)
        self.wide = None
        self._hcard = Card(self.left, radius=skin.RADIUS_PANEL, pad=4)
        self._hcard.pack(fill="x", padx=10, pady=(10, 6))
        self.header = self._hcard.body
        self.avatar = tk.Label(self.header, bg=skin.CARD)
        self.avatar.pack(side="left", padx=8, pady=8)
        self.picture_link(self.avatar, self.profile_page)
        info = tk.Frame(self.header, bg=skin.CARD)
        info.pack(side="left", fill="x", expand=True)
        name_row = tk.Frame(info, bg=skin.CARD)
        name_row.pack(fill="x")
        self.l_user = self.lbl(name_row, "", 14, bold=True, anchor="w")
        self.l_user.pack(side="left", anchor="s")
        self.l_rank = self.lbl(name_row, "", 8, skin.TEXT_MUTED, anchor="w")
        self.l_rank.pack(side="left", anchor="s", padx=(4, 0), pady=(0, 5))

        def place_rank(_=None):
            """The rank goes under the name when the two do not fit side by side (it was cut)."""
            under = self.l_user.winfo_reqwidth() + self.l_rank.winfo_reqwidth() + 12 > name_row.winfo_width() > 1
            if under == getattr(name_row, "under", None):
                return
            name_row.under = under
            self.l_user.pack_forget()
            self.l_rank.pack_forget()
            if under:
                self.l_user.pack(side="top", anchor="w")
                self.l_rank.pack(side="top", anchor="w", padx=(1, 0), pady=(0, 2))
            else:
                self.l_user.pack(side="left", anchor="s")
                self.l_rank.pack(side="left", anchor="s", padx=(4, 0), pady=(0, 5))
        name_row.bind("<Configure>", place_rank)
        self.l_rank.bind("<Configure>", place_rank)
        self.l_user.bind("<Configure>", place_rank)
        stats = tk.Frame(info, bg=skin.CARD)
        stats.pack(fill="x")

        def stat_row(r, icon, color, bold=False, size=10):
            tk.Label(stats, text=icon, bg=skin.CARD, fg=color, font=(skin.SYMBOL_FONT, 10), width=2, anchor="center").grid(row=r,
                column=0, sticky="w")
            tx = tk.Label(stats, text="", bg=skin.CARD, fg=color, font=(skin.FONT, size, "bold" if bold else "normal"),
                anchor="w")
            tx.grid(row=r, column=1, sticky="w")
            return tx
        self.l_hp = stat_row(0, "★", skin.INFO)
        self.l_true = stat_row(1, "✦", skin.TEXT)
        self.l_sp = stat_row(2, "☆", skin.TEXT_MUTED)
        tools = tk.Frame(self.header, bg=skin.CARD)
        tools.pack(side="right", padx=8, before=info)               # packed first: never pushed out by the texts
        self.b_pin = self.btn(tools, "📌", self.toggle_top, lambda: T("tip_pin"))
        self.b_pin.grid(row=0, column=0, padx=2)
        self.b_tr = self.btn(tools, "🌐", self.toggle_translate, lambda: T("tip_tr"))
        self.b_tr.grid(row=0, column=1, padx=2)
        self.btn(tools, "⚙", self.settings, lambda: T("tip_settings")).grid(row=0, column=2, padx=2)
        self._gcard = Card(self.left, radius=skin.RADIUS_PANEL, pad=4)
        self._gcard.pack(fill="x", padx=10, pady=6)
        self.gcard = self._gcard.body
        top = tk.Frame(self.gcard, bg=skin.CARD)
        top.pack(fill="x", padx=10, pady=(10, 4))
        self.gicon = tk.Label(top, bg=skin.CARD)
        self.gicon.pack(side="left")
        self.picture_link(self.gicon, self.game_page)
        self.btn(top, "🔍", self.open_search, lambda: T("tip_search"), font=(skin.SYMBOL_FONT, 13), width=3).pack(side="right",
            anchor="n")
        self.b_hc = self.btn(top, "⚡", self.toggle_hc,
            lambda: T("tip_hc_off"), font=(skin.SYMBOL_FONT, 13), width=3)
        self.b_hc.pack(side="right", anchor="n", padx=(0, 6))
        gi = tk.Frame(top, bg=skin.CARD)
        gi.pack(side="left", fill="x", expand=True, padx=10)
        self.l_game = self.lbl(gi, T("no_game"), 12, bold=True, anchor="w", wraplength=320, justify="left")
        self.l_game.pack(fill="x")
        self.l_console = self.lbl(gi, "", 9, skin.TEXT_MUTED, anchor="w")
        self.l_console.pack(fill="x")
        self.l_rp = self.lbl(gi, "", 9, skin.SUCCESS, sym=True, anchor="w", wraplength=320, justify="left")
        self.l_rp.pack(fill="x")
        gi.bind("<Configure>", lambda e: [w.config(wraplength=max(100, e.width - 6)) for w in (self.l_game, self.l_rp)])
        self.bar = Bar(self.gcard)
        self.bar.pack(fill="x", padx=10, pady=(4, 2))
        self.l_prog = self.lbl(self.gcard, "", 10, anchor="w")
        self.l_prog.pack(fill="x", padx=10)
        self.l_prog2 = self.lbl(self.gcard, "", 9, skin.TEXT_MUTED, anchor="w")
        self.l_prog2.pack(fill="x", padx=10)
        self.gpad = tk.Frame(self.gcard, bg=skin.CARD, height=10)         # bottom margin: the next lines go above it
        self.gpad.pack(fill="x")
        # average time to master the game, shown when RetroAchievements has a value
        self.l_time = self.lbl(self.gcard, "", 9, skin.TEXT_MUTED, anchor="w")
        # unlocks of the session (paint_session); a click lists them
        self.l_session = self.lbl(self.gcard, "", 9, skin.INFO, bold=True, anchor="w")
        self.l_session.pack(fill="x", padx=10, pady=(2, 0), before=self.gpad)
        self.l_session.bind("<Button-1>", lambda e: self.open_session())
        self.paint_session()
        tabs = self.tabbar = tk.Frame(self.right, bg=skin.BACKGROUND)
        tabs.pack(fill="x", padx=10, pady=(2, 0))
        self.tabs = {}
        for key, name in (("ach", "tab_ach"), ("duel", "tab_duel"), ("group", "tab_group")):
            c = RoundBtn(tabs, text=T(name), font=(skin.FONT, 10, "bold"), padx=TAB_BTN[0], pady=TAB_BTN[1],
                radius=skin.RADIUS_BUTTON_LARGE)
            c.pack(side="left", fill="x", expand=True, padx=(0, 0 if key == "group" else 6))
            c.bind("<Button-1>", lambda e, k=key: self.show_view(k))
            self.tabs[key] = c
        # fold / unfold the profile and game cards (as on the phone): only in the vertical layout, where room is short
        self.b_fold = self.btn(tabs, "▲", self.toggle_head, lambda: T("tip_head"),
                               font=(skin.SYMBOL_FONT, 11), width=3, pady=TAB_BTN[1])
        self.footer = tk.Frame(self, bg=skin.BACKGROUND)
        self.footer.pack(side="bottom", fill="x", padx=10, pady=6)
        self.l_status = self.lbl(self.footer, "", 8, skin.TEXT_MUTED, anchor="w")
        rb = self.icon_btn(self.footer, "↻", REFRESH_LABELS.get(i18n.CUR, REFRESH_LABELS["en"]), self.refresh)
        rb.pack(side="right")
        self.auto_var = tk.BooleanVar(value=self.cfg.get("auto_refresh", True))
        self.int_var = tk.StringVar(value=str(self.cfg["interval"]))
        af = tk.Frame(self.footer, bg=skin.BACKGROUND)
        af.pack(side="right", padx=(0, 8))
        self.auto_btn = RoundBtn(af, text="Auto", font=(skin.FONT, 10, "bold"), padx=10, pady=3, radius=skin.RADIUS_BUTTON)
        self.auto_btn.pack(side="left")
        self.auto_btn.bind("<Button-1>", lambda e: self.toggle_auto())
        self.paint_auto()
        sp = tk.Spinbox(af, from_=5, to=3600, increment=5, width=4, textvariable=self.int_var, command=self.on_interval,
            bg=skin.CARD, fg=skin.TEXT, insertbackground=skin.TEXT, buttonbackground=skin.CARD_ALT, relief="flat",
            font=(skin.FONT, 10), justify="center", highlightthickness=0)
        sp.pack(side="left", padx=(4, 2), ipady=3)
        sp.bind("<Return>", self.on_interval)
        sp.bind("<FocusOut>", self.on_interval)
        tk.Label(af, text="s", bg=skin.BACKGROUND, fg=skin.TEXT_MUTED, font=(skin.FONT, 10)).pack(side="left")
        # packed last: a long status message is cut instead of pushing the buttons out of the window
        self.l_status.pack(side="left")
        self.content = tk.Frame(self.right, bg=skin.BACKGROUND)
        self.content.pack(fill="both", expand=True, padx=10, pady=(6, 0))
        self.views = {k: tk.Frame(self.content, bg=skin.BACKGROUND) for k in ("ach", "duel", "group")}
        v = self.views["ach"]
        self.fbar = tk.Frame(v, bg=skin.BACKGROUND)
        self.fbar.pack(fill="x")
        self.chips = {}
        for key, txt in (("all", T("f_all")), ("todo", T("f_todo")), ("done", T("f_done"))):
            c = RoundBtn(self.fbar, text=txt, font=(skin.FONT, 9, "bold"), padx=FILTER_BTN[0], pady=FILTER_BTN[1],
                radius=skin.RADIUS_BUTTON)
            c.pack(side="left", fill="both", expand=True, padx=(0, 6), pady=4)
            c.bind("<Button-1>", lambda e, k=key: self.set_filter(k))
            self.chips[key] = c
        self.miss_chip = RoundBtn(self.fbar, text="⚠ " + T("f_miss"), font=(skin.FONT, 9, "bold"), padx=FILTER_BTN[0], pady=FILTER_BTN[1],
            radius=skin.RADIUS_BUTTON)
        self.miss_chip.pack(side="left", fill="both", expand=True, padx=(0, 6), pady=4)
        self.miss_chip.bind("<Button-1>", lambda e: self.toggle_miss())
        self.paint_miss()
        self.b_sort = self.btn(self.fbar, "⇅", self.open_sort_menu, font=(skin.SYMBOL_FONT, 13), width=3)
        self.b_sort.pack(side="right", fill="y", pady=4)
        self.set_filter(self.filter.get(), rebuild=False)
        self.make_scroll(v, "ach").pack(fill="both", expand=True)
        self.fbar.pack_configure(padx=0)
        rb.pack_configure(padx=0)
        v = self.views["duel"]
        bar = tk.Frame(v, bg=skin.BACKGROUND)
        bar.pack(fill="x", pady=(4, 2))
        self.friend_var = tk.StringVar(value=self.cfg["friend"])
        e = self.entry(bar, self.friend_var)
        e.pack(side="left", fill="x", expand=True, ipady=4)
        e.bind("<Return>", lambda ev: self.set_friend())
        self.btn(bar, T("duel_go"), self.set_friend).pack(side="left", padx=4)
        self.btn(bar, T("duel_stop"), self.clear_friend).pack(side="left")
        self.l_duel = self.lbl(v, "", 10, skin.ACCENT, bold=True, sym=True, anchor="w")
        self.l_duel.pack(fill="x", pady=(6, 0))
        self.l_duel2 = self.lbl(v, "", 9, skin.TEXT_MUTED, anchor="w", wraplength=440, justify="left")
        self.l_duel2.pack(fill="x", pady=(0, 4))
        self.make_scroll(v, "duel").pack(fill="both", expand=True)
        v = self.views["group"]
        bar = tk.Frame(v, bg=skin.BACKGROUND)
        bar.pack(fill="x", pady=(4, 2))
        self.member_var = tk.StringVar()
        e = self.entry(bar, self.member_var)
        e.pack(side="left", fill="x", expand=True, ipady=4)
        e.bind("<Return>", lambda ev: self.add_member())
        self.btn(bar, T("g_add"), self.add_member).pack(side="left", padx=4)
        self.make_scroll(v, "group").pack(fill="both", expand=True)
        self.bind_all("<MouseWheel>", self.wheel)
        self.show_view(self.view, fetch=False)
        self.relayout()

    # A window that is wide compared with its height gets another interface: the profile and the game on the left, the
    # tabs and the lists on the right.
    WIDE_MIN_WIDTH = 760
    WIDE_RATIO = 1.25
    LEFT_WIDTH = 430

    @classmethod
    def is_wide(cls, width, height):
        return width >= cls.WIDE_MIN_WIDTH and width >= cls.WIDE_RATIO * height

    def on_resize(self, e):
        if e.widget is self and os.name != "nt" and (e.width < MIN_WINDOW[0] or e.height < MIN_WINDOW[1]):
            # some Linux window managers (XWayland / WSLg) ignore the minimum size: it is enforced here
            self.geometry(f"{max(e.width, MIN_WINDOW[0])}x{max(e.height, MIN_WINDOW[1])}")
            return
        if e.widget is self and self.layout_job is None:
            self.layout_job = self.after(60, self.relayout)

    def relayout(self):
        """Choose the vertical or the horizontal interface from the shape of the window."""
        self.layout_job = None
        if not hasattr(self, "left") or not self.left.winfo_exists():
            return
        wide = self.is_wide(self.winfo_width(), self.winfo_height())
        if wide == self.wide:
            return
        self.wide = wide
        self.left.pack_forget()
        self.right.pack_forget()
        self.tabbar.pack_configure(pady=(10, 0) if wide else (2, 0))
        if wide:
            self.left.pack(side="left", fill="y", anchor="n")
            self.left.configure(width=self.LEFT_WIDTH)
            self.left.pack_propagate(False)
            self.right.pack(side="left", fill="both", expand=True)
        else:
            self.left.pack_propagate(True)
            self.right.pack(side="top", fill="both", expand=True)
        self.apply_fold()

    def toggle_head(self):
        """Fold / unfold the profile and game cards."""
        self.head_folded = not self.head_folded
        self.apply_fold()

    def apply_fold(self):
        """Show or hide the cards and the fold button: the button only exists in the vertical layout."""
        self.b_fold.pack_forget()
        self.tabbar.pack_configure(pady=(10, 0) if (self.wide or self.head_folded) else (2, 0))   # not glued to the top edge
        if self.wide:
            return
        self.b_fold.config(text="▼" if self.head_folded else "▲")
        self.b_fold.pack(side="left", fill="y", padx=(6, 0))          # same height as the tabs
        self.left.pack_forget()
        if not self.head_folded:
            self.left.pack(side="top", fill="x", before=self.right)

    def show_view(self, v, fetch=True):
        """Switch between the 'ach' (achievements), 'duel' and 'group' views."""
        self.view = v
        for f in self.views.values():
            f.pack_forget()
        self.views[v].pack(fill="both", expand=True)
        for k, c in self.tabs.items():
            c.config(bg=skin.ACCENT if k == v else skin.CARD_ALT, fg=skin.TEXT_ON_ACCENT if k == v else skin.TEXT)
        if self.payload:
            self.render_views(force=True)
        if v == "group" and fetch and self.cfg["group"]:
            self.refresh()

    def wheel(self, e):
        """Mouse-wheel scrolling for the visible list (text boxes scroll themselves)."""
        n = int(-e.delta / 120) * 2
        try:
            if isinstance(e.widget, (tk.Text, tk.Listbox)):
                e.widget.yview_scroll(n, "units")
            elif e.widget.winfo_toplevel() is self:
                self.cvs[self.view].yview_scroll(n, "units")
        except Exception:
            pass

    def rewrap(self, w):
        """Update the wrap length of the description labels after a width change."""
        for r in self.desc_labels + [l for l, _ in self.duel_items]:
            try:
                r.config(wraplength=max(120, w - 165))
            except Exception:
                pass

    # ----------------------------------------------------------------------
    # Filters, toggles and window options
    # ----------------------------------------------------------------------
    def paint_miss(self):
        """Color the 'Missable' toggle according to its state."""
        on = bool(self.cfg.get("miss_only", False))
        self.miss_chip.config(bg=skin.WARNING if on else skin.CARD_ALT, fg=skin.TEXT_ON_ACCENT if on else skin.WARNING)

    def toggle_miss(self):
        """Toggle the 'Missable only' filter (combinable with the All / Locked / Unlocked filters)."""
        self.cfg["miss_only"] = not self.cfg.get("miss_only", False)
        save_cfg(self.cfg)
        self.paint_miss()
        self.render_list(force=True)

    def set_filter(self, k, rebuild=True):
        """Select the All / Locked / Unlocked filter chip and refresh the list."""
        self.filter.set(k)
        for key, c in self.chips.items():
            c.config(bg=skin.ACCENT if key == k else skin.CARD_ALT, fg=skin.TEXT_ON_ACCENT if key == k else skin.TEXT)
        if rebuild:
            self.render_list(force=True)

    def apply_window(self):
        """Apply window options (always-on-top, opacity) and the on/off look of the toggle buttons."""
        self.attributes("-topmost", bool(self.cfg["ontop"]))
        for b, on in ((self.b_pin, self.cfg["ontop"]), (self.b_tr, self.cfg["translate"]),
            (self.b_hc, self.cfg["hc_only"])):
            b.config(bg=skin.ACCENT if on else skin.CARD_ALT, fg=skin.TEXT_ON_ACCENT if on else skin.TEXT)

    def toggle_top(self):
        """Toggle 'always on top'."""
        self.cfg["ontop"] = not self.cfg["ontop"]
        save_cfg(self.cfg)
        self.apply_window()
        if self.cfg["ontop"] and os.name != "nt":
            self.after(400, self.check_topmost)

    def check_topmost(self):
        """Some Linux window managers (and WSLg, where Windows manages the windows) ignore "always on top": the button is
        then released and a message explains it, instead of looking active without effect."""
        try:
            supported = bool(self.attributes("-topmost"))
        except tk.TclError:
            supported = False
        if not supported and self.cfg["ontop"]:
            self.cfg["ontop"] = False
            save_cfg(self.cfg)
            self.apply_window()
            self.l_status.config(text=T("ontop_unsupported"), fg=skin.DANGER)

    def toggle_hc(self):
        """Toggle 'hardcore only' counting and re-render."""
        self.cfg["hc_only"] = not self.cfg["hc_only"]
        save_cfg(self.cfg)
        self.apply_window()
        self.sig = None
        self.sigs = {"duel": None, "group": None}
        if self.payload:
            self.on_data(self.payload)

    def edit_menu(self, e):
        """Right-click menu of the text fields (settings, notes, comments): Cut / Copy / Paste / Select all."""
        w = e.widget
        try:
            editable = str(w.cget("state")) == "normal"
        except tk.TclError:
            editable = True
        is_text = w.winfo_class() == "Text"
        w.focus_set()
        try:
            selected = bool(w.tag_ranges("sel")) if is_text else w.selection_present()
        except tk.TclError:
            selected = False
        try:
            pasteable = bool(self.clipboard_get())
        except tk.TclError:
            pasteable = False

        def select_all():
            try:
                if is_text:
                    w.tag_add("sel", "1.0", "end-1c")
                else:
                    w.select_range(0, "end")
                    w.icursor("end")
            except tk.TclError:                       # the field was closed while the menu was open
                pass
        m = tk.Menu(self, tearoff=0, bg=skin.CARD, fg=skin.TEXT, activebackground=skin.ACCENT,
                    activeforeground=skin.TEXT_ON_ACCENT, bd=0, relief="flat")
        on = lambda ok: "normal" if ok else "disabled"
        m.add_command(label=T("m_cut"), state=on(editable and selected), command=lambda: w.event_generate("<<Cut>>"))
        m.add_command(label=T("m_copy"), state=on(selected), command=lambda: w.event_generate("<<Copy>>"))
        m.add_command(label=T("m_paste"), state=on(editable and pasteable), command=lambda: w.event_generate("<<Paste>>"))
        m.add_separator()
        m.add_command(label=T("m_select_all"), command=select_all)
        self.popup_menu(m, e.x_root, e.y_root, w)
        return "break"

    def popup_menu(self, m, x, y, widget):
        """Show the pop-up menu `m` at (x, y). The menu does not always close by itself on Linux: any click elsewhere, or
        Escape, closes it."""
        top = widget.winfo_toplevel()
        bind_id = {}

        def close(_ev=None):
            try:
                m.unpost()
            except tk.TclError:
                pass
            for seq, fid in list(bind_id.items()):
                try:
                    top.unbind(seq, fid)
                except tk.TclError:
                    pass
            bind_id.clear()
        try:
            m.tk_popup(x, y)
        finally:
            m.grab_release()
        if os.name != "nt":
            for seq in ("<Button-1>", "<Button-3>", "<Escape>"):
                bind_id[seq] = top.bind(seq, close, add="+")
            m.bind("<Escape>", close)

    def toggle_translate(self):
        """Toggle the automatic translation of descriptions and comments."""
        self.cfg["translate"] = not self.cfg["translate"]
        save_cfg(self.cfg)
        self.apply_window()
        if self.cfg["translate"]:
            TRANSLATOR.reset_failures()
            self.translate_labels()
        else:
            for lab, orig in self.desc_items + self.duel_items:
                if lab.winfo_exists():
                    lab.config(text=orig)

    def translate_labels(self, attempt=0, items=None):
        """Translate the descriptions (all the built ones, or `items`) in background threads and update the labels."""
        items = list(self.desc_items) + list(self.duel_items) if items is None else list(items)
        lang = tr_lang(self.cfg)

        failed = []

        def one(it):
            lab, orig = it
            if not orig or not orig.strip():
                return
            try:
                if (lang, orig) in TRANSLATOR.cache:
                    t = TRANSLATOR.cache[(lang, orig)]
                elif TRANSLATOR.pending(lang, orig):
                    t = TRANSLATOR.translate(orig, lang)
                else:
                    return
            except Exception as e:
                failed.append(orig)
                text = T("tr_error", e=e)
                self.q.put(("call", lambda: self.l_status.config(text=text, fg=skin.DANGER)))
                return
            self.q.put(("call", lambda: lab.winfo_exists() and self.cfg["translate"] and lab.config(text=t)))

        def job():
            with ThreadPoolExecutor(3) as ex:
                list(ex.map(one, items))
            TRANSLATOR.save()
            if failed and attempt < 3:           # temporary problem: try again later without the user having to do anything
                def again():
                    if self.cfg["translate"]:
                        self.translate_labels(attempt + 1)
                self.after(int((translator.RETRY_AFTER + 2) * 1000), lambda: self.q.put(("call", again)))
        threading.Thread(target=job, daemon=True).start()
    # ----------------------------------------------------------------------
    # Settings window, duel and group configuration
    # ----------------------------------------------------------------------
    def settings(self):
        """Open the settings window: account, API key, languages, skin, notifications and personal notes."""
        w = tk.Toplevel(self)
        w.title(T("s_title"))
        w.configure(bg=skin.BACKGROUND)
        w.transient(self)
        self.safe_grab(w)
        self.place_window(w, SETTINGS_WINDOW)
        self.grow_to_fit(w)

        def row(text, hint=""):
            self.lbl(w, text, 10, bold=True, anchor="w").pack(fill="x", padx=18, pady=(10, 0))
            if hint:
                self.lbl(w, hint, 8, skin.TEXT_MUTED, anchor="w").pack(fill="x", padx=18)

        sys_label = T("s_uisys")
        row(T("s_user"))
        u = tk.StringVar(value=self.cfg["user"])
        self.entry(w, u).pack(fill="x", padx=18, ipady=5)
        row(T("s_key"))
        self.link(w, API_KEY_URL, API_KEY_URL, 8).pack(anchor="w", padx=18)
        k = tk.StringVar(value=self.cfg["key"])
        self.entry(w, k, show="•").pack(fill="x", padx=18, ipady=5)
        row(T("s_uilang"))
        ui = tk.StringVar(value=next((n for n, c in UI_LANGS.items() if c == self.cfg["ui_lang"]), sys_label))
        self.combo(w, ui, [sys_label] + list(UI_LANGS)).pack(fill="x", padx=18)
        row(T("s_trlang"))
        lg = tk.StringVar(value=next((n for n, c in LANGS.items() if c == self.cfg["lang"]), sys_label))
        self.combo(w, lg, [sys_label] + list(LANGS)).pack(fill="x", padx=18)
        row(T("s_trservice"))
        sv_row = tk.Frame(w, bg=skin.BACKGROUND)
        sv_row.pack(fill="x", padx=18)
        keys_btn = RoundBtn(sv_row, text=T("s_trkeys"), font=(skin.FONT, SETTINGS_BTN_FONT, "bold"), padx=SETTINGS_BTN[0],
            pady=SETTINGS_BTN[1], radius=skin.RADIUS_BUTTON)
        keys_btn.pack(fill="x")
        tr_conf = {k: str(self.cfg.get(k, "")) for k in ("deepl_key", "libre_url", "libre_key")}
        tr_conf.update(ai_url="", ai_model="", ai_key="")             # the older single AI service: replaced by the list
        tr_conf["ai_services"] = translator.ai_entries(self.cfg)
        tr_conf["tr_order"] = translator.effective_order(self.cfg)
        tr_conf["libre_insecure"] = bool(self.cfg.get("libre_insecure", False))
        keys_btn.bind("<Button-1>", lambda e: self.translation_keys(w, tr_conf))
        sk_head = tk.Frame(w, bg=skin.BACKGROUND)
        sk_head.pack(fill="x", padx=18, pady=(10, 0))
        self.lbl(sk_head, T("s_skin"), 10, bold=True, anchor="w").pack(side="left")
        gl = tk.BooleanVar(value=bool(self.cfg.get("glass")))
        if widgets.Image is not None:                          # the bubbles are drawn with Pillow
            tk.Checkbutton(sk_head, text=T("s_glass"), variable=gl, bg=skin.BACKGROUND, fg=skin.TEXT, selectcolor=skin.CARD,
                activebackground=skin.BACKGROUND, activeforeground=skin.TEXT, font=(skin.FONT, 9), bd=0,
                highlightthickness=0, cursor="hand2").pack(side="right")
        skin_names = skins.available()
        sk = tk.StringVar(value=next((n for n, m in skin_names.items() if m == self.cfg.get("skin", "default")), skin.NAME))
        sk_box = self.combo(w, sk, list(skin_names))
        sk_box.pack(fill="x", padx=18)
        sk_new = {"box": sk_box, "ids": set()}                   # skins imported while this window is open
        sk_buttons = tk.Frame(w, bg=skin.BACKGROUND)
        sk_buttons.pack(fill="x", padx=18, pady=(6, 0))
        sk_msg = self.lbl(w, "", 8, skin.TEXT_MUTED, anchor="w", justify="left", wraplength=390)   # result of an action

        def say(text, color):
            sk_msg.config(text=text, fg=color)
            sk_msg.pack(fill="x", padx=18, pady=(4, 0), after=sk_buttons)

        def show_skins(selected):
            """Read the list of skins again and select `selected`; returns its name."""
            skin_names.clear()
            skin_names.update(skins.available())
            name = next((n for n, m in skin_names.items() if m == selected), None)
            if name is None:
                name = next((n for n, m in skin_names.items() if m == "default"), next(iter(skin_names)))
            sk_new["box"].destroy()
            sk_new["box"] = self.combo(w, sk, list(skin_names))           # a new drop-down, with the new list
            sk_new["box"].pack(fill="x", padx=18, before=sk_buttons)
            sk.set(name)
            return name

        def import_skin():
            path = filedialog.askopenfilename(parent=w, filetypes=[("Skin", "*.py"), ("*", "*.*")])
            if not path:
                return
            try:
                with open(path, encoding="utf-8") as f:
                    text = f.read(userskins.MAX_FILE + 1)
                done = userskins.install_all(text, skins.USER_DIR, os.path.splitext(os.path.basename(path))[0])
            except OSError as e:
                return say(T("n_error", e=e), skin.DANGER)
            except ValueError:
                return say(T("s_skin_bad"), skin.DANGER)
            sk_new["ids"].update(ident for ident, _values in done)
            name = show_skins(done[0][0])
            say(T("s_skin_ok", n=name) if len(done) == 1 else T("s_skins_imported", n=len(done)), skin.SUCCESS)

        def export_chosen(idents):
            try:
                if len(idents) == 1:                          # one skin: the user chooses the name of the file
                    values = userskins.load(skins.USER_DIR, idents[0])
                    path = filedialog.asksaveasfilename(parent=w, defaultextension=".py",
                        initialfile=userskins.file_name(idents[0]), filetypes=[("Skin", "*.py")])
                    if not path or not values:
                        return
                    with open(path, "w", encoding="utf-8") as f:
                        f.write(userskins.export_text(values))
                    count = 1
                else:                                         # several: one file each in the chosen folder
                    folder = filedialog.askdirectory(parent=w, mustexist=True)
                    if not folder:
                        return
                    count = len(userskins.export_files(skins.USER_DIR, idents, folder))
            except OSError as e:
                return say(T("n_error", e=e), skin.DANGER)
            say(T("s_skins_exported", n=count), skin.SUCCESS)

        def delete_chosen(idents):
            names = [n for n, m in skin_names.items() if m in idents]
            if len(names) > 12:                                # the window stays on the screen
                names = names[:12] + ["…"]
            if not self.ask(w, T("s_skin_confirm_n", n=len(idents), names="\n".join(names)), T("btn_delete"), skin.DANGER):
                return
            selected, count = skin_names.get(sk.get()), 0
            try:
                for ident in idents:
                    count += userskins.remove(skins.USER_DIR, ident)
                    sk_new["ids"].discard(ident)
            except OSError as e:
                say(T("n_error", e=e), skin.DANGER)
            else:
                say(T("s_skins_deleted", n=count), skin.TEXT_MUTED)
            if self.cfg.get("skin") in idents:                 # the skin in use: back to the default one (on saving)
                self.cfg["skin"] = "default"
                save_cfg(self.cfg)
            show_skins(self.cfg.get("skin", "default") if selected in idents else selected)

        def open_picker(title, action, color, done):
            if not userskins.listing(skins.USER_DIR):
                return say(T("s_skin_none"), skin.TEXT_MUTED)
            self.pick_skins(w, title, action, color, done)
        for i, (key, command) in enumerate((
                ("btn_import", import_skin),
                ("btn_export", lambda: open_picker(T("s_skin_pick_export"), T("btn_export"), skin.ACCENT, export_chosen)),
                ("btn_delete", lambda: open_picker(T("s_skin_pick_delete"), T("btn_delete"), skin.DANGER, delete_chosen)))):
            b = RoundBtn(sk_buttons, text=T(key) + "…", font=(skin.FONT, SETTINGS_BTN_FONT, "bold"), padx=SETTINGS_BTN[0],
                pady=SETTINGS_BTN[1], radius=skin.RADIUS_BUTTON)
            b.pack(side="left", fill="x", expand=True, padx=(8 if i else 0, 0))
            b.bind("<Button-1>", lambda _e, command=command: command())
        nv = tk.BooleanVar(value=bool(self.cfg.get("notify", True)))
        nv_row = tk.Frame(w, bg=skin.BACKGROUND)
        nv_row.pack(fill="x", padx=14, pady=(14, 0))
        tk.Checkbutton(nv_row, text=T("s_notify"), variable=nv, bg=skin.BACKGROUND, fg=skin.TEXT, selectcolor=skin.CARD,
            activebackground=skin.BACKGROUND, activeforeground=skin.TEXT, font=(skin.FONT, 10, "bold"), bd=0,
            highlightthickness=0, cursor="hand2").pack(side="left")
        og = tk.BooleanVar(value=bool(self.cfg.get("overlay_glass")))
        tk.Checkbutton(nv_row, text=T("s_overlay_glass"), variable=og, bg=skin.BACKGROUND, fg=skin.TEXT,
            selectcolor=skin.CARD, activebackground=skin.BACKGROUND, activeforeground=skin.TEXT, font=(skin.FONT, 9),
            bd=0, highlightthickness=0, cursor="hand2").pack(side="right", padx=4)
        ov = tk.BooleanVar(value=bool(self.cfg.get("overlay")))
        ov_row = tk.Frame(w, bg=skin.BACKGROUND)
        ov_row.pack(fill="x", padx=14)
        tk.Checkbutton(ov_row, text=T("s_overlay"), variable=ov, bg=skin.BACKGROUND, fg=skin.TEXT, selectcolor=skin.CARD,
            activebackground=skin.BACKGROUND, activeforeground=skin.TEXT, font=(skin.FONT, 10, "bold"), bd=0,
            highlightthickness=0, cursor="hand2").pack(side="left")
        self.lbl(ov_row, "Port", 9, skin.TEXT_MUTED).pack(side="left", padx=(8, 4))
        ov_port = tk.StringVar(value=str(self.overlay_port()))
        digits = w.register(lambda text: len(text) <= 5 and (text == "" or text.isdigit()))
        ov_field = self.entry(ov_row, ov_port, width=6, justify="center", validate="key", validatecommand=(digits, "%P"))
        ov_field.config(font=(skin.FONT, 9))                   # small: the line stays as low as the other check boxes
        ov_field.pack(side="left")

        def typed_port():
            """The port typed in the field, or None when it cannot be used (the one already saved is always accepted)."""
            port = int(ov_port.get()) if ov_port.get().isdigit() else 0
            return port if port == self.overlay_port() or 1024 <= port <= 65535 else None

        def ov_url():
            return overlay.address(typed_port() or self.overlay_port())
        ov_copy = self.lbl(ov_row, T("ov_copy"), 9, skin.INFO, cursor="hand2")
        ov_copy.pack(side="right", padx=4)
        Tip(ov_copy, lambda: f"{T('ov_hint')}\n{ov_url()}")

        def copy_address(_=None):
            self.clipboard_clear()
            self.clipboard_append(ov_url())
            ov_copy.config(text=T("ov_copied"))
        ov_copy.bind("<Button-1>", copy_address, add="+")
        ov_port.trace_add("write", lambda *_: ov_copy.winfo_exists() and ov_copy.config(text=T("ov_copy")))
        row(T("s_refresh_key"))
        rk = {"seq": self.cfg.get("refresh_key") or DEFAULT_REFRESH_KEY}
        rk_var = tk.StringVar(value=shortcut_label(rk["seq"]))
        rk_entry = self.entry(w, rk_var, state="readonly", readonlybackground=skin.CARD, cursor="hand2")
        rk_entry.pack(fill="x", padx=18, ipady=5)

        def on_refresh_key(ev):
            if ev.keysym in ("BackSpace", "Delete"):          # back to the default shortcut
                rk["seq"] = DEFAULT_REFRESH_KEY
            else:
                seq = shortcut_from_key(ev.keysym, ev.state)
                if not seq:
                    return None                               # not allowed (or Tab...): let Tk handle it
                rk["seq"] = seq
            rk_var.set(shortcut_label(rk["seq"]))
            return "break"
        rk_entry.bind("<KeyPress>", on_refresh_key)
        rk_entry.bind("<Button-1>", lambda e: rk_entry.focus_set())
        bt = RoundBtn(w, text=T("s_test_notif"), font=(skin.FONT, SETTINGS_BTN_FONT, "bold"), padx=SETTINGS_BTN[0],
            pady=SETTINGS_BTN[1], radius=skin.RADIUS_BUTTON)
        bt.pack(fill="x", padx=18, pady=(10, 0))

        def test_notification(_=None):
            self.toast({"Title": "RA Companion", "Description": T("notif_test"), "Points": 0, "BadgeName": ""})
            if self.overlay.running:                          # also on the OBS page, to place it on the video
                self.overlay.push({"title": "RA Companion", "description": T("notif_test")}, T("toast"))
        bt.bind("<Button-1>", test_notification)
        # export / import: one line per kind of data (name on the left, buttons on the right) to keep the window short
        io_msg = self.lbl(w, "", 8, skin.TEXT_MUTED, anchor="w", justify="left", wraplength=390)
        io_lines = []

        def io_row(text, export, load, delete):
            line = tk.Frame(w, bg=skin.BACKGROUND)
            line.pack(fill="x", padx=18, pady=(8, 0))
            io_lines.append(line)
            self.lbl(line, text, 10, bold=True, anchor="w").pack(side="left")

            def run(command):
                io_msg.config(text="")
                io_msg.pack(fill="x", padx=18, pady=(4, 0), after=line)      # the result appears under its line
                command(w, io_msg)
            for key, command in (("btn_delete", delete), ("btn_import", load), ("btn_export", export)):   # packed from the right
                b = RoundBtn(line, text=T(key), font=(skin.FONT, 9, "bold"), padx=9, pady=4, radius=skin.RADIUS_BUTTON,
                    fg=skin.DANGER if key == "btn_delete" else skin.TEXT)
                b.pack(side="right", padx=(6, 0))
                b.bind("<Button-1>", lambda _e, command=command: run(command))
        io_row(T("s_notes"), self.export_notes, self.import_notes, self.delete_notes)
        io_row(T("s_params"), self.export_settings, self.import_settings, self.delete_settings)
        io_row(T("s_params_all"), self.export_all, self.import_all, self.delete_all)

        vr = tk.Frame(w, bg=skin.BACKGROUND)
        vr.pack(fill="x", padx=18, pady=(10, 0))
        self.lbl(vr, T("s_version", v=appinfo.__version__), 10, bold=True, anchor="w").pack(side="left")
        us = tk.BooleanVar(value=bool(self.cfg.get("update_start")))
        tk.Checkbutton(vr, text=T("s_update_start"), variable=us, bg=skin.BACKGROUND, fg=skin.TEXT, selectcolor=skin.CARD,
            activebackground=skin.BACKGROUND, activeforeground=skin.TEXT, font=(skin.FONT, 9), bd=0,
            highlightthickness=0, cursor="hand2").pack(side="right")
        ub = tk.Frame(w, bg=skin.BACKGROUND)
        ub.pack(fill="x", padx=18, pady=(2, 0))
        upd_msg = self.lbl(w, "", 8, skin.TEXT_MUTED, anchor="w")
        upd_get = tk.Frame(w, bg=skin.BACKGROUND)
        bu = RoundBtn(ub, text=T("s_update_check"), font=(skin.FONT, SETTINGS_BTN_FONT, "bold"), padx=SETTINGS_BTN[0], pady=SETTINGS_BTN[1], radius=skin.RADIUS_BUTTON)
        bu.pack(side="left", fill="x", expand=True)
        bp = RoundBtn(ub, text=T("pn_button"), font=(skin.FONT, SETTINGS_BTN_FONT, "bold"), padx=SETTINGS_BTN[0], pady=SETTINGS_BTN[1],
            radius=skin.RADIUS_BUTTON)
        bp.pack(side="left", fill="x", expand=True, padx=(8, 0))
        bp.bind("<Button-1>", lambda _e: self.patch_notes(w))

        def check(_=None):
            upd_msg.pack(fill="x", padx=18, pady=(4, 0), before=upd_get)      # takes room only once it is used
            self.check_update(upd_msg, upd_get)
        bu.bind("<Button-1>", check)
        self.lbl(w, T("s_update_hint"), 8, skin.TEXT_MUTED, anchor="w").pack(fill="x", padx=18, pady=(3, 0))
        upd_get.pack(fill="x", padx=18)

        def ok():
            port = typed_port()
            if port is None:                          # the settings stay open: nothing is saved
                self.ask(w, T("ov_port_bad"), "OK", cancel=False)
                return
            old = i18n.CUR
            old_glass = bool(self.cfg.get("glass"))
            old_account = (self.cfg["user"], self.cfg["key"])
            new_skin = skin_names.get(sk.get(), "default")
            # (the skin in use imported again must be loaded again too)
            skin_changed = new_skin != self.skin_loaded or new_skin in sk_new["ids"]
            self.cfg.update(user=u.get().strip(), key=k.get().strip(), skin=new_skin, notify=bool(nv.get()),
                lang=LANGS.get(lg.get(), "auto"), ui_lang=UI_LANGS.get(ui.get(), "auto"), refresh_key=rk["seq"],
                tr_service="auto", overlay=bool(ov.get()), overlay_port=port, glass=bool(gl.get()), overlay_glass=bool(og.get()),
                update_start=bool(us.get()),
                **tr_conf)
            if (self.cfg["user"], self.cfg["key"]) != old_account:
                self.session = Session()
            TRANSLATOR.configure_from(self.cfg)
            TRANSLATOR.reset_failures()               # texts that failed with the old service are tried again
            save_cfg(self.cfg)
            self.apply_refresh_key()
            i18n.set_language(resolve_ui(self.cfg["ui_lang"]))
            if skin_changed:
                w.destroy()
                self.restart()
                return
            self.known = None
            self.f_known = None
            self.sig = None
            w.destroy()
            widgets.set_glass(self.cfg["glass"])
            if i18n.CUR != old or self.cfg["glass"] != old_glass:          # the cards are made again
                self.rebuild_ui()
            else:
                self.apply_window()
            self.apply_overlay()
            self.refresh()
        b = RoundBtn(w, text=T("save"), bg=skin.ACCENT, fg=skin.TEXT_ON_ACCENT, font=(skin.FONT, SAVE_BTN[0], "bold"), pady=SAVE_BTN[1],
            radius=skin.RADIUS_BUTTON_LARGE)
        b.pack(fill="x", padx=18, pady=(8, 8))
        b.bind("<Button-1>", lambda e: ok())
        links = tk.Frame(w, bg=skin.BACKGROUND)
        links.pack(pady=(0, 12))
        self.logo_link(links, "github", REPO_URL, "GitHub").pack(side="left", padx=10)
        self.logo_link(links, "ra", SITE_URL, "retroachievements.org").pack(side="left", padx=10)
        self.logo_link(links, "bmc", BMC_URL, "Buy Me a Coffee").pack(side="left", padx=10)
        # wide enough for the widest lines with their margins (the fonts of Linux are larger); the line of the overlay is
        # also measured with the text shown after a click on its link, often longer
        ov_width = 0
        for key in ("ov_copied", "ov_copy"):
            ov_copy.config(text=T(key))
            w.update_idletasks()
            ov_width = max(ov_width, ov_row.winfo_reqwidth())
        self.fit_window(w, min_width=max([line.winfo_reqwidth() + 36 for line in io_lines + [ub, vr]] + [ov_width + 28]))

    def patch_notes(self, parent):
        """Window of the patch notes: the descriptions of the GitHub releases, one version at a time, in English or
        translated with the services of the app. GitHub is only asked when the window is opened."""
        d = tk.Toplevel(parent)
        d.title(T("pn_button"))
        d.configure(bg=skin.BACKGROUND)
        d.transient(parent)
        if self.cfg["ontop"]:
            d.attributes("-topmost", True)
        self.safe_grab(d)
        self.place_window(d, PATCH_NOTES_WINDOW, parent)
        lang = tr_lang(self.cfg)
        st = {"notes": {}, "tr": bool(self.cfg["translate"]) and lang != "en"}     # notes: {label of the list: note}
        version = tk.StringVar()
        bar = tk.Frame(d, bg=skin.BACKGROUND)
        bar.pack(fill="x", padx=12, pady=(12, 0))
        info = self.lbl(d, T("se_loading"), 9, skin.TEXT_MUTED, anchor="w", justify="left", wraplength=450)
        info.pack(fill="x", padx=12, pady=(4, 0))
        box = tk.Frame(d, bg=skin.BACKGROUND)
        box.pack(fill="both", expand=True, padx=12, pady=(6, 12))
        txt = tk.Text(box, bg=skin.CARD, fg=skin.TEXT, wrap="word", relief="flat", font=(skin.FONT, 10), padx=12, pady=8,
            state="disabled", highlightthickness=0)
        sb = ttk.Scrollbar(box, command=txt.yview, style="App.Vertical.TScrollbar")
        txt.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y", padx=(8, 0))
        txt.pack(side="left", fill="both", expand=True)
        txt.tag_config("title", foreground=skin.ACCENT, font=(skin.FONT, 11, "bold"), spacing1=10, spacing3=4)
        txt.tag_config("bullet", lmargin1=4, lmargin2=18, spacing1=4)
        txt.tag_config("text", spacing1=4)

        def render():
            note = st["notes"].get(version.get())
            txt.config(state="normal")
            txt.delete("1.0", "end")
            if note:
                if not note["blocks"]:
                    txt.insert("end", T("pn_empty"), "text")
                for kind, text in note["blocks"]:
                    shown = TRANSLATOR.cached(lang, text) if st["tr"] else text
                    txt.insert("end", ("•  " if kind == "bullet" else "") + shown + "\n", kind)
            txt.config(state="disabled")

        def show(*_):
            """Show the chosen version, then translate what is not translated yet."""
            render()
            info.config(text="", fg=skin.TEXT_MUTED)
            chosen = version.get()
            note = st["notes"].get(chosen)
            if not st["tr"] or not note:
                return
            TRANSLATOR.reset_failures()
            texts = [text for _kind, text in note["blocks"] if TRANSLATOR.pending(lang, text)]
            if not texts:
                return
            info.config(text=T("translating"))
            errors = []

            def one(text):
                try:
                    TRANSLATOR.translate(text, lang)
                except Exception as e:
                    errors.append(str(e))

            def done():
                if d.winfo_exists() and st["tr"] and version.get() == chosen:        # still the version on screen
                    info.config(text=T("tr_error", e=errors[0]) if errors else "",
                                fg=skin.DANGER if errors else skin.TEXT_MUTED)
                    render()

            def job():
                with ThreadPoolExecutor(6) as ex:
                    list(ex.map(one, texts))
                TRANSLATOR.save()
                self.q.put(("call", done))
            threading.Thread(target=job, daemon=True).start()

        def set_btn():
            bt.config(text=T("orig") if st["tr"] else T("tr_btn", l=lang), bg=skin.ACCENT if st["tr"] else skin.CARD_ALT,
                fg=skin.TEXT_ON_ACCENT if st["tr"] else skin.TEXT)

        def toggle():
            st["tr"] = not st["tr"]
            set_btn()
            show()

        if lang != "en":                                    # the notes are written in English
            bt = self.btn(bar, "", toggle)
            bt.pack(side="right", padx=(8, 0))
            set_btn()

        def loaded(notes, error):
            if not d.winfo_exists():
                return
            if error or not notes:
                info.config(text=T("error", e=error) if error else T("pn_empty"),
                            fg=skin.DANGER if error else skin.TEXT_MUTED)
                return
            for note in notes:
                label = note["version"]
                if note["date"]:
                    label += " • " + fmt_date(note["date"] + " 12:00:00", False)
                if updater.parse_version(note["version"]) == updater.parse_version(appinfo.__version__):
                    label += f" ({T('pn_installed')})"
                st["notes"][label] = note
            self.combo(bar, version, list(st["notes"])).pack(side="left", fill="x", expand=True)
            version.trace_add("write", show)
            version.set(next(iter(st["notes"])))            # the newest one

        def job():
            notes, error = [], ""
            try:
                notes = updater.release_notes(appinfo.UPDATE_REPO)
            except Exception as e:
                error = updater.describe(e)
            self.q.put(("call", lambda: loaded(notes, error)))

        def close(_e=None):
            d.destroy()
            if parent.winfo_exists():
                self.safe_grab(parent)                      # the window below is modal again
        d.protocol("WM_DELETE_WINDOW", close)
        d.bind("<Escape>", close)
        threading.Thread(target=job, daemon=True).start()

    def ask(self, parent, message, action, color=skin.ACCENT, cancel=True):
        """Question with the button `action`: True when it is pressed (see choose)."""
        buttons = [(action, True, color)] + ([(T("btn_cancel"), False, None)] if cancel else [])
        return bool(self.choose(parent, message, buttons))

    def choose(self, parent, message, buttons):
        """Message window in the colors of the skin (the one of the system is white). `buttons` is a list of
        (text, value, color or None), the first one on the right. Waits and returns the value of the pressed button, or
        None with Escape or the close button of the window."""
        answer = {"value": None}
        d = tk.Toplevel(parent)
        d.title("RA Companion")
        d.configure(bg=skin.BACKGROUND)
        d.transient(parent)
        d.resizable(False, False)
        tk.Label(d, text=message, bg=skin.BACKGROUND, fg=skin.TEXT, font=(skin.FONT, 10), justify="left", anchor="w",
                 wraplength=340).pack(fill="x", padx=20, pady=(18, 4))
        foot = tk.Frame(d, bg=skin.BACKGROUND)
        foot.pack(fill="x", padx=20, pady=14)

        def close(value=None):
            answer["value"] = value
            d.destroy()

        for text, value, color in buttons:
            b = RoundBtn(foot, text=text, font=(skin.FONT, 10, "bold"), padx=14, pady=5, radius=skin.RADIUS_BUTTON,
                bg=color or skin.CARD_ALT, fg=skin.TEXT_ON_ACCENT if color else skin.TEXT)
            b.pack(side="right", padx=(8, 0))
            b.bind("<Button-1>", lambda _e, value=value: close(value))
        d.protocol("WM_DELETE_WINDOW", close)
        d.bind("<Escape>", lambda _e: close())
        d.update_idletasks()
        self.place_window(d, f"{max(380, d.winfo_reqwidth())}x{d.winfo_reqheight()}", parent)
        if self.cfg["ontop"]:
            d.attributes("-topmost", True)
        self.safe_grab(d)
        d.focus_set()
        self.wait_window(d)
        if parent is not self and parent.winfo_exists():
            self.safe_grab(parent)                             # the window below is modal again
        return answer["value"]

    def pick_skins(self, parent, title, action, color, done):
        """The list of the imported skins (see pick_list)."""
        entries = [(ident, name) for name, ident in skins.available().items() if ident.startswith(userskins.PREFIX)]
        self.pick_list(parent, title, entries, action, color, done)

    def pick_list(self, parent, title, entries, action, color, done, size="400x420"):
        """Window with a list of `entries` [(identifier, text)]: `done(identifiers)` is called with the ones that are chosen
        when the button `action` is pressed."""
        idents = [ident for ident, _text in entries]
        d = tk.Toplevel(parent)
        d.title(title)
        d.configure(bg=skin.BACKGROUND)
        d.transient(parent)
        self.safe_grab(d)
        self.place_window(d, size, parent)
        self.lbl(d, title, 10, bold=True, anchor="w").pack(fill="x", padx=14, pady=(12, 6))
        foot = tk.Frame(d, bg=skin.BACKGROUND)                    # packed first: the buttons always stay visible
        foot.pack(side="bottom", fill="x", padx=14, pady=12)
        box = tk.Frame(d, bg=skin.BACKGROUND)
        box.pack(fill="both", expand=True, padx=14)
        lb = tk.Listbox(box, selectmode="multiple", bg=skin.CARD, fg=skin.TEXT, selectbackground=skin.ACCENT,
            selectforeground=skin.TEXT_ON_ACCENT, relief="flat", font=(skin.FONT, 11), activestyle="none",
            highlightthickness=0, exportselection=False)
        bar = ttk.Scrollbar(box, command=lb.yview, style="App.Vertical.TScrollbar")
        lb.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        lb.pack(side="left", fill="both", expand=True)
        for _ident, text in entries:
            lb.insert("end", "  " + text)

        def close(_e=None):
            d.destroy()
            if parent.winfo_exists():
                self.safe_grab(parent)

        def ok(_e=None):
            chosen = [idents[i] for i in lb.curselection()]
            if chosen:
                close()
                done(chosen)

        def button(text, command, side, bg=skin.CARD_ALT, fg=skin.TEXT):
            b = RoundBtn(foot, text=text, font=(skin.FONT, 9, "bold"), padx=10, pady=5, radius=skin.RADIUS_BUTTON, bg=bg, fg=fg)
            b.pack(side=side, padx=(0, 0) if side == "left" else (8, 0))
            b.bind("<Button-1>", command)
        button(T("s_skin_all"), lambda _e: lb.selection_set(0, "end"), "left")
        button(action, ok, "right", color, skin.TEXT_ON_ACCENT)
        button(T("btn_cancel"), close, "right")
        d.protocol("WM_DELETE_WINDOW", close)
        d.bind("<Escape>", close)

    def fit_window(self, win, over=None, min_width=0):
        """Give `win` the smallest height that shows all its content (called once the content is built; the size of the
        constants above is only the starting size), and at least `min_width`. It is placed again, centered, inside the
        screen."""
        win.update_idletasks()
        over = over or self
        need = win.winfo_reqheight()
        area = screen_bounds(over.winfo_rootx() + over.winfo_width() // 2, over.winfo_rooty() + over.winfo_height() // 2)
        if area:
            need = min(need, area[3] - area[1] - 10)
        self.place_window(win, f"{max(win.winfo_width(), min_width)}x{need}", over)

    def safe_grab(self, win, tries=30):
        """Make `win` modal. On Linux the grab fails while the window is not visible yet ("window not viewable"): it is
        tried again every 50 ms until the window is shown (and given up if the window is closed meanwhile)."""
        try:
            win.grab_set()
        except tk.TclError:
            if tries > 0:
                self.after(50, lambda: win.winfo_exists() and self.safe_grab(win, tries - 1))

    def place_window(self, win, size, over=None):
        """Give `win` its size ("WIDTHxHEIGHT") and open it centered on `over` (the main window by default), kept inside
        the screen where that window is: without it, Windows opens every new window on the first screen."""
        width, height = (int(n) for n in size.split("x"))
        over = over or self
        self.update_idletasks()
        x = over.winfo_rootx() + (over.winfo_width() - width) // 2
        y = over.winfo_rooty() + (over.winfo_height() - height) // 2
        area = screen_bounds(over.winfo_rootx() + over.winfo_width() // 2, over.winfo_rooty() + over.winfo_height() // 2)
        if area:
            left, top, right, bottom = area
            x = max(left, min(x, right - width))
            y = max(top, min(y, bottom - height))
        geo = f"{width}x{height}+{x}+{y}"
        win.geometry(geo)
        # Windows may still create the window at its own cascade position (always on the first screen) before the
        # position requested above is applied, so the position is applied again once the window exists.
        win.update_idletasks()
        win.geometry(geo)
        win.after(50, lambda: win.winfo_exists() and win.geometry(geo))

    def grow_to_fit(self, win, every=250):
        """Keep `win` tall enough for its content: it grows when a message appears (test result, update message...), never
        shrinks by itself, and stays inside the screen where it is."""
        def check():
            if not win.winfo_exists():
                return
            try:
                win.update_idletasks()
                need, have = win.winfo_reqheight(), win.winfo_height()
                if need > have + 2:
                    x, y, w = win.winfo_x(), win.winfo_y(), win.winfo_width()
                    new = need
                    area = screen_bounds(x + w // 2, y + have // 2)
                    if area:
                        left, top, right, bottom = area
                        new = min(need, bottom - top - 10)
                        y = max(top, min(y, bottom - new))
                    win.geometry(f"{w}x{new}+{x}+{y}")
            except tk.TclError:
                return
            win.after(every, check)
        win.after(every, check)

    def translation_keys(self, parent, conf):
        """Small window of the settings: DeepL key, LibreTranslate server / key / invalid certificate option, and a Test
        button. `conf` is updated when Save is pressed (the settings window saves it with the rest)."""
        win = tk.Toplevel(parent)
        win.title(T("s_trkeys_title"))
        win.configure(bg=skin.BACKGROUND)
        win.transient(parent)
        self.safe_grab(win)
        self.place_window(win, TRANSLATION_KEYS_WINDOW, parent)
        self.grow_to_fit(win)
        foot = tk.Frame(win, bg=skin.BACKGROUND)                    # packed first: the Save button stays visible whatever the
        foot.pack(side="bottom", fill="x")                          # amount of text of the test results
        # The content scrolls when it is taller than the screen (several AI services); `d` is the frame that holds it.
        canvas = tk.Canvas(win, bg=skin.BACKGROUND, highlightthickness=0)
        sbar = ttk.Scrollbar(win, orient="vertical", command=canvas.yview, style="App.Vertical.TScrollbar")
        canvas.configure(yscrollcommand=sbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        d = tk.Frame(canvas, bg=skin.BACKGROUND)
        inner_id = canvas.create_window((0, 0), window=d, anchor="nw")
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(inner_id, width=e.width))
        win.bind("<MouseWheel>", lambda e: canvas.yview_scroll(-1 if e.delta > 0 else 1, "units"))

        def sync():
            """Height of the scrolling area = its content, within what the screen allows."""
            if not win.winfo_exists():
                return
            d.update_idletasks()
            h = d.winfo_reqheight()
            area = screen_bounds(win.winfo_rootx() + 50, win.winfo_rooty() + 50)
            cap = (area[3] - area[1] - 10 if area else 900) - foot.winfo_reqheight() - 4
            canvas.configure(height=min(h, cap), scrollregion=(0, 0, d.winfo_reqwidth(), h))
            if h > cap and not sbar.winfo_ismapped():
                sbar.pack(side="right", fill="y", before=canvas)
            elif h <= cap and sbar.winfo_ismapped():
                sbar.pack_forget()
            win.after(250, sync)
        order = list(conf.get("tr_order") or translator.SERVICE_IDS)
        self.lbl(d, T("s_tr_order"), 10, bold=True, anchor="w").pack(fill="x", padx=18, pady=(10, 0))
        order_box = tk.Frame(d, bg=skin.BACKGROUND)
        order_box.pack(fill="x", padx=18, pady=(2, 0))
        vars_ = {}
        ai = []                                                       # AI services: [{"url", "model", "key"}] of StringVar
        for e in conf.get("ai_services") or [{}]:
            ai.append({k: tk.StringVar(value=e.get(k, "")) for k in ("url", "model", "key")})
        labels = {"ai": T("s_tr_ai"), "deepl": "DeepL", "libretranslate": "LibreTranslate", "google": "Google",
                  "mymemory": "MyMemory"}

        def is_set(sid):
            v = {k: x.get().strip() for k, x in vars_.items()}
            return {"ai": any(e["url"].get().strip() and e["model"].get().strip() for e in ai), "deepl": bool(v.get("deepl_key")),
                    "libretranslate": bool(v.get("libre_url"))}.get(sid, True)

        def move(i, step):
            j = i + step
            if 0 <= j < len(order):
                order[i], order[j] = order[j], order[i]
                draw_order()

        def draw_order():
            for c in order_box.winfo_children():
                c.destroy()
            for i, sid in enumerate(order):
                r = tk.Frame(order_box, bg=skin.BACKGROUND)
                r.pack(fill="x", pady=1)
                on = is_set(sid)
                self.lbl(r, f"{i + 1}. {labels[sid]}" + ("" if on else f"  ({T('s_tr_unset')})"), 10,
                         skin.TEXT if on else skin.TEXT_MUTED, anchor="w").pack(side="left")
                for sym, step in (("▼", 1), ("▲", -1)):
                    bt = tk.Label(r, text=sym, bg=skin.CARD_ALT, fg=skin.TEXT, width=3, cursor="hand2", font=(skin.FONT, 9))
                    bt.pack(side="right", padx=(4, 0))
                    bt.bind("<Button-1>", lambda e, i=i, s=step: move(i, s))
        for key, label, secret in (("deepl_key", T("s_deepl_key"), True), ("libre_url", T("s_libre_url"), False),
                                   ("libre_key", T("s_libre_key"), True)):
            self.lbl(d, label, 10, bold=True, anchor="w").pack(fill="x", padx=18, pady=(10, 0))
            vars_[key] = tk.StringVar(value=conf.get(key, ""))
            self.entry(d, vars_[key], **({"show": "•"} if secret else {})).pack(fill="x", padx=18, ipady=5)
        insecure = tk.BooleanVar(value=bool(conf.get("libre_insecure", False)))
        tk.Checkbutton(d, text=T("s_libre_insecure"), variable=insecure, bg=skin.BACKGROUND, fg=skin.TEXT, selectcolor=skin.CARD,
            activebackground=skin.BACKGROUND, activeforeground=skin.TEXT, font=(skin.FONT, 9), bd=0, highlightthickness=0,
            cursor="hand2", anchor="w", wraplength=380, justify="left").pack(fill="x", padx=14, pady=(8, 0))
        ai_box = tk.Frame(d, bg=skin.BACKGROUND)
        ai_box.pack(fill="x", padx=18)

        def remove_ai(i):
            ai.pop(i)
            draw_ai()
            draw_order()

        def add_ai():
            ai.append({k: tk.StringVar() for k in ("url", "model", "key")})
            for x in ai[-1].values():
                x.trace_add("write", lambda *a: draw_order())
            draw_ai()

        def draw_ai():
            """One block (address, model, key) for each AI service, and a link to add another one."""
            for c in ai_box.winfo_children():
                c.destroy()
            for i, e in enumerate(ai):
                head = tk.Frame(ai_box, bg=skin.BACKGROUND)
                head.pack(fill="x", pady=(12, 0))
                self.lbl(head, T("s_ai_title", n=i + 1), 10, skin.ACCENT, bold=True, anchor="w").pack(side="left")
                x = tk.Label(head, text="✕", bg=skin.CARD_ALT, fg=skin.TEXT, width=3, cursor="hand2", font=(skin.FONT, 9))
                x.pack(side="right")
                x.bind("<Button-1>", lambda ev, i=i: remove_ai(i))
                for key, label, secret in (("url", T("s_ai_url"), False), ("model", T("s_ai_model"), False),
                                           ("key", T("s_ai_key"), True)):
                    self.lbl(ai_box, label, 9, skin.TEXT_MUTED, anchor="w").pack(fill="x", pady=(4, 0))
                    self.entry(ai_box, e[key], **({"show": "•"} if secret else {})).pack(fill="x", ipady=5)
            add = tk.Label(ai_box, text=sym("＋ ") + T("s_ai_add"), bg=skin.BACKGROUND, fg=skin.INFO, cursor="hand2", anchor="w",
                           font=(skin.FONT, 10, "bold"))
            add.pack(fill="x", pady=(10, 0))
            add.bind("<Button-1>", lambda ev: add_ai())
        test_btn = RoundBtn(d, text=T("s_tr_test"), font=(skin.FONT, SETTINGS_BTN_FONT, "bold"), padx=SETTINGS_BTN[0],
            pady=SETTINGS_BTN[1], radius=skin.RADIUS_BUTTON)
        test_btn.pack(fill="x", padx=18, pady=(10, 0))
        results = tk.Frame(d, bg=skin.BACKGROUND)
        results.pack(fill="x", padx=18, pady=(4, 0))
        busy = {"on": False}
        names = translator.service_title

        def show(lines):
            if not results.winfo_exists():
                return
            for c in results.winfo_children():
                c.destroy()
            for text, color in lines:
                self.lbl(results, text, 9, color, anchor="w", wraplength=380, justify="left").pack(fill="x")

        def run_test(_=None):
            if busy["on"]:
                return
            busy["on"] = True
            show([(T("s_tr_testing"), skin.TEXT_MUTED)])
            probe = translator.Translator()                 # tests the values typed here, not the saved ones
            probe.configure("auto", vars_["deepl_key"].get(), vars_["libre_url"].get(), vars_["libre_key"].get(), insecure.get(),
                            ai_list=current_ai())

            def job():
                try:
                    lines = [((f"{names(n)}: OK ({out})") if ok_ else f"{names(n)}: {out}",
                              skin.SUCCESS if ok_ else skin.DANGER) for n, ok_, out in probe.test()]
                except Exception as e:
                    lines = [(str(e)[:120], skin.DANGER)]
                busy["on"] = False
                self.q.put(("call", lambda: show(lines)))
            threading.Thread(target=job, daemon=True).start()
        test_btn.bind("<Button-1>", run_test)
        clear_btn = RoundBtn(d, text=T("s_cache_clear"), font=(skin.FONT, SETTINGS_BTN_FONT, "bold"), padx=SETTINGS_BTN[0],
            pady=SETTINGS_BTN[1], radius=skin.RADIUS_BUTTON)
        clear_btn.pack(fill="x", padx=18, pady=(6, 0))

        def clear_cache(_=None):
            n = TRANSLATOR.clear_cache()
            show([(T("s_cache_cleared", n=n), skin.SUCCESS)])
            if self.cfg["translate"]:
                self.translate_labels()                     # the visible descriptions are translated again
        clear_btn.bind("<Button-1>", clear_cache)
        self.lbl(d, T("s_trkeys_hint"), 8, skin.TEXT_MUTED, anchor="w", wraplength=380, justify="left").pack(fill="x", padx=18,
            pady=(10, 0))

        def current_ai():
            return [{k: x.get().strip() for k, x in e.items()} for e in ai]

        draw_ai()
        draw_order()
        for v in list(vars_.values()) + [x for e in ai for x in e.values()]:
            v.trace_add("write", lambda *a: draw_order())             # "not configured" follows what is typed

        def ok():
            conf.update({k: v.get().strip() for k, v in vars_.items()})
            conf["libre_insecure"] = bool(insecure.get())
            conf["tr_order"] = list(order)
            conf["ai_services"] = [e for e in current_ai() if e["url"] or e["model"] or e["key"]]
            win.destroy()
        b = RoundBtn(foot, text=T("save"), bg=skin.ACCENT, fg=skin.TEXT_ON_ACCENT, font=(skin.FONT, SAVE_BTN[0], "bold"),
            pady=SAVE_BTN[1], radius=skin.RADIUS_BUTTON_LARGE)
        b.pack(fill="x", padx=18, pady=(14, 12))
        b.bind("<Button-1>", lambda e: ok())
        sync()
        self.fit_window(win, parent)

    # ---- settings file: every setting but the skin -----------------------
    def export_settings(self, win, msg):
        """Save the settings in a file chosen by the user. It holds the keys: a warning is shown first."""
        if not self.ask(win, T("s_params_warn"), T("btn_export")):
            return
        path = filedialog.asksaveasfilename(parent=win, defaultextension=".json", initialfile="ra_companion_settings.json",
            filetypes=[("JSON", "*.json")])
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(settings_io.export_text(self.cfg))
            msg.config(text=T("s_params_exported"), fg=skin.SUCCESS)
        except OSError as e:
            msg.config(text=T("n_error", e=e), fg=skin.DANGER)

    def import_settings(self, win, msg):
        """Replace the settings by those of a file, after a confirmation; the settings window `win` is closed."""
        path = filedialog.askopenfilename(parent=win, filetypes=[("JSON", "*.json"), ("*", "*.*")])
        if not path:
            return
        try:
            with open(path, encoding="utf-8") as f:
                values = settings_io.parse(f.read(settings_io.MAX_FILE + 1))
        except OSError as e:
            msg.config(text=T("n_error", e=e), fg=skin.DANGER)
            return
        except ValueError:
            msg.config(text=T("s_params_bad"), fg=skin.DANGER)
            return
        if not self.ask(win, T("s_params_replace"), T("btn_import")):
            return
        win.destroy()                              # its fields show the old values: saving them would undo the import
        self.apply_settings(lambda cfg: cfg.update(values))
        self.ask(self, T("s_params_imported"), "OK", cancel=False)

    def delete_settings(self, win, msg):
        """Put the settings back to their default values, everything or keeping the account (asked)."""
        answer = self.choose(win, T("s_params_reset"), [(T("s_params_all"), "all", skin.DANGER),
            (T("s_params_keep"), "keep", skin.ACCENT), (T("btn_cancel"), None, None)])
        if not answer:
            return
        win.destroy()
        self.apply_settings(lambda cfg: settings_io.reset(cfg, default_cfg(), answer == "keep"))
        self.ask(self, T("s_params_reset_done"), "OK", cancel=False)
        if not (self.cfg["key"] and self.cfg["user"]):
            self.settings()                        # as at a first start: the account is asked

    def apply_settings(self, change):
        """Change the settings with `change(configuration)` and use them at once: language, shortcut, window, translation,
        overlay and account."""
        old_account = (self.cfg["user"], self.cfg["key"])
        change(self.cfg)
        save_cfg(self.cfg)
        TRANSLATOR.configure_from(self.cfg)
        TRANSLATOR.reset_failures()
        i18n.set_language(resolve_ui(self.cfg["ui_lang"]))
        widgets.set_glass(self.cfg.get("glass"))
        if (self.cfg["user"], self.cfg["key"]) != old_account:
            self.session = Session()
            self.payload = self.game = None
        self.reset_game_state()
        self.int_var.set(str(self.cfg["interval"]))       # the field of the footer must not write the old value back
        self.last_game_id = None
        self.countdown = int(self.cfg["interval"])
        self.rebuild_ui()
        self.apply_refresh_key()
        self.apply_overlay()
        if self.cfg["key"] and self.cfg["user"]:
            self.refresh()

    # ---- everything: settings, theme, imported skins and notes (backup_io.py) ----
    def export_all(self, win, msg):
        """Save everything in one file chosen by the user. It holds the keys: a warning is shown first."""
        if not self.ask(win, T("s_all_warn"), T("btn_export")):
            return
        path = filedialog.asksaveasfilename(parent=win, defaultextension=".json", initialfile="ra_companion_backup.json",
            filetypes=[("JSON", "*.json")])
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(backup_io.export_text(self.cfg, self.notes,
                                              [values for _i, values, _p in userskins.listing(skins.USER_DIR)]))
            msg.config(text=T("s_all_exported"), fg=skin.SUCCESS)
        except OSError as e:
            msg.config(text=T("n_error", e=e), fg=skin.DANGER)

    def import_all(self, win, msg):
        """Import a file of export_all, after a confirmation: settings and theme are replaced, skins added, notes merged.
        The program restarts when the colors change."""
        path = filedialog.askopenfilename(parent=win, filetypes=[("JSON", "*.json"), ("*", "*.*")])
        if not path:
            return
        try:
            with open(path, encoding="utf-8") as f:
                data = backup_io.parse(f.read(backup_io.MAX_FILE + 1))
        except OSError as e:
            msg.config(text=T("n_error", e=e), fg=skin.DANGER)
            return
        except ValueError:
            msg.config(text=T("s_all_bad"), fg=skin.DANGER)
            return
        if not self.ask(win, T("s_all_replace"), T("btn_import")):
            return
        colors = userskins.load(skins.USER_DIR, self.skin_loaded)
        try:
            installed = backup_io.install_skins(data["skins"], skins.USER_DIR, T("s_skin_custom"))
        except OSError as e:
            msg.config(text=T("n_error", e=e), fg=skin.DANGER)
            return
        added, merged, _same = notes_io.merge(self.notes, data["notes"])
        write_json(NOTES_FILE, self.notes)
        for other in self.winfo_children():            # an open page must not save its old text again
            if getattr(other, "note_id", None) in data["notes"]:
                other.note_text.delete("1.0", "end")
                other.note_text.insert("1.0", self.notes.get(other.note_id, ""))
        theme = data["skin"] if data["skin"] in skins.available().values() else self.cfg.get("skin", "default")

        def change(cfg):
            cfg.update(data["settings"], skin=theme)
        win.destroy()
        restart = theme != self.skin_loaded or userskins.load(skins.USER_DIR, theme) != colors     # new colors on screen
        if restart:
            change(self.cfg)
            save_cfg(self.cfg)
            i18n.set_language(resolve_ui(self.cfg["ui_lang"]))
        else:
            self.apply_settings(change)
        self.ask(self, T("s_all_imported", s=len(installed), a=added, m=merged), "OK", cancel=False)
        if restart:
            self.restart()

    def delete_all(self, win, msg):
        """Settings (account included) and theme back to default, imported skins and notes deleted, after a confirmation.
        The program restarts when the colors change."""
        if not self.ask(win, T("s_all_reset"), T("btn_delete"), skin.DANGER):
            return
        try:
            for ident, _values, _path in userskins.listing(skins.USER_DIR):
                userskins.remove(skins.USER_DIR, ident)
        except OSError as e:
            msg.config(text=T("n_error", e=e), fg=skin.DANGER)
            return
        self.notes.clear()
        write_json(NOTES_FILE, self.notes)
        for other in self.winfo_children():            # an open page must not save its note again
            if getattr(other, "note_id", None):
                other.note_text.delete("1.0", "end")

        def change(cfg):
            settings_io.reset(cfg, default_cfg(), keep_account=False)
            cfg["skin"] = "default"
        win.destroy()
        restart = self.skin_loaded != "default"                       # the default colors need a new start
        if restart:
            change(self.cfg)
            save_cfg(self.cfg)
            i18n.set_language(resolve_ui(self.cfg["ui_lang"]))
        else:
            self.apply_settings(change)
        self.ask(self, T("s_all_deleted"), "OK", cancel=False)
        if restart:
            self.restart()                                            # without account, the settings open at the start
        else:
            self.settings()                                           # as at a first start: the account is asked

    def delete_notes(self, win, msg):
        """Delete the personal notes chosen in a list, after a confirmation."""
        titles = {str(a.get("ID")): str(a.get("Title") or "") for a in ((self.game or {}).get("Achievements") or {}).values()}
        entries = notes_io.entries(self.notes, titles)
        if not entries:
            msg.config(text=T("n_none"), fg=skin.TEXT_MUTED)
            return

        def done(chosen):
            if not self.ask(win, T("n_delete_confirm", n=len(chosen)), T("btn_delete"), skin.DANGER):
                return
            for ident in chosen:
                self.notes.pop(ident, None)
            write_json(NOTES_FILE, self.notes)
            for other in self.winfo_children():            # an open page of one of them must not save its text again
                if getattr(other, "note_id", None) in chosen:
                    other.note_text.delete("1.0", "end")
            msg.config(text=T("n_deleted", n=len(chosen)), fg=skin.TEXT_MUTED)
            self.sig = None
            self.sigs = {"duel": None, "group": None}
            if self.payload:
                self.on_data(self.payload)
        self.pick_list(win, T("n_delete_pick"), entries, T("btn_delete"), skin.DANGER, done, "480x440")

    def export_notes(self, win, msg):
        """Save the personal notes in a JSON file chosen by the user (same format as the Android app)."""
        if not any(str(v).strip() for v in self.notes.values()):
            msg.config(text=T("n_export_none"), fg=skin.TEXT_MUTED)
            return
        path = filedialog.asksaveasfilename(parent=win, defaultextension=".json", initialfile="ra_companion_notes.json",
            filetypes=[("JSON", "*.json")])
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(notes_io.export_text(self.notes))
            msg.config(text=T("n_export_ok", n=len([1 for v in self.notes.values() if str(v).strip()])), fg=skin.SUCCESS)
        except OSError as e:
            msg.config(text=T("n_error", e=e), fg=skin.DANGER)

    def import_notes(self, win, msg):
        """Add the notes of a JSON file (merged with the existing ones) and refresh the lists."""
        path = filedialog.askopenfilename(parent=win, filetypes=[("JSON", "*.json"), ("*", "*.*")])
        if not path:
            return
        try:
            with open(path, encoding="utf-8") as f:
                imported = notes_io.parse_notes(f.read())
        except OSError as e:
            msg.config(text=T("n_error", e=e), fg=skin.DANGER)
            return
        except ValueError:
            msg.config(text=T("n_import_bad"), fg=skin.DANGER)
            return
        added, merged, unchanged = notes_io.merge(self.notes, imported)
        write_json(NOTES_FILE, self.notes)
        msg.config(text=T("n_import_ok", a=added, m=merged, u=unchanged), fg=skin.SUCCESS)
        self.sig = None
        self.sigs = {"duel": None, "group": None}
        if self.payload:
            self.on_data(self.payload)

    def check_update(self, msg, holder):
        """Look for a newer .exe in the GitHub releases (in a thread) and show the result in the settings window."""
        for child in holder.winfo_children():
            child.destroy()
        msg.config(text=T("upd_checking"), fg=skin.TEXT_MUTED)

        def show(text, color, url, version):
            if not msg.winfo_exists():
                return
            msg.config(text=text, fg=color)
            if url:
                b = RoundBtn(holder, text=T("s_update_get", v=version), bg=skin.ACCENT, fg=skin.TEXT_ON_ACCENT,
                    font=(skin.FONT, SETTINGS_BTN_FONT, "bold"), padx=SETTINGS_BTN[0], pady=SETTINGS_BTN[1], radius=skin.RADIUS_BUTTON)
                b.pack(fill="x", pady=(6, 0))
                b.bind("<Button-1>", lambda e: open_url(url))

        def job():
            url = version = ""
            try:
                res = updater.check(appinfo.UPDATE_REPO, appinfo.__version__, ext=PACKAGE_EXT)
                if res["status"] == "newer":
                    text, color, url, version = T("upd_available", v=res["version"]), skin.SUCCESS, res["url"], res["version"]
                elif res["status"] == "uptodate":
                    text, color = T("upd_uptodate", v=appinfo.__version__), skin.SUCCESS
                else:
                    text, color = T("upd_noexe").replace(".exe", PACKAGE_EXT), skin.TEXT_MUTED
            except Exception as e:
                text, color = T("upd_error", e=updater.describe(e)), skin.DANGER
            self.q.put(("call", lambda: show(text, color, url, version)))
        threading.Thread(target=job, daemon=True).start()

    def check_at_start(self):
        """Option of the settings: look for a newer version when the program starts. Nothing is shown when there is none,
        or when GitHub cannot be reached."""
        def job():
            try:
                res = updater.check(appinfo.UPDATE_REPO, appinfo.__version__, ext=PACKAGE_EXT)
            except Exception:
                return
            if res["status"] == "newer":       # (through "after": the message must not hold the queue of the interface)
                self.q.put(("call", lambda: self.after(0, self.offer_update, res["version"], res["url"])))
        threading.Thread(target=job, daemon=True).start()

    def offer_update(self, version, url):
        """Message "a new version is available", with the buttons to download it or to do it later."""
        try:
            busy = self.grab_current() is not None
        except KeyError:                        # the grab of an open drop-down list
            busy = True
        if busy:                                # another window waits for an answer (settings...): after it
            self.after(1000, self.offer_update, version, url)
            return
        if self.choose(self, T("upd_available", v=version),
                       [(T("s_update_get", v=version), True, skin.ACCENT), (T("btn_later"), False, None)]):
            open_url(url)

    def set_friend(self):
        """Start comparing with the friend typed in the Duel tab."""
        name = self.friend_var.get().strip()
        if not name:
            return
        self.cfg["friend"] = name
        save_cfg(self.cfg)
        self.f_known = None
        self.fgame = None
        self.sigs["duel"] = None
        self.render_duel(force=True)
        self.refresh()

    def clear_friend(self):
        """Stop the duel."""
        self.cfg["friend"] = ""
        save_cfg(self.cfg)
        self.friend_var.set("")
        self.fgame = None
        self.f_known = None
        self.sigs["duel"] = None
        self.render_duel(force=True)

    def add_member(self):
        """Add a player to the group dashboard."""
        name = self.member_var.get().strip()
        low = [m.lower() for m in self.cfg["group"]] + [self.cfg["user"].lower()]
        if name and name.lower() not in low:
            self.cfg["group"].append(name)
            save_cfg(self.cfg)
        self.member_var.set("")
        self.sigs["group"] = None
        self.render_group(force=True)
        self.refresh()

    def remove_member(self, name):
        """Remove a player from the group dashboard."""
        self.cfg["group"] = [m for m in self.cfg["group"] if m != name]
        save_cfg(self.cfg)
        self.sigs["group"] = None
        self.render_group(force=True)

    # ----------------------------------------------------------------------
    # Networking: background thread -> UI queue
    # ----------------------------------------------------------------------
    def apply_refresh_key(self):
        """(Re)bind the keyboard shortcut of the Refresh button (setting `refresh_key`).

        It is registered system-wide (hotkey.py), so it also works while an emulator has the focus; the Tk binding is
        the fallback when Windows refuses the key (already used by another program)."""
        old = getattr(self, "_refresh_seq", None)
        if old:
            self.unbind(old)
        key = self.cfg.get("refresh_key") or DEFAULT_REFRESH_KEY
        try:
            self.bind("<%s>" % key, lambda e: self.refresh())
        except tk.TclError:                       # unusable value in the config file -> default shortcut
            key = self.cfg["refresh_key"] = DEFAULT_REFRESH_KEY
            self.bind("<%s>" % key, lambda e: self.refresh())
        self._refresh_seq = "<%s>" % key
        if not hasattr(self, "hotkey"):
            self.hotkey = GlobalHotkey(lambda: self.q.put(("call", self.refresh)))
        if not self.hotkey.register(key) and os.name == "nt":
            self.l_status.config(text=T("hotkey_busy", k=shortcut_label(key)), fg=skin.DANGER)

    def refresh(self):
        """Start a background update (ignored if one is already running or no account is configured)."""
        if self.busy or not (self.cfg["key"] and self.cfg["user"]):
            return
        self.busy = True
        self.l_status.config(text=T("updating"), fg=skin.TEXT_MUTED)
        threading.Thread(target=self.worker, daemon=True).start()

    def img(self, path):
        """Picture of the RetroAchievements media server: read from the disk cache (imgcache.py), downloaded only if missing."""
        if path not in self.raw:
            self.raw[path] = imgcache.get_bytes(os.path.join(HOME, ".ra_companion_cache", "img"), MEDIA + path)
        return self.raw[path]

    def worker(self):
        """Background thread: fetch the profile, the current game, the friend's progress and the group data, then post the result to the UI queue."""
        try:
            key, user, view = (self.cfg["key"], self.cfg["user"], self.view)
            friend = self.cfg["friend"]
            members = list(self.cfg["group"])
            s = call_api("API_GetUserSummary.php", key, u=user, g=1, a=0)
            gid = self.cfg["game_id"] if not self.cfg["auto"] and self.cfg["game_id"] else s.get("LastGameID") or (s.get("LastGame") or {}).get("ID")
            game = fgame = group = None
            if gid:
                game = call_api("API_GetGameInfoAndUserProgress.php", key, u=user, g=gid)
                medians.apply(game, medians.fetch(call_api, key, gid, os.path.join(HOME, ".ra_companion_cache", "medians")))
                self.img(game.get("ImageIcon", ""))
                paths = []
                for a in (game.get("Achievements") or {}).values():
                    paths += [f"/Badge/{a['BadgeName']}.png", f"/Badge/{a['BadgeName']}_lock.png"]
                with ThreadPoolExecutor(8) as ex:
                    list(ex.map(self.img, paths))
                if friend:
                    try:
                        fgame = call_api("API_GetGameInfoAndUserProgress.php", key, u=friend, g=gid)
                    except Exception as ex:
                        fgame = {"error": friendly_error(ex)}
            if view == "group":

                def one(name):
                    try:
                        ss = call_api("API_GetUserSummary.php", key, u=name, g=1, a=0)
                        gg = call_api("API_GetGameInfoAndUserProgress.php", key, u=name, g=gid) if gid else None
                        pic = ss.get("UserPic") or f"/UserPic/{name}.png"
                        self.img(pic)
                        return (name.lower(), {"user": name, "s": ss, "game": gg, "pic": pic})
                    except Exception as ex:
                        return (name.lower(), {"user": name, "error": friendly_error(ex)})
                with ThreadPoolExecutor(4) as ex:
                    group = dict(ex.map(one, members))
            pic = s.get("UserPic") or f"/UserPic/{user}.png"
            self.img(pic)
            self.q.put(("ok", {"s": s, "game": game, "pic": pic, "friend": fgame, "group": group}))
        except Exception as e:
            self.q.put(("err", friendly_error(e)))

    def pump(self):
        """Run on the UI thread every 150 ms: process messages posted by the worker threads."""
        try:
            while True:
                m = self.q.get_nowait()
                if m[0] == "call":
                    try:
                        m[1]()
                    except Exception:
                        pass
                    continue
                self.busy = False
                if m[0] == "err":
                    self.l_status.config(text=T("error", e=m[1]), fg=skin.DANGER)
                else:
                    self.on_data(m[1], fresh=True)
        except queue.Empty:
            pass
        self.after(150, self.pump)

    def tick(self):
        """Run every second: trigger an automatic refresh when the countdown reaches zero."""
        self.paint_session()
        if self.cfg.get("auto_refresh", True):
            self.countdown -= 1
            if self.countdown <= 0 and (not self.busy):
                self.countdown = int(self.cfg["interval"])
                self.refresh()
        self.after(1000, self.tick)

    def paint_auto(self):
        """Color the 'Auto' button according to the automatic refresh state."""
        on = bool(self.auto_var.get())
        self.auto_btn.config(bg=skin.ACCENT if on else skin.CARD_ALT, fg=skin.TEXT_ON_ACCENT if on else skin.TEXT)

    def toggle_auto(self):
        """Click on the 'Auto' button."""
        self.auto_var.set(not self.auto_var.get())
        self.on_auto()
        self.paint_auto()

    def on_auto(self):
        """Enable / disable the automatic refresh."""
        self.cfg["auto_refresh"] = bool(self.auto_var.get())
        save_cfg(self.cfg)
        self.countdown = int(self.cfg["interval"])

    def on_interval(self, _=None):
        """Validate and store the refresh interval typed in the footer (5 to 3600 seconds)."""
        try:
            n = int(float(self.int_var.get()))
        except Exception:
            n = int(self.cfg["interval"])
        n = max(5, min(3600, n))
        self.int_var.set(str(n))
        self.cfg["interval"] = n
        save_cfg(self.cfg)
        self.countdown = n

    # ----------------------------------------------------------------------
    # Images
    # ----------------------------------------------------------------------
    def photo(self, path, size=None):
        """Return a Tk image for a downloaded picture, scaled down to about `size` pixels."""
        b = self.raw.get(path)
        if not b:
            return None
        key = (path, size)
        if key not in self.imgs:
            try:
                im = tk.PhotoImage(data=b)
                im = _fit(im, size)
                self.imgs[key] = im
            except Exception:
                try:
                    from PIL import Image, ImageTk
                    import io
                    pi = Image.open(io.BytesIO(b)).convert("RGBA")
                    if size:
                        pi = pi.resize((size, size))
                    self.imgs[key] = ImageTk.PhotoImage(pi)
                except Exception:
                    self.imgs[key] = None
        return self.imgs[key]

    def badge(self, parent, a, shown, size, bg):
        """Label showing an achievement badge (colored when unlocked, grey lock version otherwise)."""
        im = self.photo(f"/Badge/{a['BadgeName']}{('' if shown else '_lock')}.png", size)
        l = tk.Label(parent, bg=bg, image=im if im else "")
        l.image = im
        return l

    # ----------------------------------------------------------------------
    # Rendering (header, game card, achievement list, duel, group)
    # ----------------------------------------------------------------------
    def on_data(self, p, fresh=False):
        """Update the header and the game card with fresh data, send unlock notifications and re-render the active view."""
        self.payload = p
        s, game, pic = (p["s"], p["game"], p["pic"])
        hc_only = self.cfg["hc_only"]
        if fresh:
            self.countdown = int(self.cfg["interval"])
            self.l_status.config(text=T("last_update",
                    t=datetime.now().strftime("%I:%M:%S %p" if i18n.CUR == "en" else "%H:%M:%S")), fg=skin.TEXT_MUTED)
            if p.get("group") is not None:
                self.group_data = p["group"]
            self.fgame = p.get("friend") if self.cfg["friend"] else None
        self.l_user.config(text=s.get("User", self.cfg["user"]))
        hcp = s.get("TotalPoints", 0)
        scp = s.get("TotalSoftcorePoints", 0)
        tpts = s.get("TotalTruePoints", 0)
        self.l_hp.config(text=f"{fmt_int(hcp)} HardcorePoints")
        self.l_sp.config(text=f"{fmt_int(scp)} SoftcorePoints")
        self.l_true.config(text=f"{fmt_int(tpts)} RetroPoints")
        rank = s.get("Rank")
        total = s.get("TotalRanked")
        rtxt = ""
        if rank:
            rtxt = f"#{fmt_int(rank)}"
            try:
                pct = f"{100 * int(rank) / int(total):.1f}"
                if i18n.CUR in ("fr", "es", "de", "it", "pt"):
                    pct = pct.replace(".", ",")
                rtxt += f" ({pct} %)"
            except Exception:
                pass
        self.l_rank.config(text=rtxt)
        im = self.photo(pic, 56)
        if im:
            self.avatar.config(image=im)
            self.avatar.image = im
        rp = s.get("RichPresenceMsg") or ""
        self.l_rp.config(text="▶ " + rp if rp else "")
        if not game:
            self.game = None
            self.l_game.config(text=T("no_game"))
            self.publish_overlay()
            self.render_views()
            return
        self.game = game
        new_unlocks = self.session.add(game) if fresh else []
        self.l_game.config(text=game.get("Title", "?"))
        self.l_console.config(text=game.get("ConsoleName", ""))
        gi = self.photo(game.get("ImageIcon", ""), 56)
        if gi:
            self.gicon.config(image=gi)
            self.gicon.image = gi
        ach = list((game.get("Achievements") or {}).values())
        counted = [a for a in ach if is_counted(a, hc_only)]
        n_hc = sum((1 for a in ach if is_hc(a)))
        n_sc = sum((1 for a in ach if is_any(a) and (not is_hc(a))))
        tot_pts = sum((int(a.get("Points", 0)) for a in ach))
        got_pts = sum((int(a.get("Points", 0)) for a in counted))
        self.bar.set(len(counted) / len(ach) if ach else 0)
        self.l_prog.config(text=T("progress", d=len(counted), t=len(ach), gp=got_pts, tp=tot_pts,
                p=round(100 * len(counted) / len(ach)) if ach else 0))
        t100 = fmt_duration(median_master(game))               # nothing when RetroAchievements has no value for this game
        self.l_prog2.config(text=T("hcsc", h=n_hc, s=n_sc))
        self.l_time.config(text=T("t100", t=t100) if t100 else "")
        if t100:
            self.l_time.pack(fill="x", padx=10, pady=(2, 0), after=self.l_prog2)
        else:
            self.l_time.pack_forget()
        self.paint_session()
        self.publish_overlay(new_unlocks)
        gid = game.get("ID")
        if fresh:
            ids = {a["ID"] for a in ach if is_any(a)}
            if self.known is not None and gid == self.last_game_id:
                for a in ach:
                    if is_any(a) and a["ID"] not in self.known:
                        self.notify_unlock(a)
            self.known = ids
            self.last_game_id = gid
            fg = self.fgame
            if fg and (not fg.get("error")):
                fach = list((fg.get("Achievements") or {}).values())
                fids = {a["ID"] for a in fach if is_any(a)}
                fkey = (gid, self.cfg["friend"].lower())
                if self.f_known is not None and self.f_key == fkey:
                    for a in fach:
                        if is_any(a) and a["ID"] not in self.f_known:
                            self.notify_unlock(a, who=self.cfg["friend"])
                self.f_known = fids
                self.f_key = fkey
            else:
                self.f_known = None
        self.render_views()
        if fresh and self.view == "group" and (p.get("group") is None) and self.cfg["group"]:
            self.refresh()

    # ----------------------------------------------------------------------
    # Session summary and OBS overlay
    # ----------------------------------------------------------------------
    def paint_session(self):
        """Line "Session: n unlocked • points • duration" of the game card."""
        n, points, duration = self.session.summary(self.cfg["hc_only"])
        self.l_session.config(text=T("session", n=n, p=points, t=duration), cursor="hand2" if n else "")

    # ---- pictures that open a RetroAchievements page -------------------
    def picture_link(self, label, address):
        """Make a picture open the page given by `address()` (nothing when it returns None). So that it can be discovered, a
        frame of the accent color surrounds it under the mouse, with a hand pointer and a tooltip."""
        ring = label["bg"]
        label.config(cursor="hand2", bd=0, highlightthickness=2, highlightbackground=ring, highlightcolor=ring)

        def paint(color):
            label.config(highlightbackground=color, highlightcolor=color)

        def click(_event):
            url = address()
            if url:
                open_url(url)
        label.bind("<Button-1>", click)
        label.bind("<Enter>", lambda _e: paint(skin.ACCENT) if address() else None, add="+")
        label.bind("<Leave>", lambda _e: paint(ring), add="+")
        Tip(label, lambda: T("tip_ra"))

    def profile_page(self):
        name = ((self.payload or {}).get("s") or {}).get("User") or self.cfg["user"]
        return user_url(name) if name else None

    def game_page(self):
        return game_url(self.game["ID"]) if self.game and self.game.get("ID") else None

    def open_session(self):
        """Window with the achievements unlocked since the program was started, the newest first."""
        if not self.session.unlocks(self.cfg["hc_only"]):
            return
        if self.session_win is not None and self.session_win.winfo_exists():
            self.session_win.destroy()
        w = self.session_win = tk.Toplevel(self)
        w.title(T("session_title"))
        w.configure(bg=skin.BACKGROUND)
        self.place_window(w, "460x420")
        w.transient(self)
        w.attributes("-topmost", bool(self.cfg["ontop"]))
        box = tk.Frame(w, bg=skin.BACKGROUND)
        box.pack(fill="both", expand=True, padx=14, pady=14)
        text = tk.Text(box, bg=skin.CARD, fg=skin.TEXT, relief="flat", font=(skin.FONT, 10), wrap="word",
                       highlightthickness=0, padx=10, pady=8, cursor="arrow")
        bar = ttk.Scrollbar(box, command=text.yview, style="App.Vertical.TScrollbar")
        text.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        text.pack(side="left", fill="both", expand=True)
        text.tag_configure("title", font=(skin.FONT, 10, "bold"))
        text.tag_configure("info", foreground=skin.TEXT_MUTED, font=(skin.FONT, 9), spacing3=8)
        for i in self.session.unlocks(self.cfg["hc_only"]):
            text.insert("end", f"{i['title']}  (+{i['points']})\n", "title")
            hour = datetime.fromtimestamp(i["when"]).strftime("%I:%M %p" if i18n.CUR == "en" else "%H:%M")
            text.insert("end", f"{hour} • {i['game']} • {'HARDCORE' if i['hc'] else 'softcore'}\n", "info")
        text.config(state="disabled")

    def apply_overlay(self):
        """Start or stop the web page for OBS according to the settings."""
        if not self.cfg.get("overlay"):
            self.overlay.stop()
            return
        port = self.overlay_port()
        self.overlay.glass = bool(self.cfg.get("overlay_glass"))
        if self.overlay.start(port):
            self.publish_overlay()
        else:
            self.ask(self, T("ov_error", p=port), "OK", cancel=False)

    def overlay_port(self):
        """Port of the OBS page ("overlay_port" of the configuration file)."""
        try:
            port = int(self.cfg.get("overlay_port") or overlay.DEFAULT_PORT)
        except (TypeError, ValueError):
            return overlay.DEFAULT_PORT
        return port if 0 < port < 65536 else overlay.DEFAULT_PORT

    def publish_overlay(self, new=()):
        """Send the current game and the new unlocks to the OBS page (nothing when it is off)."""
        if not self.overlay.running:
            return
        game, hc_only, line = self.game, self.cfg["hc_only"], ""
        if game:
            ach = list((game.get("Achievements") or {}).values())
            done = [a for a in ach if is_counted(a, hc_only)]
            line = T("progress", d=len(done), t=len(ach), gp=sum(int(a.get("Points", 0)) for a in done),
                     tp=sum(int(a.get("Points", 0)) for a in ach), p=round(100 * len(done) / len(ach)) if ach else 0)
        self.overlay.set_game(game, hc_only, line, T("ov_last"))
        for item in new:
            if item["hc"] or not hc_only:
                self.overlay.push(item, T("toast"))

    def render_views(self, force=False):
        """Render the currently visible view."""
        if self.view == "ach":
            self.render_list(force)
        elif self.view == "duel":
            self.render_duel(force)
        else:
            self.render_group(force)

    def note_of(self, a):
        """Return the personal note stored for an achievement (empty string if none)."""
        return (self.notes.get(str(a["ID"])) or "").strip()

    def bind_click(self, w, fn):
        """Bind a click handler on a widget, all its descendants and its rounded card background."""
        w.bind("<Button-1>", lambda e: fn())
        for c in w.winfo_children():
            self.bind_click(c, fn)
        card = getattr(w, "_card", None)
        if card is not None:
            for x in (card, card.cv):
                x.bind("<Button-1>", lambda e: fn())
            card.config(cursor="hand2")

    def open_sort_menu(self):
        """Pop up the sort menu below the sort button."""
        m = tk.Menu(self, tearoff=0, bg=skin.CARD, fg=skin.TEXT, activebackground=skin.ACCENT,
            activeforeground=skin.TEXT_ON_ACCENT, font=(skin.FONT, 10), bd=0)
        m.add_command(label=sort_label(), state="disabled")
        m.add_separator()
        cur = self.cfg.get("sort", "disp_asc")
        self._sortvars = []
        for sid in SORT_IDS:
            v = tk.BooleanVar(value=sid == cur)
            self._sortvars.append(v)
            m.add_checkbutton(label=f"{SORT_ICONS[sid]}   {sort_label(sid)}", variable=v, onvalue=True, offvalue=False,
                command=lambda s=sid: self.set_sort(s))
        b = self.b_sort
        self.popup_menu(m, b.winfo_rootx(), b.winfo_rooty() + b.winfo_height(), b)

    def set_sort(self, sid):
        """Store the chosen sort mode and re-render the list."""
        self.cfg["sort"] = sid
        save_cfg(self.cfg)
        self.render_list(force=True)

    def render_list(self, force=False):
        """Render the achievement list. With the environment variable RA_PROFILE=1 the time spent in each step is printed in
        the terminal (to find out why a list is slow on a given computer): building, layout, painting."""
        if not os.environ.get("RA_PROFILE"):
            return self._render_list(force)
        import cProfile
        import faulthandler
        import widgets
        totals = {}

        def timed(name, fn):
            def run(*a, **k):
                t0 = time.perf_counter()
                try:
                    return fn(*a, **k)
                finally:
                    n, s = totals.get(name, (0, 0.0))
                    totals[name] = (n + 1, s + time.perf_counter() - t0)
            return run

        def say(text):
            print("--- RA_PROFILE: " + text, file=sys.stderr, flush=True)

        def report():
            for name, (n, s) in sorted(totals.items(), key=lambda kv: -kv[1][1]):
                print("    %-24s %5d calls  %.2f s" % (name, n, s), file=sys.stderr, flush=True)
        patched = []

        def patch(obj, name, label):
            original = getattr(obj, name)
            setattr(obj, name, timed(label, original))
            patched.append((obj, name, original))
        for name in ("lbl", "badge", "bind_click", "row_hover", "rewrap", "translate_labels", "photo"):
            patch(self, name, name)
        patch(widgets.Card, "redraw", "Card.redraw (painting)")
        patch(widgets.RoundBtn, "draw", "RoundBtn.draw")
        patch(widgets.SLabel, "_build", "SLabel._build")
        patch(widgets.SLabel, "_build_wrapped", "SLabel._build_wrapped")
        say("render_list starts (filter: %s)" % self.filter.get())
        faulthandler.dump_traceback_later(4, repeat=True)      # still running after 4 s: shows where the program is stuck
        try:
            t0 = time.perf_counter()
            self._render_list(force)
            t1 = time.perf_counter()
            say("widgets built in %.2f s, layout starts" % (t1 - t0))
            self.update_idletasks()
            t2 = time.perf_counter()
            say("layout done in %.2f s, painting starts" % (t2 - t1))
            self.update()
            t3 = time.perf_counter()
            say("painting done in %.2f s (total %.2f s)" % (t3 - t2, t3 - t0))
            report()
        finally:
            faulthandler.cancel_dump_traceback_later()
            for obj, name, original in patched:
                setattr(obj, name, original)

    def _render_list(self, force=False):
        if not self.game:
            return
        inner = self.inners["ach"]
        hc_only = self.cfg["hc_only"]
        ach = list((self.game.get("Achievements") or {}).values())
        f = self.filter.get()
        E = lambda a: is_counted(a, hc_only)
        if f == "todo":
            ach = [a for a in ach if not E(a)]
        elif f == "done":
            ach = [a for a in ach if E(a)]
        if self.cfg.get("miss_only"):
            ach = [a for a in ach if is_missable(a)]
        ach = sort_achievements(ach, self.cfg.get("sort", "disp_asc"), hc_only)
        sig = (self.game.get("ID"), f, i18n.CUR, hc_only, bool(self.cfg.get("miss_only")),
            tuple(((a["ID"], E(a), is_any(a), bool(self.note_of(a)), is_missable(a)) for a in ach)))
        if sig == self.sig and (not force):
            return
        self.sig = sig
        players = int(self.game.get("NumDistinctPlayers") or self.game.get("NumDistinctPlayersCasual") or 0)
        lang = tr_lang(self.cfg)
        self.desc_labels = []
        self.desc_items = []

        def build(a):
            e = is_counted(a, hc_only)
            card = Card(inner, fill=skin.CARD if e else skin.CARD_LOCKED, radius=skin.RADIUS_CARD, pad=4)
            card.pack(fill="x", pady=3)
            row = card.body
            self.badge(row, a, e, 52, row["bg"]).pack(side="left", padx=8, pady=8)
            mid = tk.Frame(row, bg=row["bg"])
            mid.pack(side="left", fill="x", expand=True)
            trow = tk.Frame(mid, bg=row["bg"])
            trow.pack(fill="x")
            self.lbl(trow, a.get("Title", ""), 10, skin.TEXT if e else skin.TEXT_MUTED, bold=True, bg=row["bg"],
                anchor="w").pack(side="left")
            if self.note_of(a):
                self.lbl(trow, "✎", 9, skin.TEXT_MUTED, bg=row["bg"]).pack(side="left", padx=(6, 0))
            if is_missable(a):
                self.lbl(trow, "⚠ " + T("f_miss"), 8, skin.WARNING, bold=True, bg=row["bg"]).pack(side="left",
                    padx=(8, 0))
            orig = a.get("Description", "")
            shown = TRANSLATOR.cached(lang, orig) if self.cfg["translate"] else orig
            d = self.lbl(mid, shown, 9, skin.TEXT_MUTED, bg=row["bg"], anchor="w", justify="left", wraplength=280)
            d.pack(fill="x")
            self.desc_labels.append(d)
            self.desc_items.append((d, orig))
            if e:
                tag = T("earned_hc") if is_hc(a) else T("earned_sc")
                self.lbl(mid, f"✔ {fmt_date(date_of(a))} • {tag}", 8, skin.INFO if is_hc(a) else skin.SUCCESS,
                    bg=row["bg"], anchor="w").pack(fill="x")
            elif is_any(a):
                self.lbl(mid, f"🔒 {T('sc_only')}", 8, skin.TEXT_MUTED, bg=row["bg"], anchor="w").pack(fill="x")
            else:
                pct = ""
                if players and a.get("NumAwarded"):
                    pct = T("owned_by", p=round(100 * int(a["NumAwarded"]) / players))
                self.lbl(mid, f"🔒{pct}", 8, skin.TEXT_MUTED, bg=row["bg"], anchor="w").pack(fill="x")
            self.lbl(row, str(a.get("Points", 0)), 13, skin.ACCENT if e else skin.TEXT_MUTED, bold=True, bg=row["bg"]).pack(side="right",
                padx=12)
            row.config(cursor="hand2")
            self.bind_click(row, lambda a=a: self.open_detail(a))
            self.row_hover(row)
            return d, orig
        self.fill_list("ach", (self.game.get("ID"), f, bool(self.cfg.get("miss_only")), self.cfg.get("sort", "disp_asc")), ach, build)
        if not ach:
            self.lbl(inner, T("nothing"), 11, skin.TEXT_MUTED).pack(pady=30)

    # ---- long lists: the cards are built as they come into view ---------
    def fill_list(self, name, key, items, build):
        """Show in the list `name` ("ach" or "duel") one card per item: only the first ones now, the others when the list is
        scrolled to them. `build(item)` creates a card and returns (description label, original description).

        The same list drawn again (same `key`: new unlock, note, translation...) keeps as many cards as before, so that the
        scroll position stays; another one starts at the top."""
        cv, inner = self.cvs[name], self.inners[name]
        old = self.lazy.get(name)
        count, offset = LIST_BATCH, 0
        if old and old["key"] == key:
            count, offset = max(count, old["built"]), cv.canvasy(0)
        for w in inner.winfo_children():
            w.destroy()
        self.lazy[name] = {"key": key, "pending": list(items), "build": build, "built": 0}
        self.add_cards(name, count)
        if offset:
            self.update_idletasks()                          # the new cards need their size before scrolling back
        height = inner.winfo_reqheight()
        cv.configure(scrollregion=(0, 0, cv.winfo_width(), height))
        cv.yview_moveto(offset / height if offset and height else 0)

    def add_cards(self, name, count):
        """Build the next `count` cards of the list `name`."""
        state = self.lazy[name]
        batch, state["pending"] = state["pending"][:count], state["pending"][count:]
        new = [state["build"](item) for item in batch]
        state["built"] += len(new)
        self.rewrap(self.cvs[name].winfo_width())
        if self.cfg["translate"] and new:
            self.translate_labels(items=new)
        self.check_more(name)

    def check_more(self, name):
        """Look soon whether the list `name` needs more cards (called when it is scrolled or resized)."""
        if self.lazy.get(name, {}).get("pending") and not self.more_jobs.get(name):
            self.more_jobs[name] = self.after(10, lambda: self.load_more(name))

    def load_more(self, name):
        """Build the next cards when less than one screen of them is left below the visible part of the list."""
        self.more_jobs[name] = None
        cv = self.cvs[name]
        if not self.lazy.get(name, {}).get("pending") or not cv.winfo_ismapped():
            return
        if self.inners[name].winfo_reqheight() - cv.canvasy(cv.winfo_height()) < cv.winfo_height():
            self.add_cards(name, LIST_BATCH)

    def render_duel(self, force=False):
        """Render the duel view: who unlocked what, who is ahead, with dates and modes."""
        inner = self.inners["duel"]
        fr = self.cfg["friend"]
        fg = self.fgame
        me = self.game
        hc_only = self.cfg["hc_only"]
        user = self.cfg["user"]
        msg = None
        if not fr:
            msg = T("duel_empty")
        elif not me:
            msg = T("no_game")
        elif fg is None:
            msg = T("loading")
        elif fg.get("error"):
            msg = T("error", e=fg["error"])
        if msg:
            sig = ("msg", msg, i18n.CUR)
            if sig == self.sigs["duel"] and (not force):
                return
            self.sigs["duel"] = sig
            self.lazy.pop("duel", None)                      # a message replaces the cards
            for w in inner.winfo_children():
                w.destroy()
            self.duel_items = []
            self.l_duel.config(text="")
            self.l_duel2.config(text="")
            self.lbl(inner, msg, 10, skin.TEXT_MUTED, wraplength=400, justify="left").pack(pady=20, padx=6, anchor="w")
            return
        mine = list((me.get("Achievements") or {}).values())
        theirs = {str(a["ID"]): a for a in (fg.get("Achievements") or {}).values()}
        data = []
        for a in mine:
            b = theirs.get(str(a["ID"]))
            data.append((a, b, is_counted(a, hc_only), bool(b) and is_counted(b, hc_only)))
        sig = (fr, me.get("ID"), i18n.CUR, hc_only, self.cfg["translate"],
            tuple(((a["ID"], x, y) for a, b, x, y in data)))
        if sig == self.sigs["duel"] and (not force):
            return
        self.sigs["duel"] = sig
        x = sum((1 for d in data if d[2]))
        y = sum((1 for d in data if d[3]))
        tot = len(data)
        pa = sum((int(d[0].get("Points", 0)) for d in data if d[2]))
        pb = sum((int(d[0].get("Points", 0)) for d in data if d[3]))
        if x > y:
            lead = T("duel_lead", n=user, d=x - y)
        elif y > x:
            lead = T("duel_lead", n=fr, d=y - x)
        else:
            lead = T("duel_tie", d=x)
        self.l_duel.config(text=lead)
        self.l_duel2.config(text=f"{user}: {x}/{tot} • {pa} pts     |     {fr}: {y}/{tot} • {pb} pts")
        self.duel_items = []

        def order(d):
            a, b, me_e, fr_e = d
            grp = 0 if fr_e and (not me_e) else 1 if me_e and (not fr_e) else 2 if not (me_e or fr_e) else 3
            return (grp, int(a.get("DisplayOrder", 0)))
        lang = tr_lang(self.cfg)

        def build(entry):
            a, b, me_e, fr_e = entry
            any_e = me_e or fr_e
            card = Card(inner, fill=skin.CARD if any_e else skin.CARD_LOCKED, radius=skin.RADIUS_CARD, pad=4)
            card.pack(fill="x", pady=3)
            row = card.body
            self.badge(row, a, any_e, 48, row["bg"]).pack(side="left", padx=8, pady=8)
            mid = tk.Frame(row, bg=row["bg"])
            mid.pack(side="left", fill="x", expand=True)
            trow = tk.Frame(mid, bg=row["bg"])
            trow.pack(fill="x")
            self.lbl(trow, a.get("Title", ""), 10, skin.TEXT if any_e else skin.TEXT_MUTED, bold=True, bg=row["bg"],
                anchor="w").pack(side="left")
            if is_missable(a):
                self.lbl(trow, "⚠ " + T("f_miss"), 8, skin.WARNING, bold=True, bg=row["bg"]).pack(side="left",
                    padx=(8, 0))
            orig = a.get("Description", "")
            shown = TRANSLATOR.cached(lang, orig) if self.cfg["translate"] else orig
            d = self.lbl(mid, shown, 9, skin.TEXT_MUTED, bg=row["bg"], anchor="w", justify="left", wraplength=280)
            d.pack(fill="x")
            self.duel_items.append((d, orig))
            da = fmt_date(date_of(a))
            db = fmt_date(date_of(b)) if b else ""
            tag_a = T("earned_hc") if is_hc(a) else T("earned_sc")
            tag_b = T("earned_hc") if b and is_hc(b) else T("earned_sc")
            col_a = skin.INFO if is_hc(a) else skin.SUCCESS
            col_b = skin.WARNING if b and is_hc(b) else skin.SUCCESS
            self.lbl(mid, (f"{user} • {da} • {tag_a}" if me_e else f"{user}: —"), 8, col_a if me_e else skin.TEXT_MUTED,
                bg=row["bg"], anchor="w").pack(fill="x")
            self.lbl(mid, (f"{fr} • {db} • {tag_b}" if fr_e else f"{fr}: —"), 8, col_b if fr_e else skin.TEXT_MUTED,
                bg=row["bg"], anchor="w").pack(fill="x")
            self.lbl(row, str(a.get("Points", 0)), 13, skin.ACCENT if any_e else skin.TEXT_MUTED, bold=True,
                bg=row["bg"]).pack(side="right", padx=12)
            row.config(cursor="hand2")
            self.bind_click(row, lambda a=a: self.open_detail(a))
            self.row_hover(row)
            return d, orig
        self.fill_list("duel", (fr.lower(), me.get("ID")), sorted(data, key=order), build)

    def render_group(self, force=False):
        """Render the group dashboard: every player ranked by progress on the tracked game."""
        inner = self.inners["group"]
        hc_only = self.cfg["hc_only"]

        def build(name, s, game, pic, err, me=False):
            ach = list(((game or {}).get("Achievements") or {}).values())
            cnt = sum((1 for a in ach if is_counted(a, hc_only)))
            s = s or {}
            lg = s.get("LastGame") or {}
            rp = s.get("RichPresenceMsg") or lg.get("Title") or ""
            return {"name": name, "pic": pic, "pts": s.get("TotalPoints", 0), "play": rp, "cnt": cnt, "tot": len(ach),
                "err": err, "me": me}
        entries = []
        if self.payload and self.payload.get("s"):
            entries.append(build(self.cfg["user"], self.payload["s"], self.game, self.payload["pic"], None, True))
        for m in self.cfg["group"]:
            d = self.group_data.get(m.lower())
            if d is None:
                entries.append({"name": m, "pic": None, "pts": 0, "play": "", "cnt": 0, "tot": 0, "err": None,
                        "me": False, "wait": True})
            elif d.get("error"):
                entries.append({"name": m, "pic": None, "pts": 0, "play": "", "cnt": 0, "tot": 0, "err": d["error"],
                        "me": False})
            else:
                entries.append(build(m, d["s"], d.get("game"), d["pic"], None))
        entries.sort(key=lambda e: (-(e["cnt"] / e["tot"] if e["tot"] else 0), -e["cnt"], e["name"].lower()))
        sig = (i18n.CUR, hc_only,
            tuple(((e["name"], e["cnt"], e["tot"], e["pts"], e["play"], e["err"], e.get("wait")) for e in entries)))
        if sig == self.sigs["group"] and (not force):
            return
        self.sigs["group"] = sig
        for w in inner.winfo_children():
            w.destroy()
        if self.game:
            self.lbl(inner, self.game.get("Title", ""), 10, skin.ACCENT, bold=True, anchor="w").pack(fill="x",
                pady=(4, 4))
        for e in entries:
            card = Card(inner, fill=skin.CARD, radius=skin.RADIUS_CARD, pad=4)
            card.pack(fill="x", pady=3)
            row = card.body
            im = self.photo(e["pic"], 44) if e["pic"] else None
            av = tk.Label(row, bg=skin.CARD, image=im if im else "", width=44 if not im else 0)
            av.image = im
            av.pack(side="left", padx=8, pady=8)
            mid = tk.Frame(row, bg=skin.CARD)
            mid.pack(side="left", fill="x", expand=True, padx=(0, 8))
            head = tk.Frame(mid, bg=skin.CARD)
            head.pack(fill="x")
            self.lbl(head, e["name"], 11, skin.ACCENT if e["me"] else skin.TEXT, bold=True, bg=skin.CARD).pack(side="left")
            self.lbl(head, f"   ★ {fmt_int(e['pts'])}", 9, skin.TEXT_MUTED, bg=skin.CARD).pack(side="left")
            if not e["me"]:
                x = self.lbl(head, "✕", 10, skin.TEXT_MUTED, bg=skin.CARD, cursor="hand2")
                x.pack(side="right")
                x.bind("<Button-1>", lambda ev, n=e["name"]: self.remove_member(n))
                x.bind("<Enter>", lambda ev, w_=x: w_.config(fg=skin.DANGER))
                x.bind("<Leave>", lambda ev, w_=x: w_.config(fg=skin.TEXT_MUTED))
            if e["err"]:
                self.lbl(mid, T("error", e=e["err"]), 8, skin.DANGER, bg=skin.CARD, anchor="w", wraplength=300,
                    justify="left").pack(fill="x")
                continue
            if e["play"]:
                self.lbl(mid, T("g_playing", g=e["play"]), 8, skin.SUCCESS, bg=skin.CARD, anchor="w", wraplength=300,
                    justify="left").pack(fill="x")
            if e["tot"]:
                b = Bar(mid, bg=skin.CARD, h=12)
                b.pack(fill="x", pady=(3, 0))
                b.set(e["cnt"] / e["tot"])
                self.lbl(mid, T("g_on_game", d=e["cnt"], t=e["tot"]), 8, skin.TEXT, bg=skin.CARD, anchor="w").pack(fill="x")
        if not self.cfg["group"]:
            self.lbl(inner, T("g_empty"), 10, skin.TEXT_MUTED, wraplength=400, justify="left").pack(pady=16, padx=6,
                anchor="w")

    # ----------------------------------------------------------------------
    # Game search
    # ----------------------------------------------------------------------
    def open_search(self):
        """Open the game search window (indexes each console once, then searches locally)."""
        if self.search_win is not None and self.search_win.winfo_exists():
            self.search_win.lift()
            return
        key = self.cfg["key"]
        if not key:
            return self.settings()
        if self.gdb is None:
            self.gdb = read_json(GAMES_FILE, {"consoles": [], "ct": 0, "games": {}})
        gdb = self.gdb
        w = tk.Toplevel(self)
        self.search_win = w
        w.title(T("se_title"))
        w.configure(bg=skin.BACKGROUND)
        self.place_window(w, "540x600")
        w.transient(self)
        tabs = tk.Frame(w, bg=skin.BACKGROUND)
        tabs.pack(fill="x", padx=14, pady=(12, 0))
        tab_btns = {}
        for mode, name in (("search", "se_tab_search"), ("recent", "se_tab_recent"), ("want", "se_tab_want")):
            tb = RoundBtn(tabs, text=T(name), font=(skin.FONT, 10, "bold"), padx=TAB_BTN[0], pady=TAB_BTN[1],
                radius=skin.RADIUS_BUTTON_LARGE)
            tb.pack(side="left", fill="x", expand=True, padx=(0, 0 if mode == "want" else 6))
            tb.bind("<Button-1>", lambda e, m=mode: set_mode(m))
            tab_btns[mode] = tb
        form = tk.Frame(w, bg=skin.BACKGROUND)                       # console and name fields: only in the "Search" tab
        form.pack(fill="x")
        self.lbl(form, T("se_console"), 10, bold=True, anchor="w").pack(fill="x", padx=14, pady=(10, 0))
        all_label = T("se_all")
        con_var = tk.StringVar(value=all_label)
        csel = {"name": all_label}
        pop = {"w": None, "lb": None, "items": []}
        ce = self.entry(form, con_var)
        ce.pack(fill="x", padx=14, ipady=5)
        self.lbl(form, T("se_name"), 10, bold=True, anchor="w").pack(fill="x", padx=14, pady=(10, 0))
        q_var = tk.StringVar()
        ent = self.entry(form, q_var)
        ent.pack(fill="x", padx=14, ipady=5)
        ent.focus_set()
        list_form = tk.Frame(w, bg=skin.BACKGROUND)                  # search field of the "Recent" and "Want to play" tabs
        self.lbl(list_form, T("se_filter"), 10, bold=True, anchor="w").pack(fill="x", padx=14, pady=(10, 0))
        f_var = tk.StringVar()
        f_ent = self.entry(list_form, f_var)
        f_ent.pack(fill="x", padx=14, ipady=5)
        status = self.lbl(w, "", 9, skin.TEXT_MUTED, anchor="w")
        status.pack(fill="x", padx=14, pady=4)
        lb = tk.Listbox(w, bg=skin.CARD, fg=skin.TEXT, selectbackground=skin.ACCENT,
            selectforeground=skin.TEXT_ON_ACCENT, relief="flat", font=(skin.FONT, 10), activestyle="none",
            highlightthickness=0)
        lb.pack(fill="both", expand=True, padx=14)
        st = {"results": [], "job": None, "indexing": False, "mode": "search", "lists": {}, "loading": set()}

        def selected_cids():
            n = csel["name"]
            if n == all_label:
                return [c[0] for c in gdb["consoles"]]
            return [c[0] for c in gdb["consoles"] if c[1] == n]

        def fresh(cid):
            g = gdb["games"].get(str(cid))
            return bool(g) and time.time() - g["t"] < GAMES_TTL

        def filter_now():
            if not w.winfo_exists() or st["mode"] != "search":
                return
            q = norm(q_var.get().strip())
            res = []
            if q.isdigit():
                res.append((int(q), f"→ ID {q}", "", 0))
            if len(q) >= 2:
                words = q.split()
                found = []
                for cid in selected_cids():
                    g = gdb["games"].get(str(cid))
                    if not g:
                        continue
                    for gid, title, cname, n in g["g"]:
                        nt = norm(title)
                        if all((wd in nt for wd in words)):
                            found.append((not nt.startswith(words[0]), nt, gid, title, cname, n))
                found.sort()
                res += [(f[2], f[3], f[4], f[5]) for f in found[:200]]
            st["results"] = res
            lb.delete(0, "end")
            for gid, title, cname, n in res:
                lb.insert("end", title if not cname else f"{title} — {cname} ({T('se_ach', n=n)})")
            if st["indexing"]:
                return
            status.config(text=T("se_results", n=len(res)) if res else T("se_none") if len(q) >= 2 else "")

        def index_missing():
            cids = [c for c in selected_cids() if not fresh(c)]
            if not cids or st["indexing"]:
                return
            st["indexing"] = True

            def job():
                for i, cid in enumerate(cids, 1):
                    self.q.put(("call",
                            lambda i=i: w.winfo_exists() and st["mode"] == "search" and (
                                status.config(text=T("se_index", i=i, n=len(cids))), filter_now())))
                    try:
                        games = call_api("API_GetGameList.php", key, i=cid, f=1)
                        if isinstance(games, list):
                            gdb["games"][str(cid)] = {"t": time.time(),
                                "g": [[g.get("ID"), g.get("Title", ""), g.get("ConsoleName", ""),
                                        g.get("NumAchievements", 0)] for g in games]}
                    except Exception:
                        pass
                    time.sleep(0.25)
                write_json(GAMES_FILE, gdb)
                st["indexing"] = False
                self.q.put(("call", lambda: w.winfo_exists() and filter_now()))
            threading.Thread(target=job, daemon=True).start()

        def load_consoles():

            def job():
                try:
                    cons = call_api("API_GetConsoleIDs.php", key, a=1, g=1)
                    gdb["consoles"] = sorted([[c["ID"], c["Name"]] for c in cons], key=lambda c: c[1])
                    gdb["ct"] = time.time()
                    write_json(GAMES_FILE, gdb)
                except Exception as ex:
                    msg = friendly_error(ex)
                    self.q.put(("call",
                            lambda: w.winfo_exists() and status.config(text=T("error", e=msg), fg=skin.DANGER)))
                    return

                def upd():
                    if w.winfo_exists():
                        changed()
                self.q.put(("call", upd))
            threading.Thread(target=job, daemon=True).start()

        def changed(*_):
            if st["job"]:
                w.after_cancel(st["job"])

            def go():
                if not w.winfo_exists():
                    return
                if len(norm(q_var.get().strip())) >= 2:
                    index_missing()
                filter_now()
            st["job"] = w.after(280, go)
        q_var.trace_add("write", changed)

        def con_names():
            return [all_label] + [c[1] for c in gdb["consoles"]]

        def close_pop(_=None):
            if pop["w"] is not None:
                try:
                    pop["w"].destroy()
                except Exception:
                    pass
                pop["w"] = None
            if con_var.get() not in con_names():
                con_var.set(csel["name"])

        def pick(i):
            if not 0 <= i < len(pop["items"]):
                return
            name = pop["items"][i]
            csel["name"] = name
            con_var.set(name)
            close_pop()
            changed()
            ent.focus_set()

        def open_pop(text=""):
            if pop["w"] is None:
                pw = tk.Toplevel(w)
                pw.overrideredirect(True)
                pw.attributes("-topmost", True)
                pw.configure(bg=skin.SCROLL_THUMB)
                inner = tk.Frame(pw, bg=skin.CARD)
                inner.pack(fill="both", expand=True, padx=1, pady=1)
                lb2 = tk.Listbox(inner, bg=skin.CARD, fg=skin.TEXT, selectbackground=skin.ACCENT,
                    selectforeground=skin.TEXT_ON_ACCENT, relief="flat", font=(skin.FONT, 10), activestyle="none",
                    highlightthickness=0, exportselection=False, width=10)
                sbp = ttk.Scrollbar(inner, command=lb2.yview, style="App.Vertical.TScrollbar")
                lb2.configure(yscrollcommand=sbp.set)
                lb2.pack(side="left", fill="both", expand=True)
                sbp.pack(side="right", fill="y", padx=(0, 2))
                lb2.bind("<Motion>", lambda e: (lb2.selection_clear(0, "end"), lb2.selection_set(lb2.nearest(e.y))))
                lb2.bind("<ButtonRelease-1>", lambda e: pick(lb2.nearest(e.y)))
                pop["w"], pop["lb"] = (pw, lb2)
            ft = norm(text.strip())
            lb2 = pop["lb"]
            pop["items"] = [n for n in con_names() if not ft or ft in norm(n)]
            lb2.delete(0, "end")
            for n in pop["items"]:
                lb2.insert("end", n)
            lb2.config(height=max(1, min(9, len(pop["items"]))))
            if pop["items"]:
                lb2.selection_set(0)
            pop["w"].update_idletasks()
            pop["w"].geometry(f"{ce.winfo_width()}x{pop['w'].winfo_reqheight()}+{ce.winfo_rootx()}+{ce.winfo_rooty() + ce.winfo_height()}")

        def on_key(e):
            if e.keysym == "Escape":
                close_pop()
                return
            if e.keysym in ("Return", "KP_Enter"):
                if pop["w"] is not None and pop["items"]:
                    cur = pop["lb"].curselection()
                    pick(cur[0] if cur else 0)
                return
            if e.keysym in ("Down", "Up") and pop["w"] is not None and pop["items"]:
                cur = pop["lb"].curselection()
                i = cur[0] if cur else -1
                i = max(0, min(len(pop["items"]) - 1, i + (1 if e.keysym == "Down" else -1)))
                pop["lb"].selection_clear(0, "end")
                pop["lb"].selection_set(i)
                pop["lb"].see(i)
                return
            if e.keysym in ("Tab", "Shift_L", "Shift_R", "Control_L", "Control_R", "Left", "Right", "Home", "End"):
                return
            open_pop(con_var.get())
        ce.bind("<KeyRelease>", on_key)
        ce.bind("<FocusIn>", lambda e: (ce.after(10, lambda: ce.selection_range(0, "end")), open_pop("")))
        ce.bind("<Button-1>", lambda e: open_pop("") if pop["w"] is None else None, add="+")
        ce.bind("<FocusOut>", lambda e: w.after(180, close_pop))
        if not gdb["consoles"] or time.time() - gdb.get("ct", 0) > GAMES_TTL:
            load_consoles()

        def show_list(mode):
            """Fill the list with the recently played games or the "Want to Play" games that match the search field."""
            games = filter_games(st["lists"][mode], f_var.get())
            st["results"] = [(g["game_id"], g["title"], g["console"], g["total"]) for g in games]
            lb.delete(0, "end")
            for g in games:
                count = T("se_progress", d=g["done"], t=g["total"]) if mode == "recent" else T("se_ach", n=g["total"])
                lb.insert("end", f"{g['title']} — {g['console']} ({count})")
            empty = T("se_none" if st["lists"][mode] else "se_recent_none" if mode == "recent" else "se_want_none")
            status.config(text=T("se_results", n=len(games)) if games else empty, fg=skin.TEXT_MUTED)

        def load_list(mode):
            st["results"] = []
            lb.delete(0, "end")
            status.config(text=T("se_loading"), fg=skin.TEXT_MUTED)
            if mode in st["loading"]:
                return
            st["loading"].add(mode)
            user, hc_only = self.cfg["user"], self.cfg["hc_only"]

            def job():
                try:
                    if mode == "recent":
                        games = recent_games(call_api("API_GetUserRecentlyPlayedGames.php", key, u=user, c=50), hc_only)
                    else:
                        games = want_games(call_api("API_GetUserWantToPlayList.php", key, u=user, c=500))
                except Exception as ex:
                    msg = friendly_error(ex)

                    def failed():
                        st["loading"].discard(mode)
                        if w.winfo_exists() and st["mode"] == mode:
                            status.config(text=T("error", e=msg), fg=skin.DANGER)
                    self.q.put(("call", failed))
                    return

                def done():
                    st["loading"].discard(mode)
                    st["lists"][mode] = games
                    if w.winfo_exists() and st["mode"] == mode:
                        show_list(mode)
                self.q.put(("call", done))
            threading.Thread(target=job, daemon=True).start()

        def set_mode(mode):
            st["mode"] = mode
            for m, tb in tab_btns.items():
                tb.config(bg=skin.ACCENT if m == mode else skin.CARD_ALT, fg=skin.TEXT_ON_ACCENT if m == mode else skin.TEXT)
            close_pop()
            f_var.set("")
            if mode == "search":
                list_form.pack_forget()
                form.pack(fill="x", before=status)
                status.config(text="", fg=skin.TEXT_MUTED)
                filter_now()
                ent.focus_set()
                return
            form.pack_forget()
            list_form.pack(fill="x", before=status)
            f_ent.focus_set()
            if mode in st["lists"]:
                show_list(mode)
            else:
                load_list(mode)

        def filter_list(*_):
            if st["mode"] in st["lists"]:
                show_list(st["mode"])
        f_var.trace_add("write", filter_list)
        set_mode("search")

        def follow(_=None):
            sel = lb.curselection()
            if not sel:
                return
            gid = st["results"][sel[0]][0]
            self.cfg["auto"] = False
            self.cfg["game_id"] = str(gid)
            save_cfg(self.cfg)
            self.reset_game_state()
            w.destroy()
            self.refresh()

        def auto():
            self.cfg["auto"] = True
            self.cfg["game_id"] = ""
            save_cfg(self.cfg)
            self.reset_game_state()
            w.destroy()
            self.refresh()
        lb.bind("<Double-Button-1>", follow)
        lb.bind("<Return>", follow)
        bf = tk.Frame(w, bg=skin.BACKGROUND)
        bf.pack(fill="x", padx=14, pady=12)
        b1 = RoundBtn(bf, text=T("se_follow"), bg=skin.ACCENT, fg=skin.TEXT_ON_ACCENT, font=(skin.FONT, 11, "bold"),
            pady=8, radius=skin.RADIUS_BUTTON_LARGE)
        b1.pack(side="left", fill="x", expand=True)
        b1.bind("<Button-1>", follow)
        self.icon_btn(bf, "↺", T("se_auto").replace("↺ ", ""), auto).pack(side="left", padx=(8, 0), fill="y")

    def reset_game_state(self):
        """Forget everything tied to the previously tracked game."""
        self.known = None
        self.f_known = None
        self.last_game_id = None
        self.sig = None
        self.sigs = {"duel": None, "group": None}
        self.fgame = None
        self.group_data = {}

    # ----------------------------------------------------------------------
    # Achievement detail window (notes + comments)
    # ----------------------------------------------------------------------
    def open_detail(self, a):
        """Open the detail window of an achievement: badge, description, personal note and community comments."""
        w = tk.Toplevel(self)
        w.title(a.get("Title", T("ach_default")))
        w.configure(bg=skin.BACKGROUND)
        self.place_window(w, "520x760")
        w.attributes("-topmost", bool(self.cfg["ontop"]))
        e = is_counted(a, self.cfg["hc_only"]) or is_any(a)
        _hc = Card(w, radius=skin.RADIUS_PANEL, pad=4)
        _hc.pack(fill="x", padx=10, pady=10)
        head = _hc.body
        picture = self.badge(head, a, e, 64, skin.CARD)            # a click opens the page of the achievement
        picture.pack(side="left", padx=8, pady=8)
        self.picture_link(picture, lambda: achievement_url(a["ID"]) if a.get("ID") else None)
        c = tk.Frame(head, bg=skin.CARD)
        c.pack(side="left", fill="x", expand=True)
        self.lbl(c, a.get("Title", ""), 13, bold=True, bg=skin.CARD, anchor="w", wraplength=340, justify="left").pack(fill="x")
        if is_missable(a):
            self.lbl(c, "⚠ " + T("f_miss"), 9, skin.WARNING, bold=True, bg=skin.CARD, anchor="w").pack(fill="x")
        orig = a.get("Description", "")
        desc = self.lbl(c, TRANSLATOR.cached(tr_lang(self.cfg), orig) if self.cfg["translate"] else orig, 10, skin.TEXT_MUTED,
            bg=skin.CARD, anchor="w", wraplength=340, justify="left")
        desc.pack(fill="x")
        self.lbl(c, T("pts_line", p=a.get("Points", 0), r=a.get("TrueRatio", "?")), 9, skin.ACCENT, bg=skin.CARD,
            anchor="w").pack(fill="x")
        if is_any(a):
            tag = T("earned_hc") if is_hc(a) else T("earned_sc")
            self.lbl(c, f"✔ {fmt_date(date_of(a))} • {tag}", 9, skin.INFO if is_hc(a) else skin.SUCCESS, bg=skin.CARD,
                anchor="w").pack(fill="x")
        else:
            self.lbl(c, T("not_earned"), 9, skin.TEXT_MUTED, bg=skin.CARD, anchor="w").pack(fill="x")
        nid = str(a["ID"])
        nbar = tk.Frame(w, bg=skin.BACKGROUND)
        nbar.pack(fill="x", padx=10)
        self.lbl(nbar, T("note_title"), 11, bold=True, anchor="w").pack(side="left")
        nstat = self.lbl(nbar, "", 9, skin.SUCCESS)
        nstat.pack(side="right")
        # The note area has a fixed height that the user changes by dragging the handle in its bottom-right corner;
        # a text longer than the area scrolls with the scrollbar (or the mouse wheel).
        try:
            note_h = max(NOTE_MIN, int(self.cfg.get("note_height", NOTE_HEIGHT)))
        except (TypeError, ValueError):
            note_h = NOTE_HEIGHT
        nbox = tk.Frame(w, bg=skin.BACKGROUND, height=note_h)
        nbox.pack(fill="x", padx=10, pady=(4, 8))
        nbox.grid_propagate(False)
        nbox.grid_rowconfigure(0, weight=1)
        nbox.grid_columnconfigure(0, weight=1)
        nt = tk.Text(nbox, bg=skin.CARD, fg=skin.TEXT, insertbackground=skin.TEXT, wrap="word", relief="flat",
            font=(skin.FONT, 10), padx=8, pady=6, height=1)
        nt.grid(row=0, column=0, sticky="nsew")
        nsb = ttk.Scrollbar(nbox, command=nt.yview, style="App.Vertical.TScrollbar")
        nt.configure(yscrollcommand=nsb.set)
        nsb.grid(row=0, column=1, sticky="ns", padx=(6, 0))
        grip = tk.Canvas(nbox, width=14, height=14, bg=skin.CARD, highlightthickness=0,
                         cursor="size_nw_se" if os.name == "nt" else "bottom_right_corner")
        # inside the frame, in the very bottom-right corner (Tk places inside the border and the padding of a Text, hence the offsets)
        border = int(nt.cget("bd")) + int(nt.cget("highlightthickness"))
        grip.place(in_=nt, relx=1.0, rely=1.0, x=border + int(nt.cget("padx")), y=border + int(nt.cget("pady")), anchor="se")
        for k in (4, 8, 12):
            grip.create_line(13, k, k, 13, fill=skin.TEXT_MUTED)
        drag = {}

        def grip_press(e):
            drag["y"], drag["h"] = e.y_root, nbox.winfo_height()

        def grip_move(e):
            limit = max(NOTE_MIN, w.winfo_height() - nbox.winfo_y() - NOTE_ROOM)
            nbox.config(height=max(NOTE_MIN, min(limit, drag["h"] + e.y_root - drag["y"])))

        def grip_release(e):
            self.cfg["note_height"] = nbox.winfo_height()
            save_cfg(self.cfg)
        grip.bind("<ButtonPress-1>", grip_press)
        grip.bind("<B1-Motion>", grip_move)
        grip.bind("<ButtonRelease-1>", grip_release)
        nt.insert("1.0", self.notes.get(nid, ""))
        w.note_id, w.note_text = nid, nt                       # used when notes are deleted in the settings
        nst = {"job": None}

        def save_note(_=None):
            if not nt.winfo_exists():
                return
            txt_ = nt.get("1.0", "end").strip()
            had = bool(self.note_of(a))
            if txt_:
                self.notes[nid] = txt_
            else:
                self.notes.pop(nid, None)
            write_json(NOTES_FILE, self.notes)
            nstat.config(text=T("note_saved"))
            if had != bool(txt_):
                self.sig = None
                self.render_views(force=True)

        def sched(_=None):
            nstat.config(text="")
            if nst["job"]:
                w.after_cancel(nst["job"])
            nst["job"] = w.after(900, save_note)
        nt.bind("<KeyRelease>", sched)
        nt.bind("<FocusOut>", save_note)
        w.protocol("WM_DELETE_WINDOW", lambda: (save_note(), w.destroy()))
        bar = tk.Frame(w, bg=skin.BACKGROUND)
        bar.pack(fill="x", padx=10)
        self.lbl(bar, T("comments"), 11, bold=True, anchor="w").pack(side="left")
        lang = tr_lang(self.cfg)
        st = {"tr": bool(self.cfg["translate"]), "comments": None, "info": ""}
        info = self.lbl(w, T("loading"), 9, skin.TEXT_MUTED, anchor="w")
        info.pack(fill="x", padx=10)
        box = tk.Frame(w, bg=skin.BACKGROUND)
        box.pack(fill="both", expand=True, padx=10, pady=8)
        txt = tk.Text(box, bg=skin.CARD, fg=skin.TEXT, wrap="word", relief="flat", font=(skin.FONT, 10), padx=10, pady=8,
            spacing3=6, state="disabled")
        sb = ttk.Scrollbar(box, command=txt.yview, style="App.Vertical.TScrollbar")
        txt.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y", padx=(8, 0))
        txt.pack(side="left", fill="both", expand=True)
        txt.tag_config("u", foreground=skin.ACCENT, font=(skin.FONT, 10, "bold"))
        txt.tag_config("d", foreground=skin.TEXT_MUTED, font=(skin.FONT, 8))
        txt.tag_config("link", foreground=skin.INFO, underline=True)
        txt.tag_bind("link", "<Enter>", lambda e: txt.config(cursor="hand2"))
        txt.tag_bind("link", "<Leave>", lambda e: txt.config(cursor=""))

        def render():
            if not w.winfo_exists():
                return
            cm = st["comments"]
            urls = {}
            txt.config(state="normal")
            txt.delete("1.0", "end")
            if cm is not None and (not cm):
                txt.insert("end", T("no_comments"))
            for r in cm or []:
                body = r.get("CommentText", "")
                if st["tr"]:
                    body = TRANSLATOR.cached(lang, body)
                txt.insert("end", r.get("User", "?"), "u")
                txt.insert("end", "  " + fmt_date(r.get("Submitted", "")) + '\n', "d")
                for piece, url in split_links(body.strip()):         # web links: coloured, underlined, clickable
                    if url:
                        tag = f"url{len(urls)}"
                        urls[tag] = url
                        txt.tag_config(tag, foreground=skin.INFO, underline=True)
                        txt.tag_bind(tag, "<Button-1>", lambda e, u=url: open_url(u))
                        txt.tag_bind(tag, "<Enter>", lambda e: txt.config(cursor="hand2"))
                        txt.tag_bind(tag, "<Leave>", lambda e: txt.config(cursor=""))
                        txt.insert("end", piece, tag)
                    else:
                        txt.insert("end", piece)
                txt.insert("end", '\n\n')
            txt.config(state="disabled")
            desc.config(text=TRANSLATOR.cached(lang, orig) if st["tr"] else orig)

        def one(t):
            if not TRANSLATOR.pending(lang, t):
                return
            try:
                TRANSLATOR.translate(t, lang)
            except Exception as e:
                st["tr_err"] = str(e)

        def run_tr():
            TRANSLATOR.reset_failures()
            st["tr_err"] = ""

            def job():
                texts = [orig] + [r.get("CommentText", "") for r in st["comments"] or []]
                with ThreadPoolExecutor(6) as ex:
                    list(ex.map(one, texts))
                TRANSLATOR.save()
                self.q.put(("call", lambda: (w.winfo_exists() and info.config(text=T("tr_error", e=st["tr_err"]) if st.get("tr_err") else (st["info"] or T("loading"))), render())))
            threading.Thread(target=job, daemon=True).start()

        def set_btn():
            bt.config(text=T("orig") if st["tr"] else T("tr_btn", l=lang), bg=skin.ACCENT if st["tr"] else skin.CARD_ALT,
                fg=skin.TEXT_ON_ACCENT if st["tr"] else skin.TEXT)

        def toggle():
            st["tr"] = not st["tr"]
            set_btn()
            if st["tr"]:
                info.config(text=T("translating"))
                run_tr()
            else:
                render()
        bt = self.btn(bar, "", toggle)
        bt.pack(side="right")
        set_btn()

        def load():
            try:
                key = self.cfg["key"]
                r = call_api("API_GetComments.php", key, t=2, i=a["ID"], c=100, o=0)
                total = int(r.get("Total", 0))
                res = r.get("Results", []) or []
                if total > 100:
                    res = call_api("API_GetComments.php", key, t=2, i=a["ID"], c=100, o=total - 100).get("Results", []) or []
                res = sorted(res, key=lambda x: x.get("Submitted", ""), reverse=True)

                def done():
                    if not w.winfo_exists():
                        return
                    st["comments"] = res
                    st["info"] = T("c_info", n=len(res), t=total)
                    info.config(text=st["info"])
                    render()
                    if st["tr"]:
                        info.config(text=T("translating"))
                        run_tr()
                self.q.put(("call", done))
            except Exception as ex:
                msg = friendly_error(ex)
                self.q.put(("call", lambda: w.winfo_exists() and info.config(text=T("error", e=msg), fg=skin.DANGER)))
        threading.Thread(target=load, daemon=True).start()
        if st["tr"]:
            run_tr()                        # the description does not wait for the comments

    # ----------------------------------------------------------------------
    # Unlock notifications
    # ----------------------------------------------------------------------
    TOAST_MAX = 4        # notifications shown at the same time, the others wait in a queue
    TOAST_GAP = 8        # pixels between two stacked notifications
    TOAST_MS = 7000      # display duration of one notification

    def notify_unlock(self, a, who=None):
        """Show the unlock notification unless notifications are switched off in the settings."""
        if self.cfg.get("notify", True):
            self.toast(a, who=who)

    def toast(self, a, who=None):
        """Queue an unlock notification; several of them are stacked in the bottom-right corner."""
        if not hasattr(self, "_toasts"):
            self._toasts = []
            self._toast_queue = []
        self._toast_queue.append((a, who))
        self._pump_toasts()

    def _pump_toasts(self):
        """Display queued notifications while there is room on screen."""
        while self._toast_queue and len(self._toasts) < self.TOAST_MAX:
            a, who = self._toast_queue.pop(0)
            self._show_toast(a, who)

    def _place_toasts(self):
        """Stack the visible notifications from the bottom of the screen upwards (oldest at the bottom)."""
        sw, sh = (self.winfo_screenwidth(), self.winfo_screenheight())
        y = sh - 70
        for t in self._toasts:
            try:
                w, h = (t.winfo_reqwidth(), t.winfo_reqheight())
                y -= h
                t.geometry(f"+{sw - w - 20}+{max(0, y)}")
                y -= self.TOAST_GAP
            except Exception:
                pass

    def _close_toast(self, t):
        """Remove one notification, move the others down and show the next waiting one."""
        try:
            t.destroy()
        except Exception:
            pass
        if t in self._toasts:
            self._toasts.remove(t)
        self._place_toasts()
        self._pump_toasts()

    def _show_toast(self, a, who=None):
        """Show an unlock notification (yours, or a friend's)."""
        t = tk.Toplevel(self)
        t.overrideredirect(True)
        t.attributes("-topmost", True)
        t.configure(bg=TRANSPARENT_KEY)
        try:
            t.attributes("-transparentcolor", TRANSPARENT_KEY)
        except Exception:
            pass
        tcard = Card(t, fill=skin.CARD, radius=skin.RADIUS_TOAST, pad=6, outline=skin.INFO if who else skin.ACCENT)
        tcard.pack()
        inner = tcard.body
        l = self.badge(inner, a, True, 52, skin.CARD)
        l.pack(side="left", padx=10, pady=10)
        c = tk.Frame(inner, bg=skin.CARD)
        c.pack(side="left", padx=(0, 16))
        self.lbl(c, T("f_toast", u=who) if who else T("toast"), 9, skin.INFO if who else skin.ACCENT, bold=True,
            bg=skin.CARD, anchor="w").pack(fill="x")
        self.lbl(c, a.get("Title", ""), 12, bold=True, bg=skin.CARD, anchor="w").pack(fill="x")
        d = a.get("Description", "")
        if self.cfg["translate"]:
            d = TRANSLATOR.cached(tr_lang(self.cfg), d)
        self.lbl(c, d, 9, skin.TEXT_MUTED, bg=skin.CARD, anchor="w", wraplength=260, justify="left").pack(fill="x")
        self.lbl(c, T("plus_pts", n=a.get("Points", 0)), 10, skin.SUCCESS, bold=True, bg=skin.CARD, anchor="w").pack(fill="x")
        t.update_idletasks()
        self._toasts.append(t)
        self._place_toasts()
        t.after(self.TOAST_MS, lambda t=t: self._close_toast(t))
