"""RA Companion for Android (Kivy): profile, achievements, achievement page with notes, duel, group, game search, skins, notifications."""

import os
import threading
import time
import zlib
from concurrent.futures import ThreadPoolExecutor

import kivy
kivy.require("2.1.0")

from kivy.animation import Animation
from kivy.app import App
from kivy.clock import Clock
from kivy.core.text import LabelBase
from kivy.core.text import Label as CoreLabel
from kivy.core.window import Window
from kivy.graphics import Color, Rectangle, RoundedRectangle
from kivy.graphics.texture import Texture
from kivy.lang import Builder
from kivy.logger import Logger
from kivy.metrics import dp, sp
from kivy.properties import BooleanProperty, ListProperty, NumericProperty, ObjectProperty, StringProperty
from kivy.uix.anchorlayout import AnchorLayout
from kivy.uix.behaviors import ButtonBehavior, FocusBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.dropdown import DropDown
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.label import Label
from kivy.uix.modalview import ModalView
from kivy.uix.recycleview import RecycleView
from kivy.uix.scrollview import ScrollView
from kivy.uix.screenmanager import Screen, ScreenManager
from kivy.uix.switch import Switch
from kivy.uix.textinput import TextInput
from kivy.uix.image import AsyncImage

import androidutil
import iosutil
import appinfo
import backup_io
import updater
import features
import medians
import imgcache
import layoututil
import notes_io
import notify
import settings_io
import storage
import themes
import uitext
from config import MEDIA
from ra_api import call_api
import translator
import userskins
from uitext import friendly_error, tr
from utils import (Session, achievement_url, date_of, filter_games, fmt_date, fmt_duration, fmt_int, game_url, is_any, is_hc,
                   is_missable, markup_links, median_master, norm, recent_games, user_url, want_games)

BASE = os.path.dirname(os.path.abspath(__file__))

