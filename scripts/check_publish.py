"""Read-only validation of the files and history about to be published to GitHub."""
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT).decode("utf-8", "replace")


def check():
    required = {"Dockerfile", ".dockerignore", "alembic.ini", "render.yaml",
                "backend/release.py", "backend/app/main.py", "backend/app/genie.py",
                "frontend/index.html", "frontend/voice.js", "frontend/store.js",
                "scripts/check_hosted.py", "scripts/check_mcp.py", "data/raw/intents.json",
                "data/raw/dishes.json", "data/raw/restaurants.json", "data/raw/dishes.csv",
                "data/raw/restaurants.csv"}
    for pattern in ["frontend/*.*", "frontend/images/*.webp", "backend/app/*.py",
                    "backend/migrations/versions/*.py", "backend/requirements-*.txt"]:
        required.update(p.relative_to(ROOT).as_posix() for p in ROOT.glob(pattern))
    tracked = set(git("ls-files", "-z").split("\0"))
    missing = required - tracked
    if missing:
        raise SystemExit("Missing from Git index: " + ", ".join(sorted(missing)))
    names = set(git("log", "HEAD", "--format=", "--name-only").splitlines()) | tracked
    dangerous = [p for p in names if re.search(
        r"(^|/)(\.env($|\.)|\.venv/|node_modules/|id_rsa$|[^/]+\.(key|pem|p12|db)$)", p, re.I)]
    if dangerous:
        raise SystemExit("Review before publishing. Sensitive or generated paths in history/index: "
                         + ", ".join(sorted(dangerous)[:10]))
    if git("status", "--porcelain", "--untracked-files=no").strip():
        raise SystemExit("Commit reviewed changes first. Working tree differs from HEAD.")
    print("PUBLISH FILE CHECK PASSED. This checks paths only, not embedded credentials.")


if __name__ == "__main__":
    check()
