#!/usr/bin/env bash
# Real guest-frame evidence from native Linux Xenia. No desktop screenshots.
set -euo pipefail
root="$RUNNER_TEMP/xenia-linux-guest"
evidence="$GITHUB_WORKSPACE/evidence-linux"
game="$GITHUB_WORKSPACE/fixture/game/default_mp.xex"
log="$root/xenia.log"
commit=$(git rev-parse HEAD)
mkdir -p "$evidence"
status=failed
reason='No confirmed CoD Xe plugin plus Mods menu'
patch=false
profile=false
gpu=false
plugin=false
menu=false
capture=''
pid=''
wrapper_pid=''
pad_pid=''
route="${MYERS4_CAMPAIGN_ROUTE:-system-link}"
start=$SECONDS
finish() {
  if [[ "$status" != passed && -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
    # Capture native threads before teardown for a genuine guest stall.
    ps -L -p "$pid" -o pid,tid,psr,pcpu,stat,wchan:32,comm > "$evidence/native-threads.txt" || true
    sudo timeout --kill-after=5s 25s gdb --batch -p "$pid" \
      -ex 'set pagination off' -ex 'set debuginfod enabled off' \
      -ex 'thread apply all bt 12' -ex 'detach' > "$evidence/native-stall-backtrace.txt" 2>&1 || true
  fi
  if [[ "$route" == system-link* ]]; then
    peer="$RUNNER_TEMP/xenia-linux-peer"
    if [[ -f "$peer/xenia.log" ]]; then
      head -n 4000 "$peer/xenia.log" > "$evidence/peer-xenia-startup.log" || true
      tail -n 3000 "$peer/xenia.log" > "$evidence/peer-xenia-tail.log" || true
      grep -iE 'SDL OnControllerDeviceAdded|SDL Controller|Loaded Myers4|XEX patch applied|Patcher:|NetDll' "$peer/xenia.log" > "$evidence/peer-integration-log.txt" || true
    fi
    sudo ip netns pids myers4-lan-peer 2>/dev/null | xargs -r sudo kill 2>/dev/null || true
    sudo ip netns pids myers4-lan-host 2>/dev/null | xargs -r sudo kill 2>/dev/null || true
    sudo ip netns del myers4-lan-host 2>/dev/null || true
    sudo ip netns del myers4-lan-peer 2>/dev/null || true
  fi
  if [[ -n "$pid" ]]; then
    kill "$pid" 2>/dev/null || true
    sleep 1
    kill -KILL "$pid" 2>/dev/null || true
    wait "$pid" 2>/dev/null || true
  fi
  if [[ -n "$wrapper_pid" ]]; then wait "$wrapper_pid" 2>/dev/null || true; fi
  if [[ -n "$pad_pid" ]]; then
    kill "$pad_pid" 2>/dev/null || true
    wait "$pad_pid" 2>/dev/null || true
  fi
  if [[ -f "$log" ]]; then
    head -n 4000 "$log" > "$evidence/xenia-startup.log" || true
    tail -n 3000 "$log" > "$evidence/xenia-tail.log" || true
    grep -iE 'Plugin Loader:|XEX patch applied|Module Hash:|codxe|fatal|fastfile' "$log" | head -n 1000 > "$evidence/integration-log.txt" || true
    grep -iE "SDL OnControllerDeviceAdded|SDL Controller |SDL OnControllerDeviceRemoved|Loaded Myers4" "$log" > "$evidence/controller-slots.log" || true
  fi
  python3 - "$evidence/result.json" "$status" "$reason" "$patch" "$profile" "$gpu" "$plugin" "$menu" "$capture" "$commit" "$((SECONDS-start))" <<'PY'
import json, sys
path, status, reason, patch, profile, gpu, plugin, menu, screenshot, commit, seconds = sys.argv[1:]
with open(path, "w") as f:
    json.dump(dict(scenario="myers4-scenario-campaign", route=__import__("os").environ.get("MYERS4_CAMPAIGN_ROUTE","system-link"), commit=commit, status=status, reason=reason,
                   title_update_logged=patch=="true", local_profile_logged=profile=="true",
                   software_adapter_logged=gpu=="true", plugin_loaded=plugin=="true",
                   mods_menu_visible=menu=="true", screenshot=screenshot or None,
                   duration_seconds=int(seconds), gameplay_tested=(status=="passed")), f, indent=2)
PY
  printf '### CoD Xe r351 Mods menu: %s\n%s\n\nPlugin loaded: %s; Mods menu: %s.\n\nSee campaign.jsonl for subsequent checkpoint results.\n' "$status" "$reason" "$plugin" "$menu" >> "$GITHUB_STEP_SUMMARY"
}
trap finish EXIT
export APPDIR="$root/squashfs-root" GDK_BACKEND=x11
export XDG_RUNTIME_DIR="$root/runtime"
mkdir -m 700 "$XDG_RUNTIME_DIR"
export SDL_AUDIO_DRIVER=dummy SDL_AUDIO_DUMMY_TIMESCALE=1.0 LIBGL_ALWAYS_SOFTWARE=1
mapfile -t icds < <(find /usr/share/vulkan/icd.d -maxdepth 1 -type f -name 'lvp_icd*.json' | sort)
if (( ${#icds[@]} != 1 )); then reason='Exactly one Mesa lavapipe ICD required'; exit 1; fi
export VK_DRIVER_FILES="${icds[0]}" VK_ICD_FILENAMES="${icds[0]}"
vulkaninfo --summary > "$evidence/vulkaninfo.txt" 2>&1
if ! grep -qiE 'llvmpipe|lavapipe' "$evidence/vulkaninfo.txt"; then reason='Software Vulkan device not verified'; exit 1; fi
cd "$root"
# The separately verified hosted uinput capability produces real Linux devices.
export SDL_JOYSTICK_HIDAPI=0 SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS=1
pad_count=1
if [[ "$route" == system-link-peer ]]; then pad_count=2; fi
/usr/bin/python3 "$GITHUB_WORKSPACE/tests/visual/scenarios/virtual_pad.py" --socket "$root/pads.sock" --count "$pad_count" > "$evidence/virtual-pads.log" 2>&1 &
pad_pid=$!
for i in $(seq 1 60); do
  [[ -S "$root/pads.sock" ]] && break
  if ! kill -0 "$pad_pid" 2>/dev/null; then reason='Virtual controller broker exited'; exit 1; fi
  sleep .2
done
if [[ ! -S "$root/pads.sock" ]]; then reason='Virtual controller broker not ready'; exit 1; fi
if [[ "$route" == system-link* ]]; then
  # No external network or Xbox LIVE: namespace contains only the private
  # point-to-point link, with no default route and a loopback API endpoint.
  sudo ip netns add myers4-lan-host
  sudo ip netns add myers4-lan-peer
  sudo ip link add m4h type veth peer name m4p
  sudo ip link set m4h netns myers4-lan-host
  sudo ip link set m4p netns myers4-lan-peer
  sudo ip -n myers4-lan-host addr add 10.77.0.1/24 dev m4h
  sudo ip -n myers4-lan-peer addr add 10.77.0.2/24 dev m4p
  for pair in 'myers4-lan-host m4h' 'myers4-lan-peer m4p'; do
    read -r ns dev <<< "$pair"
    sudo ip -n "$ns" link set lo up
    sudo ip -n "$ns" link set "$dev" up
    sudo ip -n "$ns" route | tee -a "$evidence/isolated-routes.txt"
    test -z "$(sudo ip -n "$ns" route show default)"
  done
  sudo ip netns exec myers4-lan-host ping -c 2 -W 2 10.77.0.2 > "$evidence/isolated-lan-ping.txt"
  # Run 52010655024: the Netplay startup warns that privileged ports
  # may fail, then NetDll_bind raises WSAEACCES (10013) and the guest
  # relaunches default_mp.xex. Allow local bindings ONLY in our isolated
  # namespaces, with no external routes; never relax the runner itself.
  host_port_start=$(sysctl -n net.ipv4.ip_unprivileged_port_start)
  for ns in myers4-lan-host myers4-lan-peer; do
    sudo ip netns exec "$ns" sysctl -qw net.ipv4.ip_unprivileged_port_start=0
    test "$(sudo ip netns exec "$ns" sysctl -n net.ipv4.ip_unprivileged_port_start)" = 0
    sudo ip netns exec "$ns" runuser -u "$(id -un)" -- python3 -c \
      'import os, socket; assert os.geteuid() != 0; s=socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.bind(("0.0.0.0", 100)); print("unprivileged UDP bind succeeded", s.getsockname()); s.close()' \
      | tee -a "$evidence/isolated-lan-bind.txt"
    test -z "$(sudo ip -n "$ns" route show default)"
  done
  test "$(sysctl -n net.ipv4.ip_unprivileged_port_start)" = "$host_port_start"
  printf 'Host unprivileged port threshold unchanged: %s\n' "$host_port_start" >> "$evidence/isolated-lan-bind.txt"
  netplay="$GITHUB_WORKSPACE/netplay-cache/xenia_canary_netplay"
  echo "$(cat "$GITHUB_WORKSPACE/netplay-cache/binary.sha256")  $netplay" | sha256sum -c -
  sdl=$(find "$APPDIR" -name libSDL3.so.0 | head -1)
  test -n "$sdl"
  mkdir -p "$root/netplay-runtime"
  cp -L "$sdl" "$root/netplay-runtime/libSDL3.so.0"
  host_isolation=()
  if [[ "$route" == system-link-peer ]]; then
    bash "$GITHUB_WORKSPACE/tests/visual/isolate-controller.sh" "$root/pads.sock" 0 "$root/host-input" | tee "$evidence/host-input-isolation.json"
    bash "$GITHUB_WORKSPACE/tests/visual/isolate-controller.sh" "$root/pads.sock" 1 "$root/peer-input" | tee "$evidence/peer-input-isolation.json"
    # Keep each real controller visible only in its own guest's mount namespace.
    host_isolation=(unshare --mount --propagation private bash -c 'mount --bind "$1" /dev/input; shift; exec "$@"' _ "$root/host-input")
  fi
  # Start the exact binary directly; the saved PID is Xenia, not GDB.
  # If it stalls, the EXIT trap records an actual native backtrace.
  sudo ip netns exec myers4-lan-host "${host_isolation[@]}" runuser -u "$(id -un)" -- env -i \
    HOME="$HOME" PATH="$PATH" DISPLAY="$DISPLAY" XAUTHORITY="${XAUTHORITY:-$HOME/.Xauthority}" \
    XDG_RUNTIME_DIR="$XDG_RUNTIME_DIR" GDK_BACKEND=x11 \
    SDL_AUDIO_DRIVER=dummy SDL_AUDIO_DUMMY_TIMESCALE=1.0 SDL_JOYSTICK_HIDAPI=0 SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS=1 \
    LIBGL_ALWAYS_SOFTWARE=1 VK_ICD_FILENAMES="$VK_ICD_FILENAMES" VK_DRIVER_FILES="$VK_DRIVER_FILES" \
    LD_LIBRARY_PATH="$root/netplay-runtime" \
    bash -c 'ulimit -c 0; printf "%s\n" "$$" > "$1"; shift; exec "$@"' _ "$root/netplay.pid" \
    "$netplay" "$game" --config="$root/xenia-canary.config.toml" --storage_root="$root" \
    --network_mode=1 --bind_interface=true --api_address=127.0.0.1:9/ --xstorage_backend=false --xhttp=false \
    --gpu=vulkan --vulkan_device=0 --apu=sdl --hid=sdl --keyboard_mode=0 --allow_plugins=true \
    --apply_patches=true --apply_title_update=true --allow_incompatible_title_update=false --flush_log=true --log_level=2 --log_file="$log" > "$evidence/console.log" 2>&1 &
  wrapper_pid=$!
  for i in $(seq 1 50); do
    [[ -s "$root/netplay.pid" ]] && break
    sleep .2
  done
  if [[ ! -s "$root/netplay.pid" ]]; then reason='Netplay guest process did not start'; exit 1; fi
  pid=$(cat "$root/netplay.pid")
  if [[ ! "$pid" =~ ^[1-9][0-9]*$ ]]; then reason="Invalid Netplay supervisor PID: $pid"; exit 1; fi
else
  "$APPDIR/AppRun" "$game" --storage_root="$root" --gpu=vulkan --vulkan_device=0 --apu=sdl --hid=sdl --keyboard_mode=0 --allow_plugins=true --apply_patches=true --apply_title_update=true --allow_incompatible_title_update=false --flush_log=true --log_level=2 --log_file="$log" > "$evidence/console.log" 2>&1 &
  pid=$!
fi
printf 'elapsed,pid,window,patch,profile,gpu,plugin,menu\n' > "$evidence/process.csv"
last_capture=-30
last_png=''
matches=0
while (( SECONDS-start < 600 )); do
  sleep 2
  if [[ -f "$log" ]]; then
    if grep -m1 -q 'XEX patch applied successfully.*new version: 0[.]0[.]4[.]1' "$log"; then patch=true; fi
    if grep -m1 -q 'Loaded Myers4 [(]GUID: E030000000000004[)] to slot 0' "$log"; then profile=true; fi
    if grep -m1 -iqE "Vulkan device '[^']*(llvmpipe|lavapipe)[^']*': API" "$log"; then gpu=true; fi
    if grep -m1 -Fq 'Plugin Loader: CoD Xe r351 Plugin successfully loaded!' "$log"; then plugin=true; fi
    if grep -m1 -qiE 'Skipping incompatible title update|Failed to apply title update|XEX patch application failed|SDL_InitSubSystem[(]SDL_INIT_AUDIO[)] failed|SDL_OpenAudioDeviceStream[(][)] failed' "$log"; then reason='Emulator reported title update or audio initialization failure'; exit 1; fi
  fi
  if ! kill -0 "$pid" 2>/dev/null; then reason='Native Xenia exited before integration checkpoint'; exit 1; fi
  window=$(xdotool search --onlyvisible --name 'Call of Duty 4' 2>/dev/null | head -n 1 || true)
  printf '%s,%s,%s,%s,%s,%s,%s,%s\n' "$((SECONDS-start))" "$pid" "$window" "$patch" "$profile" "$gpu" "$plugin" "$menu" >> "$evidence/process.csv"
  if [[ -n "$window" ]] && (( SECONDS-last_capture >= 5 )); then
    last_capture=$SECONDS
    xdotool getwindowname "$window" >> "$evidence/windows.txt" || true
    timeout 3 xdotool windowfocus "$window" || true
    xdotool key --clearmodifiers F12 || true
  fi
  png=$(find "$root/screenshots" -type f -name '*.png' -printf '%T@ %p\n' 2>/dev/null | sort -nr | head -1 | cut -d' ' -f2- || true)
  if [[ -n "$png" && "$png" != "$last_png" ]]; then
    # F12 starts asynchronous PNG writes. Do not mark a filename consumed
    # or overwrite the last valid diagnostic until the original has decoded.
    if ! /usr/bin/python3 - "$png" <<'PYFRAME'
from PIL import Image
import sys
try:
    with Image.open(sys.argv[1]) as frame:
        frame.verify()
    with Image.open(sys.argv[1]) as frame:
        frame.load()
except (OSError, ValueError, SyntaxError):
    sys.exit(1)
PYFRAME
    then continue; fi
    cp "$png" "$evidence/last-captured-guest-frame.png"
    last_png="$png"
    # OCR asserts the actual rendered menu, not just a non-black frame.
    if /usr/bin/python3 "$GITHUB_WORKSPACE/tests/visual/assert_mods_menu.py" "$png" "$evidence/ocr.txt"; then
      if [[ "$patch" == true && "$profile" == true && "$gpu" == true && "$plugin" == true ]]; then
        matches=$((matches+1))
        if [[ "$matches" -eq 1 ]]; then cp "$png" "$evidence/02-codxe-mods-menu-first.png"; fi
        if [[ "$matches" -ge 2 ]]; then
          cp "$png" "$evidence/02-codxe-mods-menu.png"
          capture=02-codxe-mods-menu.png
          menu=true
          if ! grep -q 'SDL OnControllerDeviceAdded: Added at index 0' "$log"; then reason='SDL did not assign virtual controller to slot 0'; exit 1; fi
          reason='Scenario campaign did not complete'
          /usr/bin/python3 "$GITHUB_WORKSPACE/tests/visual/scenarios/myers4_campaign.py" "$root" "$evidence" "$window" "$pid"
          status=passed
          reason='All implemented campaign assertions passed'
          exit 0
        fi
      fi
    else
      matches=0
    fi
  fi
done
if [[ "$plugin" != true ]]; then
  reason='CoD Xe plugin loader success was not observed'
else
  reason='CoD Xe plugin loaded, but Mods menu was not verified on two guest frames'
fi
exit 1


