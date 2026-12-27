#!/usr/bin/env python3
"""Drive the real guest via SDL virtual Xbox controllers. Never press A on Xbox LIVE."""
import contextlib
import hashlib
import io
import json
import os
import re
import subprocess
import socket
import sys
import time
from pathlib import Path

from PIL import Image, ImageOps

root, evidence, window, pid = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], int(sys.argv[4])
broker_root = root
journal = evidence / "campaign.jsonl"
route = os.environ.get("MYERS4_CAMPAIGN_ROUTE", "system-link")
used = set((root / "screenshots").rglob("*.png"))
last_request = time.monotonic()
if not used:
    raise RuntimeError("No prior guest screenshot found under " + str(root / "screenshots"))
rows = ("Xbox LIVE", "Split Screen", "System Link", "Options", "Mods", "Single Player")
ys = (329, 366, 403, 453, 489, 525)

def record(**data):
    with journal.open("a") as f:
        f.write(json.dumps(data, sort_keys=True) + "\n")
    print(json.dumps(data, sort_keys=True), flush=True)

def pad_request(slot, action, **values):
    os.kill(pid, 0)
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
        conn.settimeout(15)
        conn.connect(str(broker_root / "pads.sock"))
        stream = conn.makefile("rwb")
        stream.write(json.dumps(dict(slot=slot, action=action, **values)).encode() + b"\n")
        stream.flush()
        reply = json.loads(stream.readline(4096))
    record(slot=slot, action=action, values=values, result=reply)
    require(reply.get("ok"), "Virtual pad request succeeded")
    return reply

def key(k, duration=None, slot=0):
    # Normal guest controller events; longer presses remain necessary
    # on the software-rendered CI guest, with visual confirmation.
    dt = duration if duration is not None else (.7 if k in ("n","h","s","w") else .6)
    if k in ("s","w"):
        pad_request(slot,"move",axes={"LY":32767 if k == "s" else -32768},duration=dt)
    else:
        button = {"n":"DOWN","h":"UP","j":"A","b":"B","x":"START","z":"BACK"}[k]
        pad_request(slot,"press",button=button,duration=dt)
    # Give the guest time to drain SDL and menu repeat state after key-up.
    time.sleep(1.65)

class FrameTimeout(RuntimeError):
    pass

def shot(name, timeout=40, on_wait=None):
    global last_request
    os.kill(pid, 0)
    # The established boot harness requests F12 at >=5-second intervals.
    # Reuse that cadence and retry the request until a unique PNG decodes.
    # A single key press can be lost whilst the previous capture is pending.
    used.update((root / "screenshots").rglob("*.png"))
    until = time.monotonic() + timeout
    last_poll = 0.0
    interval = 10 if timeout > 40 else 5
    while time.monotonic() < until:
        if on_wait is not None and time.monotonic() - last_poll >= 1:
            on_wait()
            last_poll = time.monotonic()
        if time.monotonic() - last_request >= interval:
            os.kill(pid, 0)
            subprocess.run(["xdotool", "windowfocus", window], check=True, timeout=5)
            subprocess.run(["xdotool", "key", "--clearmodifiers", "F12"], check=True)
            last_request = time.monotonic()
            record(capture_request=name, existing_files=len(used))
        for candidate in sorted(set((root / "screenshots").rglob("*.png")) - used):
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
    raise FrameTimeout("No fresh guest framebuffer for " + name)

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

def row_ocr(path, box, threshold=165, scale=4, padding=12):
    with Image.open(path) as im:
        gray = im.convert("L").resize((1280, 720))
        line = gray.crop(box)
        line = ImageOps.invert(line.point(lambda v: 255 if v > threshold else 0))
        line = ImageOps.expand(line.resize((line.width*scale, line.height*scale)), border=padding, fill=255)
        buf = io.BytesIO()
        line.save(buf, format="PNG")
    text = subprocess.run(["tesseract", "stdin", "stdout", "-l", "eng", "--psm", "7"],
                          input=buf.getvalue(), capture_output=True, timeout=15, check=True).stdout.decode().strip()
    record(row_ocr=text, crop=box, screenshot=path.name)
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()

def solo_grace_hud(path):
    # In gameplay the full-screen OCR is overwhelmed by world textures.
    # The top split-screen panel has the server HUD, with exact text in
    # two independent crops. Calibrated on genuine run 52000525167
    # S04-split-solo-round-10 through -15, NOT menu/loading frames.
    title = row_ocr(path, (575,55,705,105), 235, scale=3, padding=10)
    banner = row_ocr(path, (465,130,815,185), 165, scale=3, padding=10)
    return title == "myers4" and banner == "mike myers is released in"


