#!/usr/bin/env python3
"""Drive the real guest via keyboard XInput. Never press A on Xbox LIVE."""
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from PIL import Image, ImageOps

root, evidence, window, pid = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], int(sys.argv[4])
journal = evidence / "campaign.jsonl"
used = set((root / "screenshots").glob("*.png"))
rows = ("Xbox LIVE", "Split Screen", "System Link", "Options", "Mods", "Single Player")
ys = (329, 366, 403, 453, 489, 525)

def record(**data):
    with journal.open("a") as f:
        f.write(json.dumps(data, sort_keys=True) + "\n")

def key(k):
    os.kill(pid, 0)
    subprocess.run(["xdotool", "windowfocus", window], check=True, timeout=5)
    subprocess.run(["xdotool", "keydown", k], check=True)
    try:
        time.sleep(.22)
    finally:
        subprocess.run(["xdotool", "keyup", k], check=True)
    time.sleep(.65)
    record(input=k)

def shot(name):
    os.kill(pid, 0)
    # Only newly generated, fully decoded original framebuffer PNGs.
    used.update((root / "screenshots").glob("*.png"))
    subprocess.run(["xdotool", "windowfocus", window], check=True, timeout=5)
    subprocess.run(["xdotool", "key", "F12"], check=True)
    until = time.monotonic() + 20
    while time.monotonic() < until:
        for candidate in sorted(set((root / "screenshots").glob("*.png")) - used):
            try:
                with Image.open(candidate) as im:
                    im.load()
                    if im.width < 320 or im.height < 180:
                        continue
            except (OSError, ValueError):
                continue
            destination = evidence / (name + ".png")
            destination.write_bytes(candidate.read_bytes())
            used.add(candidate)
            record(checkpoint=name, screenshot=destination.name,
                   sha256=hashlib.sha256(destination.read_bytes()).hexdigest())
            return destination
        time.sleep(.25)
    raise RuntimeError("No fresh guest framebuffer for " + name)

def ocr(path, crop=None):
    with Image.open(path) as im:
        gray = im.convert("L")
        if crop:
            w, h = gray.size
            gray = gray.crop(tuple(int(v * (w if i % 2 == 0 else h)) for i, v in enumerate(crop)))
        gray = ImageOps.autocontrast(gray)
        gray = gray.resize((gray.width * 2, gray.height * 2))
        buf = io.BytesIO()
        gray.save(buf, format="PNG")
    text = subprocess.run(["tesseract", "stdin", "stdout", "-l", "eng", "--psm", "11"],
                          input=buf.getvalue(), capture_output=True, timeout=20, check=True).stdout.decode(errors="replace")
    (evidence / (path.stem + ".ocr.txt")).write_text(text)
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()

def require(condition, message):
    record(assertion=message, passed=bool(condition))
    if not condition:
        raise RuntimeError(message)

def highlight(path):
    with Image.open(path) as im:
        im = im.convert("RGB").resize((1280,720))
        counts = [sum(1 for r,g,b in im.crop((399,y-12,427,y+12)).getdata()
                      if g > r+20 and g > b+20 and g > 80) for y in ys]
    record(highlight_pixels=counts)
    return counts.index(max(counts)) if max(counts) >= 75 and sum(c >= 75 for c in counts) == 1 else -1

def select_main(label, prefix):
    for i in range(8):
        path = shot(f"{prefix}-cursor-{i:02}")
        text = ocr(path, (.16,.42,.35,.77))
        require("mods" in text and ("system link" in text or "split screen" in text),
                "Main menu visible before navigation")
        selected = highlight(path)
        require(selected >= 0, "Unique green A marker identifies main-menu selection")
        if rows[selected] == label:
            require(label != "Xbox LIVE", "Never activate Xbox LIVE")
            key("j")
            return
        key("s" if selected < rows.index(label) else "w")
    raise RuntimeError("Failed to select " + label)

def wait_frame(prefix, predicate, seconds=90):
    end = time.monotonic() + seconds
    attempt = 0
    while time.monotonic() < end:
        path = shot(f"{prefix}-{attempt:02}")
        text = ocr(path)
        if predicate(text):
            record(assertion=prefix, passed=True, screenshot=path.name)
            return path
        attempt += 1
        time.sleep(2)
    require(False, prefix + " not observed")

try:
    select_main("Mods", "03-mods-navigation")
    wait_frame("03-myers4-listed", lambda t: "myers4" in t and "mods" in t)
    # Only one mod is installed, so the list entry should receive focus.
    key("j")
    wait_frame("04-myers4-selected", lambda t: "myers4" in t and "system link" in t and "split screen" in t, 150)
    select_main("System Link", "05-system-link-navigation")
    wait_frame("05-system-link-lobby", lambda t: "system link" in t and ("create game" in t or "join game" in t or "host game" in t))
    require(False, "Local lobby reached; further lobby and gameplay checkpoints still require implementation from actual guest evidence")
except Exception as error:
    record(error=str(error))
    raise
