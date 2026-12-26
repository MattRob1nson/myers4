#!/usr/bin/env bash
# Build/acquire a pinned public Linux netplay emulator. No private game fixture.
set -euo pipefail
root="$GITHUB_WORKSPACE/netplay-cache"
evidence="$GITHUB_WORKSPACE/netplay-evidence"
pin=29a0f109b3f60900c6f557774c86d67a2a6596d0
mkdir -p "$root" "$evidence"
binary="$root/xenia_canary_netplay"
if [[ ! -x "$binary" ]]; then
  archive="$RUNNER_TEMP/netplay-upstream.zip"
  # Exact public upstream Actions artifact; GitHub may reject the caller
  # repository's restricted token for the external artifact download.
  if curl -fsSL --retry 2 --max-time 120 \
      -H "Authorization: Bearer $GH_TOKEN" -H 'Accept: application/vnd.github+json' \
      'https://api.github.com/repos/AdrianCassar/xenia-canary/actions/artifacts/17816617499/zip' \
      -o "$archive"; then
    echo "37be1cc0f5f82456c2cfa09653a6de2d12ec65833df142d5f453cb48ae359fb4  $archive" | sha256sum -c -
    unzip -q "$archive" -d "$root"
    echo "661ed9e80133c49f23c6f31b0de0801bd6be1c6fcd123db3889d947bfa4e3526  $binary" | sha256sum -c -
    printf '%s\n' 'upstream-ci-artifact-17816617499' > "$root/source.txt"
    chmod +x "$binary"
  else
    # Build the exact upstream source instead of relying on an expiring
    # artifact or asking for a cross-repository personal access token.
    src="$RUNNER_TEMP/netplay-source"
    git clone --filter=blob:none --no-checkout https://github.com/AdrianCassar/xenia-canary.git "$src"
    git -C "$src" checkout --detach "$pin"
    test "$(git -C "$src" rev-parse HEAD)" = "$pin"
    (
      cd "$src"
      UBUNTU_BASE=$(lsb_release -cs)
      wget -qO- https://apt.llvm.org/llvm-snapshot.gpg.key | sudo tee /etc/apt/trusted.gpg.d/apt.llvm.org.asc >/dev/null
      sudo apt-add-repository -y "deb https://apt.llvm.org/${UBUNTU_BASE}/ llvm-toolchain-${UBUNTU_BASE}-20 main"
      sudo add-apt-repository -y ppa:ubuntu-toolchain-r/test
      sudo apt-get -y update
      sudo apt-get -y install mesa-vulkan-drivers valgrind libc++-dev libc++abi-dev g++-14 libgtk-3-dev libudev-dev libasound2-dev libpulse-dev libpipewire-0.3-dev libvulkan-dev libx11-xcb-dev clang-20 lld-20 spirv-tools libfuse2
      sudo update-alternatives --install /usr/bin/clang clang /usr/bin/clang-20 200
      sudo update-alternatives --install /usr/bin/clang++ clang++ /usr/bin/clang++-20 200
      sudo update-alternatives --install /usr/bin/ld.lld ld.lld /usr/bin/ld.lld-20 200
      sudo update-alternatives --install /usr/bin/llvm-nm llvm-nm /usr/bin/llvm-nm-20 200
      # Use the upstream Linux build recipe at the exact pinned commit.
      wget -qO "$RUNNER_TEMP/vulkan-sdk.tar.xz" https://sdk.lunarg.com/sdk/download/latest/linux/vulkan-sdk.tar.xz
      mkdir "$RUNNER_TEMP/vulkan-sdk"
      tar -xf "$RUNNER_TEMP/vulkan-sdk.tar.xz" -C "$RUNNER_TEMP/vulkan-sdk"
      export VULKAN_SDK="$(find "$RUNNER_TEMP/vulkan-sdk" -mindepth 1 -maxdepth 1 -type d | sort | head -1)/x86_64"
      export PATH="$VULKAN_SDK/bin:$PATH" CC=clang-20 CXX=clang++-20 LDFLAGS='-static-libstdc++ -static-libgcc'
      git submodule update --init --depth=1 -j"$(getconf _NPROCESSORS_ONLN)" $(grep -oP '(?<=path = )(?!third_party/(?:DirectX(?:-Headers|ShaderCompiler)|xbyak_aarch64)).+' .gitmodules)
      git submodule status --recursive > "$evidence/submodules.txt"
      ./xenia-build.py build --config=Release
      install -m 0755 build/bin/Linux/Release/xenia_canary_netplay "$binary"
      cp LICENSE "$root/LICENSE"
    )
    printf '%s\n' "source-build-$pin" > "$root/source.txt"
  fi
  sha256sum "$binary" | awk '{print $1}' > "$root/binary.sha256"
  printf '%s\n' "$pin" > "$root/source-commit.txt"
