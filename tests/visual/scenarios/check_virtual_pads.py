"""Preflight actual Linux virtual controller event devices (not gameplay)."""
import json
import os
from pathlib import Path
import select
import time
import sys
from evdev import ecodes as e, InputDevice, list_devices
from virtual_pad import Pad

evidence = Path(sys.argv[1])
evidence.mkdir(parents=True, exist_ok=True)
pads = []
devices = []
result = []
try:
    for i in range(4):
        pad = Pad(i)
        pads.append(pad)
        deadline = time.monotonic() + 10
        device = None
        while time.monotonic() < deadline and device is None:
            for path in list_devices():
                try:
                    candidate = InputDevice(path)
                except OSError:
                    continue
                if candidate.name == f"Myers4 CI Controller {i + 1}":
                    device = candidate
                    break
                candidate.close()
            if not device:
                time.sleep(.2)
        if device is None:
            raise RuntimeError(f"Controller {i + 1} not detected as a readable device")
        devices.append(device)
        # Read real kernel events and require both button transitions.
        with pad.held(buttons=("A",), axes={"DY": 1}):
            time.sleep(.2)
        deadline = time.monotonic() + 3
        events = []
        while time.monotonic() < deadline:
            if select.select([device.fd], [], [], .1)[0]:
                try:
                    events.extend((ev.type, ev.code, ev.value) for ev in device.read())
                except BlockingIOError:
                    pass
            if all(wanted in events for wanted in
                   [(e.EV_KEY, e.BTN_SOUTH, 1), (e.EV_KEY, e.BTN_SOUTH, 0),
                    (e.EV_ABS, e.ABS_HAT0Y, 1), (e.EV_ABS, e.ABS_HAT0Y, 0)]):
                break
        else:
            raise RuntimeError(f"Controller {i + 1} did not emit expected input transitions: {events}")
        result.append({"slot": i, "name": device.name, "path": device.path, "events": events})
    assert len({d.path for d in devices}) == 4
    print("All four actual Linux input devices emitted expected button and D-pad events")
finally:
    (evidence / "virtual-controllers.json").write_text(json.dumps(result, indent=2))
    for device in devices:
        device.close()
    for pad in pads:
        pad.close()
