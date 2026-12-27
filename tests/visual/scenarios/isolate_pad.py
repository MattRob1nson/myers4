"""Provide exactly one real uinput device to an isolated guest mount namespace.

The caller creates a duplicate device node with the actual character-device
major and minor. This is only done on the disposable GitHub runner; the
runner's original /dev/input is unchanged.
"""
import json
import os
from pathlib import Path
import re
import socket
import stat
import sys
import time

broker = Path(sys.argv[1])
slot = int(sys.argv[2])
output = Path(sys.argv[3])
for attempt in range(20):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
        conn.settimeout(10)
        conn.connect(str(broker))
        with conn.makefile("rwb") as stream:
            stream.write(json.dumps({"slot": slot, "action": "describe"}).encode() + b"\n")
            stream.flush()
            reply = json.loads(stream.readline())
    if reply.get("ok"):
        break
    time.sleep(.5)
else:
    raise RuntimeError(f"Could not identify virtual input device: {reply}")

node = Path(reply["event_path"])
if not re.fullmatch(r"/dev/input/event[0-9]+", str(node)):
    raise RuntimeError(f"Unexpected input device: {node}")
st = node.stat()
if not stat.S_ISCHR(st.st_mode):
    raise RuntimeError("Not a character device")
# Verify the underlying device belongs to this test's broker.
name = (Path("/sys/class/input") / node.name / "device/name").read_text().strip()
if name != f"Myers4 CI Controller {slot + 1}":
    raise RuntimeError(f"Unexpected virtual device: {name}")
output.mkdir(mode=0o755, parents=True, exist_ok=False)
print(json.dumps({"path": str(node), "major": os.major(st.st_rdev), "minor": os.minor(st.st_rdev),
                  "name": name, "target": str(output / node.name)}))