# Kivy's default font has no symbols and shows crossed boxes instead. fonts/RASans*.ttf (DejaVu Sans + 4 drawn symbols)
# replaces the default font of the whole app. DejaVu alone is used as a fallback (the 4 drawn symbols are then missing).
for _regular, _bold in (("RASans.ttf", "RASans-Bold.ttf"), ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf")):
    _f, _b = os.path.join(BASE, "fonts", _regular), os.path.join(BASE, "fonts", _bold)
    if os.path.exists(_f):
        LabelBase.register(name="Roboto", fn_regular=_f, fn_bold=_b if os.path.exists(_b) else _f)
        Logger.info("RA: font loaded: %s", _f)
        break
else:
    Logger.warning("RA: no font in fonts/: is 'ttf' in source.include_exts of buildozer.spec?")

# The soft keyboard must push the screen up so the text field being edited stays visible.
if kivy.utils.platform != "ios":
    Window.softinput_mode = "below_target"

CFG_DEFAULTS = {"friend": "", "group": [], "game_id": "", "auto": True, "hc_only": False, "interval": 30,
                "auto_refresh": True, "sort": "disp_asc", "miss_only": False, "notify": True, "translate": False,
                "ui_lang": "auto", "lang": "auto", "skin": "default", "filter": "all", "tab": "success",
                "tr_service": "auto", "deepl_key": "", "libre_url": "", "libre_key": "", "libre_insecure": False,
                "ai_url": "", "ai_key": "", "ai_model": "", "tr_order": [], "ai_services": [], "glass": False,
                "update_start": False}


def _cfg():
    return App.get_running_app().cfg


def save_cfg(cfg=None):
    """Write the settings in the private folder of the app. Returns True when they were saved (the error is kept otherwise)."""
    app = App.get_running_app()
    ok, err = storage.save_json(app.settings_path, app.cfg if cfg is None else cfg)
    app.save_error = "" if ok else err
    if not ok:
        Logger.error("RA: cannot save the settings (%s): %s", app.settings_path, err)
    return ok


def _with_owned_by(rows, game, index):
    """Locked achievements show how many players earned them ('🔒 owned by 16% of players') instead of just 'locked'."""
    try:
        players = int((game or {}).get("NumDistinctPlayers") or (game or {}).get("NumDistinctPlayersCasual") or 0)
    except (TypeError, ValueError):
        return rows
    if not players:
        return rows
    locked = tr("f_todo")
    for r in rows:
        if r.get("status") == "locked" and r.get("date") == locked:
            a = index.get(str(r.get("ach_id")))
            try:
                pct = round(100 * int(a.get("NumAwarded", 0) or 0) / players)
            except Exception:
                continue
            r["date"] = f"{uitext.ICON_LOCK} {tr('owned_by', p=pct)}"
    return rows


def _labels():
    """Translated texts used by the pure functions of features.py."""
    return {"locked": tr("f_todo"), "sc_only": tr("sc_only"), "hc": tr("earned_hc"), "sc": tr("earned_sc")}


def _rank_width(text):
    """Width in pixels of the rank line (12 sp)."""
    try:
        from kivy.core.text import Label as CoreLabel
        return CoreLabel(font_size=sp(12)).get_extents(text)[0] + dp(4)
    except Exception:
        return len(text) * dp(7)


def _name_width(text):
    """Width in pixels of the player name (17 sp bold), so that the rank can be written right after it."""
    try:
        from kivy.core.text import Label as CoreLabel
        width = CoreLabel(font_size=sp(17), bold=True).get_extents(text)[0] + dp(8)
    except Exception:
        width = len(text) * dp(11)
    return min(width, dp(130))


# ---------------------------------------------------------------------------
# Translation of descriptions and comments (Google Translate through ra_api.translate, cached in memory)
# ---------------------------------------------------------------------------
TRANSLATOR = translator.Translator()      # its cache file is set in build() (private folder of the app)


class _Retry:
    """`_TRIED.clear()` lets the texts that failed be tried again (called when the user presses the translation button)."""

    def clear(self):
        TRANSLATOR.reset_failures()


_TRIED = _Retry()


def service_label(sid):
    """Name of a translation service (an id of translator.SERVICE_IDS)."""
    return {"ai": tr("s_tr_ai"), "deepl": "DeepL", "libretranslate": "LibreTranslate", "google": "Google",
            "mymemory": "MyMemory"}.get(sid, sid)


def target_lang():
    return uitext.translation_language(_cfg().get("lang", "auto"))


def cached_translation(text):
    return TRANSLATOR.cached(target_lang(), text)


def translate_async(texts, done, attempt=0):
    """Translate the texts that are still pending in a background thread, then call `done()` on the UI thread.
    Returns False when there was nothing to do. Problems are kept in TRANSLATOR.last_error (the screens show it).
    Texts that failed are tried again by themselves (3 times at most), the user does not have to switch the translation off
    and on."""
    lang = target_lang()
    todo = [t for t in dict.fromkeys(texts) if TRANSLATOR.pending(lang, t)]
    if not todo:
        return False

    def job():
        failed = 0
        try:
            failed = TRANSLATOR.translate_many(todo, lang)[1]
        except Exception as e:                      # the callback must always be called
            failed = 1
            TRANSLATOR.last_error = f"{e.__class__.__name__}: {e}"[:120]
            Logger.exception("RA: translation failed")
        Clock.schedule_once(lambda dt: done())
        if failed and attempt < 3:
            def again(dt):
                if _cfg().get("translate"):
                    translate_async(todo, done, attempt + 1)
            Clock.schedule_once(again, translator.RETRY_AFTER + 2)
    threading.Thread(target=job, daemon=True).start()
    return True


# ---------------------------------------------------------------------------
# Small widgets styled in main.kv
# ---------------------------------------------------------------------------
class Card(BoxLayout):
    """Rounded panel."""

def _image_folder():
    return os.path.join(App.get_running_app().user_data_dir, "img_cache")


class Pic(AsyncImage):
    """Picture shown from `url` (not `source`): it is saved on the phone, so it is downloaded only once (imgcache.py)."""
    url = StringProperty("")

    def __init__(self, **kw):
        super().__init__(**kw)
        if hasattr(self, "fit_mode"):
            self.fit_mode = "contain"
        else:
            self.allow_stretch = True
        self.bind(url=self._on_url)
        if self.url:
            self._on_url(self, self.url)

    def _on_url(self, _widget, url):
        if not url:
            self.source = ""
            return
        if not url.startswith("http"):
            self.source = url
            return
        path = imgcache.cached_path(_image_folder(), url)
        if path:
            self.source = path
            return
        self.source = ""
        imgcache.fetch_async(_image_folder(), url, lambda p: Clock.schedule_once(lambda dt: self._loaded(url, p)))

    def _loaded(self, url, path):
        if self.url == url:
            self.source = path


class TapPic(ButtonBehavior, Pic):
    """Picture that reacts to a tap (opens a RetroAchievements page)."""


class DarkDropDown(DropDown):
    """List opened by a DarkSpinner, in the colors of the theme (the one of Kivy is grey). Drawn in main.kv."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.container.padding = dp(4)
        self.container.spacing = dp(4)


class ThemedSwitch(Switch):
    """On / off switch in the colors of the theme (the pictures of Kivy are blue and grey). Drawn in main.kv; it is moved
    and tapped like the one of Kivy."""

    def on_active(self, *_):
        if self.touch_control is None:             # changed by the app, not by a finger
            # Kivy keeps the way of the last slide: the knob would stay on the wrong side
            self.touch_distance = 0
            self.active_norm_pos = int(self.active)


def package_ext():
    """Kind of file looked for in the GitHub releases."""
    return ".ipa" if kivy.utils.platform == "ios" else ".apk"


def shine_texture(limit=None):
    """Kivy texture of themes.shine_bytes (the shine of the glass bubbles), filled again when Android loses its context."""
    size = (themes.SHINE_SIZE, themes.SHINE_SIZE)
    texture = Texture.create(size=size, colorfmt="rgba")
    texture.mag_filter = texture.min_filter = "linear"
    pixels = themes.shine_bytes(limit)

    def fill(t):
        t.blit_buffer(pixels, colorfmt="rgba", bufferfmt="ubyte")
    fill(texture)
    texture.add_reload_observer(fill)
    return texture


def _note_label(note):
    """Line of the list of versions of the patch notes."""
    label = note["version"]
    if note["date"]:
        label += " • " + fmt_date(note["date"] + " 12:00:00", False)
    if updater.parse_version(note["version"]) == updater.parse_version(appinfo.__version__):
        label += f" ({tr('pn_installed')})"
    return label


class PatchNotes(ModalView):
    """Window of the patch notes (opened from the settings): the descriptions of the GitHub releases, one version at a
    time, in English or translated with the services of the app. Layout in main.kv."""
    versions = ListProperty([])
    version = StringProperty("")
    message = StringProperty("")
    translated = BooleanProperty(False)
    can_translate = BooleanProperty(False)

    def __init__(self, **kw):
        super().__init__(**kw)
        self._notes = {}                                     # {line of the list: note}
        self.can_translate = target_lang() != "en"           # the notes are written in English
        self.translated = self.can_translate and bool(_cfg().get("translate"))
        self.message = tr("se_loading")
        threading.Thread(target=self._load, daemon=True).start()

    def _load(self):
        notes, error = [], ""
        try:
            notes = updater.release_notes(appinfo.UPDATE_REPO)
        except Exception as e:
            error = updater.describe(e)
        Clock.schedule_once(lambda dt: self._loaded(notes, error))

    def _loaded(self, notes, error):
        if error or not notes:
            self.message = tr("error", e=error) if error else tr("pn_empty")
            return
        self._notes = {_note_label(note): note for note in notes}
        self.versions = list(self._notes)
        self.version = self.versions[0]                      # the newest one

    def on_version(self, *_):
        self.ids.scroll.scroll_y = 1
        self.show()

    def toggle_translate(self):
        self.translated = not self.translated
        if self.translated:
            _TRIED.clear()
        self.show()

    def show(self):
        """Show the chosen version, then translate what is not translated yet."""
        self._render()
        self.message = ""
        note, chosen = self._notes.get(self.version), self.version
        if self.translated and note:
            texts = [text for _kind, text in note["blocks"]]
            if translate_async(texts, lambda: self._after_translation(chosen)):
                self.message = tr("loading")

    def _after_translation(self, chosen):
        if self.translated and self.version == chosen:       # still the version on screen
            self._render()
            self.message = tr("tr_error", e=TRANSLATOR.last_error) if TRANSLATOR.last_error else ""

    def _render(self):
        note = self._notes.get(self.version)
        box = self.ids.box
        box.clear_widgets()
        if not note:
            return
        app = App.get_running_app()
        if not note["blocks"]:
            box.add_widget(TextLabel(text=tr("pn_empty")))
        for kind, text in note["blocks"]:
            if self.translated:
                text = cached_translation(text)
            if kind == "title":
                box.add_widget(TextLabel(text=text, bold=True, font_size=sp(14), color=tuple(app.c_accent)))
            else:
                box.add_widget(TextLabel(text=("•  " if kind == "bullet" else "") + text))


class FingerBar:
    """Scroll bar of the long lists and pages, made for a finger. Kivy only gives it the few pixels of the drawn bar: a
    finger a little beside it drags the content, which moves the other way, and the glide of an earlier swipe goes on
    against the bar. Here the free margin on the right (`bar_zone`) belongs to the bar: a finger put there stops the glide,
    moves the bar and nothing else."""
    bar_zone = NumericProperty(0)

    def _holds_bar(self, touch):
        content = self._viewport
        if self.disabled or content is None or content.height <= self.height:        # nothing to scroll
            return False
        if "button" in touch.profile and touch.button.startswith("scroll"):          # mouse wheel (preview on a computer)
            return False
        return self.collide_point(*touch.pos) and touch.x >= self.right - self.bar_zone

    def _stop_glide(self):
        if self.effect_y:
            self.effect_y.is_manual = False
            self.effect_y.velocity = 0
            self.effect_y.overscroll = 0
        self.scroll_y = min(max(self.scroll_y, 0.), 1.)
        self._update_effect_bounds()                       # the next swipe starts from here

    def on_touch_down(self, touch):
        if not self._holds_bar(touch):
            return super().on_touch_down(touch)
        self._stop_glide()
        handle = self.height * self.vbar[1]
        bottom = self.y + self.height * self.vbar[0]
        reach = max(0, dp(48) - handle) / 2                # a short handle is easier to take
        if not bottom - reach <= touch.y <= bottom + handle + reach:        # elsewhere: the handle comes under the finger
            self.scroll_y = min(max((touch.y - self.y - handle / 2) / (self.height - handle), 0.), 1.)
            self._stop_glide()
        touch.ud[("bar", self.uid)] = True
        touch.grab(self)
        FocusBehavior.ignored_touch.append(touch)          # a field being typed in keeps the keyboard, as with a swipe
        return True

    def on_touch_move(self, touch):
        if ("bar", self.uid) not in touch.ud:
            return super().on_touch_move(touch)
        if touch.grab_current is self:
            free = self.height * (1 - self.vbar[1])        # the way the handle can travel
            if free > 0:
                self.scroll_y = min(max(self.scroll_y + touch.dy / free, 0.), 1.)
        return True

    def on_touch_up(self, touch):
        if ("bar", self.uid) not in touch.ud:
            return super().on_touch_up(touch)
        if touch.grab_current is self:
            touch.ungrab(self)
            self._stop_glide()
        return True


class FingerScrollView(FingerBar, ScrollView):
    pass


class FingerRecycleView(FingerBar, RecycleView):
    pass


class FlatButton(Button):
    """Flat button; `active` paints it with the accent color; `idle_color` (optional) is the text color when it is not active."""
    active = BooleanProperty(False)
    idle_color = ListProperty([])


class ChipButton(FlatButton):
    """Filter button: the font shrinks (never below 8 sp) so that the text always fits, whatever the language or the bold state."""

    max_sp = 12                    # normal size: used when the text fits

    def __init__(self, **kw):
        super().__init__(**kw)
        self.bind(size=self.fit, text=self.fit)

    @staticmethod
    def measure(text, size_sp):
        """Width in pixels of `text` written in bold at `size_sp` (the widest state of the button)."""
        try:
            from kivy.core.text import Label as CoreLabel
            return CoreLabel(font_size=sp(size_sp), bold=True).get_extents(text)[0]
        except Exception:
            return len(text) * sp(size_sp) * 0.62

    def need(self):
        """Width the text needs at the biggest size, with a little room on each side."""
        return self.measure(self.text, self.max_sp) + dp(18)

    def fit(self, *args):
        if self.width > 1 and self.text:
            self.font_size = sp(layoututil.fit_size(self.measure, self.text, self.width - dp(10), self.max_sp, 8))


class TabButton(ChipButton):
    """Tab of the main screen: normal size (13 sp), smaller only when the text (for example 'Achievements') does not fit."""
    max_sp = 13


class NameRow(BoxLayout):
    """Line of the profile card with the player name and the rank: side by side when they fit, the rank under the name when
    the screen is narrow (an iPhone in portrait) or in landscape (`force`)."""
    stacked = BooleanProperty(False)
    force = BooleanProperty(False)
    name_w = NumericProperty(0)
    rank_w = NumericProperty(0)

    def __init__(self, **kw):
        super().__init__(**kw)
        for prop in ("width", "force", "name_w", "rank_w"):
            self.bind(**{prop: self.update_stacked})

    def update_stacked(self, *args):
        self.stacked = bool(self.force or (self.width > 1 and self.name_w + self.rank_w + dp(14) > self.width))


class ChipRow(BoxLayout):
    """Row of ChipButton (+ fixed-width buttons): each chip gets a share of the width proportional to its text, so a long text
    such as 'Por desbloquear' is no longer cut."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.bind(width=self.share, children=self.share)

    def share(self, *args):
        chips = [c for c in self.children if isinstance(c, ChipButton)]
        if chips:
            for chip, weight in zip(chips, layoututil.weights([c.need() for c in chips])):
                chip.size_hint_x = weight


class EditBar(BoxLayout):
    """Bar "Cut / Copy / Paste" shown above a text field after a long press on it; the next touch outside closes it."""

    def __init__(self, field, **kw):
        super().__init__(orientation="horizontal", size_hint=(None, None), spacing=dp(1), **kw)
        self.field = field
        self.height = dp(40)
        self.width = 0
        for key, action in (("m_cut", self.cut), ("m_copy", self.copy), ("m_paste", self.paste)):
            label = tr(key)
            w = max(dp(72), CoreLabel(text=label, font_size=sp(14)).get_extents(label)[0] + dp(28))
            b = Button(text=label, font_size=sp(14), size_hint=(None, 1), width=w, background_normal="",
                       background_color=(0.13, 0.14, 0.17, 0.98), color=(1, 1, 1, 1))
            b.bind(on_release=lambda _b, f=action: f())
            self.add_widget(b)
            self.width += w + dp(1)
        self._ev = Clock.schedule_interval(self.place, 0.15)         # follows the field (keyboard, scrolling)

    def place(self, *_):
        f = self.field
        if not f.get_root_window():
            self.dismiss()
            return
        _x, y_top = f.to_window(f.x, f.top)
        _x, y_bottom = f.to_window(f.x, f.y)
        cx = f.to_window(f.center_x, 0)[0]
        px = min(max(dp(8), cx - self.width / 2), max(dp(8), Window.width - self.width - dp(8)))
        py = y_top + dp(6)
        if py + self.height > Window.height - dp(30):                # no room above: below the field
            py = y_bottom - self.height - dp(6)
        self.pos = (px, max(dp(4), py))
        self.opacity = 1 if -self.height < y_top < Window.height + self.height else 0

    def on_touch_down(self, touch):
        if not self.collide_point(*touch.pos):
            self.dismiss()
            return False                                             # the touch goes on to the field / widgets below
        return super().on_touch_down(touch)

    def dismiss(self, *_):
        self._ev.cancel()
        if self.parent is not None:
            self.parent.remove_widget(self)
        if getattr(self.field, "_bar", None) is self:
            self.field._bar = None

    def cut(self):
        text = self.field.selection_text or self.field.text          # nothing selected: the whole field
        if text:
            iosutil.clipboard_copy(text)
            if self.field.selection_text:
                self.field.delete_selection()
            else:
                self.field.text = ""

    def copy(self):
        text = self.field.selection_text or self.field.text          # nothing selected: the whole field
        if text:
            iosutil.clipboard_copy(text)

    def paste(self):
        text = iosutil.clipboard_paste()
        if not text:
            return
        if self.field.selection_text:
            self.field.delete_selection()
        self.field.insert_text(text if self.field.multiline else text.replace(chr(10), " "))


class DarkInput(TextInput):
    """Text field. A long press on it shows the bar Cut / Copy / Paste (instead of the long-press menu of Kivy,
    which is not reliable on every phone)."""
    LONG_PRESS = 0.5          # seconds
    _bar = None
    _press_ev = None
    _press_pos = None

    def __init__(self, **kw):
        kw["use_bubble"] = False
        kw["use_handles"] = True
        super().__init__(**kw)
        self.bind(focus=lambda _w, on: None if on else self.close_bar())

    def close_bar(self):
        if self._bar is not None:
            self._bar.dismiss()

    def show_bar(self, *_):
        self.close_bar()
        if self.get_root_window():
            self._bar = EditBar(self)
            Window.add_widget(self._bar)
            self._bar.place()

    def _cancel_press(self):
        if self._press_ev is not None:
            self._press_ev.cancel()
            self._press_ev = None

    def on_touch_down(self, touch):
        if self.collide_point(*touch.pos):
            self._cancel_press()
            self._press_pos = touch.pos
            self._press_ev = Clock.schedule_once(self._long_press, self.LONG_PRESS)
        return super().on_touch_down(touch)

    def on_touch_move(self, touch):
        if self._press_ev is not None and self._press_pos and (
                abs(touch.x - self._press_pos[0]) > dp(12) or abs(touch.y - self._press_pos[1]) > dp(12)):
            self._cancel_press()                                     # the finger moves: scrolling or selecting
        return super().on_touch_move(touch)

    def on_touch_up(self, touch):
        self._cancel_press()
        return super().on_touch_up(touch)

    def _long_press(self, _dt):
        self._press_ev = None
        if not self.focus:
            self.focus = True
        self.show_bar()


class SmallInput(DarkInput):
    """Narrow numeric field (refresh interval)."""


class NoteInput(DarkInput):
    """Multi-line field for the personal note of an achievement."""


class TextLabel(Label):
    """Left-aligned label that wraps its text and grows in height."""


class LinkLabel(TextLabel):
    """Label whose [ref=...] parts open a web link."""

    def on_ref_press(self, ref):
        App.get_running_app().open_url(ref)


class TapLabel(ButtonBehavior, TextLabel):
    """Text that reacts to a tap (session summary of the game card)."""


class LinkLogo(ButtonBehavior, BoxLayout):
    """Logo + name that open a web link."""
    url = StringProperty("")
    logo_url = StringProperty("")
    caption = StringProperty("")
    logo_color = ListProperty([1, 1, 1, 1])

    def on_release(self):
        App.get_running_app().open_url(self.url)


class AchievementRow(ButtonBehavior, BoxLayout):
    ach_id = StringProperty("")
    title = StringProperty("")
    description = StringProperty("")
    points = StringProperty("")
    date = StringProperty("")
    status = StringProperty("locked")
    badge_url = StringProperty("")
    missable = BooleanProperty(False)
    has_note = BooleanProperty(False)

    def on_release(self):
        App.get_running_app().root.get_screen("profile").open_detail(self.ach_id)


class DuelRow(ButtonBehavior, BoxLayout):
    ach_id = StringProperty("")
    title = StringProperty("")
    description = StringProperty("")
    points = StringProperty("")
    badge_url = StringProperty("")
    me_line = StringProperty("")
    fr_line = StringProperty("")
    side = StringProperty("none")   # not `state`: ButtonBehavior already uses that name
    missable = BooleanProperty(False)
    has_note = BooleanProperty(False)

    def on_release(self):
        App.get_running_app().root.get_screen("profile").open_detail(self.ach_id)


class GroupRow(BoxLayout):
    member = StringProperty("")
    points_line = StringProperty("")
    play = StringProperty("")
    err = StringProperty("")
    progress = NumericProperty(0)
    progress_text = StringProperty("")
    pic_url = StringProperty("")
    me = BooleanProperty(False)
    removable = BooleanProperty(True)


class GameRow(ButtonBehavior, BoxLayout):
    title = StringProperty("")
    subtitle = StringProperty("")
    game_id = StringProperty("")

    def on_release(self):
        App.get_running_app().root.get_screen("search").follow(self.game_id)


class CommentItem(BoxLayout):
    user_line = StringProperty("")
    body = StringProperty("")
    body_markup = StringProperty("")        # `body` with the web links coloured, underlined and clickable

    def on_body(self, _w, text):
        c = App.get_running_app().c_info
        color = "#%02x%02x%02x" % tuple(int(255 * v) for v in c[:3])
        self.body_markup = markup_links(text, color)


# ---------------------------------------------------------------------------
# Main screen: profile, game card and the three tabs (achievements / duel / group)
# ---------------------------------------------------------------------------
class ProfileScreen(Screen):
    username = StringProperty("")
    name_width = NumericProperty(100)
    rank_width = NumericProperty(0)
    rank_line = StringProperty("")
    hc_line = StringProperty("")
    retro_line = StringProperty("")
    sc_line = StringProperty("")
    avatar_url = StringProperty("")
    game_icon_url = StringProperty("")
    rich_presence = StringProperty("")
    current_game = StringProperty("")
    game_console = StringProperty("")
    game_progress = StringProperty("")
    hcsc_line = StringProperty("")
    time_line = StringProperty("")          # average time to master the game (empty when unknown)
    session_line = StringProperty("")       # unlocks since the app was started
    game_ratio = NumericProperty(0)
    status_text = StringProperty("")
    current_tab = StringProperty("success")
    current_filter = StringProperty("all")
    friend_name = StringProperty("")
    duel_title = StringProperty("")
    duel_detail = StringProperty("")
    group_hint = StringProperty("")
    interval_text = StringProperty("30")
    translate_on = BooleanProperty(False)
    hc_on = BooleanProperty(False)
    miss_on = BooleanProperty(False)
    auto_on = BooleanProperty(True)
    success_rows = ListProperty([])
    duel_rows = ListProperty([])
    group_rows = ListProperty([])

    def __init__(self, **kw):
        super().__init__(**kw)
        self._busy = False          # a network refresh is running
        self._gen = 0               # id of the last refresh; older results are ignored
        self._payload = None        # last data received from the API
        self._group_data = {}       # member.lower() -> API data, kept between refreshes
        self._rows_all = []         # all achievement rows (before the filters)
        self._ach_index = {}        # achievement ID -> API dict, for the detail page
        self._countdown = 0
        self._tick_ev = None
        self._from_detail = False   # coming back from the achievement page: no reload needed
        self._restored = False      # filter and tab restored from the saved settings

    # ---- lifecycle -------------------------------------------------------
    def on_enter(self):
        cfg = _cfg()
        if not self._restored:
            self._restored = True
            if cfg.get("filter") in ("all", "locked", "unlocked"):
                self.current_filter = cfg["filter"]
            if cfg.get("tab") in ("success", "duel", "group"):
                self.current_tab = cfg["tab"]
            self.ids.tabs.current = self.current_tab
        self.friend_name = str(cfg.get("friend", ""))
        self.translate_on = bool(cfg.get("translate"))
        self.hc_on = bool(cfg.get("hc_only"))
        self.miss_on = bool(cfg.get("miss_only"))
        self.auto_on = bool(cfg.get("auto_refresh", True))
        self.interval_text = str(self._interval())
        self.paint_session()
        if self._tick_ev is None:
            self._tick_ev = Clock.schedule_interval(self._tick, 1)
        if self._from_detail:
            self._from_detail = False
            self.render_all()
            return
        self._countdown = 0
        self.refresh(force=True)

    def on_leave(self):
        if self._tick_ev is not None:
            self._tick_ev.cancel()
            self._tick_ev = None

    def reset_game_state(self):
        """Forget everything about the previous game / account."""
        self._gen += 1
        self._busy = False
        self._payload = None
        self._group_data = {}
        self._rows_all = []
        self._ach_index = {}
        self.success_rows = []
        self.duel_rows = []
        self.group_rows = []
        self.current_game = tr("loading")
        self.game_console = ""
        self.game_progress = ""
        self.hcsc_line = ""
        self.time_line = ""
        self.rich_presence = ""
        self.game_ratio = 0
        self.game_icon_url = ""
        App.get_running_app().tracker.reset()

    # ---- automatic refresh -----------------------------------------------
    def _interval(self):
        try:
            return max(5, min(3600, int(_cfg().get("interval", 30) or 30)))
        except (TypeError, ValueError):
            return 30

    def _tick(self, dt):
        self.paint_session()
        if not _cfg().get("auto_refresh", True):
            return
        self._countdown -= 1
        if self._countdown <= 0 and not self._busy:
            self.refresh()

    def step_interval(self, delta):
        """Arrows of the footer: add or remove `delta` seconds between two automatic refreshes."""
        try:
            current = int(self.interval_text)
        except (TypeError, ValueError):
            current = self._interval()
        self.set_interval(current + delta)

    def toggle_auto(self):
        cfg = _cfg()
        cfg["auto_refresh"] = not cfg.get("auto_refresh", True)
        save_cfg(cfg)
        self.auto_on = bool(cfg["auto_refresh"])
        self._countdown = self._interval()

    def set_interval(self, text):
        """Seconds between two automatic refreshes (field of the footer)."""
        try:
            n = max(5, min(3600, int(text)))
        except (TypeError, ValueError):
            n = self._interval()
        cfg = _cfg()
        cfg["interval"] = n
        save_cfg(cfg)
        self.interval_text = str(n)
        self._countdown = n

    def interval_focus(self, widget, focused):
        if not focused:
            self.set_interval(widget.text)
            widget.text = self.interval_text

    # ---- network ---------------------------------------------------------
    def refresh(self, force=False):
        cfg = _cfg()
        user = str(cfg.get("user", "")).strip()
        key = str(cfg.get("key", "")).strip()
        if not user or not key:
            self.current_game = tr("need_cfg")
            self.status_text = ""
            return
        if self._busy and not force:
            return
        self._busy = True
        self._gen += 1
        forced = cfg.get("game_id") if (not cfg.get("auto", True) and cfg.get("game_id")) else None
        friend = str(cfg.get("friend", "")).strip()
        members = [m for m in cfg.get("group", []) if m]
        want_group = self.current_tab == "group"
        self.status_text = tr("updating")
        threading.Thread(target=self._worker, daemon=True,
                         args=(self._gen, user, key, forced, friend, members, want_group)).start()

    def _worker(self, gen, user, key, forced, friend, members, want_group):
        """Runs in a background thread: only API calls here, the UI is updated through Clock.schedule_once."""
        try:
            summary = call_api("API_GetUserSummary.php", key, u=user, g=1, a=0)
            if not isinstance(summary, dict):
                raise ValueError(tr("err_resp"))
            gid = forced or summary.get("LastGameID") or (summary.get("LastGame") or {}).get("ID")
            game = call_api("API_GetGameInfoAndUserProgress.php", key, u=user, g=gid) if gid else None
            if game:
                medians.apply(game, medians.fetch(call_api, key, gid, os.path.join(App.get_running_app().user_data_dir, "medians")))
            friend_game = None
            if friend and gid:
                try:
                    friend_game = call_api("API_GetGameInfoAndUserProgress.php", key, u=friend, g=gid)
                except Exception as e:
                    friend_game = {"error": friendly_error(e)}
            group = None
            if want_group and gid:
                def one(name):
                    try:
                        ss = call_api("API_GetUserSummary.php", key, u=name, g=1, a=0)
                        gg = call_api("API_GetGameInfoAndUserProgress.php", key, u=name, g=gid)
                        pic = ss.get("UserPic") or f"/UserPic/{name}.png"
                        return name.lower(), {"user": name, "s": ss, "game": gg, "pic": pic}
                    except Exception as e:
                        return name.lower(), {"user": name, "error": friendly_error(e)}
                with ThreadPoolExecutor(4) as ex:
                    group = dict(ex.map(one, members))
            payload = {"summary": summary, "game": game, "friend": friend_game, "group": group, "gid": gid}
            Clock.schedule_once(lambda dt: self._on_payload(gen, payload))
        except Exception as e:
            msg = friendly_error(e)
            Clock.schedule_once(lambda dt: self._on_error(gen, msg))

    def _on_payload(self, gen, payload):
        if gen != self._gen:
            return
        self._busy = False
        self._payload = payload
        if payload.get("group") is not None:
            self._group_data = payload["group"]
        app = App.get_running_app()
        friend = str(_cfg().get("friend", "")).strip()
        app.session.add(payload.get("game"))
        mine, theirs = app.tracker.check(payload.get("gid"), payload.get("game"), friend, payload.get("friend"))
        app.notify_unlocks(mine, None)
        app.notify_unlocks(theirs, friend)
        self._countdown = self._interval()
        self.status_text = tr("last_update", t=time.strftime("%H:%M:%S"))
        self.render_all()

    def _on_error(self, gen, msg):
        if gen != self._gen:
            return
        self._busy = False
        self._countdown = self._interval()
        self.status_text = tr("error", e=msg)

    # ---- rendering -------------------------------------------------------
    def render_all(self):
        p = self._payload
        if not p:
            return
        cfg = _cfg()
        hc = bool(cfg.get("hc_only"))
        s = p.get("summary") or {}
        game = p.get("game")
        noted = App.get_running_app().notes.ids()
        self.username = s.get("User") or str(cfg.get("user", ""))
        self.name_width = _name_width(self.username)
        pic = s.get("UserPic") or f"/UserPic/{self.username}.png"
        self.avatar_url = f"{MEDIA}{pic}"
        rank_txt = features.fmt_rank(s.get("Rank"), s.get("TotalRanked"), uitext.current_language())
        self.rank_line = ("#" + rank_txt) if rank_txt and rank_txt[0].isdigit() else rank_txt
        self.rank_width = _rank_width(self.rank_line)
        self.hc_line = f"{uitext.ICON_STAR} {fmt_int(s.get('TotalPoints', 0))} HardcorePoints"
        self.retro_line = f"{uitext.ICON_SPARK} {fmt_int(s.get('TotalTruePoints', 0))} RetroPoints"
        self.sc_line = f"{uitext.ICON_STAR_EMPTY} {fmt_int(s.get('TotalSoftcorePoints', 0))} SoftcorePoints"
        rp = s.get("RichPresenceMsg") or ""
        self.rich_presence = f"{uitext.ICON_PLAY} {rp}" if rp else ""
        desc_fn = cached_translation if cfg.get("translate") else None
        if game:
            self.current_game = game.get("Title") or "?"
            self.game_console = game.get("ConsoleName", "")
            icon = game.get("ImageIcon")
            self.game_icon_url = f"{MEDIA}{icon}" if icon else ""
            prog = features.progress_summary(game, hc)
            self.game_ratio = prog["ratio"]
            self.game_progress = tr("progress", d=prog["done"], t=prog["total"], gp=prog["got_pts"], tp=prog["tot_pts"], p=prog["pct"])
            self.hcsc_line = tr("hcsc", h=prog["n_hc"], s=prog["n_sc"])
            t100 = fmt_duration(median_master(game))
            self.time_line = tr("t100", t=t100) if t100 else ""
            achs = features.achievements_of(game)
            self._ach_index = {str(a.get("ID")): a for a in achs}
            self._rows_all = features.achievement_rows(game, MEDIA, hc, cfg.get("sort", "disp_asc"), _labels(), desc_fn, noted)
            self._rows_all = _with_owned_by(self._rows_all, game, self._ach_index)
            if desc_fn:
                translate_async([a.get("Description", "") for a in achs], self._after_translation)
        else:
            self.current_game = tr("no_game")
            self.game_console = ""
            self.game_icon_url = ""
            self.game_progress = ""
            self.hcsc_line = ""
            self.time_line = ""
            self.game_ratio = 0
            self._rows_all = []
            self._ach_index = {}
        self.paint_session()
        self.apply_filter()
        self.render_duel()
        self.render_group()

    # ---- session summary ------------------------------------------------
    def paint_session(self):
        app = App.get_running_app()
        n, points, duration = app.session.summary(bool(_cfg().get("hc_only")))
        self.session_line = tr("session", n=n, p=points, t=duration)

    def open_profile_page(self):
        """Open the RetroAchievements page of the player in the browser."""
        if self.username:
            App.get_running_app().open_url(user_url(self.username))

    def open_game_page(self):
        """Open the RetroAchievements page of the current game in the browser."""
        game = (self._payload or {}).get("game")
        if game and game.get("ID"):
            App.get_running_app().open_url(game_url(game["ID"]))

    def open_session(self):
        """Window with the achievements unlocked since the app was started, the newest first."""
        app = App.get_running_app()
        items = app.session.unlocks(bool(_cfg().get("hc_only")))
        if not items:
            return
        view = ModalView(size_hint=(0.9, None), height=min(dp(520), Window.height * 0.85), auto_dismiss=True,
                         background="", background_color=tuple(app.c_card))
        outer = BoxLayout(orientation="vertical", padding=dp(10), spacing=dp(8))
        outer.add_widget(TextLabel(text=f"{uitext.ICON_TROPHY}  {tr('session_title')}", bold=True, color=tuple(app.c_accent)))
        scroll = ScrollView(do_scroll_x=False)
        box = BoxLayout(orientation="vertical", spacing=dp(10), size_hint_y=None)
        box.bind(minimum_height=box.setter("height"))
        for i in items:
            hour = time.strftime("%H:%M", time.localtime(i["when"]))
            box.add_widget(TextLabel(text=f"{i['title']}  (+{i['points']})", bold=True))
            box.add_widget(TextLabel(text=f"{hour} • {i['game']} • {'HARDCORE' if i['hc'] else 'softcore'}", font_size=sp(11),
                                     color=tuple(app.c_muted)))
        scroll.add_widget(box)
        outer.add_widget(scroll)
        close = FlatButton(text=tr("back"), size_hint_y=None, height=dp(46))
        close.bind(on_release=lambda _b: view.dismiss())
        outer.add_widget(close)
        view.add_widget(outer)
        view.open()

    def _after_translation(self):
        self.render_all()
        if TRANSLATOR.last_error:
            self.status_text = tr("tr_error", e=TRANSLATOR.last_error)

    def apply_filter(self):
        self.success_rows = features.filter_rows(self._rows_all, self.current_filter, bool(_cfg().get("miss_only")))

    def render_duel(self):
        p = self._payload
        if not p:
            return
        cfg = _cfg()
        friend = str(cfg.get("friend", "")).strip()
        user = (p.get("summary") or {}).get("User") or str(cfg.get("user", ""))
        game, fg = p.get("game"), p.get("friend")
        self.duel_detail = ""
        self.duel_rows = []
        if not friend:
            self.duel_title = tr("duel_empty")
        elif not game:
            self.duel_title = tr("no_game")
        elif fg is None:
            self.duel_title = tr("loading")
        elif fg.get("error"):
            self.duel_title = tr("error", e=fg["error"])
        else:
            desc_fn = cached_translation if cfg.get("translate") else None
            noted = App.get_running_app().notes.ids()
            d = features.compute_duel(game, fg, user, friend, MEDIA, bool(cfg.get("hc_only")), _labels(), desc_fn, noted)
            if d["x"] > d["y"]:
                self.duel_title = tr("duel_lead", n=user, d=d["x"] - d["y"])
            elif d["y"] > d["x"]:
                self.duel_title = tr("duel_lead", n=friend, d=d["y"] - d["x"])
            else:
                self.duel_title = tr("duel_tie", d=d["x"])
            self.duel_detail = f"{user} : {d['x']}/{d['tot']} • {d['pa']} pts      {friend} : {d['y']}/{d['tot']} • {d['pb']} pts"
            rows = d["rows"]
            for r in rows:
                r["side"] = r.pop("state")
            self.duel_rows = rows

    def render_group(self):
        p = self._payload
        cfg = _cfg()
        members = [m for m in cfg.get("group", []) if m]
        self.group_hint = "" if members else tr("g_empty")
        if not p:
            self.group_rows = []
            return
        s = p.get("summary") or {}
        user = s.get("User") or str(cfg.get("user", ""))
        my_pic = s.get("UserPic") or f"/UserPic/{user}.png"
        entries = features.group_entries(user, s, p.get("game"), my_pic, members, self._group_data, bool(cfg.get("hc_only")))
        self.group_rows = features.entry_rows(entries, MEDIA)

    # ---- actions from the UI --------------------------------------------
    def switch_tab(self, name):
        self.current_tab = name
        self.ids.tabs.current = name
        cfg = _cfg()
        cfg["tab"] = name
        save_cfg(cfg)
        if name == "group" and self._payload:
            members = [m for m in cfg.get("group", []) if m]
            if any(m.lower() not in self._group_data for m in members):
                self.refresh(force=True)
            else:
                self.render_group()

    def set_filter(self, name):
        self.current_filter = name
        cfg = _cfg()
        cfg["filter"] = name
        save_cfg(cfg)
        self.apply_filter()

    def toggle_miss(self):
        """'Missable' is an option that combines with the filters All / Locked / Unlocked."""
        cfg = _cfg()
        cfg["miss_only"] = not cfg.get("miss_only", False)
        save_cfg(cfg)
        self.miss_on = bool(cfg["miss_only"])
        self.apply_filter()

    def open_sort_menu(self):
        app = App.get_running_app()
        cur = _cfg().get("sort", "disp_asc")
        view = ModalView(size_hint=(0.9, None), height=min(dp(620), Window.height * 0.88), auto_dismiss=True,
                         background="", background_color=tuple(app.c_card))
        outer = BoxLayout(orientation="vertical", padding=dp(10), spacing=dp(6))
        outer.add_widget(TextLabel(text=f"{uitext.ICON_SORT}  {tr('sort_title')}", bold=True, color=tuple(app.c_accent)))
        scroll = ScrollView(do_scroll_x=False)
        box = BoxLayout(orientation="vertical", spacing=dp(6), size_hint_y=None)
        box.bind(minimum_height=box.setter("height"))
        for sid in uitext.SORT_IDS:
            btn = FlatButton(text=tr("sort_" + sid), active=(sid == cur))
            btn.bind(on_release=lambda _b, s=sid: (view.dismiss(), self.set_sort(s)))
            box.add_widget(btn)
        scroll.add_widget(box)
        outer.add_widget(scroll)
        view.add_widget(outer)
        view.open()

    def set_sort(self, sid):
        cfg = _cfg()
        cfg["sort"] = sid
        save_cfg(cfg)
        self.render_all()

    def toggle_translate(self):
        cfg = _cfg()
        cfg["translate"] = not cfg.get("translate", False)
        save_cfg(cfg)
        self.translate_on = bool(cfg["translate"])
        if self.translate_on:
            _TRIED.clear()
        self.render_all()

    def toggle_hc(self):
        """Hardcore only / all unlocks counted (same switch as the one of the Windows version)."""
        cfg = _cfg()
        cfg["hc_only"] = not cfg.get("hc_only", False)
        save_cfg(cfg)
        self.hc_on = bool(cfg["hc_only"])
        self.render_all()
        self.status_text = tr("hc_on") if self.hc_on else tr("hc_off")

    def open_detail(self, ach_id):
        """Tap on an achievement: open its page (description, personal note, community comments)."""
        try:
            a = self._ach_index.get(str(ach_id))
            if not a:
                self.status_text = f"? {ach_id}"
                return
            self.manager.get_screen("detail").show(a, self.current_game)
            self._from_detail = True
            self.manager.current = "detail"
        except Exception as e:
            Logger.exception("RA: cannot open the achievement page")
            self.status_text = f"{e.__class__.__name__}: {e}"[:90]

    def set_friend(self, name):
        name = (name or "").strip()
        if not name:
            return
        cfg = _cfg()
        cfg["friend"] = name
        save_cfg(cfg)
        if self._payload:
            self._payload["friend"] = None
        self.render_duel()
        self.refresh(force=True)

    def clear_friend(self):
        cfg = _cfg()
        cfg["friend"] = ""
        save_cfg(cfg)
        self.friend_name = ""
        if self._payload:
            self._payload["friend"] = None
        self.render_duel()

    def add_member(self, name):
        name = (name or "").strip()
        cfg = _cfg()
        self.ids.member_input.text = ""
        low = [m.lower() for m in cfg.get("group", [])] + [str(cfg.get("user", "")).lower()]
        if not name or name.lower() in low:
            return
        cfg["group"].append(name)
        save_cfg(cfg)
        self.render_group()
        self.refresh(force=True)

    def remove_member(self, name):
        cfg = _cfg()
        cfg["group"] = [m for m in cfg.get("group", []) if m != name]
        save_cfg(cfg)
        self._group_data.pop(name.lower(), None)
        self.render_group()


# ---------------------------------------------------------------------------
# Achievement page: description, personal note and community comments
# ---------------------------------------------------------------------------
class DetailScreen(Screen):
    game_title = StringProperty("")
    badge_url = StringProperty("")
    ach_title = StringProperty("")
    ach_missable = StringProperty("")
    ach_desc = StringProperty("")
    ach_meta = StringProperty("")
    ach_earned = StringProperty("")
    earned = BooleanProperty(False)
    comments_title = StringProperty("")
    comments_info = StringProperty("")
    note_status = StringProperty("")
    translate_on = BooleanProperty(False)

    def __init__(self, **kw):
        super().__init__(**kw)
        self._gen = 0
        self._desc = ""
        self._items = []         # (CommentItem widget, original text)
        self._ach_id = ""
        self._note_loading = False
        self._note_ev = None

    def show(self, a, game_title=""):
        cfg = _cfg()
        self._gen += 1
        gen = self._gen
        self._items = []
        self.translate_on = bool(cfg.get("translate"))
        self.game_title = str(game_title or "")
        shown = not (cfg.get("hc_only") and not is_hc(a)) and is_any(a)
        name = a.get("BadgeName", "")
        self.badge_url = f"{MEDIA}/Badge/{name}{'' if shown else '_lock'}.png" if name else ""
        self.ach_title = str(a.get("Title", "") or "")
        self.ach_missable = f"{uitext.ICON_WARN} {tr('f_miss')}" if is_missable(a) else ""
        self._desc = str(a.get("Description", "") or "")
        self.ach_desc = self._desc
        self.ach_meta = tr("d_pts_line", p=a.get("Points", 0), r=a.get("TrueRatio", "?"))
        self.earned = bool(is_any(a))
        if self.earned:
            tag = tr("earned_hc") if is_hc(a) else tr("earned_sc")
            self.ach_earned = f"{uitext.ICON_CHECK} {fmt_date(date_of(a))} • {tag}"
        else:
            self.ach_earned = tr("d_not_earned")
        # personal note
        self._ach_id = str(a.get("ID", ""))
        self._note_loading = True
        self.note_status = ""
        if "note_input" in self.ids:
            self.ids.note_input.text = App.get_running_app().notes.get(self._ach_id)
        self._note_loading = False
        # community comments
        self.comments_title = uitext.ICON_CHAT + " " + tr("d_comments")
        self.comments_info = tr("d_loading")
        if "comments_box" in self.ids:
            self.ids.comments_box.clear_widgets()
        self._load_comments(gen, a.get("ID"))
        self._apply_translation(gen)
        if self.translate_on:
            TRANSLATOR.reset_failures()                  # opening a page is a new try for the texts that failed before
            translate_async([self._desc], lambda: self._apply_translation(gen))

    def open_page(self):
        """Open the RetroAchievements page of the achievement in the browser."""
        if self._ach_id:
            App.get_running_app().open_url(achievement_url(self._ach_id))

    # ---- personal note: saved 0.9 s after the last key press, when the field loses focus and when leaving the page
    def note_changed(self):
        if self._note_loading:
            return
        self.note_status = ""
        if self._note_ev is not None:
            self._note_ev.cancel()
        self._note_ev = Clock.schedule_once(lambda dt: self.save_note(), 0.9)

    def note_focus(self, focused):
        if not focused:
            self.save_note()

    def save_note(self):
        if self._note_ev is not None:
            self._note_ev.cancel()
            self._note_ev = None
        if not self._ach_id or "note_input" not in self.ids:
            return
        store = App.get_running_app().notes
        if store.set(self._ach_id, self.ids.note_input.text):
            self.note_status = tr("d_note_saved") if not store.last_error else tr("err_save", e=store.last_error)

    # ---- comments
    def _load_comments(self, gen, ach_id):
        key = str(_cfg().get("key", "")).strip()

        def job():
            err = ""
            total, comments = 0, []
            try:
                total, comments = features.load_comments(call_api, key, ach_id)
            except Exception as e:
                err = friendly_error(e)
            Clock.schedule_once(lambda dt: self._show_comments(gen, total, comments, err))
        threading.Thread(target=job, daemon=True).start()

    def _show_comments(self, gen, total, comments, err):
        if gen != self._gen:
            return
        box = self.ids.comments_box
        box.clear_widgets()
        self._items = []
        if err:
            self.comments_info = tr("error", e=err)
            return
        if not comments:
            self.comments_info = tr("d_nocomments")
            return
        self.comments_info = tr("d_cinfo", n=len(comments), t=total)
        for c in comments:
            item = CommentItem(user_line=f"{c['user']}  •  {fmt_date(c['date'])}", body=c["text"])
            box.add_widget(item)
            self._items.append((item, c["text"]))
        if self.translate_on:
            self._translate_comments(gen)

    def _translate_comments(self, gen):
        self._apply_translation(gen)
        translate_async([t for _w, t in self._items], lambda: self._apply_translation(gen))

    def _apply_translation(self, gen):
        if gen != self._gen:
            return
        on = self.translate_on
        self.ach_desc = cached_translation(self._desc) if on else self._desc
        for w, orig in self._items:
            w.body = cached_translation(orig) if on else orig
        if on and TRANSLATOR.last_error:
            self.comments_info = tr("tr_error", e=TRANSLATOR.last_error)

    def toggle_translate(self):
        cfg = _cfg()
        cfg["translate"] = not cfg.get("translate", False)
        save_cfg(cfg)
        self.translate_on = bool(cfg["translate"])
        if self.translate_on:
            _TRIED.clear()
            translate_async([self._desc], lambda: self._apply_translation(self._gen))
            self._translate_comments(self._gen)
        else:
            self._apply_translation(self._gen)

    def go_back(self):
        self.save_note()
        self.manager.current = "profile"


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------
class SettingsScreen(Screen):
    username = StringProperty("")
    api_key = StringProperty("")
    notify_on = BooleanProperty(True)
    glass_on = BooleanProperty(False)
    update_start_on = BooleanProperty(False)
    ui_lang_values = ListProperty([])
    tr_lang_values = ListProperty([])
    skin_values = ListProperty([])
    tr_order = ListProperty([])             # the translation services, in the order chosen by the user
    deepl_key = StringProperty("")
    libre_url = StringProperty("")
    libre_key = StringProperty("")
    libre_insecure = BooleanProperty(False)
    tr_test_msg = StringProperty("")
    ui_lang_text = StringProperty("")
    tr_lang_text = StringProperty("")
    skin_text = StringProperty("")
    skin_msg = StringProperty("")
    notes_msg = StringProperty("")
    params_msg = StringProperty("")
    all_msg = StringProperty("")
    _next_msg = ""                                   # shown when the page opens (after an import of the settings)
    update_msg = StringProperty("")
    update_url = StringProperty("")
    update_version = StringProperty("")
    data_info = StringProperty("")

    def on_enter(self):
        app = App.get_running_app()
        cfg = app.cfg
        auto = tr("s_auto")
        self.username = str(cfg.get("user", ""))
        self.api_key = str(cfg.get("key", ""))
        self.notify_on = bool(cfg.get("notify", True))
        self.glass_on = bool(cfg.get("glass"))
        self.update_start_on = bool(cfg.get("update_start"))
        self.ui_lang_values = [auto] + [n for _c, n in uitext.UI_LANGS]
        self.tr_lang_values = [auto] + [n for _c, n in uitext.TR_LANGS]
        self.skin_values = [s["name"] for s in app.skins]
        self.tr_order = translator.effective_order(cfg)
        self.draw_order()
        self.deepl_key = str(cfg.get("deepl_key", ""))
        self.libre_url = str(cfg.get("libre_url", ""))
        self.libre_key = str(cfg.get("libre_key", ""))
        self.libre_insecure = bool(cfg.get("libre_insecure", False))
        self.ai_entries = [dict(e) for e in translator.ai_entries(cfg)] or [{"url": "", "model": "", "key": ""}]
        self.draw_ai()
        self.tr_test_msg = ""
        ui = cfg.get("ui_lang", "auto")
        lg = cfg.get("lang", "auto")
        self.ui_lang_text = auto if ui == "auto" else (uitext.lang_label(uitext.UI_LANGS, ui) or auto)
        self.tr_lang_text = auto if lg == "auto" else (uitext.lang_label(uitext.TR_LANGS, lg) or auto)
        self.skin_text = next((s["name"] for s in app.skins if s["id"] == cfg.get("skin", "default")), app.skins[0]["name"])
        self.notes_msg = ""
        self.params_msg = ""
        self.all_msg, self._next_msg = self._next_msg, ""
        self.skin_msg = ""
        self.data_info = f"{tr('s_data_dir')}: {app.user_data_dir}"

    # ---- imported skins (their files are read, never executed: userskins.py) --
    def import_skin(self):
        androidutil.read_skin_text(self._after_skin)

    def _after_skin(self, status, text):
        if status == "cancel":
            return
        if status == "error":
            self.skin_msg = tr("error", e=text)
            return
        app = App.get_running_app()
        try:
            done = userskins.install_all(text, app.user_skins_dir, tr("s_skin_custom"))
        except ValueError:
            self.skin_msg = tr("s_skin_bad")
            return
        except OSError as e:
            self.skin_msg = tr("error", e=e)
            return
        name = self._show_skins(done[0][0])
        self.skin_msg = tr("s_skin_ok", n=name) if len(done) == 1 else tr("s_skins_imported", n=len(done))

    def _show_skins(self, selected):
        """Read the list of skins again and select the skin `selected` (an identifier); returns its name."""
        app = App.get_running_app()
        app.load_skins()
        entry = next((s for s in app.skins if s["id"] == selected),
                     next((s for s in app.skins if s["id"] == "default"), app.skins[0]))
        self.skin_values = [s["name"] for s in app.skins]
        self.skin_text = entry["name"]
        if "skin_spinner" in self.ids:
            self.ids.skin_spinner.text = entry["name"]
        return entry["name"]

    def pick_export(self):
        self._pick_skins(tr("s_skin_pick_export"), tr("btn_export"), self.export_skins)

    def pick_delete(self):
        self._pick_skins(tr("s_skin_pick_delete"), tr("btn_delete"), self.ask_delete_skins)

    def _pick_skins(self, title, action, done):
        """The list of the imported skins (see _pick)."""
        app = App.get_running_app()
        items = [(s["id"], s["name"]) for s in app.skins if s["id"].startswith(userskins.PREFIX)]
        if not items:
            self.skin_msg = tr("s_skin_none")
            return
        self._pick(title, items, action, done)

    def _pick(self, title, items, action, done):
        """Window with a list of `items` [(identifier, text)]: `done(chosen items)` is called with the selected ones."""
        app = App.get_running_app()
        view = ModalView(size_hint=(0.92, None), height=min(dp(520), Window.height * 0.85), auto_dismiss=True,
                         background="", background_color=tuple(app.c_card))
        outer = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(8))
        outer.add_widget(TextLabel(text=title, bold=True, color=tuple(app.c_accent)))
        scroll = ScrollView(do_scroll_x=False)
        box = BoxLayout(orientation="vertical", spacing=dp(6), size_hint_y=None)
        box.bind(minimum_height=box.setter("height"))
        rows = []
        for ident, name in items:
            row = FlatButton(text=name, height=dp(46), shorten=True, shorten_from="right", halign="center")
            row.bind(width=lambda b, width: setattr(b, "text_size", (width - dp(20), None)))
            row.bind(on_release=lambda b: setattr(b, "active", not b.active))     # a tap selects / unselects
            rows.append((row, ident, name))
            box.add_widget(row)
        scroll.add_widget(box)
        outer.add_widget(scroll)
        select_all = FlatButton(text=tr("s_skin_all"), height=dp(44))
        select_all.bind(on_release=lambda _b: [setattr(r, "active", True) for r, _i, _n in rows])
        outer.add_widget(select_all)
        foot = BoxLayout(size_hint_y=None, height=dp(46), spacing=dp(10))
        cancel = FlatButton(text=tr("btn_cancel"), height=dp(46))
        cancel.bind(on_release=lambda _b: view.dismiss())
        ok = FlatButton(text=action, height=dp(46))

        def confirm(_button):
            chosen = [(ident, name) for row, ident, name in rows if row.active]
            if chosen:
                view.dismiss()
                done(chosen)
        ok.bind(on_release=confirm)
        foot.add_widget(cancel)
        foot.add_widget(ok)
        outer.add_widget(foot)
        view.add_widget(outer)
        view.open()

    def export_skins(self, chosen):
        """One skin: a skin file. Several: one file that holds them all, which "Import a skin" reads back."""
        app = App.get_running_app()
        loaded = [(ident, userskins.load(app.user_skins_dir, ident)) for ident, _name in chosen]
        loaded = [(ident, values) for ident, values in loaded if values]
        if not loaded:
            return
        if len(loaded) == 1:
            filename, text = userskins.file_name(loaded[0][0]), userskins.export_text(loaded[0][1])
        else:
            filename, text = "ra_companion_skins.py", userskins.bundle_text([values for _i, values in loaded])
        androidutil.save_skin_text(filename, text, lambda status, info: self._after_skin_export(status, info, len(loaded)))

    def _after_skin_export(self, status, info, count):
        if status == "cancel":
            return
        if status == "error":
            self.skin_msg = tr("error", e=info)
        else:
            self.skin_msg = tr("s_skins_exported", n=count)

    def ask_delete_skins(self, chosen):
        """Confirmation window before the chosen skins are deleted."""
        names = "\n".join(name for _ident, name in chosen)
        self.confirm(tr("s_skin_confirm_n", n=len(chosen), names=names), tr("btn_delete"),
                     lambda: self.delete_skins([ident for ident, _name in chosen]))

    def confirm(self, message, action, done):
        """Window with `message` and the buttons "Cancel" and `action`; `done()` is called when `action` is tapped."""
        self.choose(message, [(action, done)])

    def choose(self, message, actions, cancel_text=None):
        """Window with `message`, a button per action [(text, function)] (the first one highlighted) and "Cancel" (or
        `cancel_text`)."""
        app = App.get_running_app()
        view = ModalView(size_hint=(0.9, None), height=min(dp(420), Window.height * 0.8), auto_dismiss=True, background="",
                         background_color=tuple(app.c_card))
        outer = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(10))
        scroll = ScrollView(do_scroll_x=False)
        scroll.add_widget(TextLabel(text=message, bold=True))
        outer.add_widget(scroll)
        # one action: side by side with "Cancel"; several, or a `cancel_text`: one above the other, their texts are longer
        single = len(actions) == 1 and not cancel_text
        row = BoxLayout(orientation="horizontal" if single else "vertical", size_hint_y=None, spacing=dp(10),
                        height=dp(46) if single else len(actions) * dp(54) + dp(46))
        cancel = FlatButton(text=cancel_text or tr("btn_cancel"), height=dp(46))
        cancel.bind(on_release=lambda _b: view.dismiss())
        if single:
            row.add_widget(cancel)
        for i, (text, done) in enumerate(actions):
            ok = FlatButton(text=text, height=dp(46), active=i == 0)
            ok.bind(on_release=lambda _b, done=done: (view.dismiss(), done()))
            row.add_widget(ok)
        if not single:
            row.add_widget(cancel)
            view.height = min(dp(480), Window.height * 0.85)
        outer.add_widget(row)
        view.add_widget(outer)
        view.open()
        return view

    def delete_skins(self, idents):
        app = App.get_running_app()
        selected = next((s["id"] for s in app.skins if s["name"] == self.ids.skin_spinner.text), "default")
        count, error = 0, None
        try:
            for ident in idents:
                count += userskins.remove(app.user_skins_dir, ident)
        except OSError as e:
            error = e
        if app.cfg.get("skin") in idents:                # the skin in use: back to the default one at once
            app.load_skins()
            app.set_skin("default")
            save_cfg(app.cfg)
        self._show_skins(app.cfg.get("skin", "default") if selected in idents else selected)
        self.skin_msg = tr("error", e=error) if error else tr("s_skins_deleted", n=count)

    # ---- settings file: every setting but the skin (settings_io.py) -----
    def export_settings(self):
        """The file holds the keys: a warning is shown first."""
        self.confirm(tr("s_params_warn"), tr("btn_export"), self._export_settings)

    def _export_settings(self):
        text = settings_io.export_text(App.get_running_app().cfg)
        androidutil.save_file_text("ra_companion_settings.json", text, self._after_settings_export)

    def _after_settings_export(self, status, info):
        if status == "cancel":
            return
        if status == "error":
            self.params_msg = tr("error", e=info)
        else:
            self.params_msg = tr("s_params_exported")

    def import_settings(self):
        androidutil.load_file_text(self._after_settings_text, "ra_companion_settings.json")

    def _after_settings_text(self, status, text):
        if status == "cancel":
            return
        if status == "error":
            self.params_msg = tr("error", e=text)
            return
        try:
            values = settings_io.parse(text)
        except ValueError:
            self.params_msg = tr("s_params_bad")
            return
        self.confirm(tr("s_params_replace"), tr("btn_import"),
                     lambda: self.apply_settings(lambda cfg: cfg.update(values), "s_params_imported"))

    def delete_settings(self):
        """Put the settings back to their default values, keeping the account or not (asked)."""
        self.choose(tr("s_params_reset"), [(tr("s_params_keep"), lambda: self.reset_settings(True)),
                                           (tr("s_params_all"), lambda: self.reset_settings(False))])

    def reset_settings(self, keep_account):
        defaults = dict(CFG_DEFAULTS, user="", key="")
        self.apply_settings(lambda cfg: settings_io.reset(cfg, defaults, keep_account), "s_params_reset_done")

    def apply_settings(self, change, message, **values):
        """Change the settings with `change(configuration)` and use them at once; the screens are made again so that they
        show the new values, then the text `message` (a key, with its `values`) is shown in the new language."""
        app = App.get_running_app()
        old_account = (app.cfg.get("user"), app.cfg.get("key"))
        change(app.cfg)
        saved = save_cfg(app.cfg)
        TRANSLATOR.configure_from(app.cfg)
        TRANSLATOR.reset_failures()
        if (app.cfg.get("user"), app.cfg.get("key")) != old_account:
            app.session = Session()
        app.tracker.reset()
        if app.cfg.get("notify"):
            notify.request_permission()
        app.set_glass(app.cfg.get("glass"))
        app.apply_language()
        app.rebuild_ui()
        page = app.root.get_screen("settings")
        page._next_msg = tr(message, **values) if saved else tr("err_save", e=app.save_error)[:120]
        app.root.current = "settings"

    # ---- everything: settings, theme, imported skins and notes (backup_io.py)
    def export_all(self):
        """The file holds the keys: a warning is shown first."""
        self.confirm(tr("s_all_warn"), tr("btn_export"), self._export_all)

    def _export_all(self):
        app = App.get_running_app()
        text = backup_io.export_text(app.cfg, app.notes.data,
                                     [values for _i, values, _p in userskins.listing(app.user_skins_dir)])
        androidutil.save_file_text("ra_companion_backup.json", text, self._after_all_export)

    def _after_all_export(self, status, info):
        if status == "cancel":
            return
        if status == "error":
            self.all_msg = tr("error", e=info)
        else:
            self.all_msg = tr("s_all_exported")

    def import_all(self):
        androidutil.load_file_text(self._after_all_text, "ra_companion_backup.json")

    def _after_all_text(self, status, text):
        if status == "cancel":
            return
        if status == "error":
            self.all_msg = tr("error", e=text)
            return
        try:
            data = backup_io.parse(text)
        except ValueError:
            self.all_msg = tr("s_all_bad")
            return
        self.confirm(tr("s_all_replace"), tr("btn_import"), lambda: self.apply_backup(data))

    def apply_backup(self, data):
        """Settings and theme are replaced, skins added, notes merged."""
        app = App.get_running_app()
        try:
            installed = backup_io.install_skins(data["skins"], app.user_skins_dir, tr("s_skin_custom"))
        except OSError as e:
            self.all_msg = tr("error", e=e)
            return
        added, merged, _same = app.notes.merge(data["notes"])
        page = app.root.get_screen("detail")
        if page._ach_id in data["notes"] and "note_input" in page.ids:     # its page must not save the old text again
            page._note_loading = True
            page.ids.note_input.text = app.notes.get(page._ach_id)
            page._note_loading = False
        app.load_skins()
        theme = data["skin"] if any(s["id"] == data["skin"] for s in app.skins) else app.cfg.get("skin", "default")
        app.set_skin(theme)
        self.apply_settings(lambda cfg: cfg.update(data["settings"]), "s_all_imported", s=len(installed), a=added, m=merged)

    def delete_all(self):
        """Settings (account included) and theme back to default, imported skins and notes deleted, after a confirmation."""
        self.confirm(tr("s_all_reset"), tr("btn_delete"), self.erase_all)

    def erase_all(self):
        app = App.get_running_app()
        try:
            for ident, _values, _path in userskins.listing(app.user_skins_dir):
                userskins.remove(app.user_skins_dir, ident)
        except OSError as e:
            self.all_msg = tr("error", e=e)
            return
        page = app.root.get_screen("detail")
        if "note_input" in page.ids:                      # its page must not save its note again
            page._note_loading = True
            page.ids.note_input.text = ""
            page._note_loading = False
        for ident in list(app.notes.data):
            app.notes.set(ident, "")
        app.load_skins()
        app.set_skin("default")
        defaults = dict(CFG_DEFAULTS, user="", key="")
        self.apply_settings(lambda cfg: settings_io.reset(cfg, defaults, keep_account=False), "s_all_deleted")

    # ---- update check: looks for an .apk in the GitHub releases of appinfo.UPDATE_REPO
    def check_update(self):
        if getattr(self, "_upd_busy", False):
            return
        self._upd_busy = True
        self.update_url = ""
        self.update_msg = tr("upd_checking")

        def job():
            url, version = "", ""
            try:
                res = updater.check(appinfo.UPDATE_REPO, appinfo.__version__, ext=package_ext())
                if res["status"] == "newer":
                    msg, url, version = tr("upd_available", v=res["version"]), res["url"], res["version"]
                elif res["status"] == "uptodate":
                    msg = tr("upd_uptodate", v=appinfo.__version__)
                else:
                    msg = tr("upd_noapk")
            except Exception as e:
                msg = tr("upd_error", e=updater.describe(e))
            Clock.schedule_once(lambda dt: self._update_done(msg, url, version))
        threading.Thread(target=job, daemon=True).start()

    def _update_done(self, msg, url, version):
        self._upd_busy = False
        self.update_msg, self.update_url, self.update_version = msg, url, version

    def open_patch_notes(self):
        PatchNotes().open()

    def download_update(self):
        """Opens the .apk address: the browser downloads it and Android offers to install it."""
        if self.update_url:
            App.get_running_app().open_url(self.update_url)

    def test_notification(self):
        notify.request_permission()
        UnlockBanner(tr("toast"), tr("notif_test")).show()
        notify.send(tr("toast"), tr("notif_test"), 1, tr("notif_channel"), tr("notif_channel_desc"), delay=5)

    # ---- personal notes: export / import (same JSON format as the Windows version, so the file works on both)
    def delete_notes(self):
        """Delete the personal notes chosen in a list, after a confirmation."""
        app = App.get_running_app()
        known = self.manager.get_screen("profile")._ach_index
        titles = {ident: str(a.get("Title") or "") for ident, a in known.items()}
        items = notes_io.entries(app.notes.data, titles, 40)
        if not items:
            self.notes_msg = tr("n_none")
            return
        self._pick(tr("n_delete_pick"), items, tr("btn_delete"), self.ask_delete_notes)

    def ask_delete_notes(self, chosen):
        self.confirm(tr("n_delete_confirm", n=len(chosen)), tr("btn_delete"),
                     lambda: self.remove_notes([ident for ident, _text in chosen]))

    def remove_notes(self, idents):
        app = App.get_running_app()
        page = self.manager.get_screen("detail")
        if page._ach_id in idents and "note_input" in page.ids:      # its page must not save the old text again
            page._note_loading = True
            page.ids.note_input.text = ""
            page._note_loading = False
        for ident in idents:
            app.notes.set(ident, "")
        self.notes_msg = tr("n_deleted", n=len(idents)) if not app.notes.last_error else tr("err_save", e=app.notes.last_error)
        self.manager.get_screen("profile").render_all()

    def export_notes(self):
        store = App.get_running_app().notes
        count = len(store.ids())
        if not count:
            self.notes_msg = tr("n_export_none")
            return
        androidutil.save_file_text("ra_companion_notes.json", store.export_text(),
                                   lambda status, info: self._after_export(status, info, count))

    def _after_export(self, status, info, count):
        if status == "ok":
            self.notes_msg = tr("n_export_ok", n=count)
        elif status == "error":
            self.notes_msg = tr("error", e=info)
        else:
            self.notes_msg = ""

    def import_notes(self):
        androidutil.load_file_text(self._after_import, "ra_companion_notes.json")

    def _after_import(self, status, text):
        if status == "cancel":
            return
        if status == "error":
            self.notes_msg = tr("error", e=text)
            return
        try:
            notes = features.parse_notes(text)
        except ValueError:
            self.notes_msg = tr("n_import_bad")
            return
        added, merged, unchanged = App.get_running_app().notes.merge(notes)
        self.notes_msg = tr("n_import_ok", a=added, m=merged, u=unchanged)
        self.manager.get_screen("profile").render_all()

    def draw_order(self):
        """Rows "1. DeepL  [up] [down]" of the services: the buttons change the order of use."""
        box = self.ids.tr_order_box
        box.clear_widgets()
        app = App.get_running_app()
        for i, sid in enumerate(self.tr_order):
            row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(6))
            label = Label(text=f"{i + 1}. {service_label(sid)}", color=tuple(app.c_text), font_size=sp(14), halign="left",
                          valign="middle")
            label.bind(size=lambda w, s: setattr(w, "text_size", s))
            row.add_widget(label)
            for sym, step in (("↑", -1), ("↓", 1)):
                b = FlatButton(text=sym, size_hint=(None, 1), width=dp(52))
                b.bind(on_release=lambda _b, i=i, s=step: self.move_service(i, s))
                row.add_widget(b)
            box.add_widget(row)

    def move_service(self, i, step):
        j = i + step
        if 0 <= j < len(self.tr_order):
            order = list(self.tr_order)
            order[i], order[j] = order[j], order[i]
            self.tr_order = order
            self.draw_order()

    def draw_ai(self):
        """One block (address, model, key) for each AI service: if one stops answering, the next one takes over."""
        box = self.ids.ai_box
        box.clear_widgets()
        for i, e in enumerate(self.ai_entries):
            head = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(6))
            title = Label(text=tr("s_ai_title", n=i + 1), color=tuple(App.get_running_app().c_accent), bold=True,
                          font_size=sp(13), halign="left", valign="middle")
            title.bind(size=lambda w, s: setattr(w, "text_size", s))
            head.add_widget(title)
            rm = FlatButton(text="✕", size_hint=(None, 1), width=dp(52))
            rm.bind(on_release=lambda _b, i=i: self.remove_ai(i))
            head.add_widget(rm)
            box.add_widget(head)
            for key, label, secret in (("url", "s_ai_url", False), ("model", "s_ai_model", False), ("key", "s_ai_key", True)):
                box.add_widget(TextLabel(text=tr(label), font_size=sp(12), color=tuple(App.get_running_app().c_muted)))
                field = DarkInput(text=e[key], password=secret)
                field.bind(text=lambda w, v, e=e, key=key: e.__setitem__(key, v))
                box.add_widget(field)

    def add_ai(self):
        self.ai_entries.append({"url": "", "model": "", "key": ""})
        self.draw_ai()

    def remove_ai(self, i):
        if 0 <= i < len(self.ai_entries):
            del self.ai_entries[i]
            self.draw_ai()

    def test_translation(self, deepl_key, libre_url, libre_key, libre_insecure):
        """Try every translation service with the values typed here (not saved yet) and show the result of each one."""
        if getattr(self, "_tr_test_busy", False):
            return
        self._tr_test_busy = True
        self.tr_test_msg = tr("s_tr_testing")
        probe = translator.Translator()
        probe.configure("auto", deepl_key, libre_url, libre_key, libre_insecure, ai_list=[dict(e) for e in self.ai_entries])

        def job():
            try:
                msg = "\n".join((f"{translator.service_title(n)}: OK ({out})") if ok else f"{translator.service_title(n)}: {out}"
                                for n, ok, out in probe.test())
            except Exception as e:
                msg = str(e)[:120]

            def done(dt):
                self._tr_test_busy = False
                self.tr_test_msg = msg
            Clock.schedule_once(done)
        threading.Thread(target=job, daemon=True).start()

    def clear_translation_cache(self):
        """Forget every translation (memory and file) so that the texts are translated again with the current service."""
        n = TRANSLATOR.clear_cache()
        self.tr_test_msg = tr("s_cache_cleared", n=n)
        try:
            self.manager.get_screen("profile").render_all()      # the visible descriptions are translated again
        except Exception:
            Logger.exception("RA: cannot refresh the screen after clearing the translation cache")

    def save_settings(self, username, api_key, notify_on, ui_label, tr_label, skin_label,
                      deepl_key="", libre_url="", libre_key="", libre_insecure=False, glass=False,
                      update_start=False):
        app = App.get_running_app()
        cfg = app.cfg
        old_account = (cfg.get("user"), cfg.get("key"))
        old_ui = cfg.get("ui_lang", "auto")
        cfg["user"] = username.strip()
        cfg["key"] = api_key.strip()
        cfg["notify"] = bool(notify_on)
        cfg["glass"] = bool(glass)
        cfg["update_start"] = bool(update_start)
        app.set_glass(cfg["glass"])
        cfg["tr_service"] = "auto"
        cfg["tr_order"] = list(self.tr_order)
        cfg["deepl_key"] = deepl_key.strip()
        cfg["libre_url"] = libre_url.strip()
        cfg["libre_key"] = libre_key.strip()
        cfg["libre_insecure"] = bool(libre_insecure)
        cfg["ai_services"] = [{k: v.strip() for k, v in e.items()} for e in self.ai_entries if e["url"].strip() or e["model"].strip()
                              or e["key"].strip()]
        cfg["ai_url"] = cfg["ai_key"] = cfg["ai_model"] = ""        # the older single AI service: replaced by the list
        TRANSLATOR.configure_from(cfg)
        TRANSLATOR.reset_failures()                  # texts that failed with the old service are tried again
        cfg["ui_lang"] = "auto" if ui_label == tr("s_auto") else uitext.lang_code(uitext.UI_LANGS, ui_label)
        cfg["lang"] = "auto" if tr_label == tr("s_auto") else uitext.lang_code(uitext.TR_LANGS, tr_label)
        app.set_skin(next((s["id"] for s in app.skins if s["name"] == skin_label), "default"))
        saved = save_cfg(cfg)
        if notify_on:
            notify.request_permission()
        account_changed = (cfg.get("user"), cfg.get("key")) != old_account
        if account_changed:
            app.session = Session()
        if cfg["ui_lang"] != old_ui:
            app.apply_language()
            if account_changed:
                app.tracker.reset()
            app.rebuild_ui()
        else:
            if account_changed:
                self.manager.get_screen("profile").reset_game_state()
            self.manager.current = "profile"
        if not saved:
            app.root.get_screen("profile").status_text = tr("err_save", e=app.save_error)[:120]