def green_pixels(path, box):
    with Image.open(path) as im:
        return sum(1 for r,g,b in im.convert("RGB").resize((1280,720)).crop(box).getdata()
                   if g > r+20 and g > b+20 and g > 80)

def selected_label(path, selected):
    # Exact same row and green marker; vary only OCR threshold to handle
    # animated background behind the translucent menu, never accept a typo.
    y = ys[selected]
    expected = rows[selected].lower()
    readings = []
    for threshold in (145,165,195,100):
        text = row_ocr(path, (230,y-18,399,y+18), threshold)
        readings.append(text)
        if text == expected:
            record(selected_text=text, row=rows[selected], threshold=threshold)
            return text
    record(row=rows[selected], selected_text_alternatives=readings)
    return ""

def select_main(label, prefix, initial=None):
    previous = -1
    stalled = 0
    target = rows.index(label)
    for i in range(32):
        path = initial if i == 0 and initial else shot(f"{prefix}-cursor-{i:02}")
        text = ocr(path, (.16,.42,.35,.77))
        stock = ("xbox live", "split screen", "system link", "options", "single player")
        if sum(row in text for row in stock) < 3:
            # Do not send any controller input on unrecognized frames.
            record(menu_retry=path.name, text=text)
            continue
        selected = highlight(path)
        if selected < 0:
            record(marker_retry=path.name)
            continue
        stable = shot(f"{prefix}-stable-{i:02}")
        stable_text = ocr(stable, (.16,.42,.35,.77))
        if sum(row in stable_text for row in stock) < 3 or highlight(stable) != selected:
            record(cursor_unstable=rows[selected], before=path.name, after=stable.name)
            continue
        path = stable
        record(cursor_stable=rows[selected], screenshot=path.name)
        if selected == target:
            if selected_label(path, selected) != label.lower():
                record(ocr_retry=label, screenshot=path.name)
                continue
            require(True, "Main menu layout and unique green A marker verified")
            require(True, "Highlighted target row OCR matches " + label)
            require(label != "Xbox LIVE", "Never activate Xbox LIVE")
            key("j", 1.5)
            return
        stalled = stalled + 1 if previous == selected else 0
        previous = selected
        down_steps = (target - selected) % len(rows)
        up_steps = (selected - target) % len(rows)
        down = down_steps <= up_steps
        distance = min(down_steps, up_steps)
        # The menu wraps; choose the shortest route. Unlike a fixed short
        # pulse, escalate the hold if a rendered checkpoint shows no change.
        duration = min(1.45, (.8 if distance == 1 else 1.05) + stalled*.17)
        record(selection=rows[selected], target=label, distance=distance, stalled=stalled,
               direction="down" if down else "up", duration=duration)
        key(("s" if down else "w") if stalled % 2 else ("n" if down else "h"), duration)
    raise RuntimeError("Failed to select " + label)

def main_selected(path, label):
    # A retry is safe only on the original full menu and exact selected row.
    text = ocr(path, (.16,.42,.35,.77))
    stock = ("xbox live", "split screen", "system link", "options", "single player")
    if sum(row in text for row in stock) < 3:
        return False
    selected = highlight(path)
    return selected >= 0 and rows[selected] == label and label != "Xbox LIVE" and selected_label(path, selected) == label.lower()

def mods_list(path):
    return (green_pixels(path, (553,131,580,160)) >= 75
            and any(row_ocr(path, (220,55,325,104), t) == "mods" for t in (100,145,165))
            and any(row_ocr(path, (456,126,548,170), t) == "myers4" for t in (145,100,165)))

def popup_selection(path):
    if not any(row_ocr(path, (565,306,722,348), t) == "system link" for t in (100,145,165)):
        return None
    choices = (("join game", (735,348,850,380), (851,351,879,379)),
               ("create game", (735,380,850,410), (851,383,879,410)))
    marked = [label for label, box, marker in choices if green_pixels(path, marker) >= 75
              and any(row_ocr(path, box, t) == label for t in (100,145,165))]
    return marked[0] if len(marked) == 1 else None

def choose_create(initial):
    for attempt in range(16):
        path = initial if attempt == 0 else shot(f"06-create-navigation-{attempt:02}")
        selected = popup_selection(path)
        record(local_popup_selection=selected, screenshot=path.name)
        if selected == "create game":
            stable = shot(f"06-create-stable-{attempt:02}")
            if popup_selection(stable) != "create game":
                record(cursor_unstable="create game", before=path.name, after=stable.name)
                continue
            require(True, "System Link Create Game selected on two fresh exact verified popup frames")
            key("j", 1.5)
            return
        if selected == "join game":
            key("s" if attempt % 2 else "n", min(1.6, .85 + .12*attempt))
    require(False, "Unable to highlight System Link Create Game")

