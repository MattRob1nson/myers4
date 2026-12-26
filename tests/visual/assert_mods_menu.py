"""Check OCR text from an actual Xenia guest PNG, not a desktop image."""
import io
import re
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageOps


def is_mods_menu(text: str) -> bool:
    rows = [re.sub(r"[^a-z0-9]+", " ", row.lower()).strip() for row in text.splitlines()]
    return "mods" in rows and sum(
        any(re.search(r"\b" + label + r"\b", row) for row in rows)
        for label in ("system link", "xbox live", "split screen", "options")
    ) >= 2


def main() -> int:
    path, report = map(Path, sys.argv[1:])
    try:
        with Image.open(path) as image:
            gray = ImageOps.autocontrast(image.convert("L"))
            if gray.width < 320 or gray.height < 180:
                return 1
            # Exact menu-column region, measured from the real r351 guest
            # frame in run 51950128840. The animated background and logo
            # interfere with whole-frame OCR. Crop only for the assertion;
            # the artifact remains the original full-resolution guest PNG.
            w, h = gray.size
            region = gray.crop((int(w * 0.16), int(h * 0.42), int(w * 0.35), int(h * 0.77)))
            region = ImageOps.autocontrast(region)
            region = region.resize((region.width * 3, region.height * 3))
            all_text = []
            for psm in ("6", "11"):
                buf = io.BytesIO()
                region.save(buf, format="PNG")
                result = subprocess.run(
                    ["tesseract", "stdin", "stdout", "-l", "eng", "--psm", psm],
                    input=buf.getvalue(),
                    capture_output=True,
                    timeout=15,
                    check=True,
                )
                all_text.append(result.stdout.decode("utf-8", errors="replace"))
        passed = any(is_mods_menu(text) for text in all_text)
        with report.open("a", encoding="utf-8") as f:
            f.write(f"\n{path.name}: {passed}\n" + "\n--- region ---\n".join(all_text))
        return 0 if passed else 1
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        with report.open("a", encoding="utf-8") as f:
            f.write(f"\n{path.name}: OCR failed: {error}\n")
        return 1


if __name__ == "__main__":
    sys.exit(main())
