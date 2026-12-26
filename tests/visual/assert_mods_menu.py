"""Check OCR text from an actual Xenia guest PNG, not a desktop image."""
import io
import re
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageOps


def is_mods_menu(text: str) -> bool:
    text = re.sub(r"[^a-z0-9]+", " ", text.lower())
    return bool(re.search(r"\bmods\b", text)) and any(
        re.search(r"\b" + label + r"\b", text)
        for label in ("system link", "xbox live", "split screen", "options")
    )


def main() -> int:
    path, report = map(Path, sys.argv[1:])
    try:
        with Image.open(path) as image:
            gray = ImageOps.autocontrast(image.convert("L"))
            if gray.width < 320 or gray.height < 180:
                return 1
            # Whole guest and left-side menu at 2x; preserves original evidence.
            regions = (gray, gray.crop((0, 0, gray.width * 2 // 3, gray.height)))
            all_text = []
            for region in regions:
                region = region.resize((region.width * 2, region.height * 2))
                buf = io.BytesIO()
                region.save(buf, format="PNG")
                result = subprocess.run(
                    ["tesseract", "stdin", "stdout", "-l", "eng", "--psm", "11"],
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