def host_setup(path):
    # Measured against the actual System Link Setup guest screenshot.
    return (any(row_ocr(path, (225,62,565,103), t) == "system link setup" for t in (100,145,165))
            and any(row_ocr(path, (205,140,398,174), t) == "game setup" for t in (100,145,165))
            and any(row_ocr(path, (205,176,398,210), t) == "create a class" for t in (100,145,165)))

def start_match_selected(path):
    return (host_setup(path)
            and green_pixels(path, (399,106,427,136)) >= 75
            and any(row_ocr(path, (205,105,398,138), t) == "start match" for t in (145,165,100))
            and any(row_ocr(path, (269,586,437,617), t) == "team deathmatch" for t in (100,145,165)))

def wait_frame(prefix, predicate, seconds=90, image_predicate=None, retry_selected=None, retry_if=None, capture_timeout=40, on_wait=None):
    end = time.monotonic() + seconds
    attempt = 0
    retries = 0
    last_retry = 0.0
    while time.monotonic() < end:
        try:
            path = shot(f"{prefix}-{attempt:02}", timeout=min(capture_timeout,max(1,end-time.monotonic())), on_wait=on_wait)
        except FrameTimeout as error:
            if on_wait is None:
                raise
            record(frame_timeout=str(error), checkpoint_pending=prefix)
            attempt += 1
            continue
        if (image_predicate(path) if image_predicate is not None else predicate(ocr(path))):
            record(assertion=prefix, passed=True, screenshot=path.name)
            return path
        if retries < 6 and time.monotonic() - last_retry >= 5:
            safe = retry_if(path) if retry_if else (retry_selected and main_selected(path, retry_selected))
            if safe:
                stable = shot(f"{prefix}-retry-stable-{attempt:02}")
                # The previous frame might have been rendered while a guest
                # direction/confirmation was still queued. Never send A
                # until the same specific screen and selection are stable.
                safe = retry_if(stable) if retry_if else main_selected(stable, retry_selected)
                if not safe:
                    record(retry_cursor_unstable=path.name, after=stable.name)
                    attempt += 1
                    continue
                duration = min(2.0, 1.1 + .2*retries)
                record(retry_confirm=retry_selected or prefix, screenshot=path.name, duration=duration)
                key("j", duration)
                retries += 1
                last_retry = time.monotonic()
        attempt += 1
        time.sleep(2)
    require(False, prefix + " not observed")

@contextlib.contextmanager
def peer_context(peer, peer_window, peer_pid, display):
    """Switch only capture/focus to the separately isolated guest.
    Controller broker stays the host broker; callers explicitly use slot 1.
    """
    global root, window, pid, used, last_request
    previous = root, window, pid, used, last_request
    old_env = {k: os.environ.get(k) for k in ("DISPLAY", "XAUTHORITY")}
    root, window, pid = peer, peer_window, peer_pid
    used = set((peer / "screenshots").rglob("*.png"))
    last_request = time.monotonic() - 10
    os.environ.update(display)
    try:
        yield
    finally:
        root, window, pid, used, last_request = previous
        for k, v in old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def peer_stock_selection(path):
    # The stock menu lacks the injected Mods row. Discover the unique green
    # selector and OCR its actual text rather than assume the modded row y.
    words = ocr(path, (.13,.30,.39,.85))
    choices = ("download maps", "xbox live", "split screen", "system link", "options", "single player")
    if sum(w in words for w in choices) < 3:
        return None
    with Image.open(path) as im:
        rgb = im.convert("RGB").resize((1280,720))
        counts = [sum(1 for r,g,b in rgb.crop((399,y,427,y+1)).getdata()
                      if g > r+20 and g > b+20 and g > 80) for y in range(200,620)]
    groups = []
    for i, count in enumerate(counts):
        if count:
            if groups and i - groups[-1][-1] <= 2:
                groups[-1].append(i)
            else:
                groups.append([i])
    groups = [g for g in groups if sum(counts[i] for i in g) >= 75 and len(g) <= 40]
    if len(groups) != 1:
        return None
    y = 200 + (groups[0][0]+groups[0][-1])//2
    for t in (145,165,195,100):
        label = row_ocr(path,(195,y-18,399,y+18),t)
        if label in choices:
            return label
    return None


