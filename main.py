"""GuideAI v0.3 - a dark chat app that looks at your screen and guides you
step by step on Windows. Includes a Recents sidebar and a sharp 4K-ready window.

Look and wording live in theme.py (same folder). Change them there.

Packages needed:
    pip install -r requirements.txt

Run, from inside this folder:
    python main.py

The first time you open it, GuideAI downloads its local vision model.
After that, screen analysis runs on this PC using CPU or a supported NVIDIA GPU.
Your chats and model files are saved on this PC.
"""

import ctypes
import ctypes.wintypes
import io
import json
import logging
import os
import queue
import re
import sys
import tempfile
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
import tkinter.messagebox as messagebox
import tkinter.ttk as ttk
import uuid

# Make the window sharp on 4K / high-DPI screens. This must happen before Tk starts.
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

import mss
from PIL import Image

from local_ai import LocalAI, ensure_model, MODEL_BYTES, MMPROJ_BYTES
import theme as T

# ----------------------------------------------------------------------------
# Settings and saved data
# ----------------------------------------------------------------------------

# Local model files are downloaded once and kept under the user's AppData folder.
CONFIG_DIR = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "GuideAI")
CHATS_FILE = os.path.join(CONFIG_DIR, "chats.json")
LOG_DIR = os.path.join(os.environ.get("LOCALAPPDATA") or CONFIG_DIR, "GuideAI", "logs")
LOG_FILE = os.path.join(LOG_DIR, "guideai.log")
os.makedirs(LOG_DIR, exist_ok=True)
logging.basicConfig(
    filename=LOG_FILE,
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    encoding="utf-8",
)


def load_json(path, default):
    """Load saved JSON data, falling back to the supplied default if unavailable."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default
    except (OSError, json.JSONDecodeError):
        logging.exception("Could not read saved data from %s", path)
        return default


def save_json(path, data):
    """Atomically replace saved JSON so an interrupted write preserves the old file."""
    directory = os.path.dirname(path) or "."
    os.makedirs(directory, exist_ok=True)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=directory, prefix=".chats-", suffix=".tmp", delete=False
        ) as f:
            temp_path = f.name
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp_path, path)
    except Exception:
        logging.exception("Could not safely save chat data to %s", path)
        if temp_path and os.path.exists(temp_path):
            try:
                os.unlink(temp_path)
            except OSError:
                logging.exception("Could not remove temporary chat file %s", temp_path)
        raise

SYSTEM_PROMPT = """You are GuideAI, a patient guide for people who feel unsure using a Windows PC.
You are shown a screenshot of the active app window and the person's question.

Rules:
- Use very simple, friendly words. No jargon. If you must use a technical word, explain it.
- Give ONLY the next 1 to 3 steps, not the whole process.
- Put the name of each button or setting in **bold**.
- Describe where things are on screen ("bottom-left corner", "top-right of the window").
- If the screen is not where it needs to be, say how to get there first.
- If the person seems stuck or went the wrong way, calmly say what to do to get back.
- Never tell the person to change anything risky without explaining it first.
- End by asking them to press 'I did it' or 'I'm stuck' when ready."""


# ----------------------------------------------------------------------------
# Screen + AI
# ----------------------------------------------------------------------------


def capture_screen_png():
    """Capture the active app window after GuideAI hides itself."""
    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    if not hwnd or hwnd == root.winfo_id():
        raise RuntimeError("No other app window is active. Open the app you need help with and try again.")

    rect = ctypes.wintypes.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        raise RuntimeError("Windows could not read the active app window's position.")
    width = rect.right - rect.left
    height = rect.bottom - rect.top
    if width < 2 or height < 2 or user32.IsIconic(hwnd):
        raise RuntimeError("The active app window is minimized or too small to capture.")

    mss_class = getattr(mss, "MSS", None) or mss.mss
    with mss_class() as sct:
        shot = sct.grab({"left": rect.left, "top": rect.top, "width": width, "height": height})
        img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
    img.thumbnail((1568, 1568))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def ask_local_ai(user_text, png_bytes, history_pairs):
    """Returns (ok, text) from the local vision-language model."""
    return local_ai_engine.ask(user_text, png_bytes, history_pairs, SYSTEM_PROMPT)


def show_model_information():
    messagebox.showinfo(
        "GuideAI local model",
        "GuideAI uses Qwen3-VL 4B locally. Your screenshots are sent only to the "
        "local AI engine on this computer, not to Gemini or a cloud AI service.\n\n"
        f"Current engine: {local_ai_engine.backend}\n\n"
        "The first download is about 2.75 GB. An internet connection is needed "
        "for the initial download; after that, model inference works offline.",
        parent=root,
    )


# ----------------------------------------------------------------------------
# Window + sizing helpers
# ----------------------------------------------------------------------------

root = tk.Tk()
root.withdraw()  # shown once everything is laid out
SCALE = max(1.0, root.winfo_fpixels("1i") / 96.0)


def S(px):
    """Scale a pixel size so the layout stays the same size on 4K screens."""
    return int(round(px * SCALE))


def F(size, style="normal", family=None):
    return (family or T.FONT, size, style)


def shorten(text, n):
    text = " ".join(str(text).split())
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def hex_to_colorref(color):
    color = color.lstrip("#")
    r, g, b = int(color[0:2], 16), int(color[2:4], 16), int(color[4:6], 16)
    return (b << 16) | (g << 8) | r


