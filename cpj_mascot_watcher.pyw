"""
CPJ Mascot Watcher - executor-style edition
Reads Windows notifications from the Discord app. When The Mine Shack pings
about a mascot you've ticked, it beeps, opens Club Penguin Journey and shows
the server + room.

Build into an app with build_app.bat, or run directly:
  pip install winrt-runtime winrt-Windows.Foundation winrt-Windows.Foundation.Collections winrt-Windows.UI.Notifications winrt-Windows.UI.Notifications.Management winrt-Windows.ApplicationModel
  then double-click this file.
"""

import asyncio
import json
import os
import queue
import random
import re
import threading
import time
import tkinter as tk
import webbrowser
import winsound
from pathlib import Path
from tkinter import ttk, scrolledtext, messagebox, filedialog, colorchooser
import shutil
import sys

try:
    from PIL import Image, ImageTk, ImageOps, ImageEnhance, ImageFilter
    HAVE_PIL = True
except ImportError:
    HAVE_PIL = False

try:
    from winrt.windows.ui.notifications.management import (
        UserNotificationListener, UserNotificationListenerAccessStatus)
    from winrt.windows.ui.notifications import NotificationKinds, KnownNotificationBindings
    WINRT_ERROR = None
except ImportError:
    try:
        from winsdk.windows.ui.notifications.management import (
            UserNotificationListener, UserNotificationListenerAccessStatus)
        from winsdk.windows.ui.notifications import NotificationKinds, KnownNotificationBindings
        WINRT_ERROR = None
    except ImportError as e:
        WINRT_ERROR = str(e)

# ---------------- MASCOTS ----------------
MASCOTS = {
    "Klutzy": r"\bklutzy\b",
    "Herbert": r"\bherbert\b|\bpolar\s*bear\b",
    "Rockhopper": r"\brock\s*hopper\b",
    "Aunt Arctic": r"\baunt\s*arctic\b|\bAA\b",
    "Gary": r"\bgary\b|\bgadget\s*guy\b",
    "Rookie": r"\brookie\b",
    "Dot": r"\bdot\b(?!\s*com)",
    "PH": r"\bp\.?h\.?\b|puffle\s*handler",
    "Sensei": r"\bsensei\b",
    "Cadence": r"\bcadence\b",
    "Franky": r"\bfranky\b",
    "Petey K": r"\bpetey(\s*k)?\b",
    "G Billy": r"\bg\.?\s*billy\b",
    "Stompin' Bob": r"\bstompin'?g?\s*bob\b",
    "Sam the Sasquatch": r"\bsasquatch\b|\bsam the\b",
    "Merry Walrus": r"\bmerry\s*walrus\b|\bwalrus\b",
    "Tour Dude": r"\btour\s*dude\b",
}
# Original badge for each mascot: (symbol, colour, what they're known for)
MASCOT_INFO = {
    "Klutzy": ("✂", "#e5484d", "Herbert's crab sidekick"),
    "Herbert": ("❄", "#9fb4c7", "Polar bear villain"),
    "Rockhopper": ("⚓", "#c2410c", "Pirate captain"),
    "Aunt Arctic": ("✎", "#16a34a", "Newspaper editor"),
    "Gary": ("⚙", "#64748b", "Inventor"),
    "Rookie": ("★", "#e11d48", "Agent, Comm Lead"),
    "Dot": ("◆", "#d946ef", "Disguise designer"),
    "PH": ("✿", "#f97316", "Puffle trainer"),
    "Sensei": ("☯", "#475569", "Card-Jitsu master"),
    "Cadence": ("♫", "#a855f7", "DJ and singer"),
    "Franky": ("♪", "#2563eb", "Penguin Band keys"),
    "Petey K": ("♬", "#0891b2", "Penguin Band guitar"),
    "G Billy": ("◎", "#ca8a04", "Penguin Band drums"),
    "Stompin' Bob": ("♩", "#dc2626", "Penguin Band bass"),
    "Sam the Sasquatch": ("♣", "#15803d", "Forest creature"),
    "Merry Walrus": ("✦", "#b91c1c", "Holiday gift-giver"),
    "Tour Dude": ("⚑", "#0ea5e9", "Island tour guide"),
}
ROOMS = ("Beach", "Book Room", "Boiler Room", "Cave", "Coffee Shop", "Cove", "Dance Club",
         "Dance Lounge", "Dock", "Dojo", "Dojo Courtyard", "Forest", "Gift Shop", "Iceberg",
         "Lighthouse", "Beacon", "Lodge Attic", "Mine", "Ninja Hideout", "Night Club",
         "Pet Shop", "Pizza Parlor", "Plaza", "Pool", "Ski Hill", "Ski Lodge", "Ski Village",
         "Snow Forts", "Stadium", "Town", "Underground Pool", "Welcome Room", "Lookout",
         "Recycling Plant", "Mine Shack", "Tour HQ", "Ice Rink", "Mountain", "Lighthouse Beacon")

# Starter routes. "Map" ones were checked on CPJ's island map (Dec 2026); door rooms follow
# the classic layout. A route the user writes in Settings always wins over these.
DEFAULT_ROUTES = {
    "ski hill": "Map → Ski Hill (top-left mountain)",
    "mountain": "Map → Ski Hill (top-left mountain)",
    "ski village": "Map → Ski Village",
    "ski lodge": "Map → Ski Village, then the lodge door",
    "lodge attic": "Map → Ski Village → Ski Lodge, then the stairs up",
    "tour hq": "Map → Ski Village, then the tour booth",
    "stadium": "Map → Stadium",
    "ice rink": "Map → Stadium (it's the rink in winter)",
    "dojo courtyard": "Map → Dojo Courtyard (top right of the mountain)",
    "dojo": "Map → Dojo Courtyard, then the dojo doors",
    "ninja hideout": "Map → Dojo Courtyard → Dojo, then the hidden door",
    "town": "Map → Town",
    "coffee shop": "Map → Town, then the Coffee Shop door",
    "book room": "Map → Town → Coffee Shop, then the stairs up",
    "night club": "Map → Town, then the middle door",
    "dance club": "Map → Town, then the middle door",
    "dance lounge": "Map → Town → Night Club, then the stairs up",
    "boiler room": "Map → Town → Night Club → Dance Lounge, then the hatch",
    "gift shop": "Map → Town, then the Gift Shop door",
    "snow forts": "Map → Snow Forts (above the Welcome Room)",
    "welcome room": "Map → Welcome Room (centre of the island, notice board)",
    "plaza": "Map → The Plaza",
    "pet shop": "Map → The Plaza, then the Pet Shop door",
    "pizza parlor": "Map → The Plaza, then the Pizza Parlor door",
    "forest": "Map → The Plaza, then walk off the right edge",
    "cove": "Map → Cove (far right)",
    "mine": "Map → Mine (the red building, right of the mountain)",
    "mine shack": "Map → Mine (the red building, right of the mountain)",
    "cave": "Map → Mine, then the mine entrance",
    "underground pool": "Map → Mine → Cave, then down to the pool",
    "pool": "Map → Mine → Cave, then down to the pool",
    "beach": "Map → The Beach (lighthouse, far left)",
    "lighthouse": "Map → The Beach, then the lighthouse door",
    "beacon": "Map → The Beach → Lighthouse, then the ladder up",
    "lighthouse beacon": "Map → The Beach → Lighthouse, then the ladder up",
    "dock": "Map → The Dock (bottom left)",
    "lookout": "Not on the map: walk there from a nearby room",
    "recycling plant": "Not on the map: walk there from a nearby room",
    "iceberg": "Not on the island map: try the Dock",
}

MISSIONS = ("1 · Missing Puffles", "2 · G's Secret Mission", "3 · Missing Coins",
            "4 · Avalanche Rescue", "5 · Secret of the Fur", "6 · Questions for a Crab",
            "7 · Clockwork Repairs", "8 · Mysterious Tremors", "9 · Spy & Seek",
            "10 · Waddle Squad", "11 · Veggie Villain", "EPF · Operation Mayday")

DEFAULT_ON = {"Klutzy", "Herbert"}
# Discord used in a web browser sends its notifications as the browser
BROWSERS = ("chrome", "edge", "brave", "firefox", "opera", "vivaldi")

# ---------------- VERSION / UPDATES ----------------
APP_VERSION = "2.5.0"
# GitHub repo that hosts releases, as "owner/repo". Leave empty to switch updates off.
UPDATE_REPO = "b-neless/cpj-mascot-watcher"
EXE_NAME = "CPJ-Mascot-Watcher.exe"

_SETTINGS_DIR = Path(os.environ.get("APPDATA", Path.home())) / "CPJ Mascot Watcher"
_SETTINGS_DIR.mkdir(parents=True, exist_ok=True)
SETTINGS_FILE = _SETTINGS_DIR / "settings.json"

# ---------------- THEME ----------------
KEY = "#010102"       # transparent colour for the rounded window corners
BG = "#08080b"
WIN = "#0f0f13"       # content card
WIN2 = "#15151b"      # inner panels
WIN3 = "#1c1c24"      # list items / inputs
LINE = "#25252e"
FG = "#ececf1"
MUTED = "#8a8a98"
FAINT = "#575763"
PURPLE = "#9b5cff"
PURPLE_HI = "#b382ff"
PURPLE_DIM = "#221836"
GREEN = "#3ddc97"
GREEN_DIM = "#12281e"
BLUE = "#5b8cff"
BLUE_DIM = "#161e36"
AMBER = "#f5b14a"
AMBER_DIM = "#2c2210"
RED = "#ff5a76"
RED_DIM = "#32141c"
FONT = "Segoe UI"      # upgraded to Segoe UI Variable on Windows 11 at startup
MONO = "Consolas"
ICON_FONT = None       # Segoe Fluent Icons / MDL2 Assets when available
TITLE_H = 48
SIDE_W = 216
RADIUS = 16
CARD_HEAD = 60        # height of the main panel's top bar (title, pills, window buttons)


INVISIBLE = re.compile("[\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]")
SEP = r"\s*(?:[-\u2013\u2014|\u2022\u00b7:>]|\bin\b)\s*"


def clean(t):
    """Remove the invisible text-direction marks Windows wraps names in."""
    return INVISIBLE.sub("", t or "")


def parse_location(text, mascot=None):
    """(server, room) from a tracker post. Understands:
       'Herbert - Sleet - Ski Village'   (The Mine Shack style)
       'Klutzy is online! Server: Blizzard Room: Beach'"""
    text = clean(text)
    stop = r"(?=\s*(?:$|\n|@|\||,|[-\u2013\u2014]|\(|!|\.|server\b|room\b))"

    def grab(pattern):
        m = re.search(pattern, text, re.I)
        return m.group(1).strip(" *_|`-:") if m else None
    server = grab(r"server\s*[:\-\u2013]?\s*([A-Za-z0-9][A-Za-z0-9' ]{1,24}?)" + stop)
    room = grab(r"room\s*[:\-\u2013]?\s*([A-Za-z0-9][A-Za-z0-9' ]{1,30}?)" + stop)
    if mascot and not (server and room):
        m = re.search(MASCOTS[mascot], text, re.I)
        if m:
            tail = text[m.end():].split("\n")[0]
            parts = re.split(r"\s+[-\u2013\u2014|]\s+|\s*\|\s*", tail)
            parts = [re.sub(r"@\S.*$", "", x).strip(" *_`.!:") for x in parts]
            parts = [x for x in parts if x and len(x) <= 30]
            if len(parts) >= 2 and not server:
                server, room = server or parts[0], room or parts[1]
            elif len(parts) == 1 and not room and server:
                room = parts[0]
    return server, room


def looks_like_ping(text, server):
    """A real 'mascot is here' post, not chat like 'Herbert is taking his leave'."""
    low = clean(text).lower()
    return bool(server) or "mascot ping" in low or "online" in low or "spotted" in low


def notification_text(n):
    """(app name, [title, line, line...]) for a Windows notification."""
    try:
        app = n.app_info.display_info.display_name
    except Exception:
        app = ""
    try:
        b = n.notification.visual.get_binding(KnownNotificationBindings.toast_generic)
        texts = [clean(t.text) for t in b.get_text_elements()] if b else []
    except Exception:
        texts = []
    return app, texts


def split_discord_title(title):
    """Discord titles look like 'Name (#channel, Server)'."""
    m = re.match(r"^(.*?)\s*\((#[^,]+),\s*(.+)\)\s*$", title or "")
    if m:
        return m.group(1).strip(), m.group(2).strip(), m.group(3).strip()
    return (title or "").strip(), "", ""


def norm(t):
    return re.sub(r"\s+", " ", (t or "").lower()).strip()

# ---------------- SCREEN CLIPS -> DISCORD WEBHOOK ----------------
WEBHOOK_RE = re.compile(r"^https://(?:(?:ptb|canary)\.)?discord(?:app)?\.com/api/(?:v\d+/)?"
                        r"webhooks/\d+/[\w-]+/?$")
CLIP_LIMIT = 9_500_000      # Discord's upload limit without Nitro is 10 MB
CLIP_MAX_SECS = 30


def capture_frames(seconds, fps=6, width=960, stop=None):
    """Screenshots of the main screen for `seconds`, shrunk to `width` px wide.
    Returns [(image, duration_ms), ...]."""
    from PIL import ImageGrab
    shots, step = [], 1.0 / fps
    start = time.monotonic()
    nxt = start
    while time.monotonic() - start < seconds and not (stop and stop.is_set()):
        t = time.monotonic()
        img = ImageGrab.grab()
        if img.width > width:
            img = img.resize((width, round(img.height * width / img.width)), Image.BILINEAR)
        shots.append((img.convert("RGB"), t))
        nxt += step
        time.sleep(max(0.0, nxt - time.monotonic()))
    out = []
    for i, (img, t) in enumerate(shots):
        nt = shots[i + 1][1] if i + 1 < len(shots) else t + step
        out.append((img, max(20, int((nt - t) * 1000))))
    return out


def encode_gif(frames, limit=CLIP_LIMIT):
    """Animated GIF bytes that fit in `limit`, shrinking / dropping frames if needed.
    Returns (bytes, (w, h)) or (None, None)."""
    import io
    for scale, skip in ((1, 1), (0.75, 1), (0.6, 2), (0.45, 2), (0.35, 3)):
        imgs, durs = [], []
        for i in range(0, len(frames), skip):
            img = frames[i][0]
            if scale != 1:
                img = img.resize((max(1, int(img.width * scale)), max(1, int(img.height * scale))),
                                 Image.BILINEAR)
            imgs.append(img.quantize(colors=128, method=Image.Quantize.FASTOCTREE,
                                     dither=Image.Dither.NONE))
            durs.append(sum(d for _, d in frames[i:i + skip]))
        buf = io.BytesIO()
        imgs[0].save(buf, "GIF", save_all=True, append_images=imgs[1:], duration=durs,
                     loop=0, disposal=1)
        if buf.tell() <= limit:
            return buf.getvalue(), imgs[0].size
    return None, None


def post_to_webhook(url, content, file_bytes=None, filename="clip.gif"):
    """Send a message (and optionally a file) to a Discord webhook. Raises on failure."""
    import ssl
    import urllib.error
    import urllib.request
    import uuid
    b = uuid.uuid4().hex
    payload = json.dumps({"content": content[:1900], "allowed_mentions": {"parse": []}})
    body = (f'--{b}\r\nContent-Disposition: form-data; name="payload_json"\r\n'
            f'Content-Type: application/json\r\n\r\n{payload}\r\n').encode()
    if file_bytes:
        body += (f'--{b}\r\nContent-Disposition: form-data; name="files[0]"; '
                 f'filename="{filename}"\r\nContent-Type: image/gif\r\n\r\n').encode()
        body += file_bytes + b"\r\n"
    body += f"--{b}--\r\n".encode()
    ctx = ssl.create_default_context()
    try:
        ctx.load_default_certs()
    except Exception:
        pass
    req = urllib.request.Request(
        url.rstrip("/") + "?wait=true", data=body, method="POST",
        headers={"Content-Type": f"multipart/form-data; boundary={b}",
                 "User-Agent": f"CPJMascotWatcher/{APP_VERSION}"})
    try:
        with urllib.request.urlopen(req, timeout=90, context=ctx) as r:
            return r.status
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read().decode("utf-8", "replace")).get("message", "")
        except Exception:
            msg = ""
        hint = {401: "webhook link is wrong", 404: "webhook was deleted or the link is wrong",
                413: "clip is too big for Discord", 429: "Discord says slow down"}.get(e.code, "")
        raise RuntimeError(f"Discord said {e.code} {msg or hint}".strip()) from None


def dark_titlebar(win):
    """Ask Windows 10/11 for a dark title bar."""
    try:
        import ctypes
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id())
        val = ctypes.c_int(1)
        for attr in (20, 19):
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(val),
                                                       ctypes.sizeof(val))
    except Exception:
        pass


# ================= background watcher =================
class Watcher(threading.Thread):
    def __init__(self, events: queue.Queue, get_config):
        super().__init__(daemon=True)
        self.events = events
        self.get_config = get_config
        self.stop_flag = threading.Event()

    def emit(self, kind, **data):
        self.events.put((kind, data))

    def run(self):
        try:
            asyncio.run(self.loop())
        except Exception as e:
            self.emit("error", msg=f"Watcher crashed: {e}")
        self.emit("stopped")

    async def loop(self):
        listener = UserNotificationListener.current
        status = await listener.request_access_async()
        if status != UserNotificationListenerAccessStatus.ALLOWED:
            self.emit("error", msg="Windows denied notification access. Turn it on in Settings > "
                                   "Privacy & security > Notifications, then press Start again.")
            return
        current = await listener.get_notifications_async(NotificationKinds.TOAST)
        seen = {n.id for n in current}
        last_fired = {}
        other_apps = set()
        self.emit("log", msg=f"Notification access OK. {len(current)} notification(s) already in "
                             f"Windows' Notification Centre. Watching: "
                             f"{', '.join(self.get_config().get('sources', [])) or 'nothing'}")
        self.emit("started")

        while not self.stop_flag.is_set():
            cfg = self.get_config()
            checked = discord = 0
            for n in await listener.get_notifications_async(NotificationKinds.TOAST):
                if n.id in seen:
                    continue
                seen.add(n.id)
                checked += 1
                app, texts = notification_text(n)
                browser = any(b in app.lower() for b in BROWSERS)
                if "discord" not in app.lower() and not browser:
                    if app not in other_apps:
                        other_apps.add(app)
                        self.emit("log", msg=f"(ignored a notification from '{app or 'unknown app'}')")
                    continue
                discord += 1
                text = "\n".join(texts)
                low = norm(text)
                sources = [norm(x) for x in cfg.get("sources", []) if norm(x)]
                watched = any(src in low for src in sources)
                via = "" if "discord" in app.lower() else f" (via {app})"
                self.emit("log", msg=("Watched" if watched else "Not watched") + via + ": "
                          + text.replace("\n", " | ")[:140])
                if not watched:
                    continue
                author, channel, server = split_discord_title(texts[0] if texts else "")
                self.emit("feed", author=author, channel=channel, server=server,
                          body="\n".join(texts[1:]) or text, at=time.time())
                for name, pattern in MASCOTS.items():
                    if re.search(pattern, text, re.I):
                        if time.time() - last_fired.get(name, 0) < cfg["cooldown"]:
                            self.emit("log", msg=f"{name} again (cooldown, ignored)")
                            continue
                        server, room = parse_location(text, name)
                        if not looks_like_ping(text, server):
                            self.emit("log", msg=f"{name} mentioned in chat (not a ping, ignored)")
                            continue
                        last_fired[name] = time.time()
                        self.emit("visit", mascot=name, server=server, room=room)
                        if name in cfg["mascots"]:
                            self.emit("found", mascot=name, server=server, room=room, raw=text)
            self.emit("tick", checked=checked, discord=discord)
            await asyncio.sleep(1)


def layer(canvas, op, tag, ref=None):
    """tag_raise/tag_lower that does nothing (instead of crashing) when a tag has no items yet."""
    if not canvas.find_withtag(tag) or (ref and not canvas.find_withtag(ref)):
        return
    try:
        (canvas.tag_raise if op == "raise" else canvas.tag_lower)(tag, *([ref] if ref else []))
    except tk.TclError:
        pass


