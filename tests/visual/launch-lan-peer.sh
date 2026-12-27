#!/usr/bin/env bash
# Independent stock-script peer (no CoD Xe or Myers4 plugin) on local LAN.
# Only the private fixture and pinned emulator are used. Never connects
# to an external network or shares the host's profile or writable files.
set -euo pipefail
host="$RUNNER_TEMP/xenia-linux-guest"
peer="$RUNNER_TEMP/xenia-linux-peer"
evidence="$GITHUB_WORKSPACE/evidence-linux"
netplay="$GITHUB_WORKSPACE/netplay-cache/xenia_canary_netplay"
test -d "$host/peer-input"
test ! -e "$peer"
mkdir -p "$peer/content" "$peer/patches" "$peer/runtime"
chmod 700 "$peer/runtime"
# Hard-link the game data, then detach the _codxe directory (no shared
# mod scripts or telemetry); the peer disables all game-relative writes.
cp -al "$GITHUB_WORKSPACE/fixture/game" "$peer/game"
rm -rf "$peer/game/_codxe"
test ! -e "$peer/game/_codxe"
cp -a "$host/content/0000000000000000" "$peer/content/"
cp -a "$host/content/E030000000000005" "$peer/content/"
cp -a "$host/patches/." "$peer/patches/"
python3 - "$host/xenia-canary.config.toml" "$peer/xenia-canary.config.toml" <<'PY'
import re,sys,tomllib
from pathlib import Path
source,dest=map(Path,sys.argv[1:])
data=source.read_text()
data=re.sub(r'^logged_profile_slot_[1-3]_xuid.*\n', '', data, flags=re.M)
data=data.replace('logged_profile_slot_0_xuid = "E030000000000004"', 'logged_profile_slot_0_xuid = "E030000000000005"')
data=data.replace('allow_plugins = true','allow_plugins = false')
data=data.replace('allow_game_relative_writes = true','allow_game_relative_writes = false')
d=tomllib.loads(data)
assert d["Profiles"] == {"logged_profile_slot_0_xuid":"E030000000000005"}
assert not d["General"]["allow_plugins"] and not d["General"]["allow_game_relative_writes"]
dest.write_text(data)
PY
echo "$(cat "$GITHUB_WORKSPACE/netplay-cache/binary.sha256")  $netplay" | sha256sum -c -
test -z "$(sudo ip -n myers4-lan-peer route show default)"
# Separate X server and auth, input mount, storage root, profile, and namespace.
# xvfb-run supplies DISPLAY/XAUTHORITY only to this peer command.
export MYERS4_PEER_ROOT="$peer" MYERS4_PEER_HOST="$host" MYERS4_PEER_BINARY="$netplay"
cd "$peer"
exec xvfb-run -a -s '-screen 0 1280x900x24' bash -c '
set -euo pipefail
peer="$MYERS4_PEER_ROOT"
host="$MYERS4_PEER_HOST"
python3 -c '"'"'import json,os; print(json.dumps({k:os.environ[k] for k in ("DISPLAY","XAUTHORITY")}))'"'"' > "$peer/display.json"
exec sudo ip netns exec myers4-lan-peer unshare --mount --propagation private   bash -c '"'"'mount --bind "$1" /dev/input; shift; exec "$@"'"'"' _ "$host/peer-input"   runuser -u "$(id -un)" -- env -i HOME="$HOME" PATH="$PATH" DISPLAY="$DISPLAY" XAUTHORITY="$XAUTHORITY"   XDG_RUNTIME_DIR="$peer/runtime" GDK_BACKEND=x11 SDL_AUDIO_DRIVER=dummy SDL_AUDIO_DUMMY_TIMESCALE=1.0   SDL_JOYSTICK_HIDAPI=0 SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS=1 LIBGL_ALWAYS_SOFTWARE=1   VK_ICD_FILENAMES="$VK_ICD_FILENAMES" VK_DRIVER_FILES="$VK_DRIVER_FILES" LD_LIBRARY_PATH="$host/netplay-runtime"   bash -c '"'"'ulimit -c 0; printf "%s\n" "$$" > "$1"; shift; exec "$@"'"'"' _ "$peer/netplay.pid"   "$MYERS4_PEER_BINARY" "$peer/game/default_mp.xex" --config="$peer/xenia-canary.config.toml" --storage_root="$peer"   --network_mode=1 --bind_interface=true --api_address=127.0.0.1:9/ --xstorage_backend=false --xhttp=false   --gpu=vulkan --vulkan_device=0 --apu=sdl --hid=sdl --keyboard_mode=0 --allow_plugins=false   --allow_game_relative_writes=false --apply_patches=true --apply_title_update=true --allow_incompatible_title_update=false   --flush_log=true --log_level=2 --log_file="$peer/xenia.log"
' > "$evidence/peer-console.log" 2>&1