# ---------------------------------------------------------------------------
# Game search
# ---------------------------------------------------------------------------
class SearchScreen(Screen):
    status = StringProperty("")
    results = ListProperty([])
    console_values = ListProperty([])
    all_label = StringProperty("")
    mode = StringProperty("search")             # tab shown: "search", "recent" or "want"

    def __init__(self, **kw):
        super().__init__(**kw)
        self._search_ev = None
        self._indexing = False
        self._loading_consoles = False
        self._lists = {}                        # "recent" / "want" -> games, loaded once per visit of the page
        self._visit = 0

    def on_kv_post(self, base_widget):
        # the two search forms: the one of the tab shown is in the page, the other one is kept here
        self._form = self.ids.search_form.__self__
        self._filter = self.ids.list_query.__self__

    def _index(self):
        return App.get_running_app().games_index

    def on_enter(self):
        self._visit += 1
        self._lists = {}
        self.all_label = tr("se_all")
        self._fill_consoles()
        if not self._index().consoles_fresh():
            self._load_consoles()
        self.set_mode("search")

    # ---- tabs ------------------------------------------------------------
    def set_mode(self, mode):
        self.mode = mode
        self._filter.text = ""
        self._show_form(mode == "search")
        if mode == "search":
            self.status = ""
            self.results = []
            self.run_search()
        elif mode in self._lists:
            self._show_list(mode)
        else:
            self._load_list(mode)

    def _show_form(self, search):
        """Console and name fields in the "Search" tab, the search field of the list in the two others."""
        layout = self.ids.search_layout
        shown, hidden = (self._form, self._filter) if search else (self._filter, self._form)
        if hidden.parent is not None:
            hidden.parent.remove_widget(hidden)
        if shown.parent is None:
            # just under the tabs (the children of a layout are listed from the bottom to the top)
            layout.add_widget(shown, index=layout.children.index(self.ids.search_tabs))

    def filter_changed(self):
        if self.mode in self._lists:
            self._show_list(self.mode)

    def _load_list(self, mode):
        self.results = []
        self.status = tr("se_loading")
        cfg = _cfg()
        user, key = str(cfg.get("user", "")).strip(), str(cfg.get("key", "")).strip()
        if not user or not key:
            self.status = tr("need_cfg")
            return
        visit, hc_only = self._visit, bool(cfg.get("hc_only"))

        def job():
            games, msg = None, ""
            try:
                if mode == "recent":
                    games = recent_games(call_api("API_GetUserRecentlyPlayedGames.php", key, u=user, c=50), hc_only)
                else:
                    games = want_games(call_api("API_GetUserWantToPlayList.php", key, u=user, c=500))
            except Exception as e:
                msg = friendly_error(e)
            Clock.schedule_once(lambda dt: self._list_loaded(visit, mode, games, msg))
        threading.Thread(target=job, daemon=True).start()

    def _list_loaded(self, visit, mode, games, msg):
        if visit != self._visit:
            return
        if games is not None:
            self._lists[mode] = games
        if self.mode != mode:
            return
        if games is None:
            self.status = tr("error", e=msg)
        else:
            self._show_list(mode)

    def _show_list(self, mode):
        games = filter_games(self._lists[mode], self._filter.text)
        self.results = [{
            "title": g["title"],
            "subtitle": (f"{g['console']} • " if g["console"] else "")
            + (tr("se_progress", d=g["done"], t=g["total"]) if mode == "recent" else tr("se_ach", n=g["total"])),
            "game_id": str(g["game_id"]),
        } for g in games]
        empty = tr("se_none" if self._lists[mode] else "se_recent_none" if mode == "recent" else "se_want_none")
        self.status = tr("se_results", n=len(games)) if games else empty

    def _fill_consoles(self):
        self.console_values = [self.all_label] + [name for _cid, name in self._index().console_list()]

    def _load_consoles(self):
        key = str(_cfg().get("key", "")).strip()
        if self._loading_consoles or not key:
            return
        self._loading_consoles = True

        def job():
            msg = ""
            try:
                cons = call_api("API_GetConsoleIDs.php", key, a=1, g=1)
                if isinstance(cons, list):
                    self._index().set_consoles(cons)
            except Exception as e:
                msg = friendly_error(e)
            Clock.schedule_once(lambda dt: self._consoles_loaded(msg))
        threading.Thread(target=job, daemon=True).start()

    def _consoles_loaded(self, msg):
        self._loading_consoles = False
        if msg:
            if self.mode == "search":
                self.status = msg
            return
        self._fill_consoles()
        self.run_search()

    def schedule_search(self):
        """Wait 0.3 s after the last key press before searching."""
        if self._search_ev is not None:
            self._search_ev.cancel()
        self._search_ev = Clock.schedule_once(lambda dt: self.run_search(), 0.3)

    def _selected_cids(self, label):
        consoles = self._index().console_list()
        for cid, name in consoles:
            if name == label:
                return [cid]
        return [cid for cid, _name in consoles]

    def run_search(self):
        if "query" not in self.ids or self.mode != "search":
            return
        query = self.ids.query.text
        cids = self._selected_cids(self.ids.console_spinner.text)
        idx = self._index()
        if len(norm(query.strip())) >= 2:
            missing = [c for c in cids if not idx.is_fresh(c)]
            if missing:
                self._index_missing(missing)
        self._show_results(idx.search(query, cids), query)

    def _show_results(self, found, query):
        self.results = [{
            "title": r["title"],
            "subtitle": (f"{r['console']} • " if r["console"] else "") + (tr("se_ach", n=r["count"]) if r["count"] else ""),
            "game_id": str(r["game_id"]),
        } for r in found]
        if self._indexing:
            return
        if found:
            self.status = tr("se_results", n=len(found))
        elif len(norm(query.strip())) >= 2:
            self.status = tr("se_none")
        else:
            self.status = ""

    def _index_missing(self, cids):
        key = str(_cfg().get("key", "")).strip()
        if self._indexing or not cids or not key:
            return
        self._indexing = True
        total = len(cids)

        def job():
            try:
                for i, cid in enumerate(cids, 1):
                    Clock.schedule_once(lambda dt, i=i: self._set_status(tr("se_index", i=i, n=total)))
                    try:
                        games = call_api("API_GetGameList.php", key, i=cid, f=1)
                        if isinstance(games, list):
                            self._index().set_games(cid, games)
                    except Exception:
                        pass
                    Clock.schedule_once(lambda dt: self._refresh_results())
                    time.sleep(0.25)
                self._index().save()
            finally:
                Clock.schedule_once(lambda dt: self._index_done())
        threading.Thread(target=job, daemon=True).start()

    def _set_status(self, text):
        if self.mode == "search":
            self.status = text

    def _refresh_results(self):
        if "query" in self.ids and self.mode == "search":
            query = self.ids.query.text
            self._show_results(self._index().search(query, self._selected_cids(self.ids.console_spinner.text)), query)

    def _index_done(self):
        self._indexing = False
        self._refresh_results()

    def follow(self, game_id):
        cfg = _cfg()
        cfg["auto"] = False
        cfg["game_id"] = str(game_id)
        save_cfg(cfg)
        self.manager.get_screen("profile").reset_game_state()
        self.manager.current = "profile"

    def follow_auto(self):
        cfg = _cfg()
        cfg["auto"] = True
        cfg["game_id"] = ""
        save_cfg(cfg)
        self.manager.get_screen("profile").reset_game_state()
        self.manager.current = "profile"

    def go_back(self):
        self.manager.current = "profile"


