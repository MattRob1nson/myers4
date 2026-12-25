# Offline commands. `make check` needs only Python 3.11+ and pytest; ruff is used if present.
.PHONY: check demo mod

check:
	python3 -m pytest
	@if command -v ruff >/dev/null 2>&1; then ruff check . && ruff format --check .; \
	else echo "ruff not installed: lint skipped"; fi

demo:
	python3 tools/demo.py

mod:
	python3 mod/build/build_mod.py --out dist
