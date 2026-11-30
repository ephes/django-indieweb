"""Build and publish the local Sphinx preview."""

import fcntl
import shutil
import stat
import subprocess
import sys
from pathlib import Path


def _promote(candidate: Path, preview: Path, previous: Path) -> None:
    if preview.exists():
        preview.rename(previous)
    try:
        candidate.rename(preview)
    except OSError as promotion_error:
        if previous.exists():
            try:
                previous.rename(preview)
            except OSError as restore_error:
                promotion_error.add_note(f"Could not restore the previous preview from {previous}: {restore_error}")
        raise

    if previous.exists():
        shutil.rmtree(previous)


def main() -> int:
    docs = Path(__file__).resolve().parent
    build_dir = docs / "_build"
    build_dir.mkdir(exist_ok=True)
    preview = build_dir / "html"
    previous = build_dir / ".html-previous"
    candidate = build_dir / ".html-stage"

    with (build_dir / ".preview.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if previous.exists():
            # Recover if an earlier process stopped during promotion.
            if preview.exists():
                shutil.rmtree(previous)
            else:
                previous.rename(preview)

        if candidate.exists():
            shutil.rmtree(candidate)
        candidate.mkdir(mode=0o700)
        # A Sphinx child that outlives this process still owns the stage lock.
        result = subprocess.run(
            ["sphinx-build", "-W", "-b", "html", docs, candidate],
            check=False,
            pass_fds=(lock.fileno(),),
        )
        if result.returncode:
            try:
                shutil.rmtree(candidate)
            except OSError:
                print("Could not remove .html-stage after Sphinx failed. Retry on the next run.", file=sys.stderr)
            return result.returncode
        try:
            index_mode = (candidate / "index.html").lstat().st_mode
        except FileNotFoundError:
            index_mode = 0
        if not stat.S_ISREG(index_mode):
            raise SystemExit("Sphinx did not produce a regular index.html. Retry will reclaim .html-stage.")

        _promote(candidate, preview, previous)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