def is_dark(color):
    color = color.lstrip("#")
    r, g, b = int(color[0:2], 16), int(color[2:4], 16), int(color[4:6], 16)
    return (0.299 * r + 0.587 * g + 0.114 * b) < 128


def style_titlebar(win):
    """Dark title bar on Windows 10/11 (ignored elsewhere)."""
    try:
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id())
        dwm = ctypes.windll.dwmapi
        dark = ctypes.c_int(1 if is_dark(T.BG) else 0)
        for attr in (20, 19):
            dwm.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(dark), ctypes.sizeof(dark))
        caption = ctypes.c_int(hex_to_colorref(T.BG))
        dwm.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(caption), ctypes.sizeof(caption))
    except Exception:
        pass


def rounded_rect(cv, x1, y1, x2, y2, r, **kw):
    pts = [
        x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r,
        x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
        x1, y2, x1, y2 - r, x1, y1 + r, x1, y1,
    ]
    return cv.create_polygon(pts, smooth=True, **kw)


class PillButton(tk.Canvas):
    """A rounded button."""

    def __init__(self, parent, text, command, *, bg, fg, hover, font,
                 outline="", padx=16, pady=8, parent_bg=None):
        f = tkfont.Font(font=font)
        w = f.measure(text) + S(padx) * 2
        h = f.metrics("linespace") + S(pady) * 2
        super().__init__(parent, width=w, height=h, bg=parent_bg or T.BG,
                         highlightthickness=0, bd=0, cursor="hand2")
        self._bg, self._hover, self._command = bg, hover, command
        self._shape = rounded_rect(
            self, 1, 1, w - 1, h - 1, (h - 2) // 2, fill=bg,
            outline=outline, width=1 if outline else 0,
        )
        self.create_text(w // 2, h // 2, text=text, fill=fg, font=font)
        self.bind("<Enter>", lambda e: self.itemconfig(self._shape, fill=self._hover))
        self.bind("<Leave>", lambda e: self.itemconfig(self._shape, fill=self._bg))
        self.bind("<Button-1>", lambda e: self._command())


def label_button(parent, text, command, *, font, fg, bg, hover_bg, padx=10, pady=5):
    lb = tk.Label(parent, text=text, font=font, fg=fg, bg=bg, cursor="hand2",
                  padx=S(padx), pady=S(pady))
    lb.bind("<Enter>", lambda e: lb.config(bg=hover_bg))
    lb.bind("<Leave>", lambda e: lb.config(bg=bg))
    lb.bind("<Button-1>", lambda e: command())
    return lb


class ScrollFrame(tk.Frame):
    """A frame that scrolls vertically (mouse wheel handled globally below)."""

    def __init__(self, parent, bg):
        super().__init__(parent, bg=bg)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        self.inner = tk.Frame(self.canvas, bg=bg)
        self._win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.pack(fill="both", expand=True)
        self.inner.bind(
            "<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        )
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfig(self._win, width=e.width))


class InputBox(tk.Canvas):
    """The rounded message box with a round send button."""

    def __init__(self, parent, on_submit):
        font = F(T.SIZE_BODY)
        linespace = tkfont.Font(font=font).metrics("linespace")
        btn = S(38)
        pad_y = S(14)
        start_h = max(btn + S(16), linespace + 2 * pad_y)
        super().__init__(parent, bg=T.BG, highlightthickness=0, bd=0, height=start_h)
        self.on_submit = on_submit
        self.busy = False
        self.focused = False
        self._font = font
        self._linespace = linespace
        self._btn = btn
        self._pad_x = S(22)
        self._pad_y = pad_y
        self._max_lines = 6

        self.text = tk.Text(
            self, wrap="word", height=1, bg=T.INPUT_BG, fg=T.TEXT, insertbackground=T.TEXT,
            relief="flat", bd=0, highlightthickness=0, font=font, padx=0, pady=0,
            undo=True, selectbackground=T.SELECT, selectforeground=T.TEXT,
        )
        self._ph = tk.Label(self, text=T.INPUT_PLACEHOLDER, bg=T.INPUT_BG, fg=T.MUTED,
                            font=font, anchor="w", cursor="xterm")
        self._ph.bind("<Button-1>", lambda e: self.text.focus_set())
        self._tw = self.create_window(0, 0, window=self.text, anchor="nw")
        self._pw = self.create_window(0, 0, window=self._ph, anchor="nw")

        self.text.bind("<Return>", self._on_return)
        self.text.bind("<Shift-Return>", lambda e: None)
        self.text.bind("<KeyRelease>", self._autosize)
        self.text.bind("<<Paste>>", lambda e: self.after_idle(self._autosize))
        self.text.bind("<FocusIn>", lambda e: self._set_focus(True))
        self.text.bind("<FocusOut>", lambda e: self._set_focus(False))
        self.tag_bind("send", "<Button-1>", lambda e: self._submit())
        self.tag_bind("send", "<Enter>", lambda e: self.config(cursor="hand2"))
        self.tag_bind("send", "<Leave>", lambda e: self.config(cursor=""))
        self.bind("<Configure>", lambda e: self._redraw())

    # -- sizing ---------------------------------------------------------
    def _height(self, lines):
        return max(self._btn + S(16), lines * self._linespace + 2 * self._pad_y)

    def _lines(self):
        try:
            res = self.text.count("1.0", "end-1c", "displaylines")
            n = res[0] if isinstance(res, (tuple, list)) else res
            n = int(n or 1)
        except Exception:
            n = int(self.text.index("end-1c").split(".")[0])
        return max(1, min(self._max_lines, n))

    def _autosize(self, _e=None):
        n = self._lines()
        self.text.configure(height=n)
        h = self._height(n)
        if int(float(self.cget("height"))) != h:
            self.configure(height=h)  # triggers a redraw
        else:
            self._redraw()

    def _set_focus(self, value):
        self.focused = value
        self._redraw()

    # -- drawing --------------------------------------------------------
    def _has_text(self):
        return bool(self.text.get("1.0", "end-1c").strip())

    def _redraw(self):
        w, h = self.winfo_width(), self.winfo_height()
        if w < 20 or h < 10:
            return
        self.delete("shape")
        self.delete("send")
        outline = T.ACCENT if self.focused else T.BORDER
        r = min(S(28), (h - 2) // 2)
        shape = rounded_rect(self, 1, 1, w - 1, h - 1, r, fill=T.INPUT_BG,
                             outline=outline, width=1, tags="shape")
        self.tag_lower(shape)

        n = self._lines()
        text_h = n * self._linespace
        text_w = max(S(40), w - self._pad_x - self._btn - S(30))
        y = (h - text_h) // 2
        self.coords(self._tw, self._pad_x, y)
        self.itemconfig(self._tw, width=text_w, height=text_h)
        self.coords(self._pw, self._pad_x, (h - self._linespace) // 2)
        self.itemconfig(self._pw, state="hidden" if self.text.get("1.0", "end-1c") else "normal")

        # round send button
        cx = w - S(12) - self._btn // 2
        cy = h - S(8) - self._btn // 2 if n > 1 else h // 2
        half = self._btn // 2
        active = self._has_text() and not self.busy
        fill = T.ACCENT if active else T.SEND_DISABLED
        self.create_oval(cx - half, cy - half, cx + half, cy + half, fill=fill, outline="", tags="send")
        s = self._btn * 0.22
        a = s * 0.9
        arrow = "#ffffff" if active else T.MUTED
        lw = max(2, S(2))
        self.create_line(cx, cy + s, cx, cy - s, fill=arrow, width=lw, capstyle="round", tags="send")
        self.create_line(cx - a, cy - s + a, cx, cy - s, cx + a, cy - s + a, fill=arrow,
                         width=lw, capstyle="round", joinstyle="round", tags="send")

    # -- actions --------------------------------------------------------
    def _on_return(self, _e):
        self._submit()
        return "break"

    def _submit(self):
        if self.busy:
            return
        text = self.text.get("1.0", "end-1c").strip()
        if not text:
            return
        self.clear()
        self.on_submit(text)

    def clear(self):
        self.text.delete("1.0", "end")
        self._autosize()

    def set_busy(self, value):
        self.busy = value
        self._redraw()

    def focus(self):
        self.text.focus_set()


# ----------------------------------------------------------------------------
# Main window layout
# ----------------------------------------------------------------------------

root.title(T.APP_NAME)
root.configure(bg=T.BG)
screen_w, screen_h = root.winfo_screenwidth(), root.winfo_screenheight()
win_w = min(S(T.WINDOW_SIZE[0]), screen_w - S(60))
win_h = min(S(T.WINDOW_SIZE[1]), screen_h - S(120))
root.geometry(f"{win_w}x{win_h}+{(screen_w - win_w) // 2}+{max(0, (screen_h - win_h) // 2 - S(20))}")
root.minsize(S(T.MIN_SIZE[0]), S(T.MIN_SIZE[1]))
root.attributes("-topmost", T.ALWAYS_ON_TOP)

state = {"current": None, "busy": False, "pinned": T.ALWAYS_ON_TOP, "sidebar": True}

# Saved chats
chats = load_json(CHATS_FILE, [])
if not isinstance(chats, list):
    chats = []
chats = [c for c in chats if isinstance(c, dict) and "id" in c and "messages" in c]


def new_chat_obj():
    return {"id": uuid.uuid4().hex, "title": "New chat", "updated": time.time(), "messages": []}


state["current"] = new_chat_obj()

sidebar = tk.Frame(root, bg=T.SIDEBAR_BG, width=S(T.SIDEBAR_WIDTH))
sidebar.pack(side="left", fill="y")
sidebar.pack_propagate(False)
divider = tk.Frame(root, bg=T.BORDER, width=1)
divider.pack(side="left", fill="y")
main = tk.Frame(root, bg=T.BG)
main.pack(side="left", fill="both", expand=True)

# ----------------------------------------------------------------------------
# Sidebar
# ----------------------------------------------------------------------------

brand = tk.Frame(sidebar, bg=T.SIDEBAR_BG)
brand.pack(fill="x", padx=S(18), pady=(S(20), S(10)))
tk.Label(brand, text="✦", font=F(T.SIZE_BODY + 6, "bold"), bg=T.SIDEBAR_BG, fg=T.ACCENT).pack(side="left")
tk.Label(brand, text=T.APP_NAME, font=F(T.SIZE_BODY + 4, "bold", T.FONT_TITLE),
         bg=T.SIDEBAR_BG, fg=T.TEXT).pack(side="left", padx=(S(8), 0))


def nav_row(parent, icon, text, command):
    row = tk.Frame(parent, bg=T.SIDEBAR_BG, cursor="hand2")
    ic = tk.Label(row, text=icon, font=F(T.SIZE_BODY + 2), bg=T.SIDEBAR_BG, fg=T.TEXT, width=2, cursor="hand2")
    tx = tk.Label(row, text=text, font=F(T.SIZE_BODY), bg=T.SIDEBAR_BG, fg=T.TEXT, anchor="w", cursor="hand2")
    ic.pack(side="left", padx=(S(10), 0), pady=S(8))
    tx.pack(side="left", fill="x", expand=True, padx=(S(4), 0))

    def hover(on):
        color = T.ROW_HOVER if on else T.SIDEBAR_BG
        for w in (row, ic, tx):
            w.config(bg=color)

    for w in (row, ic, tx):
        w.bind("<Enter>", lambda e: hover(True))
        w.bind("<Leave>", lambda e: hover(False))
        w.bind("<Button-1>", lambda e: command())
    return row


search_wrap = tk.Frame(sidebar, bg=T.BORDER)
search_entry = tk.Entry(
    search_wrap, font=F(T.SIZE_BODY - 1), relief="flat", bd=0, highlightthickness=0,
    bg=T.INPUT_BG, fg=T.MUTED, insertbackground=T.TEXT,
)
search_state = {"placeholder": True}


def search_text():
    return "" if search_state["placeholder"] else search_entry.get().strip().lower()


def search_focus_in(_e=None):
    if search_state["placeholder"]:
        search_entry.delete(0, "end")
        search_entry.config(fg=T.TEXT)
        search_state["placeholder"] = False


def search_focus_out(_e=None):
    if not search_entry.get():
        search_state["placeholder"] = True
        search_entry.insert(0, T.SEARCH_PLACEHOLDER)
        search_entry.config(fg=T.MUTED)


search_entry.insert(0, T.SEARCH_PLACEHOLDER)
search_entry.bind("<FocusIn>", search_focus_in)
search_entry.bind("<FocusOut>", search_focus_out)
search_entry.bind("<KeyRelease>", lambda e: refresh_recents())
search_entry.pack(fill="x", padx=1, pady=1, ipady=S(7), ipadx=S(8))

# Pack order in the sidebar: New chat, search, Recents label, list, bottom row
new_row = nav_row(sidebar, "+", T.BTN_NEW_CHAT, lambda: start_new_chat())
new_row.pack(fill="x", padx=S(8), pady=(0, S(2)))
search_wrap.pack(fill="x", padx=S(16), pady=(S(6), S(12)))
tk.Label(sidebar, text=T.RECENTS_LABEL, font=F(T.SIZE_SMALL, "bold"), bg=T.SIDEBAR_BG,
         fg=T.MUTED, anchor="w").pack(fill="x", padx=S(20), pady=(0, S(4)))

bottom_side = tk.Frame(sidebar, bg=T.SIDEBAR_BG)
bottom_side.pack(side="bottom", fill="x", pady=(0, S(10)))
tk.Frame(sidebar, bg=T.BORDER, height=1).pack(side="bottom", fill="x", padx=S(12))
key_row = nav_row(bottom_side, "✦", T.BTN_KEY, show_model_information)
key_row.pack(fill="x", padx=S(8), pady=(S(6), 0))

recents = ScrollFrame(sidebar, T.SIDEBAR_BG)
recents.pack(fill="both", expand=True)

# ----------------------------------------------------------------------------
# Header, chat area, input area (main column)
# ----------------------------------------------------------------------------

header = tk.Frame(main, bg=T.BG, height=S(52))
header.pack(side="top", fill="x")
header.pack_propagate(False)


def toggle_sidebar():
    if state["sidebar"]:
        sidebar.pack_forget()
        divider.pack_forget()
    else:
        sidebar.pack(side="left", fill="y", before=main)
        divider.pack(side="left", fill="y", before=main)
    state["sidebar"] = not state["sidebar"]


def toggle_pin():
    state["pinned"] = not state["pinned"]
    root.attributes("-topmost", state["pinned"])
    pin_btn.config(text=T.BTN_PINNED if state["pinned"] else T.BTN_PIN,
                   fg=T.ACCENT if state["pinned"] else T.MUTED)


side_btn = label_button(header, "☰", toggle_sidebar, font=F(T.SIZE_BODY + 2), fg=T.MUTED,
                        bg=T.BG, hover_bg=T.ROW_HOVER, padx=12, pady=6)
side_btn.pack(side="left", padx=(S(10), 0), pady=S(8))
title_label = tk.Label(header, text=T.APP_NAME, font=F(T.SIZE_BODY, "bold"), bg=T.BG, fg=T.TEXT, anchor="w")
title_label.pack(side="left", padx=(S(8), 0))
pin_btn = label_button(
    header, T.BTN_PINNED if state["pinned"] else T.BTN_PIN, toggle_pin,
    font=F(T.SIZE_SMALL), fg=T.ACCENT if state["pinned"] else T.MUTED,
    bg=T.BG, hover_bg=T.ROW_HOVER, padx=12, pady=6,
)
pin_btn.pack(side="right", padx=(0, S(14)), pady=S(8))

# Bottom column (status, quick buttons, input, note)
bottom = tk.Frame(main, bg=T.BG)
bottom.pack(side="bottom", fill="x", pady=(0, S(14)))
col = tk.Frame(bottom, bg=T.BG)
col.pack(fill="x", padx=S(24))

status_label = tk.Label(col, text="", font=F(T.SIZE_SMALL, "italic"), bg=T.BG, fg=T.MUTED, anchor="w")
status_label.pack(fill="x", pady=(0, S(4)))

chips_row = tk.Frame(col, bg=T.BG)
chips_row.pack(fill="x", pady=(0, S(8)))

input_box = InputBox(col, on_submit=lambda text: submit(text))
input_box.pack(fill="x")

footnote = tk.Label(col, text=T.FOOTNOTE, font=F(T.SIZE_SMALL - 1), bg=T.BG, fg=T.MUTED, justify="center")
footnote.pack(pady=(S(8), 0))

# Chat area
chat_wrap = tk.Frame(main, bg=T.BG)
chat_wrap.pack(side="top", fill="both", expand=True)

chat = tk.Text(
    chat_wrap, wrap="word", bg=T.BG, fg=T.TEXT, relief="flat", bd=0, highlightthickness=0,
    font=F(T.SIZE_BODY), state="disabled", cursor="arrow", padx=0, pady=S(10),
    spacing1=S(2), spacing2=S(5), spacing3=S(2), insertwidth=0,
    selectbackground=T.SELECT, selectforeground=T.TEXT,
)
try:
    style = ttk.Style(root)
    style.theme_use("clam")
    style.layout(
        "Chat.Vertical.TScrollbar",
        [("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
            ("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]})],
    )
    style.configure("Chat.Vertical.TScrollbar", background=T.BORDER, troughcolor=T.BG,
                    bordercolor=T.BG, lightcolor=T.BORDER, darkcolor=T.BORDER,
                    relief="flat", width=S(10))
    style.map("Chat.Vertical.TScrollbar", background=[("active", T.MUTED)])
    scroll = ttk.Scrollbar(chat_wrap, orient="vertical", command=chat.yview,
                           style="Chat.Vertical.TScrollbar")
except Exception:
    scroll = tk.Scrollbar(chat_wrap, command=chat.yview)
chat.configure(yscrollcommand=scroll.set)
scroll.pack(side="right", fill="y")
chat.pack(side="left", fill="both", expand=True)
chat.bind("<Button-1>", lambda e: chat.focus_set())

chat.tag_configure("bot_label", foreground=T.ACCENT, font=F(T.SIZE_SMALL, "bold"), spacing1=S(10), spacing3=S(2))
chat.tag_configure("bot")
chat.tag_configure("bot_li")
chat.tag_configure("user_line", justify="right")
chat.tag_configure("gap", font=(T.FONT, 6))
chat.tag_configure("bold", font=F(T.SIZE_BODY, "bold"))
chat.tag_raise("bold")

bubbles = []  # keeps the rounded message bubbles so they can be removed


def apply_margins(_e=None):
    width = chat.winfo_width()
    if width < 80:
        width = S(T.CONTENT_MAX_WIDTH)
    side = max(S(28), (width - S(T.CONTENT_MAX_WIDTH)) // 2)
    chat.tag_configure("bot", lmargin1=side, lmargin2=side, rmargin=side)
    chat.tag_configure("bot_label", lmargin1=side, lmargin2=side, rmargin=side)
    chat.tag_configure("bot_li", lmargin1=side + S(6), lmargin2=side + S(26), rmargin=side)
    chat.tag_configure("user_line", lmargin1=side, lmargin2=side, rmargin=side)


def layout_columns(_e=None):
    w = main.winfo_width()
    side = max(S(20), (w - S(T.CONTENT_MAX_WIDTH)) // 2)
    col.pack_configure(padx=side)
    footnote.config(wraplength=max(S(240), min(S(T.CONTENT_MAX_WIDTH), w - 2 * S(20))))
    apply_margins()


main.bind("<Configure>", layout_columns)
chat.bind("<Configure>", apply_margins)

# Welcome screen shown on an empty chat
welcome = tk.Frame(chat_wrap, bg=T.BG)
tk.Label(welcome, text="✦", font=F(T.SIZE_HERO + 8, "bold"), bg=T.BG, fg=T.ACCENT).pack()
tk.Label(welcome, text=T.WELCOME_TITLE, font=F(T.SIZE_HERO, "normal", T.FONT_TITLE),
         bg=T.BG, fg=T.TEXT).pack(pady=(S(6), S(8)))
tk.Label(welcome, text=T.WELCOME_SUB, font=F(T.SIZE_BODY - 1), bg=T.BG, fg=T.MUTED,
         wraplength=S(520), justify="center").pack()
chips_grid = tk.Frame(welcome, bg=T.BG)
chips_grid.pack(pady=S(20))
for i, suggestion in enumerate(T.SUGGESTIONS):
    PillButton(
        chips_grid, suggestion, lambda s=suggestion: submit(s), bg=T.CHIP_BG, fg=T.TEXT,
        hover=T.CHIP_HOVER, font=F(T.SIZE_BODY - 1), outline=T.BORDER, parent_bg=T.BG,
    ).grid(row=i // 2, column=i % 2, padx=S(5), pady=S(5))


def show_welcome(show):
    if show:
        welcome.place(in_=chat_wrap, relx=0.5, rely=0.42, anchor="center")
        welcome.lift()
    else:
        welcome.place_forget()


# Quick buttons (I did it / I'm stuck)
PillButton(
    chips_row, T.BTN_DID_IT, lambda: on_did_it(), bg=T.CHIP_BG, fg=T.TEXT, hover=T.CHIP_HOVER,
    font=F(T.SIZE_SMALL), outline=T.BORDER, padx=14, pady=6, parent_bg=T.BG,
).pack(side="left")
PillButton(
    chips_row, T.BTN_STUCK, lambda: on_stuck(), bg=T.CHIP_BG, fg=T.TEXT, hover=T.CHIP_HOVER,
    font=F(T.SIZE_SMALL), outline=T.BORDER, padx=14, pady=6, parent_bg=T.BG,
).pack(side="left", padx=S(8))

# ----------------------------------------------------------------------------
# Drawing messages
# ----------------------------------------------------------------------------


def insert_rich(text):
    text = re.sub(r"^\s*[\*\-]\s+", "• ", text, flags=re.MULTILINE)
    for line in text.split("\n"):
        tag = "bot_li" if re.match(r"^\s*(\d+[\.\)]|•)\s", line) else "bot"
        for part in re.split(r"(\*\*.+?\*\*)", line):
            if part.startswith("**") and part.endswith("**") and len(part) > 4:
                chat.insert("end", part[2:-2], (tag, "bold"))
            else:
                chat.insert("end", part, tag)
        chat.insert("end", "\n", tag)


def make_user_bubble(text):
    width = chat.winfo_width()
    if width < 80:
        width = S(T.CONTENT_MAX_WIDTH)
    content = min(S(T.CONTENT_MAX_WIDTH), width - 2 * S(28))
    max_w = int(content * 0.8)
    cv = tk.Canvas(chat, bg=T.BG, highlightthickness=0, bd=0)
    tid = cv.create_text(S(18), S(11), text=text, anchor="nw", fill=T.TEXT,
                         font=F(T.SIZE_BODY), width=max_w - S(36))
    x1, y1, x2, y2 = cv.bbox(tid)
    w, h = x2 + S(18), y2 + S(11)
    cv.configure(width=w, height=h)
    shape = rounded_rect(cv, 0, 0, w, h, min(S(18), h // 2), fill=T.USER_BG, outline="")
    cv.tag_lower(shape)
    return cv


def draw_message(who, text):
    chat.config(state="normal")
    if who == "user":
        bubble = make_user_bubble(text)
        bubbles.append(bubble)
        start = chat.index("end-1c")
        chat.window_create("end", window=bubble, pady=S(8))
        chat.insert("end", "\n")
        chat.tag_add("user_line", start, "end-1c")
    else:
        chat.insert("end", "✦ " + T.BOT_LABEL + "\n", "bot_label")
        insert_rich(text)
    chat.insert("end", "\n", "gap")
    chat.config(state="disabled")
    chat.see("end")


def render_chat():
    chat.config(state="normal")
    chat.delete("1.0", "end")
    for b in bubbles:
        try:
            b.destroy()
        except Exception:
            pass
    bubbles.clear()
    chat.config(state="disabled")
    cur = state["current"]
    for m in cur["messages"]:
        draw_message(m["who"], m["text"])
    show_welcome(not cur["messages"])
    chat.see("end")


def update_title():
    cur = state["current"]
    title_label.config(text=cur["title"] if cur["messages"] else T.APP_NAME)


# ----------------------------------------------------------------------------
# Recents list
# ----------------------------------------------------------------------------


def persist():
    cur = state["current"]
    if cur["messages"] and not any(c["id"] == cur["id"] for c in chats):
        chats.append(cur)
    cur["updated"] = time.time()
    try:
        save_json(CHATS_FILE, chats)
    except OSError as exc:
        messagebox.showwarning(
            "Chat not saved",
            f"GuideAI could not save this chat. Your previous chat file was kept safe.\n\n{exc}",
            parent=root,
        )


def open_chat(chat_obj):
    if state["busy"]:
        return
    state["current"] = chat_obj
    render_chat()
    update_title()
    refresh_recents()
    input_box.focus()


def start_new_chat():
    if state["busy"]:
        return
    state["current"] = new_chat_obj()
    render_chat()
    update_title()
    refresh_recents()
    input_box.focus()


def delete_chat(chat_obj):
    if state["busy"]:
        return
    if not messagebox.askyesno("Delete chat", "Delete this chat?", parent=root):
        return
    previous_chats = chats[:]
    chats[:] = [c for c in chats if c["id"] != chat_obj["id"]]
    try:
        save_json(CHATS_FILE, chats)
    except OSError as exc:
        chats[:] = previous_chats
        messagebox.showwarning(
            "Chat not deleted",
            f"GuideAI could not update the chat file. Your saved chats were kept safe.\n\n{exc}",
            parent=root,
        )
        return
    if state["current"]["id"] == chat_obj["id"]:
        start_new_chat()
    else:
        refresh_recents()


def chat_menu(event, chat_obj):
    menu = tk.Menu(root, tearoff=0, bg=T.INPUT_BG, fg=T.TEXT, activebackground=T.ACCENT,
                   activeforeground="#ffffff", bd=0, font=F(T.SIZE_BODY - 1))
    menu.add_command(label="Delete chat", command=lambda: delete_chat(chat_obj))
    try:
        menu.tk_popup(event.x_root, event.y_root)
    finally:
        menu.grab_release()


def add_recent_row(chat_obj):
    active = chat_obj["id"] == state["current"]["id"]
    base = T.ROW_ACTIVE if active else T.SIDEBAR_BG
    row = tk.Frame(recents.inner, bg=base, cursor="hand2")
    row.pack(fill="x", padx=S(8), pady=S(1))
    title = tk.Label(row, text=shorten(chat_obj["title"], 30), font=F(T.SIZE_BODY - 1),
                     bg=base, fg=T.TEXT, anchor="w", cursor="hand2")
    title.pack(side="left", fill="x", expand=True, padx=(S(12), 0), pady=S(9))
    dots = tk.Label(row, text="⋯", font=F(T.SIZE_BODY + 2, "bold"), bg=base,
                    fg=T.MUTED if active else base, cursor="hand2")
    dots.pack(side="right", padx=(0, S(10)))

    def hover(on):
        color = T.ROW_ACTIVE if active else (T.ROW_HOVER if on else T.SIDEBAR_BG)
        for w in (row, title, dots):
            w.config(bg=color)
        dots.config(fg=T.MUTED if (on or active) else color)

    for w in (row, title, dots):
        w.bind("<Enter>", lambda e: hover(True))
        w.bind("<Leave>", lambda e: hover(False))
        w.bind("<Button-3>", lambda e, c=chat_obj: chat_menu(e, c))
    for w in (row, title):
        w.bind("<Button-1>", lambda e, c=chat_obj: open_chat(c))
    dots.bind("<Button-1>", lambda e, c=chat_obj: chat_menu(e, c))


def refresh_recents():
    for child in recents.inner.winfo_children():
        child.destroy()
    q = search_text()
    items = sorted(chats, key=lambda c: c.get("updated", 0), reverse=True)
    shown = 0
    for c in items:
        if q and q not in str(c.get("title", "")).lower():
            continue
        add_recent_row(c)
        shown += 1
    if not shown:
        msg = "No matching chats" if q else "Your chats will appear here"
        tk.Label(recents.inner, text=msg, font=F(T.SIZE_SMALL), bg=T.SIDEBAR_BG, fg=T.MUTED,
                 anchor="w").pack(fill="x", padx=S(20), pady=S(8))


def on_wheel(event):
    try:
        w = root.winfo_containing(event.x_root, event.y_root)
    except Exception:
        return
    while w is not None:
        if w is recents:
            if recents.canvas.yview() != (0.0, 1.0):
                recents.canvas.yview_scroll(int(-event.delta / 120), "units")
            return
        w = w.master


root.bind_all("<MouseWheel>", on_wheel)

# ----------------------------------------------------------------------------
# Sending a message
# ----------------------------------------------------------------------------

result_queue = queue.Queue()
anim = {"base": "", "n": 0, "job": None}


def tick_status():
    if not state["busy"]:
        status_label.config(text="")
        anim["job"] = None
        return
    status_label.config(text="✦ " + anim["base"] + "." * (anim["n"] % 4))
    anim["n"] += 1
    anim["job"] = root.after(400, tick_status)


def start_status(base):
    anim["base"] = base
    anim["n"] = 0
    if anim["job"] is None:
        tick_status()


def finish_with_message(text, is_error=False):
    cur = state["current"]
    msg = {"who": "bot", "text": text}
    if is_error:
        msg["error"] = True
    cur["messages"].append(msg)
    persist()
    draw_message("bot", text)
    refresh_recents()


def submit(display, prompt=None):
    display = display.strip()
    if state["busy"] or not display:
        return
    cur = state["current"]
    history_pairs = [
        ("Person" if m["who"] == "user" else "GuideAI", m["text"])
        for m in cur["messages"] if not m.get("error")
    ]
    cur["messages"].append({"who": "user", "text": display})
    if cur["title"] == "New chat":
        cur["title"] = shorten(display, 40)
    persist()
    show_welcome(False)
    draw_message("user", display)
    update_title()
    refresh_recents()

    state["busy"] = True
    input_box.set_busy(True)
    start_status("Looking at the active window")
    root.update_idletasks()

    # Hide this window for a moment so it is not in the screenshot.
    root.withdraw()
    root.update()
    time.sleep(0.6)
    try:
        png_bytes = capture_screen_png()
    except Exception as e:
        root.deiconify()
        state["busy"] = False
        input_box.set_busy(False)
        finish_with_message(f"Sorry, I couldn't capture the active app window.\n\nDetails: {e}", True)
        return
    root.deiconify()
    start_status("Thinking")

    def worker():
        result_queue.put(ask_local_ai(prompt or display, png_bytes, history_pairs))

    threading.Thread(target=worker, daemon=True).start()
    root.after(200, poll_result)


def poll_result():
    try:
        ok, text = result_queue.get_nowait()
    except queue.Empty:
        root.after(200, poll_result)
        return
    state["busy"] = False
    input_box.set_busy(False)
    finish_with_message(text, not ok)
    input_box.focus()


def on_did_it():
    submit(T.BTN_DID_IT, "I did that step. Here is my screen now. What is the next step?")


def on_stuck():
    submit(
        T.BTN_STUCK,
        "I'm stuck or something looks different. Here is my screen now. Please help me.",
    )


# ----------------------------------------------------------------------------
# Local model information and first-run setup
# ----------------------------------------------------------------------------


def start_local_ai_setup():
    """Download model if needed, start llama.cpp, then reveal the main window."""
    dlg = tk.Toplevel(root)
    dlg.title("Setting up GuideAI")
    dlg.configure(bg=T.BG)
    dlg.resizable(False, False)
    dlg.attributes("-topmost", True)
    w, h = S(520), S(320)
    dlg.geometry(f"{w}x{h}+{(screen_w - w) // 2}+{(screen_h - h) // 2}")
    dlg.minsize(S(480), S(300))
    dlg.resizable(True, True)
    dlg.protocol("WM_DELETE_WINDOW", lambda: None)

    tk.Label(dlg, text="✦", font=F(T.SIZE_HERO, "bold"), bg=T.BG, fg=T.ACCENT).pack(
        anchor="w", padx=S(26), pady=(S(20), 0))
    tk.Label(dlg, text="Preparing your local AI", font=F(T.SIZE_HERO - 4, "normal", T.FONT_TITLE),
             bg=T.BG, fg=T.TEXT).pack(anchor="w", padx=S(26), pady=(S(2), S(8)))
    status = tk.Label(dlg, text="Checking model files...", font=F(T.SIZE_BODY - 1),
                      bg=T.BG, fg=T.MUTED, anchor="w", justify="left")
    status.pack(fill="x", padx=S(26), pady=(0, S(12)))
    bar = ttk.Progressbar(dlg, mode="determinate", maximum=100)
    bar.pack(fill="x", padx=S(26), ipady=S(3))
    detail = tk.Label(dlg, text="The first download is approximately 2.75 GB.",
                      font=F(T.SIZE_SMALL), bg=T.BG, fg=T.MUTED, anchor="w",
                      justify="left", wraplength=S(460))
    detail.pack(fill="x", padx=S(26), pady=(S(8), 0))

    setup_queue = queue.Queue()
    total = MODEL_BYTES + MMPROJ_BYTES

    def progress(filename, downloaded, file_total):
        offset = 0 if filename.startswith("Qwen3VL-") else MODEL_BYTES
        setup_queue.put(("progress", filename, offset + downloaded, total))

    def work():
        try:
            setup_queue.put(("status", "Checking local AI engine..."))
            local_ai_engine.check_runtime()
            model, mmproj = ensure_model(progress)
            setup_queue.put(("status", "Starting local AI engine..."))
            backend = local_ai_engine.start(model, mmproj)
            setup_queue.put(("ready", backend))
        except Exception as exc:
            setup_queue.put(("error", str(exc)))

    def poll_setup():
        try:
            while True:
                item = setup_queue.get_nowait()
                kind = item[0]
                if kind == "progress":
                    _, filename, downloaded, all_bytes = item
                    bar["value"] = min(100, downloaded * 100 / all_bytes)
                    status.config(text="Downloading " + ("AI model" if filename.startswith("Qwen3VL-") else "vision component") + "...")
                    detail.config(text=f"{downloaded / (1024**3):.2f} GB of {all_bytes / (1024**3):.2f} GB")
                elif kind == "status":
                    status.config(text=item[1])
                elif kind == "ready":
                    status.config(text=f"Ready — using {item[1]}")
                    bar["value"] = 100
                    dlg.destroy()
                    render_chat()
                    update_title()
                    refresh_recents()
                    root.deiconify()
                    style_titlebar(root)
                    root.after(100, lambda: (layout_columns(), render_chat(), input_box.focus()))
                    return
                elif kind == "error":
                    logging.error("AI setup failed: %s", item[1])
                    status.config(text="Setup could not finish.")
                    detail.config(text=item[1])
                    bar.stop()
                    retry = PillButton(
                        dlg, "Retry", lambda: (dlg.destroy(), start_local_ai_setup()),
                        bg=T.ACCENT, fg="#ffffff", hover=T.ACCENT_HOVER,
                        font=F(T.SIZE_BODY - 1, "bold"), padx=22, pady=8, parent_bg=T.BG,
                    )
                    retry.pack(anchor="w", padx=S(26), pady=(S(12), 0))
                    dlg.geometry(f"{w}x{S(420)}")
                    dlg.minsize(S(480), S(360))
                    dlg.lift()
                    retry.lift()
                    return
        except queue.Empty:
            pass
        root.after(200, poll_setup)

    style_titlebar(dlg)
    dlg.update_idletasks()
    dlg.lift()
    threading.Thread(target=work, daemon=True).start()
    root.after(200, poll_setup)


# ----------------------------------------------------------------------------
# Start
# ----------------------------------------------------------------------------

root.bind("<Control-n>", lambda e: start_new_chat())

local_ai_engine = LocalAI(os.path.dirname(os.path.abspath(__file__)))


def close_app():
    try:
        local_ai_engine.stop()
    except Exception as exc:
        logging.exception("The local AI engine did not stop cleanly")
        messagebox.showerror(
            "GuideAI engine",
            f"GuideAI could not confirm that its local AI engine stopped.\n\n"
            f"Details: {exc}\n\nLog file: {LOG_FILE}",
            parent=root,
        )
    finally:
        root.destroy()


root.protocol("WM_DELETE_WINDOW", close_app)
root.update_idletasks()
start_local_ai_setup()
root.mainloop()