def run_peer(telemetry):
    workspace = Path(os.environ["GITHUB_WORKSPACE"])
    peer = Path(os.environ["RUNNER_TEMP"]) / "xenia-linux-peer"
    process = subprocess.Popen(["bash", str(workspace / "tests/visual/launch-lan-peer.sh")])
    until = time.monotonic()+300
    peer_pid = None
    display = None
    peer_window = None
    while time.monotonic() < until:
        telemetry.poll()
        if process.poll() is not None:
            raise RuntimeError(f"Independent LAN guest exited before its window: {process.returncode}")
        try:
            peer_pid = int((peer / "netplay.pid").read_text())
            display = json.loads((peer / "display.json").read_text())
            os.kill(peer_pid, 0)
            peer_log = (peer / "xenia.log").read_text(errors="replace")
            windows = subprocess.run(["xdotool","search","--onlyvisible","--name","Call of Duty 4"],
                       env=dict(os.environ,**display),capture_output=True,text=True,timeout=5).stdout.split()
            if (windows and "Loaded Myers4P2 (GUID: E030000000000005) to slot 0" in peer_log
                    and "SDL OnControllerDeviceAdded: Added at index 0" in peer_log
                    and "Enable COD4 Systemlink" in peer_log
                    and re.search(r"XEX patch applied successfully.*new version: 0[.]0[.]4[.]1",peer_log)):
                peer_window = windows[0]
                break
        except (OSError, ValueError, subprocess.TimeoutExpired):
            pass
        time.sleep(1)
    require(bool(peer_window), "Independent TU4 peer, distinct profile, controller and LAN patch booted")
    require(not (peer / "plugins").exists() or not any((peer / "plugins").rglob("*.xex")),
            "Independent peer has no plugin or Myers4 scripts")
    with peer_context(peer,peer_window,peer_pid,display):
        for step in range(32):
            path = shot(f"P01-stock-menu-{step:02}",timeout=90,on_wait=telemetry.poll)
            label = peer_stock_selection(path)
            if label is None:
                continue
            stable = shot(f"P01-stock-stable-{step:02}",timeout=90,on_wait=telemetry.poll)
            if peer_stock_selection(stable) != label:
                continue
            if label == "system link":
                record(assertion="P01-stock-system-link-selected",passed=True,screenshot=stable.name)
                key("j",1.5,slot=1)
                break
            # Only a verified stock menu is allowed to receive navigation;
            # never activate Xbox LIVE or change the host's controller.
            stock_rows = ("download maps", "xbox live", "split screen", "system link", "options", "single player")
            key("n" if stock_rows.index(label) < 3 else "h", 0.9, slot=1)
        else:
            raise RuntimeError("Independent stock System Link row not verified")
        for i in range(16):
            path = shot(f"P02-join-popup-{i:02}",timeout=90,on_wait=telemetry.poll)
            selection = popup_selection(path)
            if selection == "join game":
                stable = shot(f"P02-join-popup-stable-{i:02}",timeout=90,on_wait=telemetry.poll)
                if popup_selection(stable) == "join game":
                    record(assertion="P02-join-game-selected",passed=True,screenshot=stable.name)
                    key("j",1.5,slot=1)
                    break
            elif selection == "create game":
                key("h",1.2,slot=1)
        else:
            raise RuntimeError("Independent guest Join Game popup not verified")
        # The browsing guest is in a point-to-point namespace with precisely
        # one possible host. Require visible host name and map in a LAN view;
        # do not confirm an empty, ambiguous or LIVE session list.
        def discovered(path):
            words = ocr(path)
            return ("myers4" in words and "backlot" in words and
                    ("system link" in words or "join game" in words))
        listing = wait_frame("P03-real-lan-host-listed",None,300,image_predicate=discovered,
                             capture_timeout=90,on_wait=telemetry.poll)
        stable = wait_frame("P03-real-lan-host-listed-stable",None,120,image_predicate=discovered,
                            capture_timeout=90,on_wait=telemetry.poll)
        key("j",1.5,slot=1)
        from engine_assertions import grace, rotated, command_ack
        actual = {}
        def peer_ingame(path):
            state = telemetry.poll()
            if not state or not grace(state,1,"mp_backlot"):
                return False
            if not any(p.name=="Myers4P2" and p.role=="human" and p.alive and not p.is_bot for p in state.players):
                return False
            if not telemetry.event("player_join",None,name="Myers4P2") and not any(
                    event.type == "player_join" and event.payload.get("name") == "Myers4P2"
                    for event in telemetry.events.values()):
                return False
            words = ocr(path)
            if "myers4" not in words or not ("you are a human" in words or "mike myers is released in" in words):
                return False
            actual["state"] = state
            return True
        first = wait_frame("P04-independent-peer-joined",None,900,image_predicate=peer_ingame,
                           capture_timeout=180,on_wait=telemetry.poll)
        state = actual["state"]
        record(assertion="P04-independent-peer-joined",passed=True,screenshot=first.name,
               guest_status_sequence=state.sequence,match_id=state.match_id,peer="Myers4P2")
        telemetry.send("ci-peer-restart","restart_round")
        ack = telemetry.wait(lambda s: command_ack(s,"ci-peer-restart","applied"),
                             "Peer session restart acknowledged",seconds=240)
        def peer_restarted(path):
            next_state=telemetry.poll()
            return (next_state is not None and next_state.match_id!=state.match_id
                    and rotated(next_state,state.boot_id,state.match_id,"mp_backlot",telemetry)
                    and grace(next_state,1,"mp_backlot") and peer_ingame(path))
        after=wait_frame("P05-independent-peer-same-map-restart",None,900,image_predicate=peer_restarted,
                         capture_timeout=180,on_wait=telemetry.poll)
        record(assertion="P05-independent-peer-same-map-restart",passed=True,screenshot=after.name,
               before_sequence=state.sequence,guest_status_sequence=telemetry.latest.sequence,
               before_screenshot=first.name,ack_sequence=ack.sequence,peer="Myers4P2")
    require(False,"Independent LAN client joined and restarted; leave/rejoin and map-change assertions still required")