Builder.load_file(os.path.join(BASE, "main.kv"))

class UnlockBanner(BoxLayout):
    """In-app banner with the layout of the Windows toast: badge, header, title, description, points.
    Up to 4 are stacked from the top of the screen, each one stays 7 s, a tap closes it."""
    _active = []
    MAX_SHOWN = 4

    def __init__(self, header, title, desc="", pts="", badge="", friend=False, **kw):
        super().__init__(orientation="horizontal", size_hint=(None, None),
                         padding=dp(12), spacing=dp(12), **kw)
        app = App.get_running_app()
        self._gone = False
        self._ev = None
        edge = app.c_info if friend else app.c_accent

        width = min(Window.width - dp(24), dp(520))
        text_w = width - dp(24) - dp(6) - ((dp(52) + dp(12)) if badge else 0)

        def fit(text, size, bold, max_lines):
            """Height and number of lines the text really needs at this width (capped at max_lines)."""
            one = CoreLabel(text="Ag", font_size=sp(size), bold=bold)
            one.refresh()
            line_h = one.texture.height
            full = CoreLabel(text=text, font_size=sp(size), bold=bold, text_size=(text_w, None))
            full.refresh()
            lines = max(1, min(max_lines, round(full.texture.height / line_h)))
            return lines * line_h + dp(4), lines

        specs = [(header, 12, True, edge, 1), (title, 15, True, app.c_text, 2)]
        if desc:
            specs.append((desc, 12, False, app.c_muted, 5))
        if pts:
            specs.append((pts, 13, True, app.c_success, 1))
        rows = []
        for text, size, bold, color, max_lines in specs:
            height, lines = fit(text, size, bold, max_lines)
            rows.append((text, size, bold, color, height, lines))

        col = BoxLayout(orientation="vertical", spacing=dp(1), size_hint=(1, None))
        for text, size, bold, color, height, lines in rows:
            lbl = Label(text=text, font_size=sp(size), bold=bold, color=color, halign="left", valign="middle",
                        size_hint_y=None, height=height, max_lines=lines)
            lbl.bind(size=lambda w, s: setattr(w, "text_size", s))
            col.add_widget(lbl)
        col.height = sum(r[4] for r in rows) + dp(1) * (len(rows) - 1)

        self.width = width
        self.height = max(col.height, dp(52)) + dp(24)
        self.x = (Window.width - self.width) / 2
        self.top = Window.height + self.height                       # starts above the screen

        with self.canvas.before:
            Color(*edge)
            self.edge = RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(16)])
            Color(*app.c_card)
            self.fill = RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(14)])
        self.bind(pos=self._sync, size=self._sync)

        if badge:
            holder = AnchorLayout(anchor_x="center", anchor_y="center", size_hint=(None, 1), width=dp(52))
            holder.add_widget(Pic(url=badge, size_hint=(None, None), size=(dp(52), dp(52))))
            self.add_widget(holder)
        text_holder = AnchorLayout(anchor_x="left", anchor_y="center")
        text_holder.add_widget(col)
        self.add_widget(text_holder)

    def _sync(self, *_):
        self.edge.pos, self.edge.size = self.pos, self.size
        self.fill.pos = (self.x + dp(2), self.y + dp(2))
        self.fill.size = (self.width - dp(4), self.height - dp(4))

    @classmethod
    def _restack(cls):
        app = App.get_running_app()
        y = Window.height - max(getattr(app, "safe_top", 0), dp(24)) - dp(8)
        for b in cls._active:
            Animation.cancel_all(b, "top")
            Animation(top=y, d=0.25, t="out_cubic").start(b)
            y -= b.height + dp(8)

    def show(self, duration=7.0):
        while len(UnlockBanner._active) >= self.MAX_SHOWN:
            UnlockBanner._active[0].dismiss()
        UnlockBanner._active.append(self)
        Window.add_widget(self)
        UnlockBanner._restack()
        self._ev = Clock.schedule_once(self.dismiss, duration)

    def dismiss(self, *_):
        if self._gone:
            return
        self._gone = True
        if self._ev is not None:
            self._ev.cancel()
        if self in UnlockBanner._active:
            UnlockBanner._active.remove(self)
        UnlockBanner._restack()
        Animation.cancel_all(self)
        anim = Animation(top=Window.height + self.height, opacity=0, d=0.2)
        anim.bind(on_complete=lambda *a: self.parent and Window.remove_widget(self))
        anim.start(self)

    def on_touch_down(self, touch):
        if self.collide_point(*touch.pos):
            self.dismiss()
            return True
        return super().on_touch_down(touch)

