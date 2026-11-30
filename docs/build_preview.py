"""Build and publish the local Sphinx preview."""

import fcntl
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory


def main() -> int:
    docs = Path(__file__).resolve().parent
    build_dir = docs / "_build"
    build_dir.mkdir(exist_ok=True)
    preview = build_dir / "html"
    previous = build_dir / ".html-previous"

    with (build_dir / ".preview.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if previous.exists():
            # Recover if an earlier process stopped during promotion.
            if preview.exists():
                shutil.rmtree(previous)
            else:
                previous.rename(preview)

        with TemporaryDirectory(prefix=".html-", dir=build_dir) as staging:
            candidate = Path(staging)
            result = subprocess.run(["sphinx-build", "-W", "-b", "html", docs, candidate], check=False)
            if result.returncode:
                return result.returncode
            if not (candidate / "index.html").is_file():
                raise SystemExit("Sphinx did not produce an index.html")

            if preview.exists():
                preview.rename(previous)
            try:
                candidate.rename(preview)
            except OSError as promotion_error:
                if previous.exists():
                    try:
                        previous.rename(preview)
                    except OSError as restore_error:
                        promotion_error.add_note(
                            f"Could not restore the previous preview from {previous}: {restore_error}"
                        )
                raise

        if previous.exists():
            shutil.rmtree(previous)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