# ================= background =================
def snowy_scene(w, h):
    """The app's own snowy night scene at any size (original artwork)."""
    from PIL import ImageDraw
    img = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(img)
    top, bot = (10, 12, 30), (40, 46, 96)
    for y in range(h):
        t = y / max(1, h)
        d.line([(0, y), (w, y)], fill=tuple(int(a + (b - a) * t) for a, b in zip(top, bot)))
    glow = Image.new("RGB", (w, h))
    gd = ImageDraw.Draw(glow)
    for i, col in enumerate(((43, 36, 102), (58, 42, 122), (31, 58, 107))):
        pts = [(x, h * .11 + i * h * .03 + h * .04 * ((x // 90) % 3 - 1))
               for x in range(-90, w + 180, 90)]
        gd.line(pts, fill=col, width=max(2, int(h * .03)), joint="curve")
    glow = glow.filter(ImageFilter.GaussianBlur(max(1, h * .02)))
    img = Image.composite(glow, img, glow.convert("L").point(lambda v: 255 if v > 8 else 0))
    d = ImageDraw.Draw(img)
    rnd = random.Random(7)
    for _ in range(int(w * h / 9000)):
        x, y = rnd.randint(0, w), rnd.randint(0, int(h * .6))
        r = rnd.choice((1, 1, 2, 2, 3))
        d.ellipse([x, y, x + r, y + r], fill=(217, 220, 255))
    d.polygon([(0, h * .80), (w * .18, h * .48), (w * .30, h * .62), (w * .42, h * .44),
               (w * .62, h * .70), (w, h * .52), (w, h), (0, h)], fill=(43, 52, 112))
    d.polygon([(w * .18, h * .48), (w * .22, h * .56), (w * .26, h * .54)], fill=(230, 232, 255))
    d.polygon([(w * .42, h * .44), (w * .39, h * .52), (w * .46, h * .50)], fill=(230, 232, 255))
    d.ellipse([-w * .2, h * .84, w * 1.3, h * 1.6], fill=(223, 227, 255))
    return img


def rounded_mask(w, h, r, scale=3):
    """Anti-aliased rounded-rectangle mask."""
    from PIL import ImageDraw
    m = Image.new("L", (w * scale, h * scale), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w * scale - 1, h * scale - 1), r * scale, fill=255)
    return m.resize((w, h), Image.LANCZOS)


class Scene:
    """Paints the whole window as one image: your background, a frosted-glass sidebar,
    the solid content card and rounded window corners. Snow falls on top."""

    def __init__(self, canvas: tk.Canvas, boxes, on_theme=None):
        self.c = canvas
        self.boxes = boxes          # callable -> dict of named boxes (x0, y0, x1, y1)
        self.on_theme = on_theme    # called with the picture's average colour
        self.flakes = []
        self.w = self.h = 0
        self.image_path = ""
        self.dim = 35
        self.blur = False
        self.square = False         # True while maximised (no rounded corners)
        self._photo = None
        self._job = None
        self.animate()

    def set_background(self, path, dim, blur):
        self.image_path, self.dim, self.blur = path, dim, blur
        self.schedule(0)

    def resize(self, w, h):
        if (w, h) != (self.w, self.h):
            self.w, self.h = w, h
            self.schedule(60)

    def schedule(self, ms):
        if self._job:
            self.c.after_cancel(self._job)
        self._job = self.c.after(ms, self.redraw)

    def base(self, w, h):
        img = None
        if self.image_path and Path(self.image_path).exists():
            try:
                img = ImageOps.fit(Image.open(self.image_path).convert("RGB"), (w, h), Image.LANCZOS)
            except Exception:
                img = None
        if img is None:
            img = snowy_scene(w, h)
        if self.blur:
            img = img.filter(ImageFilter.GaussianBlur(4))
        return ImageEnhance.Brightness(img).enhance(1 - self.dim / 100)

    def redraw(self):
        self._job = None
        w, h = self.w, self.h
        if w < 50 or h < 50:
            return
        if not HAVE_PIL:
            self.c.configure(bg=BG)
            return
        from PIL import ImageDraw
        b = self.boxes()
        src = self.base(w, h).convert("RGBA")
        if self.on_theme:
            self.on_theme(src.convert("RGB").resize((1, 1), Image.LANCZOS).getpixel((0, 0)))
        out = Image.new("RGBA", (w, h), _rgb(KEY) + (255,))   # see-through everywhere else

        def panel_img(box, r, kind):
            x0, y0, x1, y1 = [int(v) for v in box]
            bw, bh = x1 - x0, y1 - y0
            if bw < 4 or bh < 4:
                return
            crop = src.crop((x0, y0, x1, y1))
            if kind == "side":    # frosted glass
                crop = crop.filter(ImageFilter.GaussianBlur(20))
                crop = Image.alpha_composite(crop, Image.new("RGBA", (bw, bh), _rgb(WIN) + (150,)))
            else:                 # main panel: the picture, dimmed more towards the bottom
                shade = Image.new("L", (1, bh))
                for y in range(bh):
                    shade.putpixel((0, y), int(120 + 90 * y / max(1, bh)))
                dark = Image.new("RGBA", (bw, bh), _rgb(WIN) + (255,))
                dark.putalpha(shade.resize((bw, bh)))
                crop = Image.alpha_composite(crop, dark)
            ImageDraw.Draw(crop).rounded_rectangle((0, 0, bw - 1, bh - 1), r,
                                                   outline=(255, 255, 255, 26), width=1)
            out.paste(crop, (x0, y0), rounded_mask(bw, bh, r))

        panel_img(b["side"], 18, "side")
        panel_img(b["card"], 18, "card")
        self._photo = ImageTk.PhotoImage(out.convert("RGB"))
        self.c.delete("scene")
        self.c.create_image(0, 0, anchor="nw", image=self._photo, tags="scene")
        layer(self.c, "lower", "scene")

    def animate(self):
        c = self.c
        snowing = False   # cleaner without snow over the glass panels
        if snowing and self.w and len(self.flakes) < 60:
            x = random.randint(8, max(9, self.w - 8))
            r = random.choice((1.5, 2, 2.5))
            fid = c.create_oval(x, -5, x + r, -5 + r, fill="#ffffff", width=0, tags="flake")
            self.flakes.append([fid, random.uniform(0.5, 1.5), random.uniform(-0.3, 0.3)])
        for f in list(self.flakes):
            fid, vy, vx = f
            c.move(fid, vx, vy)
            pos = c.coords(fid)
            if not snowing or (pos and pos[1] > self.h - 6):
                c.delete(fid)
                self.flakes.remove(f)
        layer(c, "raise", "flake", "scene")
        c.after(40, self.animate)


# ================= colour + animation helpers =================
import math


def _rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _hex(rgb):
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(v))) for v in rgb)


def mix(a, b, t):
    """Blend colour a towards b (t = 0..1)."""
    ra, rb = _rgb(a), _rgb(b)
    return _hex(tuple(x + (y - x) * t for x, y in zip(ra, rb)))


def ease_out(t):
    return 1 - (1 - t) ** 3


def fade_window(win, start, end, ms=300, done=None):
    """Fade a Tk/Toplevel window's opacity."""
    steps = max(1, ms // 16)

    def step(i=0):
        try:
            win.attributes("-alpha", start + (end - start) * ease_out(i / steps))
        except tk.TclError:
            return
        if i < steps:
            win.after(16, step, i + 1)
        elif done:
            done()
    step()


def round_rect(c, x0, y0, x1, y1, r, **kw):
    """Rounded rectangle on a Tk canvas (smoothed polygon)."""
    r = min(r, (x1 - x0) / 2, (y1 - y0) / 2)
    pts = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1, x1 - r, y1,
           x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]
    return c.create_polygon(pts, smooth=True, **kw)


def set_round_rect(c, item, x0, y0, x1, y1, r):
    r = min(r, max(0.1, (x1 - x0) / 2), max(0.1, (y1 - y0) / 2))
    c.coords(item, x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1, x1 - r, y1,
             x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0)


class CanvasPill:
    """A status pill drawn on the title bar; .config(text=, fg=, bg=) like a Label."""

    def __init__(self, canvas, text, fg, bg, tag):
        self.c, self.tag = canvas, tag
        self.bgid = round_rect(canvas, 0, 0, 10, 10, 11, fill=bg, outline="", tags=(tag, "chrome"))
        self.tid = canvas.create_text(0, 0, text=text, fill=fg, font=(FONT, 9, "bold"),
                                      tags=(tag, "chrome"))
        self.x = 0

    def width(self):
        bb = self.c.bbox(self.tid)
        return (bb[2] - bb[0] if bb else 40) + 24

    def place(self, right, cy):
        w = self.width()
        set_round_rect(self.c, self.bgid, right - w, cy - 12, right, cy + 12, 12)
        self.c.coords(self.tid, right - w / 2, cy)
        return right - w

    def config(self, text=None, fg=None, bg=None):
        if text is not None:
            self.c.itemconfigure(self.tid, text=text)
        if fg is not None:
            self.c.itemconfigure(self.tid, fill=fg)
        if bg is not None:
            self.c.itemconfigure(self.bgid, fill=bg)


