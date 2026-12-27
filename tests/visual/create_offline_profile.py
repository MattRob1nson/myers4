"""Provision a synthetic local Xenia profile, not an Xbox LIVE account.

The file layout and integrity encoding follow the pinned Xenia Canary
ProfileManager::CreateProfile / EncryptAccountFile implementation.
No real account, credentials, console identity or game data are used.
"""
import argparse
import hashlib
import hmac
import re
from pathlib import Path

PROFILE_NAME = "Myers4"
# Fixed, emulator-only offline XUID; not a real Xbox Live account.
PROFILE_XUID = "E030000000000004"


def rc4(key: bytes, data: bytes) -> bytes:
    state = list(range(256))
    j = 0
    for i in range(256):
        j = (j + state[i] + key[i % len(key)]) % 256
        state[i], state[j] = state[j], state[i]
    i = j = 0
    output = bytearray()
    for byte in data:
        i = (i + 1) % 256
        j = (j + state[i]) % 256
        state[i], state[j] = state[j], state[i]
        output.append(byte ^ state[(state[i] + state[j]) % 256])
    return bytes(output)


def account_blob(crypt_source: str, profile_name: str = PROFILE_NAME) -> bytes:
    if not re.fullmatch(r"[A-Za-z0-9]{1,15}", profile_name):
        raise ValueError("Invalid synthetic local name")
    # Read the emulator's public local-account serialization constant from
    # the same pinned upstream source as the emulator executable.
    match = re.search(r"\bkey19\s*\[\s*\]\s*=\s*\{([^}]+)\}", crypt_source)
    if not match:
        raise ValueError("Pinned Xenia local-account format not found")
    key = bytes(int(v, 16) for v in re.findall(r"0x[0-9A-Fa-f]{2}", match[1]))
    if len(key) != 16:
        raise ValueError("Unexpected local-account format")
    # X_XAMACCOUNTINFO: 0x17C bytes, gamertag at offset 8 (UTF-16BE).
    # All flags, Xbox LIVE XUID, network fields and credentials stay zero.
    account = bytearray(0x17C)
    name = profile_name.encode("utf-16-be")
    account[8:8 + len(name)] = name
    plain = b"\xfd" * 8 + account
    signature = hmac.digest(key, plain, "sha1")[:16]
    stream_key = hmac.digest(key, signature, "sha1")[:16]
    encrypted = rc4(stream_key, plain)
    # Self-check encoding and name before provisioning.
    decoded = rc4(stream_key, encrypted)
    assert decoded == plain
    assert hmac.compare_digest(signature, hmac.digest(key, decoded, "sha1")[:16])
    assert decoded[16:16 + len(name)].decode("utf-16-be") == profile_name
    return signature + encrypted


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--content-root", required=True, type=Path)
    parser.add_argument("--crypt-source", required=True, type=Path)
    parser.add_argument("--players", type=int, choices=range(1, 5), default=1)
    args = parser.parse_args()
    profile = args.content_root / PROFILE_XUID / "FFFE07D1" / "00010000" / PROFILE_XUID / "Account"
    profile.parent.mkdir(parents=True, exist_ok=True)
    blob = account_blob(args.crypt_source.read_text(encoding="utf-8"))
    profile.write_bytes(blob)
    print(f"Provisioned {PROFILE_NAME} ({PROFILE_XUID}), local-only, SHA256 {hashlib.sha256(blob).hexdigest()}")
    for slot in range(1, args.players):
        xuid = f"{int(PROFILE_XUID, 16) + slot:016X}"
        name = f"Myers4P{slot + 1}"
        path = args.content_root / xuid / "FFFE07D1" / "00010000" / xuid / "Account"
        path.parent.mkdir(parents=True, exist_ok=True)
        extra = account_blob(args.crypt_source.read_text(encoding="utf-8"), name)
        path.write_bytes(extra)
        print(f"Provisioned {name} ({xuid}), local-only, SHA256 {hashlib.sha256(extra).hexdigest()}")


if __name__ == "__main__":
    main()