try:
    select_main("Mods", "03-mods-navigation", evidence / "02-codxe-mods-menu.png")
    wait_frame("03-myers4-listed", None, 150, image_predicate=mods_list, retry_selected="Mods")
    # Require a second fresh, independently decoded list frame before A.
    wait_frame("03-myers4-listed-stable", None, 60, image_predicate=mods_list)
    key("j", 1.5)
    def active(p):
        log = (root / "xenia.log").read_text(errors="replace")
        return (row_ocr(p, (4,17,135,38), 100) == "mod myers4"
                and "[codxe][IW3][ModList] Activating mods/myers4" in log
                and "[codxe][IW3][FastFiles] Mod zone reload complete" in log)
    selected_frame = wait_frame("04-myers4-selected", None, 150, image_predicate=active, retry_if=mods_list)
    require("Patcher: Applying patch for: Call of Duty 4: Modern Warfare(415607E6) - Enable COD4 Systemlink" in (root / "xenia.log").read_text(errors="replace"), "Pinned offline System Link patch applied")
    if route in ("split-screen", "split-screen-two", "split-screen-three"):
        local_count = {"split-screen": 2, "split-screen-two": 3, "split-screen-three": 4}[route]
        # Actual guest frame S01-split-screen-setup-10.png, run 51985769531:
        # SPLIT SCREEN SIGNIN and four "Join Game" prompts, not "press A to join".
        def split_signin(path):
            return any(row_ocr(path, (220,60,600,105), t) == "split screen signin"
                       for t in (145,165,195))
        def join_prompt(path, slot):
            x = 305 + 480 * (slot % 2)
            y = 174 + 285 * (slot // 2)
            return split_signin(path) and any(row_ocr(path, (x,y,x+145,y+36), t) == "join game"
                                             for t in (145,165,195))
        def signed_in(path, slot, profile):
            # Joined profile panels move left relative to the unjoined Join Game
            # prompts. Measured on genuine e97c86e guest screenshot.
            x = 265 + 390 * (slot % 2)
            y = 135 + 285 * (slot // 2)
            name = any(row_ocr(path, (x,y,x+135,y+41), t) == profile
                       for t in (195,220,165,145))
            cont = any(row_ocr(path, (x+40,y+45,x+170,y+75), t) == "continue"
                       for t in (165,195,145))
            return split_signin(path) and name and cont and not join_prompt(path, slot)
        def local_join(slot, name, prefix):
            for attempt in range(5):
                wait_frame(prefix + f"-prompt-{attempt}", None, 60,
                           image_predicate=lambda p: join_prompt(p,slot))
                wait_frame(prefix + f"-stable-{attempt}", None, 40,
                           image_predicate=lambda p: join_prompt(p,slot))
                key("j", 1.5, slot=slot)
                for frame in range(4):
                    path = shot(prefix + f"-result-{attempt}-{frame}")
                    if signed_in(path,slot,name):
                        record(assertion=prefix, passed=True, screenshot=path.name, slot=slot, profile=name)
                        return
                    if not join_prompt(path,slot):
                        raise RuntimeError("Local join changed screen; inspect the actual guest frame " + path.name)
            require(False, "Profile not visibly signed in: " + name)
        select_main("Split Screen", "S01-split-screen-navigation", selected_frame)
        wait_frame("S01-split-screen-setup", None, seconds=150,
                   image_predicate=lambda p: join_prompt(p,0) and join_prompt(p,1),
                   retry_selected="Split Screen")
        local_join(0, "myers4", "S01-first-profile-visible")
        profiles = ["myers4"] + [f"myers4p{i}" for i in range(2, local_count+1)]
        for slot in range(1, local_count):
            pad_request(slot, "add")
            marker = f"SDL OnControllerDeviceAdded: Added at index {slot}"
            until = time.monotonic() + 30
            while time.monotonic() < until and marker not in (root / "xenia.log").read_text(errors="replace"):
                time.sleep(.5)
            require(marker in (root / "xenia.log").read_text(errors="replace"),
                    f"SDL assigned physical-equivalent input device to slot {slot}")
            local_join(slot, profiles[slot], f"S02-local-profile-{slot+1}-visible")
        def all_signed_in(path):
            return all(signed_in(path, slot, profile) for slot, profile in enumerate(profiles))
        wait_frame("S03-local-profiles-ready", None, 60, image_predicate=all_signed_in)
        wait_frame("S03-local-profiles-stable", None, 60, image_predicate=all_signed_in)
        key("j",1.5,slot=0)
        def split_setup(path):
            return (any(row_ocr(path,(200,60,650,105),t) == "split screen setup" for t in (145,165,195))
                    and any(row_ocr(path,(205,140,398,174),t) == "game setup" for t in (145,165,100))
                    and any(row_ocr(path,(205,105,398,138),t) == "start match" for t in (145,165,100)))
        def split_start(path):
            return (split_setup(path) and green_pixels(path,(399,106,427,136)) >= 75
                    and any(row_ocr(path,(269,586,437,617),t) == "team deathmatch" for t in (100,145,165)))
        wait_frame("S03-split-match-setup", None, 120, image_predicate=split_setup, retry_if=all_signed_in)
        wait_frame("S04-split-start-match", None, 60, image_predicate=split_start)
        wait_frame("S04-split-start-match-stable", None, 60, image_predicate=split_start)
        from guest_telemetry import GuestTelemetry
        io_dir = Path(os.environ["GITHUB_WORKSPACE"]) / "fixture/game/_codxe/mods/myers4/io"
        require(not any(io_dir.glob("status[01].txt")), "No stale guest status exists before split match start")
        require(not any(io_dir.glob("observe[01].txt")), "No stale guest observation exists before split match start")
        telemetry = GuestTelemetry(io_dir,evidence)
        key("j",1.5,slot=0)
        if local_count > 2:
            from engine_assertions import grace, rotated, active_hunter, command_ack
            n = local_count-1
            names = {f"Myers4P{i}" for i in range(2, local_count+1)}
            selected = {}
            def has_multi_hud(path):
                # Actual three-panel screenshot from run 52026066824
                # has exact role labels at top-right and bottom-center.
                # Four-panel layout uses the same top/bottom text heights,
                # but both left/right centers on the bottom row.
                # Require both independently rendered roles, not noisy
                # full-image OCR through the map textures.
                roles = set()
                panels = ((320,112),(960,112),(640,418),(320,418),(960,418))
                for x,y in panels:
                    for t in (235,195,165,220):
                        role = row_ocr(path,(x-128,y-17,x+128,y+20),t)
                        if role in ("you are a human","you are mike myers"):
                            roles.add(role)
                            break
                    if len(roles) == 2:
                        return True
                return False
            def multi_grace(path):
                state = telemetry.poll()
                if not state or not grace(state, n, "mp_backlot") or {p.name for p in state.players} != names:
                    return False
                if not telemetry.event("round_start", state.match_id, map_id="mp_backlot", human_count=n, bot_count=0):
                    return False
                obs = telemetry.observation(state)
                if obs is None or {p.name for p in obs.players} != names:
                    return False
                if not all(not p.bot and p.health == p.max_health == 1 and
                           p.clip + p.stock > 0 for p in obs.players):
                    return False
                if not has_multi_hud(path):
                    return False
                selected.update(state=state, observation=obs)
                return True
            first = wait_frame(f"M{n}-first-live-roster", None, 900, image_predicate=multi_grace,
                               retry_if=lambda p: telemetry.latest is None and split_start(p),
                               capture_timeout=180,on_wait=telemetry.poll)
            before = selected["state"]
            record(assertion=f"M{n}-actual-live-roster", passed=True, screenshot=first.name,
                   guest_status_sequence=before.sequence, match_id=before.match_id,
                   hunter=active_hunter(before), names=sorted(names))
            if n == 2:
                # Exercise the production command interface, not phase injection.
                # A fresh match on the same map must choose the other person.
                command_id = "ci-two-restart"
                sent = telemetry.send(command_id, "restart_round")
                require(sent.match_id == before.match_id, "Restart sent for the observed first match")
                ack_state = telemetry.wait(lambda s: command_ack(s, command_id, "applied"),
                                           "Actual restart_round acknowledgement", seconds=240)
                def rotated_hunter(path):
                    state = telemetry.poll()
                    return (state is not None and state.match_id != before.match_id
                            and rotated(state, before.boot_id, before.match_id, "mp_backlot", telemetry)
                            and grace(state, n, "mp_backlot")
                            and {p.name for p in state.players} == names
                            and active_hunter(state) != active_hunter(before)
                            and has_multi_hud(path))
                after_frame = wait_frame("13-two-eligible-humans", None, 900, image_predicate=rotated_hunter,
                                         capture_timeout=180, on_wait=telemetry.poll)
                after = telemetry.latest
                record(assertion="13-two-eligible-humans", passed=True, screenshot=after_frame.name,
                       before_screenshot=first.name, before_sequence=before.sequence,
                       guest_status_sequence=after.sequence, ack_sequence=ack_state.sequence,
                       command_id=command_id, match_id=after.match_id,
                       previous_hunter=active_hunter(before), hunter=active_hunter(after))
                require(False, "Real two-player role rotation reached; combat assertions still required")
            require(False, "Real three-player roster reached; melee and last-survivor assertions still required")
        chosen_grace = {}
        def solo_guest(path):
            state=telemetry.poll()
            if state:
                record(guest_phase=state.phase, guest_map=state.map_id, guest_health=state.health,
                       guest_status_sequence=state.sequence, humans=state.human_count, bots=state.bot_count)
            if not state or not grace(state, 1, "mp_backlot"):
                return False
            if not telemetry.event("round_start", state.match_id, map_id="mp_backlot", human_count=1, bot_count=1):
                return False
            if not any(p.name == "Myers4P2" and p.role == "human" and p.alive and not p.is_bot for p in state.players):
                return False
            obs = telemetry.observation(state)
            if not obs or len(obs.players) != 2:
                return False
            players = {p.role: p for p in obs.players}
            if set(players) != {"human", "hunter"}:
                return False
            human, bot = players["human"], players["hunter"]
            if not (human.health == human.max_health == bot.health == bot.max_health == 1
                    and not human.bot and bot.bot and human.clip + human.stock > 0
                    and bot.clip == bot.stock == 0):
                return False
            if not solo_grace_hud(path):
                return False
            chosen_grace.update(state=state, observation=obs)
            return True
        from engine_assertions import grace, released
        solo_frame = wait_frame("S04-split-solo-round", None, 720, image_predicate=solo_guest, retry_if=lambda p: telemetry.latest is None and split_start(p),
                                capture_timeout=180, on_wait=telemetry.poll)
        prior = chosen_grace["state"]
        observation = chosen_grace["observation"]
        obs_file = evidence / f"observe-{observation.sequence:08}.txt"
        record(assertion="guest-observation-spawn", passed=True, screenshot=solo_frame.name,
               guest_observation=obs_file.name, guest_observation_sha256=hashlib.sha256(obs_file.read_bytes()).hexdigest(),
               guest_status_sequence=prior.sequence, match_id=prior.match_id,
               players=[dict(role=p.role, health=p.health, max_health=p.max_health,
                             weapon=p.weapon, clip=p.clip, stock=p.stock)
                        for p in observation.players])
        record(assertion="07-solo-survivor-and-ai-hunter", passed=True, screenshot=solo_frame.name,
               match_id=prior.match_id, guest_status_sequence=prior.sequence)
        raw_records = [p for p in evidence.glob("status-*.txt") if b"\r\n" in p.read_bytes()]
        require(len(raw_records) >= 2, "At least two complete genuine CRLF guest status records")
        record(assertion="06-real-status-crlf", passed=True, screenshot=solo_frame.name,
               actual_raw_status_files=sorted(p.name for p in raw_records), boot_id=prior.boot_id, map_id=prior.map_id)
        def released_hud(path):
            state = telemetry.poll()
            if not state or not released(state, prior):
                return False
            # Release for a solo survivor immediately enters LAST_HUMAN.
            # Actual run 52010655024 frames -100 and -110 both visibly
            # contained this entire banner, but the wide 165 crop read
            # "pike". These tighter bounds and thresholds read it exactly.
            return any(row_ocr(path, (373,140,910,170), t) ==
                       "last human mike myers can now be knifed"
                       for t in (195,235,165))
        release_frame = wait_frame("08-split-hunter-released", None, 1200,
                                   image_predicate=released_hud, capture_timeout=180, on_wait=telemetry.poll)
        record(assertion="08-grace-release", passed=True, screenshot=release_frame.name,
               match_id=prior.match_id, guest_status_sequence=telemetry.latest.sequence)
        # Leave the real survivor idle for the first round. Only accept a
        # real outcome from the same match and its matching on-screen banner.
        from engine_assertions import round_outcome, rotated
        outcome_state = telemetry.wait(
            lambda state: state.match_id == prior.match_id and state.phase == "ENDING"
            and bool(telemetry.event("round_end", prior.match_id)),
            "First actual solo round finished", seconds=1200)
        ends = telemetry.event("round_end", prior.match_id)
        require(len(ends) == 1, "Exactly one round_end for the first solo match")
        event = ends[0].payload
        if event["outcome"] == "hunter_win" and event["reason"] == "humans_eliminated":
            outcome_id, banner = "10-myers-wins", "mike myers wins"
            require(not any(p.alive and p.role == "human" for p in outcome_state.players),
                    "No surviving human after hunter victory")
        elif event["outcome"] == "humans_win" and event["reason"] == "time_expired":
            outcome_id, banner = "12-round-timeout", "humans win"
            require(round_outcome(telemetry, prior.match_id, "humans_win", "time_expired", 60, 61),
                    "Exact 60-second fixture round timeout")
        else:
            raise RuntimeError(f"Unexpected first solo outcome: {event}")
        def outcome_visible(path):
            text = any(row_ocr(path, (400,140,880,170), t) == banner for t in (195,235,165))
            state = telemetry.poll()
            return (text and state is not None and state.match_id == prior.match_id
                    and state.phase == "ENDING"
                    and len(telemetry.event("round_end", prior.match_id)) == 1)
        wait_frame(outcome_id, None, 240, image_predicate=outcome_visible,
                   capture_timeout=120, on_wait=telemetry.poll)
        def rotation_visible(path):
            state = telemetry.poll()
            return (state is not None and rotated(state, prior.boot_id, prior.match_id, "mp_crash", telemetry)
                    and state.match_id != prior.match_id and grace(state, 1, "mp_crash")
                    and solo_grace_hud(path))
        wait_frame("17-map-rotation", None, 720, image_predicate=rotation_visible,
                   capture_timeout=180, on_wait=telemetry.poll)
        require(False, "Actual first solo outcome and rotation reached; other gameplay scenario assertions still required")
    require(route in ("system-link","system-link-peer"), "Known scenario route")
    select_main("System Link", "05-system-link-navigation", selected_frame)
    popup = wait_frame("05-system-link-lobby", None, seconds=150,
                       image_predicate=lambda p: popup_selection(p) is not None,
                       retry_selected="System Link")
    choose_create(popup)
    lobby = wait_frame("06-created-local-lobby", None, image_predicate=host_setup,
                       seconds=150, retry_if=lambda p: popup_selection(p) == "create game")
    # The actual create screen defaults to a selected Start Match and TDM.
    # Backlot was the actual stock TDM default on the pristine fixture.
    # Verify its identity in real guest status, never infer from a preview.
    require(start_match_selected(lobby), "Actual local host screen highlights Start Match with Team Deathmatch")
    wait_frame("06-start-match-stable", None, 60, image_predicate=start_match_selected)
    from guest_telemetry import GuestTelemetry
    from engine_assertions import idle
    io_dir = Path(os.environ["GITHUB_WORKSPACE"]) / "fixture/game/_codxe/mods/myers4/io"
    require(not any(io_dir.glob("status[01].txt")), "No stale guest status exists before match start")
    telemetry = GuestTelemetry(io_dir, evidence)
    key("j", 1.5)
    status_crlf_verified = False
    def idle_hud(path):
        global status_crlf_verified
        state = telemetry.poll()
        if state:
            record(guest_phase=state.phase, guest_map=state.map_id, guest_health=state.health,
                   guest_status_sequence=state.sequence)
            raw_records = [p for p in evidence.glob("status-*.txt")
                           if b"\r\n" in p.read_bytes()]
            if len(raw_records) >= 2 and not status_crlf_verified:
                record(assertion="06-real-status-crlf", passed=True, screenshot=path.name,
                       actual_raw_status_files=sorted(p.name for p in raw_records),
                       boot_id=state.boot_id, map_id=state.map_id)
                status_crlf_verified = True
        text = ocr(path)
        if "active network connection" in text and ("systemlink matches" in text or "system link matches" in text):
            record(assertion="System Link network available", passed=False, screenshot=path.name)
            raise RuntimeError("Pinned Xenia guest explicitly requires an active network connection for System Link; local split-screen route is independent")
        if not state or not idle(state,"mp_backlot") or not telemetry.event("host_ready", None):
            return False
        return "myers4" in text and "waiting for players" in text
    wait_frame("06-backlot-idle-hud", None, seconds=420, image_predicate=idle_hud, retry_if=start_match_selected,
               capture_timeout=180, on_wait=telemetry.poll)
    telemetry.wait(lambda state: idle(state,"mp_backlot"), "Second distinct genuine healthy Backlot IDLE status", seconds=90)
    require(True, "Actual Backlot TDM map loaded; idle state, no eligible players or bots, and Myers4 HUD verified")
    if route == "system-link-peer":
        run_peer(telemetry)
    # This dedicated host route is scoped to IDLE. The independent-peer,
    # split-screen and global manifest gates still enforce actual players.
except Exception as error:
    record(error=str(error))
    raise

