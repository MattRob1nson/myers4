"""Linux uinput Xbox-shaped virtual controllers for offline Xenia scenario tests.

Run with a permitted /dev/uinput and readable generated /dev/input/event nodes.
Create one at a time and audit Xenia's SDL slot assignment before using it.
No guest state manipulation: only normal gamepad axes and buttons.
"""
import contextlib
import time
from evdev import AbsInfo, UInput, ecodes as e

BUTTONS = {"A": e.BTN_SOUTH, "B": e.BTN_EAST, "X": e.BTN_NORTH,
           "Y": e.BTN_WEST, "BACK": e.BTN_SELECT, "START": e.BTN_START,
           "LB": e.BTN_TL, "RB": e.BTN_TR, "LS": e.BTN_THUMBL, "RS": e.BTN_THUMBR,
           "GUIDE": e.BTN_MODE}
AXES = {"LX": e.ABS_X, "LY": e.ABS_Y, "RX": e.ABS_RX, "RY": e.ABS_RY,
        "LT": e.ABS_Z, "RT": e.ABS_RZ, "DX": e.ABS_HAT0X, "DY": e.ABS_HAT0Y}


def make_pad(index):
    axes = [(AXES[name], AbsInfo(0, -32768, 32767, 16, 128, 0))
            for name in ("LX", "LY", "RX", "RY")]
    axes.extend((AXES[name], AbsInfo(0, 0, 255, 0, 0, 0)) for name in ("LT", "RT"))
    axes.extend((AXES[name], AbsInfo(0, -1, 1, 0, 0, 0)) for name in ("DX", "DY"))
    return UInput({e.EV_KEY: list(BUTTONS.values()), e.EV_ABS: axes},
                  name=f"Myers4 CI Controller {index + 1}", vendor=0x045e,
                  product=0x028e, version=0x0114, bustype=e.BUS_USB)


class Pad:
    def __init__(self, index):
        self.index = index
        self.device = make_pad(index)

    def close(self):
        self.device.close()

    @contextlib.contextmanager
    def held(self, buttons=(), axes=None):
        axes = axes or {}
        for button in buttons:
            self.device.write(e.EV_KEY, BUTTONS[button], 1)
        for axis, value in axes.items():
            self.device.write(e.EV_ABS, AXES[axis], value)
        self.device.syn()
        try:
            yield
        finally:
            for button in buttons:
                self.device.write(e.EV_KEY, BUTTONS[button], 0)
            for axis in axes:
                self.device.write(e.EV_ABS, AXES[axis], 0)
            self.device.syn()

    def press(self, button, duration=.22):
        if button in ("UP", "DOWN", "LEFT", "RIGHT"):
            axis, value = {"UP": ("DY", -1), "DOWN": ("DY", 1),
                           "LEFT": ("DX", -1), "RIGHT": ("DX", 1)}[button]
            with self.held(axes={axis: value}):
                time.sleep(duration)
        else:
            with self.held(buttons=(button,)):
                time.sleep(duration)

if __name__ == "__main__":
    import argparse
    import json
    from pathlib import Path
    import socket

    parser = argparse.ArgumentParser()
    parser.add_argument("--socket", type=Path, required=True)
    parser.add_argument("--count", type=int, default=1, choices=range(1, 5))
    args = parser.parse_args()
    pads = {}
    def add(index):
        if index in pads or index not in range(4):
            raise ValueError("Invalid slot")
        pads[index] = Pad(index)
        # Deterministic device enumeration; no guest input is emitted.
        time.sleep(.3)

    try:
        for index in range(args.count):
            add(index)
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server:
            server.bind(str(args.socket))
            server.listen(4)
            print("Virtual controller broker ready", flush=True)
            while True:
                conn, _ = server.accept()
                with conn, conn.makefile("rwb") as stream:
                    try:
                        request = json.loads(stream.readline(4096))
                        index = int(request["slot"])
                        action = request["action"]
                        if action == "add":
                            add(index)
                        elif action == "describe":
                            # The independent guests get separate mount-visible
                            # event nodes. Report the actual kernel path, never
                            # infer it from enumeration order.
                            pass
                        elif action == "remove":
                            pads.pop(index).close()
                        elif action == "press":
                            duration = float(request.get("duration", .22))
                            if not .05 <= duration <= 2:
                                raise ValueError("Invalid duration")
                            pads[index].press(request["button"], duration)
                        elif action == "move":
                            duration = float(request["duration"])
                            axes = request["axes"]
                            if not 0 < duration <= 10:
                                raise ValueError("Invalid duration")
                            with pads[index].held(axes=axes):
                                time.sleep(duration)
                        else:
                            raise ValueError("Unknown action")
                        result = {"ok": True, "slots": sorted(pads)}
                        if action == "describe":
                            result["event_path"] = pads[index].device.device.path
                    except Exception as exc:
                        result = {"ok": False, "error": str(exc)}
                    stream.write(json.dumps(result).encode() + b"\n")
                    stream.flush()
    finally:
        for pad in pads.values():
            pad.close()
        args.socket.unlink(missing_ok=True)