fi
test "$(cat "$root/source-commit.txt")" = "$pin"
echo "$(cat "$root/binary.sha256")  $binary" | sha256sum -c -
test -s "$root/LICENSE"
cp "$root/source.txt" "$root/source-commit.txt" "$root/binary.sha256" "$evidence/"
file "$binary" | tee "$evidence/binary-format.txt"
if [[ "${MYERS4_NETPLAY_ACQUIRE_ONLY:-0}" == 1 ]]; then exit 0; fi
# The current already-pinned AppImage supplies SDL3's dynamic runtime.
appimage="$RUNNER_TEMP/xenia-runtime.AppImage"
curl -fsSL --retry 3 'https://github.com/xenia-canary/xenia-canary/releases/download/9f27f98/xenia_canary_linux.AppImage' -o "$appimage"
echo "6fe3eec2fec791de14db7889a49774b641f9ccf4979bb33b188613fcbaba8fdf  $appimage" | sha256sum -c -
chmod +x "$appimage"
(cd "$RUNNER_TEMP" && "$appimage" --appimage-extract >/dev/null)
sdl=$(find "$RUNNER_TEMP/squashfs-root" -name 'libSDL3.so.0' | head -1)
test -n "$sdl"
# Do not replace host GTK/glib with the unrelated AppImage's copies.
mkdir -p "$RUNNER_TEMP/netplay-runtime"
cp -L "$sdl" "$RUNNER_TEMP/netplay-runtime/libSDL3.so.0"
export LD_LIBRARY_PATH="$RUNNER_TEMP/netplay-runtime:${LD_LIBRARY_PATH:-}"
ldd "$binary" | tee "$evidence/ldd.txt"
if grep -q 'not found' "$evidence/ldd.txt"; then exit 1; fi
# --help is not a CLI on this build: it opens the window. Verify the
# executable really launches and stays alive with no title and explicit offline mode.
strings "$binary" | grep -xE 'network_mode|allow_plugins|apply_title_update|api_address' | sort -u > "$evidence/flags.txt"
for flag in network_mode allow_plugins apply_title_update api_address; do
  grep -qx "$flag" "$evidence/flags.txt"
done
export SDL_AUDIO_DRIVER=dummy
mkdir -p "$RUNNER_TEMP/netplay-empty"
timeout 45s xvfb-run -a bash -s -- "$binary" "$evidence" "$RUNNER_TEMP/netplay-empty" <<'LAUNCH'
set -euo pipefail
binary=$1; evidence=$2; storage=$3
"$binary" --network_mode=0 --api_address=127.0.0.1:9/ --storage_root="$storage" --log_file="$evidence/netplay.log" > "$evidence/console.txt" 2>&1 &
pid=$!
cleanup_emulator() {
  kill "$pid" 2>/dev/null || true
  for i in $(seq 1 10); do
    if ! kill -0 "$pid" 2>/dev/null; then break; fi
    sleep .2
  done
  kill -KILL "$pid" 2>/dev/null || true
  wait "$pid" 2>/dev/null || true
}
trap cleanup_emulator EXIT
for i in $(seq 1 30); do
  kill -0 "$pid"
  window=$(xdotool search --onlyvisible --name 'Xenia' 2>/dev/null | head -1 || true)
  if [[ -n "$window" ]]; then
    xdotool getwindowname "$window" | tee "$evidence/window-title.txt"
    exit 0
  fi
  sleep 1
done
exit 1
LAUNCH
# Verify independent isolated local LAN peers on the hosted VM without any
# default route. This is infrastructure evidence, not a CoD4 network session.
cleanup() {
  sudo ip netns del myers4-preflight-a 2>/dev/null || true
  sudo ip netns del myers4-preflight-b 2>/dev/null || true
}
trap cleanup EXIT
sudo ip netns add myers4-preflight-a
sudo ip netns add myers4-preflight-b
sudo ip link add m4a type veth peer name m4b
sudo ip link set m4a netns myers4-preflight-a
sudo ip link set m4b netns myers4-preflight-b
sudo ip -n myers4-preflight-a addr add 10.77.0.1/24 dev m4a
sudo ip -n myers4-preflight-b addr add 10.77.0.2/24 dev m4b
for pair in 'myers4-preflight-a m4a' 'myers4-preflight-b m4b'; do
  read -r ns dev <<< "$pair"
  sudo ip -n "$ns" link set lo up
  sudo ip -n "$ns" link set "$dev" up
  sudo ip -n "$ns" route | tee -a "$evidence/isolated-routes.txt"
  test -z "$(sudo ip -n "$ns" route show default)"
done
sudo ip netns exec myers4-preflight-a ping -c 2 -W 2 10.77.0.2 | tee "$evidence/isolated-lan-ping.txt"
printf '%s\n' 'Pinned native Netplay window launched offline; isolated hosted LAN peers verified. No CoD4 session or Xbox LIVE was tested.' >> "$GITHUB_STEP_SUMMARY"
