# Shared by the install and uninstall scripts. Source it, do not run it.
# MYERS4_ROOT is a test hook: it prefixes every path and skips system commands.
# shellcheck shell=bash

ROOT="${MYERS4_ROOT:-}"
DRY=0
YES=0
PURGE=0

say() { printf '%s\n' "$*"; }
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

# A failed check stops a real run; a dry run reports it and carries on.
problem() {
    if [ "$DRY" = 1 ]; then say "CHECK FAILED (a real run stops here): $*"; else die "$*"; fi
}

parse_args() {
    local arg
    for arg in "$@"; do
        case "$arg" in
            --dry-run) DRY=1 ;;
            --yes) YES=1 ;;
            --purge) [ "${ALLOW_PURGE:-0}" = 1 ] || die "unknown option: $arg"; PURGE=1 ;;
            *) die "unknown option: $arg" ;;
        esac
    done
}

# Change files.
run() {
    if [ "$DRY" = 1 ]; then say "would run: $*"; else "$@"; fi
}

# Change the system (users, services, ownership, pip).
sys() {
    if [ "$DRY" = 1 ]; then say "would run: $*"
    elif [ -n "$ROOT" ]; then say "skipped (test root): $*"
    else "$@"; fi
}

need_root() {
    [ -n "$ROOT" ] || [ "$(id -u)" = 0 ] || problem "run this as root (sudo)"
}

check_platform() {
    [ -n "$ROOT" ] && return 0
    [ -d /run/systemd/system ] || problem "systemd is not running here"
    # shellcheck disable=SC1091
    local id
    id="$(. /etc/os-release && printf '%s %s' "${ID:-}" "${VERSION_ID:-}")"
    case "$id" in
        "debian 12" | "raspbian 12") ;;
        "debian "* | "raspbian "*) say "Note: tested layout is Debian 12, this is $id" ;;
        *) problem "expected Debian 12 or Raspberry Pi OS, found: $id" ;;
    esac
    python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null \
        || problem "python3 3.11 or newer is required"
}

confirm_target() {
    say "Target machine: $(uname -n)"
    [ "$DRY" = 1 ] || [ "$YES" = 1 ] && return 0
    local answer=""
    read -r -p "$1 Type the machine name to continue: " answer || true
    [ "$answer" = "$(uname -n)" ] || die "not confirmed, nothing changed"
}

next_release() {
    # $1 = releases directory, $2 = version
    local name="$2" n=2
    while [ -e "$1/$name" ]; do name="$2-$n"; n=$((n + 1)); done
    printf '%s\n' "$name"
}

switch_current() {
    # $1 = program directory, $2 = release name. One rename, so never half done.
    run ln -sfn "releases/$2" "$1/current.new"
    run mv -T "$1/current.new" "$1/current"
}

# Read a systemd-style EnvironmentFile into the environment without executing it.
load_env() {
    local line key value
    while IFS= read -r line || [ -n "$line" ]; do
        [[ "$line" =~ ^[[:space:]]*([A-Z][A-Z0-9_]*)=(.*)$ ]] || continue
        key="${BASH_REMATCH[1]}"
        value="${BASH_REMATCH[2]%$'\r'}"
        if [[ "$value" =~ ^\'(.*)\'$ || "$value" =~ ^\"(.*)\"$ ]]; then
            value="${BASH_REMATCH[1]}"
        fi
        export "$key=$value"
    done <"$1"
}

# Refuse to take over files that an earlier run of this installer did not create.
# $1 = marker file, then every path the installer owns.
check_ownership() {
    local marker="$1" path
    shift
    [ -f "$marker" ] && return 0
    for path in "$@"; do
        if [ -e "$path" ] && { [ ! -d "$path" ] || [ -n "$(ls -A "$path")" ]; }; then
            problem "$path exists but was not created by this installer"
        fi
    done
}

write_marker() {
    # $1 = marker, $2 = user. Remembers whether we created the user, for --purge.
    [ -f "$1" ] && return 0
    local created=0
    if [ -z "$ROOT" ] && ! id "$2" >/dev/null 2>&1; then created=1; fi
    if [ "$DRY" = 1 ]; then say "would write: $1"; else printf 'user_created=%s\n' "$created" >"$1"; fi
}

create_user() {
    if [ -z "$ROOT" ] && id "$1" >/dev/null 2>&1; then return 0; fi
    sys useradd --system --user-group --no-create-home --home-dir /nonexistent \
        --shell /usr/sbin/nologin "$1"
}

# An existing env file holds the operator's secrets and is never overwritten.
install_env() {
    # $1 = example, $2 = destination
    if [ -e "$2" ]; then
        say "Keeping existing $2"
        run chmod 600 "$2"
    else
        run install -m 0600 "$1" "$2"
    fi
}

# $1 = env file, $2 = user, $3 = release directory, $4 = python, $5 = module
config_ok() (
    load_env "$1"
    export PYTHONPATH="$3" PYTHONDONTWRITEBYTECODE=1
    cd "$3" && runuser -u "$2" -- "$4" -m "$5" --check-config
)

# Enable and (re)start only once the configuration passes.
# $1 = service, $2.. = config_ok arguments
start_if_configured() {
    local service="$1" env_file="$2"
    shift
    if [ "$DRY" = 1 ] || [ -n "$ROOT" ]; then
        sys systemctl enable "$service"
        sys systemctl restart "$service" "(only if --check-config passes)"
    elif config_ok "$@"; then
        systemctl enable "$service"
        systemctl restart "$service"
        sleep 3
        systemctl is-active --quiet "$service" || die "$service did not stay up: journalctl -u $service"
        say "$service is running."
    else
        say "Not started: fill in $env_file, then run: sudo systemctl enable --now $service"
    fi
}
