"""GuideAI look and wording.

Change anything in this file, press Ctrl + S, then close and reopen the app
(python main.py). You never need to touch main.py to change how it looks.
"""

# ---------------------------------------------------------------------------
# Names and text
# ---------------------------------------------------------------------------
APP_NAME = "GuideAI"
TAGLINE = "your PC guide"
BOT_LABEL = "GuideAI"

WELCOME_TITLE = "How can I help you today?"
WELCOME_SUB = (
    "Ask me how to do anything on your PC. I'll look at your screen "
    "and guide you one step at a time."
)
SUGGESTIONS = [
    "Change my wallpaper",
    "Connect to Wi-Fi",
    "Make the text bigger",
    "Turn on Bluetooth",
]

INPUT_PLACEHOLDER = "Ask GuideAI how to do something..."
FOOTNOTE = (
    "GuideAI can make mistakes. Avoid using it with banking pages, "
    "passwords or private messages on screen."
)

BTN_NEW_CHAT = "New chat"
BTN_DID_IT = "I did it"
BTN_STUCK = "I'm stuck"
BTN_KEY = "Local AI model"
BTN_PIN = "Pin on top"
BTN_PINNED = "Pinned"
SEARCH_PLACEHOLDER = "Search chats"
RECENTS_LABEL = "Recents"

# ---------------------------------------------------------------------------
# Window (sizes are for a normal screen; they grow automatically on 4K)
# ---------------------------------------------------------------------------
WINDOW_SIZE = (1180, 760)   # width, height
MIN_SIZE = (480, 560)
SIDEBAR_WIDTH = 272
CONTENT_MAX_WIDTH = 780     # width of the chat column
ALWAYS_ON_TOP = True        # True = stays above other windows (you can also click Pin)

# ---------------------------------------------------------------------------
# Fonts
# ---------------------------------------------------------------------------
FONT = "Segoe UI"
FONT_TITLE = "Georgia"      # used for the big greeting
SIZE_BODY = 12
SIZE_SMALL = 10
SIZE_HERO = 26

# ---------------------------------------------------------------------------
# Colours (dark theme - the default)
# ---------------------------------------------------------------------------
SIDEBAR_BG = "#1b1a19"    # left panel
BG = "#262624"            # main background
TEXT = "#ece9e1"          # main text
MUTED = "#9b978d"         # small grey text
ACCENT = "#6d28d9"        # violet accent (send button, GuideAI name)
ACCENT_HOVER = "#7c3aed"
USER_BG = "#3a3835"       # your message bubbles
INPUT_BG = "#30302e"      # message box
BORDER = "#3e3d3a"
ROW_HOVER = "#2a2927"     # sidebar row under the mouse
ROW_ACTIVE = "#363431"    # sidebar row that is open
CHIP_BG = "#2d2c2a"       # small buttons
CHIP_HOVER = "#3a3935"
SEND_DISABLED = "#4a4844"
SELECT = "#4a4844"        # text selection
ERROR = "#ff7b72"

# ---------------------------------------------------------------------------
# Want a light theme? Delete the # at the start of each line below.
# The lines below replace the dark colours above.
# ---------------------------------------------------------------------------
# SIDEBAR_BG = "#f0eee6"
# BG = "#faf9f5"
# TEXT = "#2b2a27"
# MUTED = "#8a867c"
# ACCENT = "#6d28d9"
# ACCENT_HOVER = "#5b21b6"
# USER_BG = "#ece8dd"
# INPUT_BG = "#ffffff"
# BORDER = "#d8d4c8"
# ROW_HOVER = "#e6e3d9"
# ROW_ACTIVE = "#dedacd"
# CHIP_BG = "#f4f2ea"
# CHIP_HOVER = "#e6e3d9"
# SEND_DISABLED = "#d8d4c8"
# SELECT = "#d8d4c8"
# ERROR = "#b00020"