class RACompanionApp(App):
    title = "RA Companion"
    safe_left = NumericProperty(0)
    safe_top = NumericProperty(0)
    safe_right = NumericProperty(0)
    safe_bottom = NumericProperty(0)
    foreground = True
    # Colors of the current skin (rgba). main.kv uses them as `app.c_card`... so a skin change is applied immediately everywhere.
    c_bg = ListProperty([0.059, 0.078, 0.125, 1])
    c_card = ListProperty([0.102, 0.129, 0.200, 1])
    c_alt = ListProperty([0.133, 0.173, 0.263, 1])
    c_locked = ListProperty([0.078, 0.102, 0.160, 1])
    c_shine = ListProperty([1, 1, 1, 1])                  # color of the shine of the glass bubbles
    shine = ObjectProperty(None, allownone=True)          # its picture, None when the effect is off
    card_shine = ObjectProperty(None, allownone=True)     # the one of the cards and rows, which goes less far inwards
    c_press = ListProperty([0.220, 0.280, 0.420, 1])
    c_text = ListProperty([0.910, 0.925, 0.961, 1])
    c_muted = ListProperty([0.541, 0.580, 0.671, 1])
    c_accent = ListProperty([0.961, 0.725, 0.259, 1])
    c_on_accent = ListProperty([0.102, 0.075, 0, 1])
    c_success = ListProperty([0.239, 0.863, 0.592, 1])
    c_info = ListProperty([0.416, 0.690, 1, 1])
    c_warning = ListProperty([1, 0.624, 0.263, 1])
    c_danger = ListProperty([1, 0.420, 0.420, 1])
    info_hex = StringProperty("6ab0ff")
    bmc_logo = StringProperty("")                   # path of the Buy Me a Coffee icon (written from the embedded copy)
    github_color = ListProperty([1, 1, 1, 1])      # the GitHub logo is white: it is turned black on a light skin

    def build(self):
        self.settings_path = os.path.join(self.user_data_dir, "settings.json")
        self.save_error = ""
        self.cfg = self._load_settings()
        self.user_skins_dir = os.path.join(self.user_data_dir, "user_skins")      # skins imported in the settings
        self.load_skins()
        self.set_skin(self.cfg.get("skin", "default"))
        self.set_glass(self.cfg.get("glass"))
        self.apply_language()
        self.tracker = features.UnlockTracker()
        self.session = Session()                    # achievements unlocked since the app was started
        self.games_index = features.GameIndex(os.path.join(self.user_data_dir, "games_index.json"))
        self.notes = features.NotesStore(os.path.join(self.user_data_dir, "notes.json"))
        self.bmc_logo = self._write_embedded_icon("bmc_logo.png", uitext.BMC_ICON_B64)
        TRANSLATOR.set_cache_file(os.path.join(self.user_data_dir, "translations.json"))
        TRANSLATOR.configure_from(self.cfg)
        self._bg_stop = None
        if os.path.exists(os.path.join(BASE, "icon.png")):
            self.icon = os.path.join(BASE, "icon.png")
        Logger.info("RA: data folder: %s", self.user_data_dir)
        cache_dir = os.path.join(self.user_data_dir, "img_cache")
        os.makedirs(cache_dir, exist_ok=True)
        try:
            files = os.listdir(cache_dir)
        except OSError as exc:
            files = []
            Logger.error("RA: cannot list cache dir: %r", exc)
        Logger.info("RA: img_cache=%s files=%d", cache_dir, len(files))
        sm = ScreenManager()
        for screen in self._make_screens():
            sm.add_widget(screen)
        Window.bind(on_keyboard=self._on_keyboard)
        def apply_safe_area(*_args):
            self.safe_left, self.safe_top, self.safe_right, self.safe_bottom = iosutil.safe_area()
            Logger.info("RA: safe area l=%s t=%s r=%s b=%s", self.safe_left, self.safe_top, self.safe_right, self.safe_bottom)
        Clock.schedule_once(apply_safe_area, 0)
        Window.bind(size=apply_safe_area)
        return sm

    def _write_embedded_icon(self, name, b64):
        """Write an icon embedded in config.py to the private folder of the app and return its path ('' on failure)."""
        path = os.path.join(self.user_data_dir, name)
        try:
            import base64
            data = base64.b64decode(b64)
            current = None
            if os.path.exists(path):
                with open(path, "rb") as f:
                    current = f.read()
            if current != data:
                with open(path, "wb") as f:
                    f.write(data)
        except Exception:
            Logger.exception("RA: cannot write %s", name)
            return ""
        return path

    def _load_settings(self):
        """Settings from the private folder. On the very first start, the old settings file of config.py is imported once."""
        data = storage.load_json(self.settings_path, None)
        first_start = not isinstance(data, dict)
        if first_start:
            data = {}
            try:
                from config import load_cfg as legacy_load
                legacy = legacy_load()
                if isinstance(legacy, dict):
                    data.update(legacy)
            except Exception:
                pass
        for k, v in CFG_DEFAULTS.items():
            data.setdefault(k, v if not isinstance(v, list) else list(v))
        if not isinstance(data["group"], list):
            data["group"] = []
        if first_start:
            storage.save_json(self.settings_path, data)
        return data

    def load_skins(self):
        """The skins of the app and the imported ones."""
        self.skins = themes.discover(os.path.join(BASE, "skins"), self.user_skins_dir)

    def set_glass(self, on):
        """Glass bubble effect (option of the settings): main.kv draws the shine while `shine` holds its picture."""
        self.card_shine = (self.card_shine or shine_texture(themes.CARD_SHINE_DEPTH)) if on else None
        self.shine = (self.shine or shine_texture()) if on else None

    def set_skin(self, skin_id):
        """Apply a skin (the same skin files as the Windows version). Colors are properties: the interface updates by itself."""
        entry = next((s for s in self.skins if s["id"] == skin_id), self.skins[0])
        pal = themes.palette(themes.read_skin(entry["path"]) if entry["path"] else {})
        for key, value in pal.items():
            if key == "info_hex":
                self.info_hex = value
            elif key != "muted_hex":
                setattr(self, "c_" + key, value)
        Window.clearcolor = pal["bg"]
        self.c_shine = themes.shine_tint(pal["bg"])
        r, g, b = pal["bg"][:3]
        self.github_color = [0, 0, 0, 1] if 0.299 * r + 0.587 * g + 0.114 * b > 0.5 else [1, 1, 1, 1]
        self.cfg["skin"] = entry["id"]

    def _make_screens(self):
        return [ProfileScreen(name="profile"), DetailScreen(name="detail"),
                SettingsScreen(name="settings"), SearchScreen(name="search")]

    def apply_language(self):
        uitext.set_language(uitext.resolve_ui_language(self.cfg.get("ui_lang", "auto")))

    def rebuild_ui(self):
        """Recreate every screen so that all static texts (evaluated when a screen is created) use the new language."""
        sm = self.root
        if sm.has_screen("profile"):
            sm.get_screen("profile").on_leave()
        sm.clear_widgets()
        for screen in self._make_screens():
            sm.add_widget(screen)
        sm.current = "profile"

    def open_url(self, url):
        androidutil.open_url(url)

    def flush(self):
        """Write everything to disk (called whenever the app leaves the screen)."""
        try:
            self.root.get_screen("detail").save_note()
        except Exception:
            pass
        save_cfg(self.cfg)
        self.notes.save()

    def on_start(self):
        if self.cfg.get("notify", True):
            notify.request_permission()
        if self.cfg.get("update_start"):
            self.check_at_start()

    def check_at_start(self):
        """Option of the settings: look for a newer version when the app starts. Nothing is shown when there is none, or
        when GitHub cannot be reached."""
        def job():
            try:
                res = updater.check(appinfo.UPDATE_REPO, appinfo.__version__, ext=package_ext())
            except Exception:
                return
            if res["status"] == "newer":
                Clock.schedule_once(lambda dt: self.offer_update(res["version"], res["url"]))
        threading.Thread(target=job, daemon=True).start()

    def offer_update(self, version, url):
        """Window "a new version is available", with the buttons to download it or to do it later."""
        view = self.root.get_screen("settings").choose(tr("upd_available", v=version),
                                                       [(tr("s_update_get", v=version), lambda: self.open_url(url))],
                                                       cancel_text=tr("btn_later"))
        view.height = dp(210)                              # a short message: a small window

    def on_stop(self):
        self.flush()

    # ---- notifications ---------------------------------------------------
    def notify_unlocks(self, items, who=None):
        """One notification per new achievement (at most 5, then a summary).
        App open: in-app banner. App in the background: system notification."""
        if not items or not self.cfg.get("notify", True):
            return
        title = tr("f_toast", u=who) if who else tr("toast")
        channel = (tr("notif_channel"), tr("notif_channel_desc"))
        for a in items[:5]:
            text = f"{a.get('Title', '')} (+{a.get('Points', 0)})"
            if self.foreground:
                desc = str(a.get("Description", "") or "")
                if self.cfg.get("translate", False):
                    desc = cached_translation(desc)
                badge = a.get("BadgeName", "")
                Clock.schedule_once(
                    lambda dt, a=a, desc=desc, badge=badge: UnlockBanner(
                        title, str(a.get("Title", "")), desc, f"+{a.get('Points', 0)} pts",
                        f"{MEDIA}/Badge/{badge}.png" if badge else "", bool(who)).show(), 0)
            else:
                nid = zlib.crc32(f"{who}:{a.get('ID')}".encode()) & 0x7FFFFFFF
                notify.send(title, text, nid, *channel)
        if len(items) > 5:
            text = tr("more_unlocks", n=len(items) - 5)
            if self.foreground:
                Clock.schedule_once(lambda dt, text=text: UnlockBanner(title, text).show(), 0)
            else:
                nid = zlib.crc32(f"{who}:more".encode()) & 0x7FFFFFFF
                notify.send(title, text, nid, *channel)

    # ---- background polling while the app is paused -------------------------
    def _start_background_poll(self):
        if self._bg_stop is not None or not self.cfg.get("notify", True):
            return
        self._bg_stop = threading.Event()
        threading.Thread(target=self._bg_loop, args=(self._bg_stop,), daemon=True).start()

    def _stop_background_poll(self):
        if self._bg_stop is not None:
            self._bg_stop.set()
            self._bg_stop = None

    def _bg_loop(self, stop):
        """Best effort: Android may freeze the app after a while, then notifications arrive when it wakes up."""
        while not stop.wait(max(30, int(self.cfg.get("interval", 30) or 30))):
            try:
                self._bg_check()
            except Exception:
                pass

    def _bg_check(self):
        cfg = self.cfg
        user, key = str(cfg.get("user", "")).strip(), str(cfg.get("key", "")).strip()
        if not user or not key:
            return
        summary = call_api("API_GetUserSummary.php", key, u=user, g=1, a=0)
        forced = cfg.get("game_id") if (not cfg.get("auto", True) and cfg.get("game_id")) else None
        gid = forced or summary.get("LastGameID") or (summary.get("LastGame") or {}).get("ID")
        if not gid:
            return
        game = call_api("API_GetGameInfoAndUserProgress.php", key, u=user, g=gid)
        friend = str(cfg.get("friend", "")).strip()
        fgame = None
        if friend:
            try:
                fgame = call_api("API_GetGameInfoAndUserProgress.php", key, u=friend, g=gid)
            except Exception:
                fgame = None
        self.session.add(game)
        mine, theirs = self.tracker.check(gid, game, friend, fgame)
        self.notify_unlocks(mine, None)
        self.notify_unlocks(theirs, friend)

    # ---- Android lifecycle -----------------------------------------------
    def _on_keyboard(self, window, key, *args):
        """Android back button (key 27): go back to the main screen before leaving the app."""
        if key == 27 and self.root.current != "profile":
            if self.root.current == "detail":
                self.root.get_screen("detail").save_note()
            self.root.current = "profile"
            return True
        return False

    def on_pause(self):
        self.foreground = False
        self.flush()
        self._start_background_poll()
        return True   # keep the app alive when it goes to the background

    def on_resume(self):
        self.foreground = True
        self._stop_background_poll()
        if self.root.current == "profile":
            self.root.get_screen("profile").refresh()


if __name__ == "__main__":
    RACompanionApp().run()
