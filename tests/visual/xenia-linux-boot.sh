#!/usr/bin/env bash
# Native Linux experiment, same private fixture/profile/guest as Windows.
set -euo pipefail
root="$RUNNER_TEMP/xenia-linux-guest"
evidence="$GITHUB_WORKSPACE/evidence-linux"
game="$GITHUB_WORKSPACE/fixture/game/default_mp.xex"
mkdir -p "$evidence"
log="$root/xenia.log"
status=failed
reason='No confirmed profile + TU4 + Vulkan software device + non-uniform framebuffer'
patch=false
profile=false
gpu=false
capture=''
pid=''
start=$SECONDS
snapshot() {
  if [[ -n "$pid" ]]; then
    kill "$pid" 2>/dev/null || true
    sleep 1
    kill -KILL "$pid" 2>/dev/null || true
    wait "$pid" 2>/dev/null || true
  fi
  if [[ -f "$log" ]]; then
    head -n 4000 "$log" > "$evidence/xenia-startup.log" || true
    tail -n 2000 "$log" > "$evidence/xenia-tail.log" || true
  fi
  python3 - "$evidence/result.json" "$status" "$reason" "$patch" "$profile" "$gpu" "$capture" "$((SECONDS-start))" <<'PY'
import json, os, sys
path, status, reason, patch, profile, gpu, capture, seconds = sys.argv[1:]
with open(path, "w") as f:
    json.dump(dict(scenario="01-tu4-boot-linux", commit=os.environ["GITHUB_SHA"],
        status=status, reason=reason, title_update_logged=patch=="true",
        local_profile_logged=profile=="true", software_adapter_logged=gpu=="true",
        screenshot=capture or None, duration_seconds=int(seconds)), f, indent=2)
PY
  printf '### Native Linux TU4 boot: %s\n%s\n' "$status" "$reason" >> "$GITHUB_STEP_SUMMARY"
  printf 'Evidence only; CoD Xe and Myers4 gameplay are not yet tested.\n' >> "$GITHUB_STEP_SUMMARY"
}
trap snapshot EXIT
export APPDIR="$root/squashfs-root" GDK_BACKEND=x11
export XDG_RUNTIME_DIR="$root/runtime"
mkdir -m 700 "$XDG_RUNTIME_DIR"
export SDL_AUDIO_DRIVER=dummy SDL_AUDIO_DUMMY_TIMESCALE=1.0 LIBGL_ALWAYS_SOFTWARE=1
# Select Mesa's CPU Vulkan ICD only (no hardware fallback).
mapfile -t icds < <(find /usr/share/vulkan/icd.d -maxdepth 1 -type f -name 'lvp_icd*.json' | sort)
if (( ${#icds[@]} != 1 )); then reason='Exactly one Mesa lavapipe ICD required'; exit 1; fi
export VK_DRIVER_FILES="${icds[0]}" VK_ICD_FILENAMES="${icds[0]}"
vulkaninfo --summary > "$evidence/vulkaninfo.txt" 2>&1
if ! grep -qiE 'llvmpipe|lavapipe' "$evidence/vulkaninfo.txt"; then reason='Mesa software Vulkan device not verified'; exit 1; fi
cd "$root"
"$APPDIR/AppRun" "$game" --storage_root="$root" --gpu=vulkan --vulkan_device=0 --apu=sdl --hid=keyboard --apply_title_update=true --allow_incompatible_title_update=false --flush_log=true --log_level=2 --log_file="$log" > "$evidence/console.log" 2>&1 &
pid=$!
printf 'elapsed,pid,window,patch,profile,gpu\n' > "$evidence/process.csv"
last_capture=-30
last_png=''
while (( SECONDS-start < 360 )); do
  sleep 4
  if ! kill -0 "$pid" 2>/dev/null; then reason='Native Xenia exited before boot checkpoint'; exit 1; fi
  if [[ -f "$log" ]]; then
    if grep -m1 -q 'XEX patch applied successfully.*new version: 0[.]0[.]4[.]1' "$log"; then patch=true; fi
    if grep -m1 -q 'Loaded Myers4 [(]GUID: E030000000000004[)] to slot 0' "$log"; then profile=true; fi
    if grep -m1 -iqE "Vulkan device '[^']*(llvmpipe|lavapipe)[^']*': API" "$log"; then gpu=true; fi
    if grep -m1 -qiE 'Skipping incompatible title update|Failed to apply title update|XEX patch application failed|SDL_InitSubSystem[(]SDL_INIT_AUDIO[)] failed|SDL_OpenAudioDeviceStream[(][)] failed' "$log"; then reason='Native emulator reported title update or audio initialization failure'; exit 1; fi
  fi
  window=$(xdotool search --onlyvisible --name 'Call of Duty 4' 2>/dev/null | head -n 1 || true)
  printf '%s,%s,%s,%s,%s,%s\n' "$((SECONDS-start))" "$pid" "$window" "$patch" "$profile" "$gpu" >> "$evidence/process.csv"
  if [[ -n "$window" ]] && (( SECONDS-last_capture >= 12 )); then
    last_capture=$SECONDS
    xdotool getwindowname "$window" >> "$evidence/windows.txt" || true
    timeout 3 xdotool windowfocus "$window" || true
    # Xenia F12 exports CaptureGuestOutput, not the host desktop.
    xdotool key --clearmodifiers F12 || true
  fi
  png=$(find "$root/screenshots" -type f -name '*.png' -printf '%T@ %p\n' 2>/dev/null | sort -nr | head -1 | cut -d' ' -f2- || true)
  if [[ -n "$png" && "$png" != "$last_png" ]]; then
    cp "$png" "$evidence/last-captured-guest-frame.png"
    if /usr/bin/python3 - "$png" "$evidence/frames.txt" <<'PY'
from PIL import Image
import sys
try:
    with Image.open(sys.argv[1]) as im:
        im = im.convert("RGBA")
        w, h = im.size
        colors = len({im.getpixel((x,y)) for x in range(0,w,max(1,round(w/30))) for y in range(0,h,max(1,round(h/20)))})
    with open(sys.argv[2], "a") as f:
        f.write(f"{sys.argv[1]}: {w}x{h}, sampled colors {colors}\n")
    sys.exit(0 if w>=320 and h>=180 and colors>=8 else 1)
except (OSError, ValueError):
    sys.exit(2)
PY
    then
      cp "$png" "$evidence/last-guest-frame.png"
      if [[ "$profile" == true && "$patch" == true && "$gpu" == true ]]; then
        cp "$png" "$evidence/01-tu4-boot-linux.png"
        capture=01-tu4-boot-linux.png
        status=passed
        reason='Myers4 signed in; TU4 patched; Mesa software Vulkan device initialized; non-uniform guest framebuffer captured'
        exit 0
      fi
    fi
    last_png="$png"
  fi
done
exit 1
