"""GuideAI v0.1 (Gemini version) - looks at your screen and guides you step by step.

Setup (run once in the VS Code terminal):
    pip install google-genai mss pillow

Each time you open a NEW terminal, set your free key first:
    $env:GEMINI_API_KEY="paste-your-key-here"

Run:
    python guideai.py
"""

import io
import os
import threading
import time
import tkinter as tk
from tkinter import scrolledtext

import mss
from google import genai
from google.genai import types
from PIL import Image

# The app tries these models in order. If Google renames or retires one,
# it automatically tries the next. You can edit this list any time.
MODELS = ["gemini-3.7-flash", "gemini-3.6-flash", "gemini-2.5-flash"]

api_key = os.environ.get("GEMINI_API_KEY")
if not api_key:
    raise SystemExit(
        "No key found. In the terminal, run:\n"
        '  $env:GEMINI_API_KEY="paste-your-key-here"\n'
        "then run this file again."
    )
client = genai.Client(api_key=api_key)

SYSTEM_PROMPT = """You are GuideAI, a patient guide for people who feel unsure using a Windows PC.
You are shown a screenshot of the person's current screen and their question.

Rules:
- Use very simple words. No jargon. If you must use a technical word, explain it.
- Give ONLY the next 1 to 3 steps, not the whole process.
- Describe where things are on screen ("bottom-left corner", "top-right of the window").
- If the screen is not where it needs to be, say how to get there first.
- If the person seems stuck or went the wrong way, calmly say what to do to get back.
- Never tell the person to change anything risky without explaining it first.
- End by asking them to press 'I did it' or 'I'm stuck' when ready."""

history = []  # list of (who, text) so the guide remembers the conversation


def capture_screen_png():
    """Take a screenshot of the main monitor and return PNG bytes."""
    with mss.MSS() as sct:
        shot = sct.grab(sct.monitors[1])
        img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
    img.thumbnail((1568, 1568))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def build_prompt(user_text):
    if not history:
        return user_text
    lines = ["Conversation so far:"]
    for who, text in history:
        lines.append(f"{who}: {text}")
    lines.append("")
    lines.append(f"Latest message from the person: {user_text}")
    return "\n".join(lines)


def ask_gemini(user_text, png_bytes):
    prompt = build_prompt(user_text)
    last_error = None
    for model in MODELS:
        try:
            response = client.models.generate_content(
                model=model,
                contents=[
                    types.Part.from_bytes(data=png_bytes, mime_type="image/png"),
                    prompt,
                ],
                config=types.GenerateContentConfig(system_instruction=SYSTEM_PROMPT),
            )
            answer = response.text or "I couldn't read the screen. Please try again."
            history.append(("Person", user_text))
            history.append(("GuideAI", answer))
            return answer
        except Exception as e:
            last_error = e
            text = str(e)
            if "429" in text or "RESOURCE_EXHAUSTED" in text:
                return (
                    "You've reached the free limit for now.\n"
                    "Please wait a minute and try again."
                )
            # otherwise try the next model in the list
    return f"Sorry, something went wrong:\n{last_error}"


result_holder = {"done": False, "text": ""}


def start_request(user_text):
    if not user_text.strip():
        return
    show("You: " + user_text + "\n\nLooking at your screen...\n")
    # Hide this window briefly so it is not in the screenshot.
    root.withdraw()
    root.update()
    time.sleep(0.6)
    png_bytes = capture_screen_png()
    root.deiconify()

    result_holder["done"] = False

    def worker():
        result_holder["text"] = ask_gemini(user_text, png_bytes)
        result_holder["done"] = True

    threading.Thread(target=worker, daemon=True).start()
    poll_result()


def poll_result():
    if result_holder["done"]:
        show(result_holder["text"])
        entry.delete(0, tk.END)
    else:
        root.after(200, poll_result)


def show(text):
    output.config(state="normal")
    output.delete("1.0", tk.END)
    output.insert(tk.END, text)
    output.config(state="disabled")


def on_ask(_event=None):
    history.clear()  # a new question starts a new guide
    start_request(entry.get())


def on_did_it():
    start_request("I did that step. Here is my screen now. What is the next step?")


def on_stuck():
    start_request("I'm stuck or something looks different. Here is my screen now. Please help me.")


root = tk.Tk()
root.title("GuideAI")
root.geometry("460x420")
root.attributes("-topmost", True)  # keep the guide above other windows

tk.Label(root, text="What do you want to do on your PC?", font=("Segoe UI", 11)).pack(pady=(10, 4))
entry = tk.Entry(root, font=("Segoe UI", 11))
entry.pack(fill="x", padx=12)
entry.bind("<Return>", on_ask)
tk.Button(root, text="Ask", command=on_ask, font=("Segoe UI", 10)).pack(pady=6)

output = scrolledtext.ScrolledText(root, wrap="word", font=("Segoe UI", 11), height=12, state="disabled")
output.pack(fill="both", expand=True, padx=12, pady=4)

buttons = tk.Frame(root)
buttons.pack(pady=8)
tk.Button(buttons, text="I did it", command=on_did_it, width=14, font=("Segoe UI", 10)).pack(side="left", padx=6)
tk.Button(buttons, text="I'm stuck", command=on_stuck, width=14, font=("Segoe UI", 10)).pack(side="left", padx=6)

show("Type a question above, for example:\n'How do I change my wallpaper?'")
root.mainloop()