# ================= small widgets =================
class Btn(tk.Label):
    """Flat button with hover."""

    def __init__(self, parent, text, command, bg=WIN3, fg=FG, hover=None, border=LINE, **kw):
        super().__init__(parent, text=text, bg=bg, fg=fg, cursor="hand2",
                         font=kw.pop("font", (FONT, 10)), padx=kw.pop("padx", 14),
                         pady=kw.pop("pady", 7), highlightthickness=1,
                         highlightbackground=border, **kw)
        self.base, self.hover = bg, hover or LINE
        self.command = command
        self._t = 0.0          # 0 = resting colour, 1 = hover colour
        self._target = 0.0
        self._anim = None
        self._inside = False
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<Enter>", lambda _e: self._go(1.0, True))
        self.bind("<Leave>", lambda _e: self._go(0.0, False))

    def _go(self, target, inside):
        self._inside = inside
        self._target = target
        if self._anim is None:
            self._tick()

    def _tick(self):
        self._t += (self._target - self._t) * 0.35
        if abs(self._target - self._t) < 0.02:
            self._t = self._target
        try:
            self.config(bg=mix(self.base, self.hover, self._t))
        except tk.TclError:
            return
        self._anim = self.after(16, self._tick) if self._t != self._target else None

    def _press(self, _e):
        if not hasattr(self, "_pad"):
            self._pad = (int(str(self.cget("padx"))), int(str(self.cget("pady"))))
            self._border = self.cget("highlightbackground")
        px, py = self._pad
        self.config(bg=mix(self.hover, "#000000", 0.25), padx=max(0, px - 2), pady=max(0, py - 1))

    def _release(self, _e):
        self.config(bg=self.hover if self._inside else self.base)
        self._pop()
        if self._inside:
            self.command()

    def _pop(self):
        """Tap pop: overshoot a little, then settle. Border flashes white like a ripple."""
        px, py = self._pad
        bounce = (3, 2, 1, -1, 0)

        def step(i=0):
            try:
                if i < len(bounce):
                    self.config(padx=px + bounce[i], pady=py + max(0, bounce[i] // 2))
                t = min(1, i / 10)
                self.config(highlightbackground=mix("#ffffff", self._border, t))
            except tk.TclError:
                return
            if i < 10:
                self.after(22, step, i + 1)
        step()

    def recolor(self, bg, hover, fg=None, border=None):
        self.base, self.hover = bg, hover
        self.config(bg=mix(bg, hover, self._t), fg=fg or self.cget("fg"),
                    highlightbackground=border or bg)


def pill(parent, text, fg, bg):
    return tk.Label(parent, text=text, fg=fg, bg=bg, font=(FONT, 9, "bold"), padx=12, pady=5)


def panel(parent, **kw):
    return tk.Frame(parent, bg=WIN2, highlightthickness=0, **kw)


# ================= GUI =================
class App:
    # (name, Fluent icon, fallback symbol); None = divider
    NAV = (("Dashboard", "\uE80F", "⌂"), ("Tracker", "\uE8BD", "✉"), None,
           ("Mascots", "\uE734", "★"), ("EPF", "\uEA18", "◎"), None,
           ("Console", "\uE756", "›"), ("Settings", "\uE713", "⚙"), ("About", "\uE946", "ℹ"))
    PAGES = [n[0] for n in NAV if n]

    def __init__(self, root: tk.Tk):
        self.root = root
        self.events = queue.Queue()
        self.watcher = None
        self.started_at = None
        self.counts = {"checked": 0, "discord": 0, "found": 0}
        self.cfg_lock = threading.Lock()
        self._cfg = {}
        s = self.load_settings()
        self.mascot_on = {m: (m in s["mascots"]) for m in MASCOTS}
        self.icons = {k: v for k, v in s.get("icons", {}).items() if k in MASCOTS}
        self.icon_cache = {}
        self.stats = s.get("stats", {"total": 0, "per": {}, "last": {}})
        self.agent = s.get("agent", "Agent Frost")
        self.routes = {k.lower(): v for k, v in s.get("routes", {}).items() if v}
        self.missions_done = [m for m in s.get("missions", []) if m in MISSIONS]
        self.badge_custom = {k: v for k, v in s.get("badges", {}).items() if k in MASCOTS}

        self.feed = s.get("feed", [])[-150:]
        root.title(f"Mascot Watcher v{APP_VERSION}")
        root.configure(bg=KEY)
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        W, H = min(1400, sw - 60), min(860, sh - 80)
        root.geometry(f"{W}x{H}+{(sw - W) // 2}+{(sh - H) // 2}")
        self.maximised = False
        self.normal_geo = None

        style = ttk.Style()
        style.theme_use("clam")
        style.configure("Treeview", background=WIN2, fieldbackground=WIN2, foreground=FG,
                        rowheight=30, borderwidth=0, font=(FONT, 10))
        style.configure("Treeview.Heading", background=WIN3, foreground=MUTED, borderwidth=0,
                        font=(FONT, 9, "bold"))
        style.map("Treeview", background=[("selected", PURPLE_DIM)],
                  foreground=[("selected", FG)])
        style.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
        style.configure("Treeview", relief="flat", bordercolor=WIN2, lightcolor=WIN2,
                        darkcolor=WIN2)
        style.layout("Vertical.TScrollbar", [("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
            ("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]})])
        style.configure("Vertical.TScrollbar", background="#2a2a34", troughcolor=WIN2,
                        bordercolor=WIN2, lightcolor="#2a2a34", darkcolor="#2a2a34",
                        arrowcolor=MUTED, relief="flat", width=8)
        style.map("Vertical.TScrollbar", background=[("active", "#3a3a46")])

        # the whole window is one canvas: background, glass sidebar, card, title bar
        self.canvas = tk.Canvas(root, bg=KEY, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.scene = Scene(self.canvas, self.boxes, self.retheme)
        self.glow_color = PURPLE
        self.flash = 0.0
        self.phase = 0.0
        self.shake = 0.0
        self.particles = []
        self.win_box = (0, 0, 0, 0)
        self.nav_y = None
        self.build_chrome()

        # the content card's widgets
        self.win = tk.Frame(self.canvas, bg=WIN)
        self.win_id = self.canvas.create_window(0, 0, anchor="nw", window=self.win)
        body = tk.Frame(self.win, bg=WIN)
        body.pack(fill="both", expand=True, padx=8, pady=8)
        self.build_right(body)
        self.center = tk.Frame(body, bg=WIN)
        self.center.pack(side="left", fill="both", expand=True, padx=(4, 14))
        self.canvas.bind("<Configure>", self.place_window, add="+")

        self.pages = {name: tk.Frame(self.center, bg=WIN) for name in self.PAGES}
        self.build_dashboard(self.pages["Dashboard"])
        self.build_tracker(self.pages["Tracker"])
        self.build_mascots_page(self.pages["Mascots"])
        self.build_console_page(self.pages["Console"])
        self.build_settings(self.scroller(self.pages["Settings"]), s)
        self.build_about(self.pages["About"])
        self.build_epf(self.pages["EPF"])

        self.page = None
        self.show_page("Dashboard")
        self.save_settings()
        self.apply_background()
        self.update_pills()

        self.log("Mascot Watcher ready.")
        self.log("Tip: keep Discord minimised - it doesn't send notifications while focused.")
        if WINRT_ERROR:
            self.log(f"⚠ Missing Windows packages ({WINRT_ERROR}). Run build_app.bat again.")

        root.protocol("WM_DELETE_WINDOW", self.on_close)
        root.after(200, self.pump)
        root.after(1000, self.refresh_stats)
        root.after(16, self.fx_loop)
        root.after(60_000, self.tick_last_seen)
        root.after(4000, self.update_loop)
        self.shown = {k: 0.0 for k in ("checked", "discord", "found")}

    # ---------- layout ----------
    def boxes(self):
        w, h = max(self.canvas.winfo_width(), 400), max(self.canvas.winfo_height(), 300)
        g = 0 if self.maximised else 6
        side = (g, g, g + SIDE_W, h - g)
        card = (side[2] + 10, g, w - g, h - g)
        return {"side": side, "card": card, "w": w, "h": h}

    def place_window(self, e=None):
        b = self.boxes()
        x0, y0, x1, y1 = b["card"]
        inset = 12
        self.canvas.coords(self.win_id, x0 + inset, y0 + CARD_HEAD)
        self.canvas.itemconfigure(self.win_id, width=max(10, x1 - x0 - inset * 2),
                                  height=max(10, y1 - y0 - CARD_HEAD - inset))
        self.win_box = b["card"]
        # small windows: hide the mascot list on the right so the page has room
        if hasattr(self, "right_panel") and hasattr(self, "center"):
            narrow = (x1 - x0) < 980
            shown = bool(self.right_panel.winfo_manager())
            if narrow and shown:
                self.right_panel.pack_forget()
            elif not narrow and not shown:
                self.right_panel.pack(side="right", fill="y", before=self.center)
        self.scene.square = self.maximised
        self.scene.resize(b["w"], b["h"])
        self.layout_chrome()

    # ---------- custom window chrome ----------
    def icon(self, fluent, fallback):
        return (fluent, ICON_FONT) if ICON_FONT else (fallback, FONT)

    def build_chrome(self):
        c = self.canvas
        # brand at the top of the sidebar
        self.brand_mark = c.create_text(0, 0, text="❄", fill=PURPLE_HI, font=(FONT, 15, "bold"),
                                        anchor="w", tags="chrome")
        self.brand_text = c.create_text(0, 0, text="Mascot Watcher", fill=FG, anchor="w",
                                        font=(FONT, 12, "bold"), tags="chrome")
        self.brand_line = c.create_line(0, 0, 0, 0, fill="#2a2a33", tags="chrome")
        # title bar
        self.title_text = c.create_text(0, 0, text="", fill=MUTED, anchor="w",
                                        font=(FONT, 10), tags="chrome")
        self.pill_status = CanvasPill(c, "● Stopped", RED, RED_DIM, "pill")
        self.pill_ver = CanvasPill(c, f"v{APP_VERSION}", MUTED, "#1a1a21", "pill")
        self.pill_count = CanvasPill(c, "0 mascots", AMBER, AMBER_DIM, "pill")
        self.pill_src = CanvasPill(c, "Mine Shack", BLUE, BLUE_DIM, "pill")
        self.pill_discord = self.pill_src   # kept for older code paths
        self.pill_shack = self.pill_src
        self.ctrl = {}
        for key, fl, fb in (("min", "\uE921", "–"), ("max", "\uE922", "□"), ("close", "\uE8BB", "✕")):
            t, f = self.icon(fl, fb)
            bg = round_rect(c, 0, 0, 1, 1, 9, fill="", outline="", tags=("chrome", f"ctl_{key}"))
            tx = c.create_text(0, 0, text=t, fill=FG, font=(f, 9 if ICON_FONT else 11),
                               tags=("chrome", f"ctl_{key}"))
            self.ctrl[key] = (bg, tx)
            hover = "#e81123" if key == "close" else "#ffffff22"
            c.tag_bind(f"ctl_{key}", "<Enter>", lambda _e, b=bg, h=hover: c.itemconfigure(
                b, fill=h if len(h) == 7 else mix(WIN, "#ffffff", 0.12)))
            c.tag_bind(f"ctl_{key}", "<Leave>", lambda _e, b=bg: c.itemconfigure(b, fill=""))
            c.tag_bind(f"ctl_{key}", "<ButtonRelease-1>", lambda _e, k=key: self.window_button(k))
        # resize grip
        self.grip = c.create_text(0, 0, text="◢", fill="#3a3a44", font=(FONT, 9),
                                  tags=("chrome", "grip"))
        c.tag_bind("grip", "<Enter>", lambda _e: c.configure(cursor="size_nw_se"))
        c.tag_bind("grip", "<Leave>", lambda _e: c.configure(cursor=""))
        c.tag_bind("grip", "<ButtonPress-1>", self._resize_start)
        c.tag_bind("grip", "<B1-Motion>", self._resize_move)
        # drag + double-click on empty title bar
        c.bind("<ButtonPress-1>", self._drag_start)
        c.bind("<B1-Motion>", self._drag_move)
        c.bind("<Double-Button-1>", lambda e: (self.boxes()["card"][1] <= e.y <= self.boxes()["card"][1]
                                                + CARD_HEAD) and self.window_button("max"))
        # nav: glow, sliding pill, indicator, items
        self.nav = {}
        self.nav_glow = [round_rect(c, 0, 0, 1, 1, 14, fill="", outline=BG, width=2, tags="nav")
                         for _ in range(3)]
        self.nav_pill = round_rect(c, 0, 0, 1, 1, 14, fill="#1d1530", outline="#5b3a9e",
                                   width=1, tags="nav")
        self.nav_bar = round_rect(c, 0, 0, 1, 1, 2, fill=PURPLE, outline="", tags="nav")
        self.nav_lines = []
        for entry in self.NAV:
            if entry is None:
                self.nav_lines.append(c.create_line(0, 0, 0, 0, fill="#26262f", tags="nav"))
                continue
            name, fl, fb = entry
            t, f = self.icon(fl, fb)
            hit = c.create_rectangle(0, 0, 0, 0, fill="", outline="", tags=("nav", f"nav_{name}"))
            ic = c.create_text(0, 0, text=t, fill=MUTED, font=(f, 12 if ICON_FONT else 13),
                               tags=("nav", f"nav_{name}"))
            tx = c.create_text(0, 0, text=name, fill=MUTED, anchor="w", font=(FONT, 10),
                               tags=("nav", f"nav_{name}"))
            badge = CanvasPill(c, "", FG, "#1a1a21", f"nav_{name}")
            c.itemconfigure(badge.bgid, state="hidden")
            c.itemconfigure(badge.tid, state="hidden")
            c.tag_bind(f"nav_{name}", "<ButtonRelease-1>", lambda _e, n=name: self.show_page(n))
            c.tag_bind(f"nav_{name}", "<Enter>", lambda _e, n=name: self.nav_hover(n, True))
            c.tag_bind(f"nav_{name}", "<Leave>", lambda _e, n=name: self.nav_hover(n, False))
            self.nav[name] = {"hit": hit, "icon": ic, "text": tx, "badge": badge, "y": 0}

    def layout_chrome(self):
        c = self.canvas
        b = self.boxes()
        w = b["w"]
        sx0, sy0, sx1, sy1 = b["side"]
        c.coords(self.brand_mark, sx0 + 22, sy0 + 34)
        c.coords(self.brand_text, sx0 + 52, sy0 + 34)
        c.coords(self.brand_line, sx0 + 18, sy0 + 64, sx1 - 18, sy0 + 64)
        # the main panel's top bar: page title left; pills and window buttons right
        cx0, cy0, cx1, cy1 = b["card"]
        mid = cy0 + CARD_HEAD / 2
        bw = 38
        for i, key in enumerate(("close", "max", "min")):
            x1 = cx1 - 12 - i * (bw + 4)
            bg, tx = self.ctrl[key]
            set_round_rect(c, bg, x1 - bw, mid - 15, x1, mid + 15, 9)
            c.coords(tx, x1 - bw / 2, mid)
        t, f = self.icon("\uE923" if self.maximised else "\uE922", "❐" if self.maximised else "□")
        c.itemconfigure(self.ctrl["max"][1], text=t)
        right = cx1 - 12 - 3 * (bw + 4) - 10
        for pl in (self.pill_status, self.pill_count, self.pill_src, self.pill_ver):
            right = pl.place(right, mid) - 8
        c.coords(self.title_text, cx0 + 24, mid)
        c.coords(self.grip, cx1 - 10, cy1 - 10)
        # nav items
        y = sy0 + 84
        line_i = 0
        for entry in self.NAV:
            if entry is None:
                c.coords(self.nav_lines[line_i], sx0 + 18, y + 4, sx1 - 18, y + 4)
                line_i += 1
                y += 12
                continue
            item = self.nav[entry[0]]
            item["y"] = y
            c.coords(item["hit"], sx0 + 10, y, sx1 - 10, y + 42)
            c.coords(item["icon"], sx0 + 36, y + 21)
            c.coords(item["text"], sx0 + 60, y + 21)
            if c.itemcget(item["badge"].tid, "state") != "hidden":
                item["badge"].place(sx1 - 22, y + 21)
            y += 46
        if self.page in self.nav and self.nav_y is None:
            self.nav_y = self.nav[self.page]["y"]
        self.draw_nav_pill()
        layer(c, "raise", "chrome")
        layer(c, "raise", "nav")
        layer(c, "raise", "flake", "scene")

    def draw_nav_pill(self):
        if self.nav_y is None:
            return
        c = self.canvas
        sx0, _, sx1, _ = self.boxes()["side"]
        x0, x1, y = sx0 + 12, sx1 - 12, self.nav_y
        set_round_rect(c, self.nav_pill, x0, y, x1, y + 42, 14)
        for i, g in enumerate(self.nav_glow):
            d = (i + 1) * 2
            set_round_rect(c, g, x0 - d, y - d, x1 + d, y + 42 + d, 14 + d)
        set_round_rect(c, self.nav_bar, sx0 + 3, y + 11, sx0 + 7, y + 31, 2)

    def nav_badge(self, name, text):
        badge = self.nav[name]["badge"]
        state = "normal" if text else "hidden"
        badge.config(text=text)
        self.canvas.itemconfigure(badge.bgid, state=state)
        self.canvas.itemconfigure(badge.tid, state=state)
        self.layout_chrome()

    # ---------- colours follow the background picture ----------
    def retheme(self, avg):
        """Re-tint every panel colour from the picture's average colour."""
        global WIN, WIN2, WIN3, LINE
        import colorsys
        r, g, b = [v / 255 for v in avg[:3]]
        hue, sat, _v = colorsys.rgb_to_hsv(r, g, b)
        sat = min(0.42, sat * 0.85)

        def tone(val, sv=sat):
            rr, gg, bb = colorsys.hsv_to_rgb(hue, sv, val)
            return _hex((rr * 255, gg * 255, bb * 255))
        new = {"WIN": tone(0.075), "WIN2": tone(0.105), "WIN3": tone(0.135), "LINE": tone(0.18, sat * .7)}
        old = {"WIN": WIN, "WIN2": WIN2, "WIN3": WIN3, "LINE": LINE}
        if old == new:
            return
        mapping = {old[k].lower(): new[k] for k in old}
        WIN, WIN2, WIN3, LINE = new["WIN"], new["WIN2"], new["WIN3"], new["LINE"]
        opts = ("bg", "highlightbackground", "activebackground", "selectcolor", "troughcolor",
                "buttonbackground", "highlightcolor")

        def walk(wd):
            for opt in opts:
                try:
                    v = str(wd.cget(opt)).lower()
                except (tk.TclError, AttributeError):
                    continue
                if v in mapping and not (opt == "highlightcolor" and v != old["LINE"].lower()):
                    try:
                        wd.configure(**{opt: mapping[v]})
                    except tk.TclError:
                        pass
            if isinstance(wd, Btn):
                wd.base = mapping.get(str(wd.base).lower(), wd.base)
                wd.hover = mapping.get(str(wd.hover).lower(), wd.hover)
                if hasattr(wd, "_border"):
                    wd._border = mapping.get(str(wd._border).lower(), wd._border)
            if isinstance(wd, tk.Text):
                for tag in wd.tag_names():
                    try:
                        v = str(wd.tag_cget(tag, "background")).lower()
                        if v in mapping:
                            wd.tag_config(tag, background=mapping[v])
                    except tk.TclError:
                        pass
            for child in wd.winfo_children():
                walk(child)
        walk(self.win)
        st = ttk.Style()
        st.configure("Treeview", background=WIN2, fieldbackground=WIN2, bordercolor=WIN2,
                     lightcolor=WIN2, darkcolor=WIN2)
        st.configure("Treeview.Heading", background=WIN3)
        st.configure("Vertical.TScrollbar", troughcolor=WIN2, bordercolor=WIN2)
        self.canvas.itemconfigure(self.nav_pill, fill=mix(WIN, PURPLE, 0.16))

    # ---------- window behaviour (no Windows title bar) ----------
    def _hwnd(self):
        import ctypes
        return ctypes.windll.user32.GetParent(self.root.winfo_id())

    def window_button(self, key):
        if key == "close":
            self.on_close()
        elif key == "min":
            try:
                import ctypes
                ctypes.windll.user32.ShowWindow(self._hwnd(), 6)   # SW_MINIMIZE
            except Exception:
                self.root.iconify()
        elif key == "max":
            if self.maximised:
                self.maximised = False
                if self.normal_geo:
                    self.root.geometry(self.normal_geo)
            else:
                self.normal_geo = self.root.geometry()
                x, y, w, h = 0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight()
                try:
                    import ctypes
                    from ctypes import wintypes
                    r = wintypes.RECT()
                    ctypes.windll.user32.SystemParametersInfoW(48, 0, ctypes.byref(r), 0)
                    x, y, w, h = r.left, r.top, r.right - r.left, r.bottom - r.top
                except Exception:
                    pass
                self.maximised = True
                self.root.geometry(f"{w}x{h}+{x}+{y}")
            self.place_window()

    def _drag_start(self, e):
        """Drag the window by the main panel's top bar or the sidebar's logo area."""
        self._drag = None
        b = self.boxes()
        cx0, cy0, cx1, _ = b["card"]
        sx0, sy0, sx1, _ = b["side"]
        in_head = cx0 <= e.x <= cx1 and cy0 <= e.y <= cy0 + CARD_HEAD
        in_brand = sx0 <= e.x <= sx1 and sy0 <= e.y <= sy0 + 64
        if not (in_head or in_brand):
            return
        for item in self.canvas.find_overlapping(e.x, e.y, e.x, e.y):
            if any(t.startswith("ctl_") for t in self.canvas.gettags(item)):
                return
        self._drag = (e.x_root - self.root.winfo_x(), e.y_root - self.root.winfo_y())

    def _drag_move(self, e):
        if getattr(self, "_drag", None):
            if self.maximised:
                self.window_button("max")
                self._drag = (self.root.winfo_width() // 2, e.y)
            self.root.geometry(f"+{e.x_root - self._drag[0]}+{e.y_root - self._drag[1]}")

    def _resize_start(self, e):
        self._rs = (e.x_root, e.y_root, self.root.winfo_width(), self.root.winfo_height())

    def _resize_move(self, e):
        x, y, w, h = self._rs
        nw, nh = max(1080, w + e.x_root - x), max(680, h + e.y_root - y)
        self.root.geometry(f"{nw}x{nh}")

    # ---------- effects ----------
    def fx_loop(self):
        """One animation frame (~60 fps): glow pulse, status breathing, particles, shake."""
        self.phase += 0.05
        pulse = 0.55 + 0.25 * math.sin(self.phase)
        self.flash *= 0.94
        col = mix(PURPLE, "#ffffff", self.flash * 0.6)
        strength = min(1.0, pulse + self.flash)
        for i, ring in enumerate(self.nav_glow):
            fall = (1 - i / len(self.nav_glow)) ** 1.6 * 0.55
            self.canvas.itemconfigure(ring, outline=mix("#0d0d12", col, strength * fall))
        # nav pill glides to the selected tab
        if self.page in self.nav:
            target = self.nav[self.page]["y"]
            if self.nav_y is None:
                self.nav_y = target
            elif abs(self.nav_y - target) > 0.4:
                self.nav_y += (target - self.nav_y) * 0.25
                self.draw_nav_pill()
            elif self.nav_y != target:
                self.nav_y = target
                self.draw_nav_pill()

        # breathing status light
        if self.started_at:
            b = 0.5 + 0.5 * math.sin(self.phase * 1.6)
            self.pill_status.config(fg=mix(GREEN, "#ffffff", b * 0.45))
            self.feed_dot.config(fg=mix(GREEN_DIM, GREEN, 0.4 + 0.6 * b))

        # screen shake (moves the whole window a little)
        if self.shake > 0.01 and not self.maximised:
            if not hasattr(self, "_shake_home"):
                self._shake_home = (self.root.winfo_x(), self.root.winfo_y())
            self.shake *= 0.88
            dx = int(math.sin(self.shake * 40) * 9 * self.shake)
            self.root.geometry(f"+{self._shake_home[0] + dx}+{self._shake_home[1]}")
        elif hasattr(self, "_shake_home"):
            self.root.geometry(f"+{self._shake_home[0]}+{self._shake_home[1]}")
            del self._shake_home
            self.shake = 0

        # confetti
        alive = []
        for p in self.particles:
            pid, x, y, vx, vy, life, col0 = p
            vy += 0.35
            vx *= 0.985
            x, y, life = x + vx, y + vy, life - 1
            if life <= 0 or y > self.canvas.winfo_height() + 20:
                self.canvas.delete(pid)
                continue
            size = 2 + 5 * (life / 70)
            self.canvas.coords(pid, x - size, y - size, x + size, y + size)
            self.canvas.itemconfigure(pid, fill=mix("#000000", col0, min(1, life / 30)))
            alive.append([pid, x, y, vx, vy, life, col0])
        self.particles = alive

        # count-up numbers
        for k in self.shown:
            target = self.counts[k]
            if abs(self.shown[k] - target) > 0.01:
                self.shown[k] += (target - self.shown[k]) * 0.18
                if abs(self.shown[k] - target) < 0.5:
                    self.shown[k] = target
                self.tiles[k].config(text=str(int(round(self.shown[k]))))
        self.root.after(16, self.fx_loop)

    def celebrate(self):
        """Confetti burst from the window edges, glow flash and a little shake."""
        self.flash = 1.0
        self.shake = 1.0
        x0, y0, x1, y1 = self.win_box
        colors = (PURPLE_HI, GREEN, AMBER, BLUE, RED, "#ffffff", "#ff8de1")
        for _ in range(140):
            side = random.random()
            if side < 0.35:      # top edge
                x, y = random.uniform(x0, x1), y0
                vx, vy = random.uniform(-4, 4), random.uniform(-11, -4)
            elif side < 0.55:    # left edge
                x, y = x0, random.uniform(y0, y1)
                vx, vy = random.uniform(-10, -3), random.uniform(-7, 1)
            elif side < 0.75:    # right edge
                x, y = x1, random.uniform(y0, y1)
                vx, vy = random.uniform(3, 10), random.uniform(-7, 1)
            else:                # bottom edge
                x, y = random.uniform(x0, x1), y1
                vx, vy = random.uniform(-5, 5), random.uniform(-4, 2)
            col = random.choice(colors)
            shape = self.canvas.create_oval if random.random() < 0.6 else self.canvas.create_rectangle
            pid = shape(x, y, x + 4, y + 4, fill=col, width=0, tags="fx")
            self.particles.append([pid, x, y, vx, vy, random.randint(45, 80), col])
        layer(self.canvas, "raise", "fx")

    def grab_attention(self):
        """Flash the taskbar button and, if switched on, bring the app back from minimised."""
        try:
            import ctypes

            class FLASHWINFO(ctypes.Structure):
                _fields_ = [("cbSize", ctypes.c_uint), ("hwnd", ctypes.c_void_p),
                            ("dwFlags", ctypes.c_uint), ("uCount", ctypes.c_uint),
                            ("dwTimeout", ctypes.c_uint)]
            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id())
            info = FLASHWINFO(ctypes.sizeof(FLASHWINFO), hwnd, 0x3 | 0xC, 0, 0)  # flash until focused
            ctypes.windll.user32.FlashWindowEx(ctypes.byref(info))
        except Exception:
            pass
        if self.restore_var.get():
            try:
                import ctypes
                ctypes.windll.user32.ShowWindow(self._hwnd(), 9)   # SW_RESTORE
            except Exception:
                pass
            if self.root.state() in ("iconic", "withdrawn"):
                self.root.deiconify()
            self.root.lift()
            self.root.attributes("-topmost", True)
            self.root.after(400, lambda: self.root.attributes("-topmost", False))
            try:
                self.root.focus_force()
            except tk.TclError:
                pass

    def slam(self, mascot, then):
        """Big angled banner that slams in over everything, then whips away."""
        key = "#010203"
        try:
            ov = tk.Toplevel(self.root)
            ov.overrideredirect(True)
            ov.attributes("-topmost", True)
            ov.attributes("-transparentcolor", key)
        except tk.TclError:
            then()
            return
        W, H = 1000, 300
        if self.root.state() in ("iconic", "withdrawn") or not self.root.winfo_viewable():
            rx = (self.root.winfo_screenwidth() - W) // 2
            ry = (self.root.winfo_screenheight() - H) // 2
        else:
            rx = self.root.winfo_rootx() + (self.root.winfo_width() - W) // 2
            ry = self.root.winfo_rooty() + (self.root.winfo_height() - H) // 2
        ov.geometry(f"{W}x{H}+{rx}+{ry}")
        c = tk.Canvas(ov, width=W, height=H, bg=key, highlightthickness=0)
        c.pack()
        name = mascot.upper()
        frames_in, hold, frames_out = 9, 45, 8

        def draw(off, scale):
            c.delete("all")
            # three stacked slanted slabs
            for dx, dy, col in ((22, 18, "#000000"), (10, 8, PURPLE_DIM), (0, 0, PURPLE)):
                x = off + dx
                c.create_polygon(x + 90, 40 + dy, x + W - 20, 20 + dy, x + W - 90, 250 + dy,
                                 x + 20, 275 + dy, fill=col, outline="")
            c.create_polygon(off + 60, 222, off + W - 120, 205, off + W - 140, 240, off + 50, 255,
                             fill=GREEN, outline="")
            size = int(92 * scale)
            c.create_text(off + W / 2 + 6, 112 + 6, text=name, fill="#000000",
                          font=(FONT, size, "bold italic"))
            c.create_text(off + W / 2, 112, text=name, fill="#ffffff",
                          font=(FONT, size, "bold italic"))
            c.create_text(off + W / 2 - 10, 230, text="IS ONLINE!", fill="#04140c",
                          font=(FONT, int(26 * scale), "bold italic"))

        def run(i=0):
            if not ov.winfo_exists():
                return
            if i < frames_in:                          # slam in from the left, oversized
                t = ease_out(i / frames_in)
                draw(-W * (1 - t), 1.35 - 0.35 * t)
            elif i < frames_in + hold:                 # tiny wobble while holding
                k = i - frames_in
                draw(math.sin(k * 0.9) * 6 * max(0, 1 - k / 12), 1.0)
            elif i < frames_in + hold + frames_out:    # whip off to the right
                t = (i - frames_in - hold) / frames_out
                draw(W * 1.2 * t * t, 1.0)
            else:
                ov.destroy()
                then()
                return
            ov.after(16, run, i + 1)
        run()

    def flash_widget(self, w, color, base, steps=12):
        def step(i=0):
            try:
                w.config(bg=mix(color, base, i / steps))
            except tk.TclError:
                return
            if i < steps:
                w.after(25, step, i + 1)
        step()



    def build_right(self, body):
        r = panel(body, width=300)
        r.pack(side="right", fill="y")
        r.pack_propagate(False)
        self.right_panel = r
        tk.Label(r, text="Mascots", bg=WIN2, fg=FG, font=(FONT, 12, "bold")).pack(
            anchor="w", padx=14, pady=(14, 8))
        self.search_var = tk.StringVar()
        se = tk.Entry(r, textvariable=self.search_var, bg=WIN3, fg=FG, insertbackground=FG,
                      relief="flat", font=(FONT, 10), highlightthickness=1,
                      highlightbackground=LINE, highlightcolor=PURPLE)
        se.pack(fill="x", padx=14, ipady=6)
        se.insert(0, "")
        self.search_var.trace_add("write", lambda *_: self.fill_quick_list())

        holder = tk.Frame(r, bg=WIN2)
        holder.pack(fill="both", expand=True, padx=(14, 6), pady=10)
        self.quick_canvas = tk.Canvas(holder, bg=WIN2, highlightthickness=0)
        sb = ttk.Scrollbar(holder, orient="vertical", command=self.quick_canvas.yview)
        self.quick = tk.Frame(self.quick_canvas, bg=WIN2)
        self.quick.bind("<Configure>", lambda _e: self.quick_canvas.configure(
            scrollregion=self.quick_canvas.bbox("all")))
        self.quick_win = self.quick_canvas.create_window(0, 0, anchor="nw", window=self.quick)
        self.quick_canvas.bind("<Configure>", lambda e: self.quick_canvas.itemconfigure(
            self.quick_win, width=e.width))
        self.quick_canvas.configure(yscrollcommand=sb.set)
        self.quick_canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.quick_canvas.bind_all("<MouseWheel>", self._wheel)

        tk.Frame(r, bg=LINE, height=1).pack(fill="x")
        foot = tk.Frame(r, bg=WIN2)
        foot.pack(fill="x", padx=14, pady=10)
        tk.Label(foot, text="Watching:", bg=WIN2, fg=MUTED, font=(MONO, 10)).pack(side="left")
        self.src_label = tk.Label(foot, text="", bg=WIN2, fg=GREEN, font=(MONO, 10))
        self.src_label.pack(side="left", padx=6)
        self.fill_quick_list()

    def _wheel(self, e):
        w = self.root.winfo_containing(e.x_root, e.y_root)
        while w is not None:
            if w is self.quick_canvas or w in (getattr(self, "mascot_grid_canvas", None),
                                               getattr(self, "route_canvas", None),
                                               *getattr(self, "scroll_canvases", [])):
                w.yview_scroll(int(-e.delta / 120), "units")
                return
            w = getattr(w, "master", None)

    def fill_quick_list(self):
        for child in self.quick.winfo_children():
            child.destroy()
        q = self.search_var.get().strip().lower()
        self.quick_ago = []
        for name in MASCOTS:
            if q and q not in name.lower() and q not in self.info(name)[2].lower():
                continue
            on = self.mascot_on[name]
            item = tk.Frame(self.quick, bg=WIN3, cursor="hand2")
            item.pack(fill="x", pady=4)
            b = self.badge(item, name, 34, WIN3)
            b.pack(side="left", padx=(10, 0), pady=8)
            left = tk.Frame(item, bg=WIN3)
            left.pack(side="left", padx=10, pady=6)
            a = tk.Label(left, text=name, bg=WIN3, fg=FG, font=(FONT, 10, "bold"), anchor="w")
            a.pack(anchor="w")
            r = tk.Label(left, text=self.info(name)[2], bg=WIN3, fg=MUTED, font=(FONT, 9),
                         anchor="w")
            r.pack(anchor="w")
            c = tk.Label(left, text="Alerts on" if on else "Alerts off", bg=WIN3,
                         fg=GREEN if on else FAINT, font=(FONT, 9, "bold"), anchor="w")
            c.pack(anchor="w")
            ls = tk.Label(left, text=self.visit_line(name), bg=WIN3, fg=self.ago_colour(name),
                          font=(FONT, 8), anchor="w")
            ls.pack(anchor="w")
            self.quick_ago.append((ls, name))
            t = tk.Label(item, text="●" if on else "○", bg=WIN3, fg=PURPLE if on else FAINT,
                         font=(FONT, 15))
            t.pack(side="right", padx=12)
            for wdg in (item, b, left, a, r, c, ls, t):
                wdg.bind("<Button-1>", lambda _e, n=name: self.toggle_mascot(n))

    def badge(self, parent, name, size, bg):
        """Round badge: your own icon if you've set one, otherwise an original symbol badge."""
        c = tk.Canvas(parent, width=size, height=size, bg=bg, highlightthickness=0)
        self.paint_badge(c, name, size)
        return c

    def paint_badge(self, c, name, size):
        c.delete("all")
        sym, col, _role = self.info(name)
        path = self.icons.get(name)
        img = self.load_icon(path, size) if path else None
        if img:
            c.create_image(size / 2, size / 2, image=img)
            c.create_oval(1, 1, size - 1, size - 1, outline=col, width=2)
            c._img = img
        else:
            c.create_oval(1, 1, size - 1, size - 1, fill=mix(col, "#000000", 0.35), outline=col,
                          width=2)
            c.create_text(size / 2, size / 2, text=sym, fill="#ffffff",
                          font=(FONT, int(size * 0.42), "bold"))

    def load_icon(self, path, size):
        key = (path, size)
        if key in self.icon_cache:
            return self.icon_cache[key]
        if not HAVE_PIL or not Path(path).exists():
            return None
        try:
            im = ImageOps.fit(Image.open(path).convert("RGBA"), (size, size), Image.LANCZOS)
            mask = Image.new("L", (size * 4, size * 4), 0)
            from PIL import ImageDraw
            ImageDraw.Draw(mask).ellipse((0, 0, size * 4 - 1, size * 4 - 1), fill=255)
            im.putalpha(mask.resize((size, size), Image.LANCZOS))
            photo = ImageTk.PhotoImage(im)
        except Exception:
            return None
        self.icon_cache[key] = photo
        return photo

    def set_icon(self, name):
        path = filedialog.askopenfilename(
            title=f"Choose an icon for {name}",
            filetypes=[("Images", "*.png *.jpg *.jpeg *.webp *.gif *.bmp"), ("All files", "*.*")])
        if not path:
            return
        folder = _SETTINGS_DIR / "icons"
        folder.mkdir(exist_ok=True)
        slug = re.sub(r"[^a-z0-9]+", "_", name.lower())
        dest = folder / (slug + Path(path).suffix.lower())
        try:
            for old in folder.glob(slug + ".*"):
                old.unlink()
            shutil.copy(path, dest)
        except Exception as e:
            self.log(f"⚠ Couldn't use that icon: {e}")
            return
        self.icons[name] = str(dest)
        self.icon_cache.clear()
        self.refresh_badges()
        self.save_settings()
        self.log(f"Icon set for {name}")

    def reset_icon(self, name):
        if self.icons.pop(name, None):
            self.icon_cache.clear()
            self.refresh_badges()
            self.save_settings()
            self.log(f"{name} back to the default badge")

    def refresh_badges(self):
        for name, card in self.mascot_cards.items():
            self.paint_badge(card[3], name, 38)
            card[5].config(text=self.info(name)[2])
        self.fill_quick_list()

    def info(self, name):
        """(symbol, colour, description) with your edits applied over the defaults."""
        sym, col, role = MASCOT_INFO[name]
        c = self.badge_custom.get(name, {})
        return c.get("sym") or sym, c.get("col") or col, c.get("role") or role

    def edit_badge(self, name):
        """Small editor: symbol, colour, description, picture, with a live preview."""
        win = tk.Toplevel(self.root)
        win.title(f"Edit {name}'s badge")
        win.configure(bg=WIN)
        win.resizable(False, False)
        win.transient(self.root)
        win.attributes("-topmost", True)
        dark_titlebar(win)
        tk.Frame(win, bg=PURPLE, height=4).pack(fill="x")
        body = tk.Frame(win, bg=WIN)
        body.pack(padx=24, pady=18)

        sym0, col0, role0 = self.info(name)
        state = {"col": col0}

        top = tk.Frame(body, bg=WIN)
        top.pack(fill="x")
        prev = tk.Canvas(top, width=96, height=96, bg=WIN, highlightthickness=0)
        prev.pack(side="left")
        names = tk.Frame(top, bg=WIN)
        names.pack(side="left", padx=16)
        tk.Label(names, text=name, bg=WIN, fg=FG, font=(FONT, 18, "bold")).pack(anchor="w")
        prev_role = tk.Label(names, text=role0, bg=WIN, fg=MUTED, font=(FONT, 10))
        prev_role.pack(anchor="w")

        def field(label):
            tk.Label(body, text=label, bg=WIN, fg=MUTED, font=(FONT, 9, "bold")).pack(
                anchor="w", pady=(14, 4))

        field("Symbol (any letter, symbol or emoji)")
        sym_var = tk.StringVar(value=sym0)
        srow = tk.Frame(body, bg=WIN)
        srow.pack(fill="x")
        tk.Entry(srow, textvariable=sym_var, width=6, bg=WIN3, fg=FG, insertbackground=FG,
                 relief="flat", font=(FONT, 14), justify="center", highlightthickness=1,
                 highlightbackground=LINE, highlightcolor=PURPLE).pack(side="left", ipady=4)
        for quick in ("✂", "❄", "⚓", "♫", "★", "⚙", "☯", "♣", "⚑", "✿", "◆", "🐧", "👑", "🔥"):
            b = tk.Label(srow, text=quick, bg=WIN2, fg=FG, font=(FONT, 11), width=2,
                         cursor="hand2")
            b.pack(side="left", padx=2)
            b.bind("<Button-1>", lambda _e, q=quick: sym_var.set(q))

        field("Colour")
        crow = tk.Frame(body, bg=WIN)
        crow.pack(fill="x")
        swatches = ("#e5484d", "#f97316", "#ca8a04", "#16a34a", "#0891b2", "#2563eb",
                    "#7c5cff", "#a855f7", "#d946ef", "#e11d48", "#64748b", "#9fb4c7")
        for sw in swatches:
            b = tk.Label(crow, bg=sw, width=2, cursor="hand2", relief="flat")
            b.pack(side="left", padx=2, ipady=6)
            b.bind("<Button-1>", lambda _e, c=sw: pick(c))

        def custom_colour():
            res = colorchooser.askcolor(color=state["col"], parent=win, title="Pick a colour")
            if res and res[1]:
                pick(res[1])
        Btn(crow, "Custom…", custom_colour, pady=3).pack(side="left", padx=(8, 0))

        field("Description")
        role_var = tk.StringVar(value=role0)
        tk.Entry(body, textvariable=role_var, bg=WIN3, fg=FG, insertbackground=FG, relief="flat",
                 font=(FONT, 10), highlightthickness=1, highlightbackground=LINE,
                 highlightcolor=PURPLE).pack(fill="x", ipady=5)

        field("Picture")
        prow = tk.Frame(body, bg=WIN)
        prow.pack(fill="x")
        pic_lbl = tk.Label(prow, bg=WIN, fg=MUTED, font=(FONT, 9))

        def use_pic():
            self.set_icon(name)
            redraw()

        def drop_pic():
            self.reset_icon(name)
            redraw()
        Btn(prow, "🖼  Use my own picture…", use_pic, pady=4).pack(side="left")
        Btn(prow, "Remove picture", drop_pic, pady=4).pack(side="left", padx=6)
        pic_lbl.pack(side="left", padx=6)

        def redraw(*_):
            # draw a temporary badge using what's typed so far
            saved = self.badge_custom.get(name)
            self.badge_custom[name] = {"sym": sym_var.get().strip()[:3], "col": state["col"],
                                       "role": role_var.get().strip()}
            self.paint_badge(prev, name, 96)
            prev_role.config(text=self.info(name)[2])
            if saved is None:
                self.badge_custom.pop(name)
            else:
                self.badge_custom[name] = saved
            pic_lbl.config(text="Using your picture (it covers the symbol)"
                           if self.icons.get(name) else "")

        def pick(c):
            state["col"] = c
            redraw()
        sym_var.trace_add("write", redraw)
        role_var.trace_add("write", redraw)

        def save():
            d0 = MASCOT_INFO[name]
            entry = {}
            sym = sym_var.get().strip()[:3]
            role = role_var.get().strip()
            if sym and sym != d0[0]:
                entry["sym"] = sym
            if state["col"].lower() != d0[1].lower():
                entry["col"] = state["col"]
            if role and role != d0[2]:
                entry["role"] = role
            if entry:
                self.badge_custom[name] = entry
            else:
                self.badge_custom.pop(name, None)
            self.refresh_badges()
            self.save_settings()
            self.log(f"Updated {name}'s badge")
            win.destroy()

        def reset():
            sym_var.set(MASCOT_INFO[name][0])
            role_var.set(MASCOT_INFO[name][2])
            pick(MASCOT_INFO[name][1])

        row = tk.Frame(body, bg=WIN)
        row.pack(fill="x", pady=(20, 0))
        Btn(row, "Reset to default", reset).pack(side="left")
        Btn(row, "Cancel", win.destroy).pack(side="right")
        Btn(row, "Save", save, bg=PURPLE, hover=PURPLE_HI, fg="#ffffff", border=PURPLE).pack(
            side="right", padx=6)
        redraw()
        win.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - win.winfo_reqwidth()) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - win.winfo_reqheight()) // 2
        win.geometry(f"+{max(0, x)}+{max(0, y)}")

    # ---------- pages ----------
    def show_page(self, name):
        if name == self.page:
            return
        old = self.page
        self.page = name
        for n, f in self.pages.items():
            if n != name:
                f.place_forget()
        page = self.pages[name]
        steps = 12

        def slide(i=0):
            t = ease_out(i / steps)
            page.place(x=int(46 * (1 - t)), y=0, relwidth=1, relheight=1)
            if i < steps and self.page == name:
                self.root.after(16, slide, i + 1)
        slide()
        if old is None:
            page.place(x=0, y=0, relwidth=1, relheight=1)
        for n, item in self.nav.items():
            col = "#ffffff" if n == name else MUTED
            self.canvas.itemconfigure(item["icon"], fill=PURPLE_HI if n == name else MUTED)
            self.canvas.itemconfigure(item["text"], fill=col,
                                      font=(FONT, 10, "bold" if n == name else "normal"))
        if name == "Tracker":
            self.unread = 0
            self.nav_badge("Tracker", "")
        self.canvas.itemconfigure(self.title_text, text=f"Mascot Watcher  /  {name}")

    def nav_hover(self, name, inside):
        if name == self.page:
            return
        item = self.nav[name]
        self.canvas.itemconfigure(item["text"], fill=FG if inside else MUTED)
        self.canvas.itemconfigure(item["icon"], fill=FG if inside else MUTED)
        self.canvas.configure(cursor="hand2" if inside else "")

    def build_dashboard(self, f):
        tabs = tk.Frame(f, bg=WIN)
        tabs.pack(fill="x")
        t = tk.Frame(tabs, bg=WIN2, highlightthickness=1, highlightbackground=LINE)
        t.pack(side="left")
        tk.Label(t, text="Recent sightings", bg=WIN2, fg=FG, font=(FONT, 10), padx=14, pady=6).pack(
            side="left")
        self.feed_dot = tk.Label(t, text="●", bg=WIN2, fg=FAINT, font=(FONT, 9))
        self.feed_dot.pack(side="left", padx=(0, 12))

        feed = panel(f)
        feed.pack(fill="both", expand=True)
        stats = tk.Frame(feed, bg=WIN2)
        stats.pack(fill="x", padx=14, pady=(12, 6))
        self.tiles = {}
        for i, (key, label, col) in enumerate((("uptime", "Uptime", PURPLE_HI),
                                               ("checked", "Notifications", BLUE),
                                               ("discord", "From Discord", AMBER),
                                               ("found", "Mascots found", GREEN))):
            box = tk.Frame(stats, bg=WIN3)
            box.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 8, 0))
            stats.columnconfigure(i, weight=1)
            tk.Label(box, text=label, bg=WIN3, fg=MUTED, font=(FONT, 9)).pack(
                anchor="w", padx=10, pady=(8, 0))
            v = tk.Label(box, text="0", bg=WIN3, fg=col, font=(FONT, 17, "bold"))
            v.pack(anchor="w", padx=10, pady=(0, 8))
            self.tiles[key] = v
        self.tiles["uptime"].config(text="--")
        self.tree = ttk.Treeview(feed, columns=("time", "mascot", "server", "room"),
                                 show="headings", height=6)
        for col, w in (("time", 80), ("mascot", 110), ("server", 130), ("room", 160)):
            self.tree.heading(col, text=col.title())
            self.tree.column(col, width=w, anchor="w")
        self.tree.pack(fill="both", expand=True, padx=14, pady=(6, 12))
        self.tree.bind("<Double-1>", lambda _e: webbrowser.open(self.url_var.get()))

        row = tk.Frame(f, bg=WIN)
        row.pack(fill="x", pady=10)
        self.btn = Btn(row, "▶  Start", self.toggle, bg=PURPLE, hover=PURPLE_HI, fg="#ffffff",
                       border=PURPLE, font=(FONT, 11, "bold"), padx=30, pady=9)
        self.btn.pack(side="left")
        for text, cmd in (("🔔  Test alert", self.test_alert),
                          ("↗  Open CPJ", lambda: webbrowser.open(self.url_var.get())),
                          ("🗑  Clear", self.clear_found)):
            Btn(row, text, cmd, bg=WIN2, hover=WIN3, pady=9).pack(side="left", padx=(8, 0))

        con = panel(f)
        con.pack(fill="x")
        ch = tk.Frame(con, bg=WIN2)
        ch.pack(fill="x", padx=12, pady=(8, 0))
        tk.Label(ch, text="Console", bg=WIN2, fg=FG, font=(FONT, 10, "bold")).pack(side="left")
        clr = tk.Label(ch, text="🗑", bg=WIN2, fg=MUTED, cursor="hand2", font=(FONT, 10))
        clr.pack(side="right")
        clr.bind("<Button-1>", lambda _e: self.clear_log())
        self.mini_log = tk.Text(con, height=6, bg=WIN2, fg="#c9c9d9", relief="flat",
                                font=(MONO, 9), state="disabled", borderwidth=0)
        self.mini_log.pack(fill="x", padx=12, pady=(4, 10))
        self.style_log(self.mini_log)

    def build_mascots_page(self, f):
        top = tk.Frame(f, bg=WIN)
        top.pack(fill="x")
        tk.Label(top, text="Mascots", bg=WIN, fg=FG, font=(FONT, 16, "bold")).pack(side="left")
        Btn(top, "All off", lambda: self.set_all(False), bg=WIN2, hover=WIN3, pady=5).pack(
            side="right")
        Btn(top, "All on", lambda: self.set_all(True), bg=WIN2, hover=WIN3, pady=5).pack(
            side="right", padx=6)
        tk.Label(f, text="Click a mascot to switch alerts on or off. Right-click (or the picture "
                         "button) to use your own icon.", bg=WIN, fg=MUTED, font=(FONT, 9)).pack(
            anchor="w", pady=(2, 8))
        holder = tk.Frame(f, bg=WIN)
        holder.pack(fill="both", expand=True)
        cv = tk.Canvas(holder, bg=WIN, highlightthickness=0)
        sb = ttk.Scrollbar(holder, orient="vertical", command=cv.yview)
        grid = tk.Frame(cv, bg=WIN)
        grid.bind("<Configure>", lambda _e: cv.configure(scrollregion=cv.bbox("all")))
        gid = cv.create_window(0, 0, anchor="nw", window=grid)
        cv.bind("<Configure>", lambda e: cv.itemconfigure(gid, width=e.width))
        cv.configure(yscrollcommand=sb.set)
        cv.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.mascot_grid_canvas = cv
        self.mascot_cards = {}
        cols = 3
        for i, name in enumerate(MASCOTS):
            c = tk.Frame(grid, bg=WIN2, highlightthickness=1, cursor="hand2")
            c.grid(row=i // cols, column=i % cols, sticky="nsew",
                   padx=(0 if i % cols == 0 else 8, 0), pady=4)
            grid.columnconfigure(i % cols, weight=1, uniform="m")
            b = self.badge(c, name, 38, WIN2)
            b.pack(side="left", padx=(10, 8), pady=10)
            txt = tk.Frame(c, bg=WIN2)
            txt.pack(side="left", fill="x", expand=True)
            nm = tk.Label(txt, text=name, bg=WIN2, font=(FONT, 10, "bold"), anchor="w")
            nm.pack(anchor="w")
            role = tk.Label(txt, text=self.info(name)[2], bg=WIN2, fg=MUTED, font=(FONT, 8),
                            anchor="w")
            role.pack(anchor="w")
            st_row = tk.Frame(txt, bg=WIN2)
            st_row.pack(anchor="w", pady=(3, 0))
            st = pill(st_row, "", FG, WIN3)
            st.config(padx=8, pady=1, font=(FONT, 8, "bold"))
            st.pack(side="left")
            vis = tk.Label(st_row, text=self.visit_line(name), bg=WIN2,
                           fg=self.ago_colour(name), font=(FONT, 8))
            vis.pack(side="left", padx=(6, 0))
            ic = tk.Label(c, text="🖼", bg=WIN2, fg=MUTED, cursor="hand2", font=(FONT, 10))
            ic.pack(side="right", anchor="n", padx=6, pady=4)
            ic.bind("<Button-1>", lambda _e, n=name: self.edit_badge(n))
            for w in (c, b, txt, nm, role, st):
                w.bind("<Button-1>", lambda _e, n=name: self.toggle_mascot(n))
                w.bind("<Button-3>", lambda e, n=name: self.icon_menu(e, n))
            self.mascot_cards[name] = (c, nm, st, b, txt, role, vis)
            self.paint_card(name)

    def icon_menu(self, e, name):
        m = tk.Menu(self.root, tearoff=0, bg=WIN2, fg=FG, activebackground=PURPLE,
                    activeforeground="#ffffff", bd=0)
        m.add_command(label=f"Edit {name}'s badge…", command=lambda: self.edit_badge(name))
        m.add_command(label=f"Use my own picture for {name}…", command=lambda: self.set_icon(name))
        m.add_command(label="Back to default badge", command=lambda: self.reset_icon(name))
        m.tk_popup(e.x_root, e.y_root)

    def set_all(self, on):
        for n in MASCOTS:
            self.mascot_on[n] = on
            self.paint_card(n)
        self.fill_quick_list()
        self.save_settings()
        self.update_pills()
        self.log("All mascots " + ("on" if on else "off"))

    def paint_card(self, name):
        c, nm, st, b, txt, role, _vis = self.mascot_cards[name]
        on = self.mascot_on[name]
        c.config(highlightbackground=PURPLE if on else LINE)
        nm.config(fg=FG if on else MUTED)
        st.config(text="ON" if on else "OFF", fg=GREEN if on else FAINT,
                  bg=GREEN_DIM if on else WIN3)

    def toggle_mascot(self, name):
        self.mascot_on[name] = not self.mascot_on[name]
        self.paint_card(name)
        self.flash_widget(self.mascot_cards[name][0], PURPLE if self.mascot_on[name] else WIN3, WIN2)
        self.fill_quick_list()
        self.save_settings()
        self.update_pills()
        self.log(f"{name} alerts {'on' if self.mascot_on[name] else 'off'}")

    def build_console_page(self, f):
        top = tk.Frame(f, bg=WIN)
        top.pack(fill="x", pady=(0, 8))
        tk.Label(top, text="Console", bg=WIN, fg=FG, font=(FONT, 16, "bold")).pack(side="left")
        Btn(top, "🗑  Clear", self.clear_log, bg=WIN2, hover=WIN3).pack(side="right")
        box = panel(f)
        box.pack(fill="both", expand=True)
        self.log_box = scrolledtext.ScrolledText(box, bg=WIN2, fg="#c9c9d9", relief="flat",
                                                 font=(MONO, 10), state="disabled",
                                                 borderwidth=0)
        self.log_box.pack(fill="both", expand=True, padx=10, pady=10)
        self.style_log(self.log_box)

    def style_log(self, box):
        box.tag_config("time", foreground=FAINT)
        box.tag_config("star", foreground=GREEN)
        box.tag_config("warn", foreground=AMBER)

    def scroller(self, page):
        """A vertically scrolling area inside a page; returns the frame to fill."""
        cv = tk.Canvas(page, bg=WIN, highlightthickness=0)
        sb = ttk.Scrollbar(page, orient="vertical", command=cv.yview)
        inner = tk.Frame(cv, bg=WIN)
        inner.bind("<Configure>", lambda _e: cv.configure(scrollregion=cv.bbox("all")))
        wid = cv.create_window(0, 0, anchor="nw", window=inner)
        cv.bind("<Configure>", lambda e: cv.itemconfigure(wid, width=e.width))
        cv.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        cv.pack(side="left", fill="both", expand=True)
        self.scroll_canvases = getattr(self, "scroll_canvases", []) + [cv]
        return inner

    def build_settings(self, f, s):
        head = tk.Frame(f, bg=WIN)
        head.pack(fill="x", pady=(6, 0), padx=(0, 10))
        tk.Label(head, text="Settings", bg=WIN, fg=FG, font=(FONT, 16, "bold")).pack(side="left")
        Btn(head, "⟳  Check for update", lambda: self.check_updates(silent=False), bg=PURPLE,
            hover=PURPLE_HI, fg="#ffffff", border=PURPLE, pady=5).pack(side="right")
        tk.Label(f, text=f"Saved automatically  ·  you have v{APP_VERSION}", bg=WIN, fg=MUTED,
                 font=(FONT, 10)).pack(anchor="w", pady=(2, 10))

        box = panel(f)
        box.pack(fill="x")
        inner = tk.Frame(box, bg=WIN2)
        inner.pack(fill="x", padx=16, pady=14)
        tk.Label(inner, text="Servers and channels to watch", bg=WIN2, fg=MUTED,
                 font=(FONT, 9, "bold")).pack(anchor="w")
        src = list(s.get("sources") or ["Mine Shack"])
        if not s.get("sources_v2") and not any(x.lower() == "mascot ping" for x in src):
            src.append("Mascot Ping")     # Mine Shack's pings always say this
        self.src_var = tk.StringVar(value=", ".join(src))
        tk.Entry(inner, textvariable=self.src_var, bg=WIN3, fg=FG, insertbackground=FG,
                 relief="flat", font=(FONT, 10), highlightthickness=1, highlightbackground=LINE,
                 highlightcolor=PURPLE).pack(fill="x", ipady=6, pady=(4, 2))
        tk.Label(inner, text="Separate with commas. A Discord notification counts when it mentions "
                             "any of these, e.g. Mine Shack, waver, m-test.", bg=WIN2, fg=FAINT,
                 font=(FONT, 8), wraplength=520, justify="left").pack(anchor="w", pady=(0, 10))
        self.src_var.trace_add("write", lambda *_: (self.save_settings(), self.update_pills()))
        tk.Label(inner, text="CPJ address", bg=WIN2, fg=MUTED, font=(FONT, 9, "bold")).pack(
            anchor="w")
        self.url_var = tk.StringVar(value=s["url"])
        tk.Entry(inner, textvariable=self.url_var, bg=WIN3, fg=FG, insertbackground=FG,
                 relief="flat", font=(FONT, 10), highlightthickness=1, highlightbackground=LINE,
                 highlightcolor=PURPLE).pack(fill="x", ipady=6, pady=(4, 10))
        self.open_var = tk.BooleanVar(value=s["open_cpj"])
        self.beep_var = tk.BooleanVar(value=s["beep"])
        self.restore_var = tk.BooleanVar(value=s.get("restore", True))
        for text, var in (("Open CPJ in my browser when a mascot is found", self.open_var),
                          ("Beep when a mascot is found", self.beep_var),
                          ("Bring this app back up when a mascot is found (even if minimised)",
                           self.restore_var)):
            tk.Checkbutton(inner, text=text, variable=var, bg=WIN2, fg=FG, selectcolor=WIN3,
                           activebackground=WIN2, activeforeground=FG, font=(FONT, 10),
                           command=self.save_settings).pack(anchor="w", pady=1)
        row = tk.Frame(inner, bg=WIN2)
        row.pack(anchor="w", pady=(8, 0))
        tk.Label(row, text="Ignore repeat pings for", bg=WIN2, fg=FG, font=(FONT, 10)).pack(
            side="left")
        self.cool_var = tk.IntVar(value=s["cooldown"] // 60)
        tk.Spinbox(row, from_=0, to=30, width=4, textvariable=self.cool_var, bg=WIN3, fg=FG,
                   relief="flat", buttonbackground=WIN3, command=self.save_settings).pack(
            side="left", padx=6)
        tk.Label(row, text="minutes", bg=WIN2, fg=FG, font=(FONT, 10)).pack(side="left")

        bgc = panel(f)
        bgc.pack(fill="x", pady=(10, 0))
        bi = tk.Frame(bgc, bg=WIN2)
        bi.pack(fill="x", padx=16, pady=14)
        tk.Label(bi, text="Background", bg=WIN2, fg=MUTED, font=(FONT, 9, "bold")).pack(anchor="w")
        self.bg_path = s.get("bg_image", "")
        brow = tk.Frame(bi, bg=WIN2)
        brow.pack(fill="x", pady=(6, 8))
        Btn(brow, "🖼  Choose image…", self.choose_background, bg=PURPLE, hover=PURPLE_HI,
            fg="#ffffff", border=PURPLE).pack(side="left")
        Btn(brow, "Use snowy scene", self.clear_background).pack(side="left", padx=8)
        wrow = tk.Frame(bi, bg=WIN2)
        wrow.pack(fill="x", pady=(0, 8))
        Btn(wrow, "🖥  Set as PC wallpaper", self.set_wallpaper, pady=4).pack(side="left")
        Btn(wrow, "↺  Restore my old wallpaper", self.restore_wallpaper, pady=4).pack(
            side="left", padx=8)
        self.auto_wp_var = tk.BooleanVar(value=s.get("auto_wallpaper", True))
        tk.Checkbutton(bi, text="Automatically match my PC wallpaper to this background",
                       variable=self.auto_wp_var, bg=WIN2, fg=FG, selectcolor=WIN3,
                       activebackground=WIN2, activeforeground=FG, font=(FONT, 10),
                       command=self.toggle_auto_wallpaper).pack(anchor="w", pady=(0, 6))
        self.bg_name = tk.Label(brow, bg=WIN2, fg=MUTED, font=(FONT, 9))
        self.bg_name.pack(side="left", padx=6)
        drow = tk.Frame(bi, bg=WIN2)
        drow.pack(fill="x")
        tk.Label(drow, text="Darken", bg=WIN2, fg=FG, font=(FONT, 10)).pack(side="left")
        self.dim_var = tk.IntVar(value=s.get("bg_dim", 35))
        tk.Scale(drow, from_=0, to=85, orient="horizontal", variable=self.dim_var, length=220,
                 bg=WIN2, fg=FG, troughcolor=WIN3, highlightthickness=0,
                 activebackground=PURPLE, sliderrelief="flat",
                 command=lambda _v: self.apply_background()).pack(side="left", padx=8)
        self.blur_var = tk.BooleanVar(value=s.get("bg_blur", False))
        tk.Checkbutton(drow, text="Soft blur", variable=self.blur_var, bg=WIN2, fg=FG,
                       selectcolor=WIN3, activebackground=WIN2, activeforeground=FG,
                       font=(FONT, 10), command=self.apply_background).pack(side="left", padx=8)
        if not HAVE_PIL:
            tk.Label(bi, text="Only PNG/GIF work without Pillow - run build_app.bat again.",
                     bg=WIN2, fg=AMBER, font=(FONT, 9)).pack(anchor="w", pady=(6, 0))
        self.url_var.trace_add("write", lambda *_: self.save_settings())

        cp = panel(f)
        cp.pack(fill="x", pady=(10, 0))
        ci = tk.Frame(cp, bg=WIN2)
        ci.pack(fill="x", padx=16, pady=14)
        tk.Label(ci, text="Screen clips to Discord", bg=WIN2, fg=MUTED,
                 font=(FONT, 9, "bold")).pack(anchor="w")
        tk.Label(ci, text="Records your main screen as a GIF and posts it to a Discord webhook. "
                          "Make one in Discord: Server Settings → Integrations → Webhooks → "
                          "New Webhook → Copy Webhook URL. Everything on your screen gets "
                          "recorded, so close anything private first.", bg=WIN2, fg=FG,
                 font=(FONT, 9), justify="left", wraplength=560).pack(anchor="w", pady=(4, 6))
        self.hook_var = tk.StringVar(value=s.get("clip_webhook", ""))
        hrow = tk.Frame(ci, bg=WIN2)
        hrow.pack(fill="x")
        self.hook_entry = tk.Entry(hrow, textvariable=self.hook_var, show="•", bg=WIN3, fg=FG,
                                   insertbackground=FG, relief="flat", font=(FONT, 10),
                                   highlightthickness=1, highlightbackground=LINE,
                                   highlightcolor=PURPLE)
        self.hook_entry.pack(side="left", fill="x", expand=True, ipady=6)
        Btn(hrow, "Show", lambda: self.hook_entry.config(
            show="" if self.hook_entry.cget("show") else "•"), pady=4).pack(side="left", padx=(6, 0))
        self.hook_var.trace_add("write", lambda *_: self.save_settings())
        crow = tk.Frame(ci, bg=WIN2)
        crow.pack(anchor="w", pady=(8, 4))
        tk.Label(crow, text="Clip length", bg=WIN2, fg=FG, font=(FONT, 10)).pack(side="left")
        self.clip_secs_var = tk.IntVar(value=s.get("clip_secs", 10))
        tk.Spinbox(crow, from_=3, to=CLIP_MAX_SECS, width=4, textvariable=self.clip_secs_var,
                   bg=WIN3, fg=FG, relief="flat", buttonbackground=WIN3,
                   command=self.save_settings).pack(side="left", padx=6)
        tk.Label(crow, text="seconds", bg=WIN2, fg=FG, font=(FONT, 10)).pack(side="left")
        self.clip_auto_var = tk.BooleanVar(value=s.get("clip_auto", False))
        tk.Checkbutton(ci, text="Also record a clip automatically when a mascot is found",
                       variable=self.clip_auto_var, bg=WIN2, fg=FG, selectcolor=WIN3,
                       activebackground=WIN2, activeforeground=FG, font=(FONT, 10),
                       command=self.save_settings).pack(anchor="w")
        brow2 = tk.Frame(ci, bg=WIN2)
        brow2.pack(fill="x", pady=(8, 0))
        self.rec_btn = Btn(brow2, "⏺  Record clip now", self.record_clip, bg=RED_DIM,
                           hover="#4a1a26", fg=RED, border=RED, pady=5)
        self.rec_btn.pack(side="left")
        Btn(brow2, "Send test message", self.test_webhook, pady=5).pack(side="left", padx=6)
        self.clip_status = tk.Label(brow2, text="", bg=WIN2, fg=MUTED, font=(FONT, 9))
        self.clip_status.pack(side="left", padx=6)

        rp = panel(f)
        rp.pack(fill="x", pady=(10, 0))
        ri = tk.Frame(rp, bg=WIN2)
        ri.pack(fill="x", padx=16, pady=14)
        rh = tk.Frame(ri, bg=WIN2)
        rh.pack(fill="x")
        tk.Label(rh, text="Room routes", bg=WIN2, fg=MUTED, font=(FONT, 9, "bold")).pack(
            side="left")
        self.new_room = tk.StringVar()
        Btn(rh, "＋ Other room", lambda: self.new_room_prompt(), pady=3).pack(side="right")
        tk.Label(ri, text="Click a room to write how to get there. It shows in the alert when a "
                          "mascot is in that room.", bg=WIN2, fg=FG, font=(FONT, 9),
                 justify="left", wraplength=560).pack(anchor="w", pady=(4, 8))
        holder = tk.Frame(ri, bg=WIN2, height=190)
        holder.pack(fill="x")
        holder.pack_propagate(False)
        cv = tk.Canvas(holder, bg=WIN2, highlightthickness=0)
        sb = ttk.Scrollbar(holder, orient="vertical", command=cv.yview)
        self.route_list = tk.Frame(cv, bg=WIN2)
        self.route_list.bind("<Configure>", lambda _e: cv.configure(scrollregion=cv.bbox("all")))
        rid = cv.create_window(0, 0, anchor="nw", window=self.route_list)
        cv.bind("<Configure>", lambda e: cv.itemconfigure(rid, width=e.width))
        cv.configure(yscrollcommand=sb.set)
        cv.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.route_canvas = cv
        self.fill_routes()

        up = panel(f)
        up.pack(fill="x", pady=(10, 0))
        ui = tk.Frame(up, bg=WIN2)
        ui.pack(fill="x", padx=16, pady=14)
        tk.Label(ui, text="Updates", bg=WIN2, fg=MUTED, font=(FONT, 9, "bold")).pack(anchor="w")
        urow = tk.Frame(ui, bg=WIN2)
        urow.pack(fill="x", pady=(6, 6))
        tk.Label(urow, text=f"You have v{APP_VERSION}", bg=WIN2, fg=FG,
                 font=(FONT, 10, "bold")).pack(side="left")
        self.update_status = tk.Label(urow, text="", bg=WIN2, fg=MUTED, font=(FONT, 9))
        self.update_status.pack(side="left", padx=10)
        Btn(urow, "⟳  Check for update", lambda: self.check_updates(silent=False),
            pady=4).pack(side="right")
        auto = s.get("auto_update", True)
        if not s.get("auto_update_default_v2", False):
            auto = True                      # everyone gets automatic updates from v2.2.1 on
        self.auto_up_var = tk.BooleanVar(value=auto)
        tk.Checkbutton(ui, text="Install updates automatically (no need to ask me)",
                       variable=self.auto_up_var, bg=WIN2, fg=FG, selectcolor=WIN3,
                       activebackground=WIN2, activeforeground=FG, font=(FONT, 10),
                       command=self.save_settings).pack(anchor="w")
        if not UPDATE_REPO:
            self.update_status.config(text="(updates not set up in this build)")

        keep = panel(f)
        keep.pack(fill="x", pady=(10, 0))
        ki = tk.Frame(keep, bg=WIN2)
        ki.pack(fill="x", padx=16, pady=14)
        tk.Label(ki, text="Your customisations", bg=WIN2, fg=MUTED, font=(FONT, 9, "bold")).pack(
            anchor="w")
        tk.Label(ki, text="Badges, pictures, background and settings save automatically and stay "
                          "when you update or rebuild the app. Back them up to move them to "
                          "another PC.", bg=WIN2, fg=FG, font=(FONT, 9), justify="left",
                 wraplength=560).pack(anchor="w", pady=(4, 8))
        krow = tk.Frame(ki, bg=WIN2)
        krow.pack(anchor="w")
        Btn(krow, "⬇  Back up…", self.export_custom, pady=5).pack(side="left")
        Btn(krow, "⬆  Restore backup…", self.import_custom, pady=5).pack(side="left", padx=6)
        Btn(krow, "📂  Open folder", lambda: os.startfile(_SETTINGS_DIR), pady=5).pack(side="left")

    # ---------- room routes ----------
    def route_for(self, room):
        if not room:
            return ""
        key = room.strip().lower()
        if key in self.routes:
            return self.routes[key]
        for k, v in self.routes.items():          # loose match: "Disco" in "Dance Club (Disco)"
            if k in key or key in k:
                return v
        if key in DEFAULT_ROUTES:
            return DEFAULT_ROUTES[key]
        for k, v in DEFAULT_ROUTES.items():
            if k in key or key in k:
                return v
        return ""

    def edit_route(self, room, on_save=None):
        win = tk.Toplevel(self.root)
        win.title(f"Route to {room}")
        win.configure(bg=WIN)
        win.resizable(False, False)
        win.attributes("-topmost", True)
        dark_titlebar(win)
        tk.Frame(win, bg=PURPLE, height=4).pack(fill="x")
        body = tk.Frame(win, bg=WIN)
        body.pack(padx=22, pady=18)
        tk.Label(body, text=f"How to get to {room}", bg=WIN, fg=FG,
                 font=(FONT, 15, "bold")).pack(anchor="w")
        tk.Label(body, text="Write it the way you'd tell a friend, e.g. \"Town, then the door on "
                            "the left\".", bg=WIN, fg=MUTED, font=(FONT, 9)).pack(anchor="w",
                                                                                pady=(2, 10))
        box = tk.Text(body, width=46, height=4, bg=WIN3, fg=FG, insertbackground=FG,
                      relief="flat", font=(FONT, 11), wrap="word", highlightthickness=1,
                      highlightbackground=LINE, highlightcolor=PURPLE)
        box.pack()
        box.insert("1.0", self.routes.get(room.strip().lower(),
                                          DEFAULT_ROUTES.get(room.strip().lower(), "")))
        box.focus_set()

        def save():
            text = box.get("1.0", "end").strip()
            key = room.strip().lower()
            if text:
                self.routes[key] = text
            else:
                self.routes.pop(key, None)
            self.save_settings()
            self.fill_routes()
            self.log(f"Route for {room} {'saved' if text else 'removed'}")
            if on_save:
                on_save(text)
            win.destroy()
        row = tk.Frame(body, bg=WIN)
        row.pack(fill="x", pady=(14, 0))
        Btn(row, "Cancel", win.destroy).pack(side="right")
        Btn(row, "Save", save, bg=PURPLE, hover=PURPLE_HI, fg="#ffffff", border=PURPLE).pack(
            side="right", padx=6)
        win.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - win.winfo_reqwidth()) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - win.winfo_reqheight()) // 2
        win.geometry(f"+{max(0, x)}+{max(0, y)}")

    def new_room_prompt(self):
        from tkinter import simpledialog
        name = simpledialog.askstring("Add a room", "Room name (as Mine Shack writes it):",
                                      parent=self.root)
        if name and name.strip():
            self.edit_route(name.strip().title())

    def fill_routes(self):
        if not hasattr(self, "route_list"):
            return
        for child in self.route_list.winfo_children():
            child.destroy()
        rooms = list(ROOMS) + [r.title() for r in self.routes if r.title() not in ROOMS]
        for i, room in enumerate(sorted(set(rooms))):
            note = self.routes.get(room.lower(), "")
            starter = "" if note else DEFAULT_ROUTES.get(room.lower(), "")
            r = tk.Frame(self.route_list, bg=WIN3 if i % 2 == 0 else WIN2, cursor="hand2")
            r.pack(fill="x")
            a = tk.Label(r, text=room, bg=r["bg"], fg=FG, font=(FONT, 10, "bold"), width=16,
                         anchor="w")
            a.pack(side="left", padx=(10, 0), pady=5)
            b = tk.Label(r, text=note or starter or "+ add route", bg=r["bg"],
                         fg=FG if note else (MUTED if starter else FAINT), font=(FONT, 9),
                         anchor="w")
            b.pack(side="left", fill="x", expand=True)
            for w in (r, a, b):
                w.bind("<Button-1>", lambda _e, rm=room: self.edit_route(rm))

    def export_custom(self):
        import zipfile
        dest = filedialog.asksaveasfilename(title="Back up your customisations",
                                            defaultextension=".zip",
                                            initialfile="Mascot Watcher backup.zip",
                                            filetypes=[("Backup", "*.zip")])
        if not dest:
            return
        self.save_settings()
        try:
            with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
                for f in _SETTINGS_DIR.rglob("*"):
                    if f.is_file() and f.suffix != ".tmp":
                        z.write(f, f.relative_to(_SETTINGS_DIR))
            self.log(f"Backed up to {dest}")
        except Exception as e:
            self.log(f"⚠ Backup failed: {e}")

    def import_custom(self):
        import zipfile
        src = filedialog.askopenfilename(title="Restore a backup", filetypes=[("Backup", "*.zip")])
        if not src:
            return
        try:
            with zipfile.ZipFile(src) as z:
                for member in z.namelist():
                    target = (_SETTINGS_DIR / member).resolve()
                    if _SETTINGS_DIR.resolve() not in target.parents:
                        continue  # ignore anything trying to write outside the folder
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(z.read(member))
        except Exception as e:
            self.log(f"⚠ Restore failed: {e}")
            return
        # paths inside the backup point at the old PC's folder: re-point them here
        try:
            data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            if data.get("bg_image"):
                data["bg_image"] = str(_SETTINGS_DIR / Path(data["bg_image"]).name)
            data["icons"] = {k: str(_SETTINGS_DIR / "icons" / Path(v).name)
                             for k, v in data.get("icons", {}).items()}
            SETTINGS_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False),
                                     encoding="utf-8")
        except Exception:
            pass
        messagebox.showinfo("Mascot Watcher", "Backup restored. The app will close now - "
                                              "open it again to load everything.")
        self.on_close()

    # ================= EPF field terminal =================
    EPF_G = "#39ff88"
    EPF_DIM = "#1d6b43"
    EPF_BG = "#06100b"
    EPF_BG2 = "#0a1a12"
    RANKS = ((0, "Recruit"), (1, "Field Agent"), (5, "Special Agent"), (15, "Senior Agent"),
             (30, "Elite Agent"), (60, "Commander"))
    VILLAINS = ("Herbert", "Klutzy")

    def term_panel(self, parent, title):
        box = tk.Frame(parent, bg=self.EPF_BG, highlightthickness=1,
                       highlightbackground=self.EPF_DIM)
        hdr = tk.Frame(box, bg=self.EPF_BG2)
        hdr.pack(fill="x")
        tk.Label(hdr, text="▌" + title, bg=self.EPF_BG2, fg=self.EPF_G,
                 font=(MONO, 9, "bold")).pack(side="left", padx=6, pady=3)
        tk.Label(hdr, text="● ● ●", bg=self.EPF_BG2, fg=self.EPF_DIM, font=(MONO, 7)).pack(
            side="right", padx=6)
        return box

    def rank_for(self, n):
        cur, nxt = self.RANKS[0], None
        for i, r in enumerate(self.RANKS):
            if n >= r[0]:
                cur = r
                nxt = self.RANKS[i + 1] if i + 1 < len(self.RANKS) else None
        return cur, nxt

    def build_epf(self, f):
        G, DIM, BG, BG2 = self.EPF_G, self.EPF_DIM, self.EPF_BG, self.EPF_BG2
        head = tk.Frame(f, bg=WIN)
        head.pack(fill="x")
        self.epf_title = tk.Label(head, text="", bg=WIN, fg=G, font=(MONO, 15, "bold"))
        self.epf_title.pack(side="left")
        self.epf_clock = tk.Label(head, text="", bg=WIN, fg=DIM, font=(MONO, 10))
        self.epf_clock.pack(side="right")
        tk.Label(f, text="Secure channel · mascot surveillance · clearance granted", bg=WIN,
                 fg=DIM, font=(MONO, 9)).pack(anchor="w", pady=(0, 8))

        top = tk.Frame(f, bg=WIN)
        top.pack(fill="x")
        # agent card
        card = self.term_panel(top, "AGENT FILE")
        card.pack(side="left", fill="both", expand=True)
        ci = tk.Frame(card, bg=BG)
        ci.pack(fill="both", expand=True, padx=12, pady=10)
        tk.Label(ci, text="CODENAME", bg=BG, fg=DIM, font=(MONO, 8)).pack(anchor="w")
        self.agent_var = tk.StringVar(value=self.agent)
        e = tk.Entry(ci, textvariable=self.agent_var, bg=BG2, fg=G, insertbackground=G,
                     relief="flat", font=(MONO, 13, "bold"), highlightthickness=1,
                     highlightbackground=DIM, highlightcolor=G, width=10)
        e.pack(fill="x", ipady=3)
        self.agent_var.trace_add("write", lambda *_: self._set_agent())
        self.epf_rank = tk.Label(ci, text="", bg=BG, fg=G, font=(MONO, 12, "bold"))
        self.epf_rank.pack(anchor="w", pady=(10, 2))
        self.epf_bar = tk.Canvas(ci, height=10, width=120, bg=BG2, highlightthickness=0)
        self.epf_bar.pack(fill="x")
        self.epf_next = tk.Label(ci, text="", bg=BG, wraplength=160, justify="left", fg=DIM, font=(MONO, 8))
        self.epf_next.pack(anchor="w", pady=(3, 8))
        self.epf_total = tk.Label(ci, text="", bg=BG, wraplength=160, justify="left", fg=G, font=(MONO, 10))
        self.epf_total.pack(anchor="w")
        self.epf_fav = tk.Label(ci, text="", bg=BG, wraplength=160, justify="left", fg=DIM, font=(MONO, 9))
        self.epf_fav.pack(anchor="w")

        # mission checklist (ticks are saved)
        mp = self.term_panel(top, "MISSIONS")
        mp.pack(side="left", fill="both", padx=(10, 0))
        mg = tk.Frame(mp, bg=BG)
        mg.pack(fill="both", expand=True, padx=8, pady=4)
        self.mission_head = tk.Label(mg, text="", bg=BG, fg=G, font=(MONO, 9, "bold"))
        self.mission_head.grid(row=0, column=0, sticky="w", pady=(0, 2))
        self.mission_vars = {}
        for i, m in enumerate(MISSIONS):
            v = tk.BooleanVar(value=m in self.missions_done)
            cb = tk.Checkbutton(mg, text=m, variable=v, bg=BG, fg=G, selectcolor=BG2,
                                activebackground=BG, activeforeground=G, font=(MONO, 8),
                                anchor="w", relief="flat", highlightthickness=0, bd=0,
                                command=self._missions_changed)
            cb.grid(row=1 + i, column=0, sticky="w", pady=0)
            self.mission_vars[m] = v
        self._missions_changed(save=False)

        # radar
        rad = self.term_panel(top, "RADAR")
        rad.pack(side="left", padx=(10, 0))
        self.radar = tk.Canvas(rad, width=230, height=230, bg=BG, highlightthickness=0)
        self.radar.pack(padx=8, pady=8)
        self.radar_angle = 0.0
        self.radar_pings = {}
        # fixed-width panels claim their space first; the agent card takes what's left
        for w in (card, mp, rad):
            w.pack_forget()
        rad.pack(side="right", padx=(10, 0))
        mp.pack(side="right", fill="both", padx=(10, 0))
        card.pack(side="left", fill="both", expand=True)

        bottom = tk.Frame(f, bg=WIN)
        bottom.pack(fill="both", expand=True, pady=(10, 0))
        # wanted board
        wb = self.term_panel(bottom, f"WANTED · {len(MASCOTS)}")
        wb.pack(side="left", fill="y")
        wcv = tk.Canvas(wb, bg=BG, highlightthickness=0, width=310)
        wsb = ttk.Scrollbar(wb, orient="vertical", command=wcv.yview)
        wlist = tk.Frame(wcv, bg=BG)
        wlist.bind("<Configure>", lambda _e: wcv.configure(scrollregion=wcv.bbox("all")))
        wid = wcv.create_window(0, 0, anchor="nw", window=wlist)
        wcv.bind("<Configure>", lambda e: wcv.itemconfigure(wid, width=e.width))
        wcv.configure(yscrollcommand=wsb.set)
        wsb.pack(side="right", fill="y")
        wcv.pack(side="left", fill="both", expand=True)
        self.scroll_canvases = getattr(self, "scroll_canvases", []) + [wcv]
        self.wanted = {}
        for v in MASCOTS:
            row = tk.Frame(wlist, bg=BG)
            row.pack(fill="x", padx=10, pady=5)
            b = self.badge(row, v, 36, BG)
            b.pack(side="left")
            txt = tk.Frame(row, bg=BG)
            txt.pack(side="left", padx=8)
            tk.Label(txt, text=v.upper(), bg=BG, fg="#ff5c7a" if v in self.VILLAINS else G,
                     font=(MONO, 10, "bold")).pack(anchor="w")
            seen = tk.Label(txt, text="", bg=BG, fg=G, font=(MONO, 8), anchor="w")
            seen.pack(anchor="w")
            last = tk.Label(txt, text="", bg=BG, fg=DIM, font=(MONO, 8), anchor="w")
            last.pack(anchor="w")
            hot = "#ff5c7a" if v in self.VILLAINS else "#f5b14a"
            stamp = tk.Label(row, text="WANTED", bg=BG, fg=hot, font=(MONO, 8, "bold"),
                             highlightthickness=1, highlightbackground=hot, padx=4)
            stamp.pack(side="right", padx=(10, 0))
            self.wanted[v] = (seen, last, stamp)

        # intel log
        il = self.term_panel(bottom, "INTEL FEED")
        il.pack(side="left", fill="both", expand=True, padx=(10, 0))
        self.intel = tk.Text(il, bg=BG, fg=G, relief="flat", font=(MONO, 9), height=8,
                             state="disabled", borderwidth=0, insertbackground=G)
        self.intel.pack(fill="both", expand=True, padx=8, pady=6)
        self.intel.tag_config("dim", foreground=DIM)
        self.intel.tag_config("hot", foreground="#ffffff", font=(MONO, 9, "bold"))
        self.intel_queue = []
        self.intel_busy = False

        self.refresh_epf()
        self._typed_title("ELITE PENGUIN FORCE // FIELD TERMINAL")
        self.queue_intel("Terminal online. Surveillance on " +
                         str(sum(self.mascot_on.values())) + " target(s).", dim=True)
        self.root.after(60, self.radar_loop)
        self.root.after(1000, self.epf_tick)

    def _missions_changed(self, save=True):
        self.missions_done = [m for m, v in self.mission_vars.items() if v.get()]
        n = len(self.missions_done)
        self.mission_head.config(text=f"{n}/{len(MISSIONS)} CLEARED" +
                                 ("  ★ ALL DONE" if n == len(MISSIONS) else ""))
        if save:
            self.save_settings()

    def _set_agent(self):
        self.agent = self.agent_var.get().strip()[:24] or "Agent"
        self.save_settings()

    def _typed_title(self, text, i=0):
        cursor = "█" if i % 2 == 0 else " "
        self.epf_title.config(text=text[:i] + cursor)
        if i < len(text):
            self.root.after(35, self._typed_title, text, i + 1)
        else:
            self._blink_title(text)

    def _blink_title(self, text, on=True):
        self.epf_title.config(text=text + (" █" if on else "  "))
        self.root.after(530, self._blink_title, text, not on)

    def epf_tick(self):
        self.epf_clock.config(text=time.strftime("%H:%M:%S  //  %d.%m.%Y"))
        self.root.after(1000, self.epf_tick)

    def refresh_epf(self):
        n = self.stats.get("total", 0)
        cur, nxt = self.rank_for(n)
        self.epf_rank.config(text=f"RANK: {cur[1].upper()}")
        self.epf_bar.update_idletasks()
        w = max(self.epf_bar.winfo_width(), 200)
        self.epf_bar.delete("all")
        if nxt:
            frac = (n - cur[0]) / max(1, nxt[0] - cur[0])
            self.epf_next.config(text=f"{nxt[0] - n} more sighting(s) to {nxt[1]}")
        else:
            frac = 1
            self.epf_next.config(text="Maximum clearance reached")
        for i in range(int(w // 8)):
            x = i * 8
            col = self.EPF_G if x / w < frac else "#12301f"
            self.epf_bar.create_rectangle(x, 1, x + 6, 9, fill=col, width=0)
        total_visits = sum(self.stats.get("visits", {}).values())
        self.epf_total.config(text=f"FOUND: {n}   ·   VISITS LOGGED: {total_visits}")
        per = self.stats.get("per", {})
        if per:
            fav = max(per, key=per.get)
            self.epf_fav.config(text=f"Most tracked: {fav} ×{per[fav]}")
        else:
            self.epf_fav.config(text="No sightings on file yet")
        for v, (seen, last, stamp) in self.wanted.items():
            seen.config(text=f"VISITS LOGGED: {self.visits(v)}")
            where = self.stats.get("last_where", {}).get(v)
            last.config(text="LAST SEEN: " + self.ago(v).upper() + (f" · {where}" if where else ""))

    # ---- radar ----
    def radar_pos(self, name, r):
        h = sum(ord(ch) * (i + 7) for i, ch in enumerate(name))
        ang = (h % 360) * math.pi / 180
        dist = 0.3 + ((h // 360) % 60) / 100
        return 115 + math.cos(ang) * r * dist, 115 + math.sin(ang) * r * dist, ang

    def radar_loop(self):
        if self.page == "EPF":
            c, G, DIM = self.radar, self.EPF_G, self.EPF_DIM
            c.delete("all")
            cx = cy = 115
            R = 105
            for k in (1, 0.66, 0.33):
                c.create_oval(cx - R * k, cy - R * k, cx + R * k, cy + R * k, outline="#12301f")
            c.create_line(cx - R, cy, cx + R, cy, fill="#12301f")
            c.create_line(cx, cy - R, cx, cy + R, fill="#12301f")
            self.radar_angle = (self.radar_angle + 0.06) % (2 * math.pi)
            for t in range(14):                       # fading sweep trail
                a = self.radar_angle - t * 0.045
                col = mix(G, self.EPF_BG, t / 14)
                c.create_line(cx, cy, cx + math.cos(a) * R, cy + math.sin(a) * R, fill=col,
                              width=2)
            for name, on in self.mascot_on.items():
                if not on:
                    continue
                x, y, ang = self.radar_pos(name, R)
                diff = (self.radar_angle - ang) % (2 * math.pi)
                glow = max(0, 1 - diff / 2.5)           # brightest just after the sweep passes
                ping = self.radar_pings.get(name, 0)
                col = self.info(name)[1]
                size = 4 + 3 * glow + 10 * ping
                if ping > 0.02:
                    c.create_oval(x - size * 2, y - size * 2, x + size * 2, y + size * 2,
                                  outline=mix(self.EPF_BG, "#ffffff", ping), width=2)
                    self.radar_pings[name] = ping * 0.93
                c.create_oval(x - size, y - size, x + size, y + size,
                              fill=mix(self.EPF_BG, col, 0.35 + 0.65 * glow), outline="")
                c.create_text(x + 9, y - 9, text=name, anchor="w", font=(MONO, 7),
                              fill=mix(self.EPF_BG, G, 0.3 + 0.7 * glow))
            c.create_oval(cx - 3, cy - 3, cx + 3, cy + 3, fill=G, outline="")
        self.root.after(33, self.radar_loop)

    # ---- intel feed ----
    def queue_intel(self, text, dim=False, hot=False):
        self.intel_queue.append((f"[{time.strftime('%H:%M')}] ", text, dim, hot))
        if not self.intel_busy:
            self._type_next()

    def _type_next(self):
        if not self.intel_queue:
            self.intel_busy = False
            return
        self.intel_busy = True
        stamp, text, dim, hot = self.intel_queue.pop(0)
        tag = "dim" if dim else "hot" if hot else None
        self.intel.config(state="normal")
        self.intel.insert("end", stamp, "dim")
        self.intel.config(state="disabled")

        def type_char(i=0):
            self.intel.config(state="normal")
            if i < len(text):
                self.intel.insert("end", text[i], tag)
                self.intel.see("end")
                self.intel.config(state="disabled")
                self.root.after(14, type_char, i + 1)
            else:
                self.intel.insert("end", "\n")
                self.intel.see("end")
                self.intel.config(state="disabled")
                self.root.after(120, self._type_next)
        type_char()

    def epf_report(self, mascot, server, room, test):
        where = f"SERVER {(server or '?').upper()} / ROOM {(room or '?').upper()}"
        label = "TEST SIGNAL" if test else "INTEL"
        villain = mascot in self.VILLAINS
        self.queue_intel(f"{label}: {mascot.upper()} SIGHTED — {where}", hot=True)
        if villain and not test:
            self.queue_intel("Hostile confirmed. Agents, move in.", dim=True)
        self.radar_pings[mascot] = 1.0
        self.refresh_epf()
        if villain and mascot in getattr(self, "wanted", {}):
            stamp = self.wanted[mascot][2]

            def flash(k=0):
                stamp.config(bg="#ff5c7a" if k % 2 == 0 else self.EPF_BG,
                             fg=self.EPF_BG if k % 2 == 0 else "#ff5c7a")
                if k < 9:
                    self.root.after(140, flash, k + 1)
            flash()

    # ================= Tracker: the watched chat =================
    def build_tracker(self, f):
        top = tk.Frame(f, bg=WIN)
        top.pack(fill="x", pady=(6, 10))
        tk.Label(top, text="Tracker", bg=WIN, fg=FG, font=(FONT, 16, "bold")).pack(side="left")
        Btn(top, "Clear", self.clear_feed, bg=WIN2, hover=WIN3, pady=4).pack(side="right")
        Btn(top, "⏺  Clip to Discord", self.record_clip, bg=RED_DIM, hover="#4a1a26", fg=RED,
            border=RED, pady=4).pack(side="right", padx=(0, 6))
        self.feed_info = tk.Label(f, text="", bg=WIN, fg=MUTED, font=(FONT, 9), anchor="w")
        self.feed_info.pack(fill="x", pady=(0, 8))
        box = panel(f)
        box.pack(fill="both", expand=True)
        self.chat = tk.Text(box, bg=WIN2, fg=FG, relief="flat", wrap="word", borderwidth=0,
                            font=(FONT, 10), padx=16, pady=12, spacing1=2, spacing3=2,
                            state="disabled", cursor="arrow", insertbackground=FG)
        sb = ttk.Scrollbar(box, orient="vertical", command=self.chat.yview)
        self.chat.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.chat.pack(fill="both", expand=True)
        self.chat.tag_config("author", font=(FONT, 10, "bold"), foreground=FG)
        self.chat.tag_config("meta", font=(FONT, 8), foreground=FAINT)
        self.chat.tag_config("body", font=(FONT, 10), foreground="#cfcfd8", lmargin1=0, lmargin2=0,
                             spacing3=12)
        self.chat.tag_config("hit", background=PURPLE_DIM, foreground=PURPLE_HI,
                             font=(FONT, 10, "bold"))
        self.chat.tag_config("empty", foreground=MUTED, font=(FONT, 10), justify="center",
                             spacing1=80)
        self.unread = 0
        self.render_feed()

    def render_feed(self):
        self.chat.config(state="normal")
        self.chat.delete("1.0", "end")
        if not self.feed:
            self.chat.insert("end", "Nothing yet.\nPings from the channels you watch "
                                    "will appear here as they come in.", "empty")
        for m in self.feed:
            self._chat_line(m)
        self.chat.config(state="disabled")
        self.chat.see("end")
        self.feed_info.config(text=f"Live messages from {', '.join(self.sources()) or 'nothing'}"
                                   f"  ·  {len(self.feed)} saved")

    def _chat_line(self, m):
        colour = ["#b382ff", "#5b8cff", "#3ddc97", "#f5b14a", "#ff7aa8", "#56d4dd"][
            sum(map(ord, m.get("author", "?"))) % 6]
        tag = f"a_{colour}"
        self.chat.tag_config(tag, foreground=colour, font=(FONT, 10, "bold"))
        when = time.strftime("%d %b %H:%M", time.localtime(m.get("at", time.time())))
        where = " · ".join(x for x in (m.get("channel"), m.get("server")) if x)
        self.chat.insert("end", (m.get("author") or "Unknown") + "  ", tag)
        self.chat.insert("end", f"{where}  {when}\n" if where else f"{when}\n", "meta")
        body = m.get("body", "")
        pos = 0
        hits = []
        for name, pattern in MASCOTS.items():
            for mt in re.finditer(pattern, body, re.I):
                hits.append((mt.start(), mt.end()))
        for a, b in sorted(hits):
            if a < pos:
                continue
            self.chat.insert("end", body[pos:a], "body")
            self.chat.insert("end", body[a:b], ("body", "hit"))
            pos = b
        self.chat.insert("end", body[pos:] + "\n", "body")

    def add_feed(self, d):
        m = {k: d.get(k) for k in ("author", "channel", "server", "body", "at")}
        first = not self.feed
        self.feed.append(m)
        self.feed = self.feed[-150:]
        if first:
            self.render_feed()
        else:
            self.chat.config(state="normal")
            self._chat_line(m)
            self.chat.config(state="disabled")
            self.chat.see("end")
            self.feed_info.config(text=f"Live messages from {', '.join(self.sources())}"
                                       f"  ·  {len(self.feed)} saved")
        if self.page != "Tracker":
            self.unread = getattr(self, "unread", 0) + 1
            self.nav_badge("Tracker", str(min(self.unread, 99)))
        self.save_settings()

    def clear_feed(self):
        self.feed = []
        self.save_settings()
        self.render_feed()

    def build_about(self, f):
        tk.Label(f, text="About", bg=WIN, fg=FG, font=(FONT, 16, "bold")).pack(anchor="w")
        box = panel(f)
        box.pack(fill="x", pady=(10, 0))
        txt = ("Mascot Watcher reads Discord's Windows notifications. When The Mine Shack pings "
               "for a mascot you've switched on, it beeps, opens Club Penguin Journey and shows "
               "the server and room.\n\nIt never logs in to Discord or your penguin, and it "
               "doesn't play the game for you.")
        tk.Label(box, text=txt, bg=WIN2, fg=FG, font=(FONT, 10), justify="left",
                 wraplength=520).pack(anchor="w", padx=16, pady=14)

    # ---------- background ----------
    def choose_background(self):
        path = filedialog.askopenfilename(
            title="Choose a background image",
            filetypes=[("Images", "*.png *.jpg *.jpeg *.webp *.bmp *.gif"), ("All files", "*.*")])
        if not path:
            return
        dest = _SETTINGS_DIR / ("background" + Path(path).suffix.lower())
        try:
            for old in _SETTINGS_DIR.glob("background.*"):
                old.unlink()
            shutil.copy(path, dest)
        except Exception as e:
            self.log(f"⚠ Couldn't use that image: {e}")
            return
        self.bg_path = str(dest)
        self.log(f"Background set to {Path(path).name}")
        self.apply_background()

    # ---------- self-update ----------
    @staticmethod
    def _ver(v):
        return tuple(int(x) for x in re.findall(r"\d+", v)[:3]) or (0,)

    def flash_ver(self, text, fg, bg, ms=3500):
        """Show a short message in the version pill, then put the version back."""
        self.pill_ver.config(text=text, fg=fg, bg=bg)
        self.layout_chrome()
        if ms:
            self.root.after(ms, lambda: (self.pill_ver.config(text=f"v{APP_VERSION}", fg=MUTED,
                                                              bg="#1a1a21"), self.layout_chrome()))

    def update_loop(self):
        """Check once each time the app starts."""
        self.check_updates(silent=True)

    def check_updates(self, silent=True):
        if not UPDATE_REPO:
            if not silent:
                self.log("Updates aren't set up in this build yet.")
            return
        if not silent:
            self.update_status.config(text="Checking…")
            self.flash_ver("Checking…", MUTED, "#1a1a21", 0)
        threading.Thread(target=self._check_thread, args=(silent,), daemon=True).start()

    @staticmethod
    def _open(url, timeout=20, accept=None):
        """HTTPS request that trusts the certificates Windows trusts."""
        import ssl
        import urllib.request
        ctx = ssl.create_default_context()
        try:
            ctx.load_default_certs()
        except Exception:
            pass
        headers = {"User-Agent": "MascotWatcher"}
        if accept:
            headers["Accept"] = accept
        return urllib.request.urlopen(urllib.request.Request(url, headers=headers),
                                      timeout=timeout, context=ctx)

    def _latest_release(self):
        """Newest release as (tag, notes, {asset name: url}). Tries GitHub's API, then the
        plain website (some networks block api.github.com)."""
        errors = []
        try:
            with self._open(f"https://api.github.com/repos/{UPDATE_REPO}/releases/latest",
                            accept="application/vnd.github+json") as r:
                rel = json.loads(r.read().decode("utf-8"))
            return (rel.get("tag_name", ""), rel.get("body") or "",
                    {a["name"]: a["browser_download_url"] for a in rel.get("assets", [])})
        except Exception as e:
            errors.append(f"api.github.com: {e}")
        try:
            with self._open(f"https://github.com/{UPDATE_REPO}/releases/latest") as r:
                final = r.geturl()
            tag = final.rstrip("/").rsplit("/", 1)[-1]
            if not tag.startswith("v"):
                raise ValueError(f"unexpected page {final}")
            base = f"https://github.com/{UPDATE_REPO}/releases/download/{tag}/"
            name = f"CPJ-Mascot-Watcher-{tag}.exe"
            return tag, "", {name: base + name, "SHA256SUMS.txt": base + "SHA256SUMS.txt"}
        except Exception as e:
            errors.append(f"github.com: {e}")
        raise RuntimeError(" | ".join(errors))

    def _check_thread(self, silent):
        try:
            tag, notes, assets = self._latest_release()
        except Exception as e:
            self.events.put(("update_none", {"msg": f"⚠ Couldn't check for updates - {e}",
                                             "silent": silent}))
            return
        if self._ver(tag) <= self._ver(APP_VERSION):
            self.events.put(("update_none", {"msg": "You're on the latest version ✓",
                                             "silent": silent}))
            return
        exe_name = EXE_NAME if EXE_NAME in assets else next(
            (n for n in assets if n.lower().endswith(".exe")), None)
        if not exe_name or "SHA256SUMS.txt" not in assets:
            self.events.put(("update_none", {"msg": f"{tag} is out but has no installer yet",
                                             "silent": silent}))
            return
        self.events.put(("update_found", {"tag": tag, "notes": notes,
                                          "exe": assets[exe_name], "exe_name": exe_name,
                                          "sums": assets["SHA256SUMS.txt"]}))

    def on_update_found(self, d):
        self.update_status.config(text=f"{d['tag']} available", fg=GREEN)
        self.log(f"Update {d['tag']} available")
        if self.auto_up_var.get():
            self.log(f"Installing {d['tag']} automatically - the app will restart in a moment")
            self.pill_ver.config(text=f"Updating to {d['tag']}…", fg=GREEN, bg=GREEN_DIM)
            self.layout_chrome()
            self.install_update(d)
        else:
            self.update_dialog(d)

    def update_dialog(self, d):
        win = tk.Toplevel(self.root)
        win.title("Update available")
        win.configure(bg=WIN)
        win.resizable(False, False)
        win.attributes("-topmost", True)
        dark_titlebar(win)
        tk.Frame(win, bg=GREEN, height=4).pack(fill="x")
        body = tk.Frame(win, bg=WIN)
        body.pack(padx=24, pady=18)
        pill(body, "UPDATE AVAILABLE", GREEN, GREEN_DIM).pack(anchor="w")
        tk.Label(body, text=f"Mascot Watcher {d['tag']}", bg=WIN, fg=FG,
                 font=(FONT, 18, "bold")).pack(anchor="w", pady=(8, 0))
        tk.Label(body, text=f"You have v{APP_VERSION}", bg=WIN, fg=MUTED,
                 font=(FONT, 9)).pack(anchor="w")
        if d["notes"].strip():
            n = tk.Text(body, width=52, height=7, bg=WIN2, fg=FG, relief="flat",
                        font=(FONT, 9), wrap="word", borderwidth=0)
            n.insert("1.0", d["notes"].strip()[:2000])
            n.config(state="disabled")
            n.pack(pady=(10, 0))
        always = tk.BooleanVar(value=False)
        tk.Checkbutton(body, text="Always install updates automatically", variable=always,
                       bg=WIN, fg=FG, selectcolor=WIN3, activebackground=WIN,
                       activeforeground=FG, font=(FONT, 9)).pack(anchor="w", pady=(10, 0))

        def go():
            if always.get():
                self.auto_up_var.set(True)
                self.save_settings()
            win.destroy()
            self.install_update(d)
        row = tk.Frame(body, bg=WIN)
        row.pack(fill="x", pady=(14, 0))
        Btn(row, "Later", win.destroy).pack(side="right")
        Btn(row, "⬇  Install now", go, bg=GREEN, hover="#5ae79b", fg="#04140c",
            border=GREEN).pack(side="right", padx=6)

    def install_update(self, d):
        if not getattr(sys, "frozen", False):
            self.log("⚠ Auto-install only works in the built app (.exe). "
                     "Download the new version from the release page instead.")
            webbrowser.open(f"https://github.com/{UPDATE_REPO}/releases/latest")
            return
        self.update_status.config(text=f"Downloading {d['tag']}…", fg=AMBER)
        threading.Thread(target=self._install_thread, args=(d,), daemon=True).start()

    def _install_thread(self, d):
        import hashlib
        import subprocess
        import tempfile
        import urllib.request
        try:
            tmp = Path(tempfile.mkdtemp(prefix="mw_update_"))
            new_exe = tmp / EXE_NAME
            ua = {"User-Agent": "MascotWatcher"}
            with self._open(d["exe"], timeout=180) as r:
                new_exe.write_bytes(r.read())
            with self._open(d["sums"], timeout=30) as r:
                sums = r.read().decode("utf-8", "replace")
            expected = None
            for line in sums.splitlines():
                parts = line.strip().split(None, 1)
                norm = lambda n: re.sub(r"[ ._-]", "", n.lower())
                if len(parts) == 2 and norm(parts[1].strip(" *")) == norm(d.get("exe_name", EXE_NAME)):
                    expected = parts[0].lower()
            actual = hashlib.sha256(new_exe.read_bytes()).hexdigest()
            if not expected or actual != expected:
                raise ValueError("the download didn't match its checksum, so it wasn't installed")
            current = Path(sys.executable)
            target = current.parent / f"CPJ-Mascot-Watcher-{d['tag']}.exe"
            remove_old = (f'if /i not "{current}"=="{target}" del "{current}" >nul 2>nul\r\n'
                          if current != target else "")
            bat = tmp / "apply_update.bat"
            bat.write_text(
                "@echo off\r\n"
                ":wait\r\n"
                f'tasklist /FI "PID eq {os.getpid()}" | find "{os.getpid()}" >nul '
                "&& (timeout /t 1 /nobreak >nul & goto wait)\r\n"
                f'move /y "{new_exe}" "{target}" >nul\r\n'
                + remove_old +
                f'start "" "{target}"\r\n'
                '(goto) 2>nul & del "%~f0"\r\n', encoding="utf-8")
            subprocess.Popen(["cmd", "/c", str(bat)], creationflags=0x08000000,
                             close_fds=True)
            self.events.put(("update_ready", {"tag": d["tag"]}))
        except Exception as e:
            self.events.put(("update_none", {"msg": f"⚠ Update failed: {e}", "silent": False}))

    # ---------- desktop wallpaper ----------
    def _current_wallpaper(self):
        import ctypes
        buf = ctypes.create_unicode_buffer(520)
        ctypes.windll.user32.SystemParametersInfoW(0x0073, 520, buf, 0)  # SPI_GETDESKWALLPAPER
        return buf.value

    def _apply_wallpaper(self, path):
        import ctypes
        # SPI_SETDESKWALLPAPER, save to profile + tell Windows to refresh
        return ctypes.windll.user32.SystemParametersInfoW(20, 0, str(path), 0x01 | 0x02)

    def render_snowy_wallpaper(self, w, h):
        """Full-resolution version of the app's snowy night scene."""
        from PIL import ImageDraw
        img = Image.new("RGB", (w, h))
        d = ImageDraw.Draw(img)
        top, bot = (10, 12, 30), (40, 46, 96)
        for y in range(h):
            t = y / h
            d.line([(0, y), (w, y)], fill=tuple(int(a + (b - a) * t) for a, b in zip(top, bot)))
        glow = Image.new("RGB", (w, h))
        gd = ImageDraw.Draw(glow)
        for i, col in enumerate(((43, 36, 102), (58, 42, 122), (31, 58, 107))):
            pts = [(x, h * .11 + i * h * .03 + h * .04 * ((x // 90) % 3 - 1))
                   for x in range(-90, w + 180, 90)]
            gd.line(pts, fill=col, width=int(h * .03), joint="curve")
        glow = glow.filter(ImageFilter.GaussianBlur(h * .02))
        img = Image.composite(glow, img, glow.convert("L").point(lambda v: 255 if v > 8 else 0))
        d = ImageDraw.Draw(img)
        rnd = random.Random(7)
        for _ in range(int(w * h / 9000)):
            x, y = rnd.randint(0, w), rnd.randint(0, int(h * .6))
            r = rnd.choice((1, 1, 2, 2, 3))
            d.ellipse([x, y, x + r, y + r], fill=(217, 220, 255))
        d.polygon([(0, h * .80), (w * .18, h * .48), (w * .30, h * .62), (w * .42, h * .44),
                   (w * .62, h * .70), (w, h * .52), (w, h), (0, h)], fill=(43, 52, 112))
        d.polygon([(w * .18, h * .48), (w * .22, h * .56), (w * .26, h * .54)], fill=(230, 232, 255))
        d.polygon([(w * .42, h * .44), (w * .39, h * .52), (w * .46, h * .50)], fill=(230, 232, 255))
        d.ellipse([-w * .2, h * .84, w * 1.3, h * 1.6], fill=(223, 227, 255))
        for _ in range(int(w * h / 14000)):
            x, y = rnd.randint(0, w), rnd.randint(0, h)
            r = rnd.choice((2, 3, 4))
            d.ellipse([x, y, x + r, y + r], fill=(255, 255, 255))
        return img

    def set_wallpaper(self):
        if not HAVE_PIL:
            self.log("⚠ Setting the wallpaper needs Pillow - run build_app.bat again.")
            return
        w, h = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        try:
            # remember the wallpaper you had first, so it can be put back
            if not self.stats.get("old_wallpaper"):
                old = self._current_wallpaper()
                if old:
                    keep = _SETTINGS_DIR / ("previous_wallpaper" + Path(old).suffix.lower())
                    try:
                        shutil.copy(old, keep)   # Windows sometimes overwrites its own copy
                        self.stats["old_wallpaper"] = str(keep)
                    except Exception:
                        self.stats["old_wallpaper"] = old
            if self.bg_path and Path(self.bg_path).exists():
                img = ImageOps.fit(Image.open(self.bg_path).convert("RGB"), (w, h), Image.LANCZOS)
            else:
                img = self.render_snowy_wallpaper(w, h)
            out = _SETTINGS_DIR / "wallpaper.png"
            img.save(out)
            if self._apply_wallpaper(out):
                self.save_settings()
                self.log("Desktop wallpaper changed ✓")
                self.flash = 1.0
            else:
                self.log("⚠ Windows didn't accept the wallpaper change.")
        except Exception as e:
            self.log(f"⚠ Couldn't set the wallpaper: {e}")

    def _auto_set(self, key):
        self._wp_job = None
        self.set_wallpaper()
        self._wp_applied = key

    def toggle_auto_wallpaper(self):
        self.save_settings()
        if self.auto_wp_var.get():
            self._wp_applied = None
            self.apply_background()
            self.log("Auto wallpaper on - your PC wallpaper now follows the app background")
        else:
            self.log("Auto wallpaper off")
            if self.stats.get("old_wallpaper"):
                self.restore_wallpaper()

    def restore_wallpaper(self):
        old = self.stats.get("old_wallpaper")
        if not old or not Path(old).exists():
            self.log("⚠ No saved wallpaper to restore (the app only saves it the first time "
                     "you use 'Set as PC wallpaper').")
            return
        try:
            if self._apply_wallpaper(old):
                self.stats.pop("old_wallpaper", None)
                self.save_settings()
                self.log("Your old wallpaper is back ✓")
            else:
                self.log("⚠ Windows didn't accept the wallpaper change.")
        except Exception as e:
            self.log(f"⚠ Couldn't restore the wallpaper: {e}")

    def clear_background(self):
        self.bg_path = ""
        self.log("Background set back to the snowy scene")
        self.apply_background()

    def apply_background(self):
        if not hasattr(self, "bg_name"):
            return
        self.bg_name.config(text="Custom image" if self.bg_path else "Snowy scene (default)")
        self.scene.set_background(self.bg_path, int(self.dim_var.get()), self.blur_var.get())
        self.save_settings()
        if getattr(self, "auto_wp_var", None) and self.auto_wp_var.get():
            key = self.bg_path or "snowy"
            if key != getattr(self, "_wp_applied", None):
                if getattr(self, "_wp_job", None):
                    self.root.after_cancel(self._wp_job)
                self._wp_job = self.root.after(800, lambda: self._auto_set(key))

    # ---------- settings ----------
    def load_settings(self):
        d = {"mascots": sorted(DEFAULT_ON), "url": "https://cpjourney.net/",
             "open_cpj": True, "beep": True, "cooldown": 120,
             "bg_image": "", "bg_dim": 35, "bg_blur": False, "restore": True,
             "icons": {}, "badges": {}, "stats": {"total": 0, "per": {}, "last": {}},
             "agent": "Agent Frost", "routes": {}, "auto_wallpaper": True,
             "auto_update": True, "sources": ["Mine Shack", "Mascot Ping"], "feed": [],
             "clip_webhook": "", "clip_secs": 10, "clip_auto": False}
        try:
            d.update(json.loads(SETTINGS_FILE.read_text(encoding="utf-8")))
        except Exception:
            pass
        d["mascots"] = [m for m in d["mascots"] if m in MASCOTS]
        return d

    def current_config(self):
        with self.cfg_lock:
            return dict(self._cfg)

    def save_settings(self):
        if not hasattr(self, "blur_var") or not hasattr(self, "auto_wp_var"):
            return
        try:
            cooldown = max(0, int(self.cool_var.get())) * 60
        except (tk.TclError, ValueError):
            cooldown = 120
        cfg = {"mascots": [n for n, on in self.mascot_on.items() if on],
               "url": self.url_var.get().strip(), "open_cpj": self.open_var.get(),
               "beep": self.beep_var.get(), "cooldown": cooldown,
               "bg_image": self.bg_path, "bg_dim": int(self.dim_var.get()),
               "bg_blur": self.blur_var.get(), "restore": self.restore_var.get(),
               "icons": self.icons, "badges": self.badge_custom,
               "stats": self.stats, "agent": self.agent, "routes": self.routes,
               "missions": self.missions_done,
               "auto_wallpaper": self.auto_wp_var.get(),
               "auto_update": self.auto_up_var.get() if hasattr(self, "auto_up_var") else False,
               "sources": self.sources(), "feed": self.feed[-150:],
               "auto_update_default_v2": True, "sources_v2": True}
        if hasattr(self, "clip_auto_var"):
            try:
                secs = min(CLIP_MAX_SECS, max(3, int(self.clip_secs_var.get())))
            except (tk.TclError, ValueError):
                secs = 10
            cfg.update(clip_webhook=self.hook_var.get().strip(), clip_secs=secs,
                       clip_auto=self.clip_auto_var.get())
        with self.cfg_lock:
            self._cfg = cfg
        try:
            try:
                merged = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            except Exception:
                merged = {}
            merged.update(cfg)
            tmp = SETTINGS_FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps(merged, indent=2, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, SETTINGS_FILE)
        except Exception:
            pass

    def sources(self):
        if not hasattr(self, "src_var"):
            return ["Mine Shack"]
        return [x.strip() for x in self.src_var.get().split(",") if x.strip()]

    def update_pills(self):
        n = sum(self.mascot_on.values())
        self.pill_count.config(text=f"{n} mascot{'s' if n != 1 else ''}")
        src = self.sources()
        label = src[0] if len(src) == 1 else f"{len(src)} channels" if src else "No channels"
        self.pill_src.config(text=label)
        if hasattr(self, "src_label"):
            self.src_label.config(text=", ".join(src)[:28] or "nothing")
        self.layout_chrome()

    # ---------- start / stop ----------
    def toggle(self):
        if WINRT_ERROR:
            self.log("⚠ Can't start: Windows packages are missing.")
            return
        if self.watcher and self.watcher.is_alive():
            self.watcher.stop_flag.set()
            self.btn.config(text="Stopping…")
        else:
            self.save_settings()
            if not self._cfg["mascots"]:
                self.log("⚠ Switch on at least one mascot first.")
                self.show_page("Mascots")
                return
            self.set_status("Starting", AMBER, AMBER_DIM)
            self.watcher = Watcher(self.events, self.current_config)
            self.watcher.start()

    def set_status(self, text, fg, bg):
        self.pill_status.config(text="● " + text, fg=fg, bg=bg)
        self.feed_dot.config(fg=fg)
        self.glow_color = {GREEN: GREEN, AMBER: AMBER}.get(fg, PURPLE)
        self.flash = max(self.flash, 0.5)

    # ---------- event pump ----------
    def pump(self):
        while True:
            try:
                kind, d = self.events.get_nowait()
            except queue.Empty:
                break
            if kind == "started":
                self.started_at = time.time()
                self.set_status("Watching", GREEN, GREEN_DIM)
                self.btn.config(text="■  Stop")
                self.btn.recolor(RED, "#ff7690", "#ffffff", RED)
                self.log("Started. Watching for: " + ", ".join(self._cfg["mascots"]))
            elif kind == "stopped":
                self.started_at = None
                self.set_status("Stopped", RED, RED_DIM)
                self.btn.config(text="▶  Start")
                self.btn.recolor(PURPLE, PURPLE_HI, "#ffffff", PURPLE)
                self.log("Stopped.")
            elif kind == "tick":
                self.counts["checked"] += d["checked"]
                self.counts["discord"] += d["discord"]
            elif kind == "log":
                self.log(d["msg"])
            elif kind == "error":
                self.log("⚠ " + d["msg"])
                self.set_status("Problem", AMBER, AMBER_DIM)
            elif kind == "update_found":
                self.on_update_found(d)
            elif kind == "update_none":
                if d["silent"] and d["msg"].startswith("⚠"):
                    self.log(d["msg"])
                if not d["silent"]:
                    self.log(d["msg"])
                    self.update_status.config(text=d["msg"].lstrip("⚠ "), fg=MUTED)
                    ok = "latest" in d["msg"]
                    self.flash_ver("Up to date ✓" if ok else "Update check failed",
                                   GREEN if ok else AMBER, GREEN_DIM if ok else AMBER_DIM)
            elif kind == "update_ready":
                self.log(f"Installing {d['tag']} - restarting…")
                self.root.after(600, self.on_close)
            elif kind == "feed":
                self.add_feed(d)
            elif kind == "visit":
                self.record_visit(d["mascot"], d["server"], d["room"])
            elif kind == "found":
                self.on_found(d["mascot"], d["server"], d["room"], d["raw"])
        self.root.after(200, self.pump)

    def refresh_stats(self):
        if self.started_at:
            up = int(time.time() - self.started_at)
            self.tiles["uptime"].config(text=f"{up // 3600}:{up // 60 % 60:02d}:{up % 60:02d}")
        else:
            self.tiles["uptime"].config(text="--")
        self.root.after(1000, self.refresh_stats)

    # ---------- alerts ----------
    def visits(self, name):
        return self.stats.get("visits", {}).get(name, 0)

    def record_visit(self, mascot, server, room):
        """Every Mine Shack ping counts as a visit, alerts on or off."""
        self.stats.setdefault("visits", {})[mascot] = self.visits(mascot) + 1
        self.stats.setdefault("last_ts", {})[mascot] = time.time()
        self.stats.setdefault("last_where", {})[mascot] = f"{server or '?'} / {room or '?'}"
        self.stats.setdefault("last", {})[mascot] = (
            f"{time.strftime('%d %b %H:%M')} · {server or '?'} / {room or '?'}")
        self.save_settings()
        if not self.mascot_on.get(mascot):
            self.log(f"{mascot} visited ({server or '?'} / {room or '?'}) - alerts are off for them")
            self.queue_intel(f"LOGGED: {mascot.upper()} VISIT (no alert)", dim=True)
        self.refresh_visit_labels()
        self.refresh_epf()

    def ago(self, name):
        """'just now', '5 min ago', '3 hours ago', '1,000 days ago' or 'never'."""
        ts = self.stats.get("last_ts", {}).get(name)
        if not ts:
            return "never"
        secs = max(0, time.time() - ts)
        if secs < 60:
            return "just now"
        if secs < 3600:
            m = int(secs // 60)
            return f"{m} min ago"
        if secs < 86400:
            h = int(secs // 3600)
            return f"{h} hour{'s' if h != 1 else ''} ago"
        days = int(secs // 86400)
        return f"{days:,} day{'s' if days != 1 else ''} ago"

    def ago_colour(self, name):
        ts = self.stats.get("last_ts", {}).get(name)
        if not ts:
            return FAINT
        age = time.time() - ts
        return GREEN if age < 3600 else AMBER if age < 7 * 86400 else MUTED

    def visit_line(self, name):
        n = self.visits(name)
        return f"{n} visit{'s' if n != 1 else ''}  ·  last seen {self.ago(name)}"

    def refresh_visit_labels(self, rebuild_list=True):
        for name, card in getattr(self, "mascot_cards", {}).items():
            card[6].config(text=self.visit_line(name), fg=self.ago_colour(name))
        if rebuild_list:
            self.fill_quick_list()

    def tick_last_seen(self):
        """Keep the 'x min ago' text fresh."""
        self.refresh_visit_labels(rebuild_list=False)
        for lbl, name in getattr(self, "quick_ago", []):
            try:
                lbl.config(text=self.visit_line(name), fg=self.ago_colour(name))
            except tk.TclError:
                pass
        if hasattr(self, "wanted"):
            self.refresh_epf()
        self.root.after(60_000, self.tick_last_seen)

    def on_found(self, mascot, server, room, raw, test=False):
        if not test:
            self.counts["found"] += 1
            self.stats["total"] = self.stats.get("total", 0) + 1
            self.stats.setdefault("per", {})[mascot] = self.stats["per"].get(mascot, 0) + 1
            self.save_settings()
        self.epf_report(mascot, server, room, test)
        self.tree.insert("", 0, values=(time.strftime("%H:%M:%S"),
                                        mascot + (" (test)" if test else ""),
                                        server or "?", room or "?"))
        self.log(f"★ {mascot} found! Server: {server or '?'}  Room: {room or '?'}")
        self.celebrate()
        first = self.tree.get_children()[0]
        self.tree.selection_set(first)
        if self.beep_var.get():
            def beep():
                try:
                    for f in (660, 880, 1100):
                        winsound.Beep(f, 180)
                except Exception:
                    pass
            threading.Thread(target=beep,
                             daemon=True).start()
        if self.open_var.get() and not test:
            webbrowser.open(self.url_var.get())
        self.grab_attention()
        self.slam(mascot, lambda: self.popup(mascot, server, room, raw))
        if not test and getattr(self, "clip_auto_var", None) and self.clip_auto_var.get() \
                and self.hook_var.get().strip():
            where = " · ".join(x for x in (server, room) if x)
            self.root.after(1500, lambda: self.record_clip(
                note=f"{mascot} found" + (f" ({where})" if where else ""), auto=True))

    # ---------- screen clips ----------
    def _clip_msg(self, text, fg=MUTED):
        if hasattr(self, "clip_status"):
            self.clip_status.config(text=text, fg=fg)

    def _webhook(self):
        url = self.hook_var.get().strip() if hasattr(self, "hook_var") else ""
        if not url:
            return None, "Paste a Discord webhook link in Settings → Screen clips first."
        if not WEBHOOK_RE.match(url):
            return None, ("That doesn't look like a Discord webhook link. It should start "
                          "https://discord.com/api/webhooks/")
        return url, None

    def test_webhook(self):
        url, err = self._webhook()
        if err:
            messagebox.showwarning("Screen clips", err, parent=self.root)
            return
        self._clip_msg("Sending…")

        def run():
            try:
                post_to_webhook(url, f"✅ CPJ Mascot Watcher v{APP_VERSION} is connected. "
                                     "Screen clips will appear here.")
                self.root.after(0, lambda: self._clip_msg("Test sent ✓", GREEN))
            except Exception as e:
                self.root.after(0, lambda e=e: self._clip_msg(f"Failed: {e}", RED))
        threading.Thread(target=run, daemon=True).start()

    def record_clip(self, note="", auto=False):
        if not HAVE_PIL:
            messagebox.showwarning("Screen clips", "Recording needs Pillow - use the released "
                                   "app from GitHub.", parent=self.root)
            return
        url, err = self._webhook()
        if err:
            if auto:
                self.log("Clip skipped: " + err)
            else:
                messagebox.showwarning("Screen clips", err, parent=self.root)
            return
        if getattr(self, "_recording", False):
            self._clip_msg("Already recording…", AMBER)
            return
        try:
            secs = min(CLIP_MAX_SECS, max(3, int(self.clip_secs_var.get())))
        except (tk.TclError, ValueError, AttributeError):
            secs = 10
        self._recording = True
        self._rec_stop = threading.Event()
        self._rec_badge(secs)
        self.log(f"⏺ Recording your screen for {secs}s…")

        def run():
            try:
                frames = capture_frames(secs, stop=self._rec_stop)
                self.root.after(0, lambda: self._clip_msg("Encoding…", AMBER))
                data, size = encode_gif(frames)
                if not data:
                    raise RuntimeError("clip is too big for Discord even when shrunk - "
                                       "try a shorter length")
                self.root.after(0, lambda: self._clip_msg(
                    f"Uploading {len(data) / 1e6:.1f} MB…", AMBER))
                stamp = time.strftime("%Y-%m-%d %H:%M")
                text = f"🎥 Screen clip · {stamp}" + (f" · {note}" if note else "")
                post_to_webhook(url, text, data, f"clip-{time.strftime('%Y%m%d-%H%M%S')}.gif")
                self.root.after(0, lambda: (self._clip_msg("Clip sent to Discord ✓", GREEN),
                                            self.log(f"✓ Clip sent to Discord "
                                                     f"({size[0]}×{size[1]}, "
                                                     f"{len(data) / 1e6:.1f} MB)")))
            except Exception as e:
                self.root.after(0, lambda e=e: (self._clip_msg(f"Failed: {e}", RED),
                                                self.log(f"Clip failed: {e}")))
            finally:
                self._recording = False
                self.root.after(0, self._rec_badge_close)
        threading.Thread(target=run, daemon=True).start()

    def _rec_badge(self, secs):
        """Small always-on-top '● REC' tag in the screen corner; click it to stop early."""
        w = tk.Toplevel(self.root)
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.configure(bg=RED)
        lab = tk.Label(w, text="", bg=RED, fg="#ffffff", font=(FONT, 10, "bold"), padx=10,
                       pady=4, cursor="hand2")
        lab.pack()
        lab.bind("<Button-1>", lambda _e: self._rec_stop.set())
        w.update_idletasks()
        w.geometry(f"+{w.winfo_screenwidth() - 190}+12")
        self._rec_win = w
        end = time.monotonic() + secs

        def tick():
            if not w.winfo_exists():
                return
            left = int(end - time.monotonic() + 0.99)
            if left > 0 and not self._rec_stop.is_set():
                lab.config(text=f"●  REC {left}s  ·  stop")
                self._clip_msg(f"Recording… {left}s", RED)
                w.after(250, tick)
            else:
                lab.config(text="●  sending…")
        tick()

    def _rec_badge_close(self):
        w = getattr(self, "_rec_win", None)
        if w is not None and w.winfo_exists():
            w.destroy()

    def popup(self, mascot, server, room, raw):
        win = tk.Toplevel(self.root)
        win.title(f"{mascot} is online!")
        win.configure(bg=WIN)
        win.attributes("-topmost", True)
        win.attributes("-alpha", 0.0)
        win.resizable(False, False)
        dark_titlebar(win)
        bar = tk.Frame(win, bg=PURPLE, height=5)
        bar.pack(fill="x")
        body = tk.Frame(win, bg=WIN)
        body.pack(padx=30, pady=20)
        if mascot in MASCOT_INFO:
            self.badge(body, mascot, 72, WIN).pack(pady=(0, 10))
        pill(body, "MASCOT SPOTTED", GREEN, GREEN_DIM).pack()
        tk.Label(body, text=f"{mascot} is online!", bg=WIN, fg=FG,
                 font=(FONT, 22, "bold")).pack(pady=(10, 12))
        info = panel(body)
        info.pack(fill="x")
        for label, val in (("Server", server), ("Room", room)):
            r = tk.Frame(info, bg=WIN2)
            r.pack(fill="x", padx=16, pady=6)
            tk.Label(r, text=label, bg=WIN2, fg=MUTED, font=(FONT, 10), width=8,
                     anchor="w").pack(side="left")
            tk.Label(r, text=val or "?", bg=WIN2, fg=FG, font=(FONT, 14, "bold")).pack(
                side="left")
        if not (server and room):
            tk.Label(body, text=raw[:300], bg=WIN, fg=MUTED, wraplength=420, justify="left",
                     font=(FONT, 9)).pack(pady=(10, 0))
        if room:
            route = self.route_for(room)
            rbox = tk.Frame(body, bg=PURPLE_DIM, highlightthickness=1,
                            highlightbackground=PURPLE)
            rbox.pack(fill="x", pady=(10, 0))
            tk.Label(rbox, text="ROUTE", bg=PURPLE_DIM, fg=PURPLE_HI,
                     font=(FONT, 8, "bold")).pack(anchor="w", padx=12, pady=(8, 0))
            rtxt = tk.Label(rbox, text=route or "No route note for this room yet.",
                            bg=PURPLE_DIM, fg=FG if route else MUTED, font=(FONT, 11),
                            wraplength=400, justify="left")
            rtxt.pack(anchor="w", padx=12, pady=(2, 4))
            edit = tk.Label(rbox, text="✎ Edit route" if route else "＋ Add a route note",
                            bg=PURPLE_DIM, fg=PURPLE_HI, cursor="hand2", font=(FONT, 9))
            edit.pack(anchor="w", padx=12, pady=(0, 8))
            edit.bind("<Button-1>", lambda _e: self.edit_route(
                room, on_save=lambda t: rtxt.config(text=t or "No route note for this room yet.",
                                                    fg=FG if t else MUTED)))
        row = tk.Frame(body, bg=WIN)
        row.pack(pady=(16, 0))
        Btn(row, "↗  Open CPJ", lambda: webbrowser.open(self.url_var.get()), bg=PURPLE,
            hover=PURPLE_HI, fg="#ffffff", border=PURPLE).pack(side="left", padx=5)
        Btn(row, "Got it", win.destroy).pack(side="left", padx=5)

        # centre on screen, then slide up while fading in
        win.update_idletasks()
        pw, ph = win.winfo_reqwidth(), win.winfo_reqheight()
        sx = (win.winfo_screenwidth() - pw) // 2
        sy = (win.winfo_screenheight() - ph) // 2

        def slide(i=0, steps=18):
            t = ease_out(i / steps)
            try:
                win.geometry(f"+{sx}+{int(sy + 60 * (1 - t))}")
                win.attributes("-alpha", t)
            except tk.TclError:
                return
            if i < steps:
                win.after(16, slide, i + 1)
        slide()
        win.after(320, lambda: win.winfo_exists() and (win.lift(), win.focus_force()))

        def pulse_bar(k=0):
            if not win.winfo_exists():
                return
            bar.config(bg=mix(PURPLE, GREEN, 0.5 + 0.5 * math.sin(k / 5)))
            win.after(40, pulse_bar, k + 1)
        pulse_bar()
        win.after(90_000, lambda: win.winfo_exists() and win.destroy())

    def test_alert(self):
        self.on_found("Klutzy", "Blizzard", "Beach",
                      "Test: Klutzy | Server: Blizzard | Room: Beach", test=True)

    # ---------- misc ----------
    def log(self, msg):
        tag = "star" if msg.startswith("★") else "warn" if msg.startswith("⚠") else None
        stamp = f"[{time.strftime('%H:%M:%S')}] "
        for box in (getattr(self, "mini_log", None), getattr(self, "log_box", None)):
            if box is None:
                continue
            box.config(state="normal")
            box.insert("end", stamp, "time")
            box.insert("end", msg + "\n", tag)
            box.see("end")
            box.config(state="disabled")

    def clear_log(self):
        for box in (self.mini_log, self.log_box):
            box.config(state="normal")
            box.delete("1.0", "end")
            box.config(state="disabled")

    def clear_found(self):
        for item in self.tree.get_children():
            self.tree.delete(item)

    def on_close(self):
        if self.watcher:
            self.watcher.stop_flag.set()
        self.root.destroy()


# ================= single instance =================
def already_running():
    import ctypes
    kernel32 = ctypes.windll.kernel32
    already_running.handle = kernel32.CreateMutexW(None, False, "CPJMascotWatcherGUI")
    return kernel32.GetLastError() == 183  # ERROR_ALREADY_EXISTS


def make_borderless(root):
    """Remove the Windows title bar but keep a taskbar button and Alt+Tab entry."""
    root.overrideredirect(True)
    try:
        root.attributes("-transparentcolor", KEY)
    except tk.TclError:
        pass
    try:
        import ctypes
        root.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(root.winfo_id())
        style = ctypes.windll.user32.GetWindowLongW(hwnd, -20)          # GWL_EXSTYLE
        style = (style & ~0x00000080) | 0x00040000                      # -TOOLWINDOW +APPWINDOW
        ctypes.windll.user32.SetWindowLongW(hwnd, -20, style)
        root.withdraw()
        root.after(10, root.deiconify)
    except Exception:
        pass


def pick_fonts(root):
    global FONT, ICON_FONT
    from tkinter import font as tkfont
    fams = set(tkfont.families(root))
    for f in ("Segoe UI Variable Text", "Segoe UI"):
        if f in fams:
            FONT = f
            break
    for f in ("Segoe Fluent Icons", "Segoe MDL2 Assets"):
        if f in fams:
            ICON_FONT = f
            break


if __name__ == "__main__":
    root = tk.Tk()
    if already_running():
        root.withdraw()
        messagebox.showinfo("CPJ Mascot Watcher",
                            "Mascot Watcher is already open.\n\n"
                            "Check your taskbar - this extra copy will close now.")
        raise SystemExit
    pick_fonts(root)
    root.attributes("-alpha", 0.0)
    app = App(root)
    make_borderless(root)
    root.after(80, lambda: fade_window(root, 0.0, 1.0, 450))
    root.mainloop()
