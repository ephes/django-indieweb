import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
COMMANDS_PAGE = "indieweb.management.commands.rst"


@pytest.fixture
def docs_checkout(tmp_path: Path) -> Path:
    if shutil.which("just") is None:
        pytest.skip("just is required for the documentation recipes")
    shutil.copy(ROOT / "justfile", tmp_path)
    shutil.copytree(ROOT / "docs", tmp_path / "docs", ignore=shutil.ignore_patterns("_build"))
    shutil.copytree(ROOT / "src" / "indieweb", tmp_path / "src" / "indieweb")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()

    # Use the test environment's tools in the copied checkout and record browser launches.
    uv = bin_dir / "uv"
    uv.write_text(
        f"#!{sys.executable}\n"
        "import os, sys\n"
        "from pathlib import Path\n"
        "args = sys.argv[2:]\n"
        "if args[:2] == ['python', '-c']:\n"
        "    Path('browser-opened').write_text(Path('docs/_build/html/index.html').read_text())\n"
        "else:\n"
        "    os.execvp(args[0], args)\n"
    )
    uv.chmod(0o755)

    build = bin_dir / "sphinx-build"
    build.write_text('#!/bin/sh\nmkdir -p "$5"\necho "new preview" > "$5/index.html"\n')
    build.chmod(0o755)
    return tmp_path


def run_docs(checkout: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["just", "docs"],
        cwd=checkout,
        env={
            **os.environ,
            "PATH": os.pathsep.join([str(checkout / "bin"), str(Path(sys.executable).parent), os.environ["PATH"]]),
        },
        capture_output=True,
        text=True,
        check=False,
    )


def test_docs_refreshes_only_generated_command_page(docs_checkout: Path) -> None:
    if not Path(sys.executable).with_name("sphinx-apidoc").is_file():
        pytest.skip("Sphinx is required to check the generated command page")
    docs = docs_checkout / "docs"
    page = docs / COMMANDS_PAGE
    page.write_text("stale command index\n")
    with (docs / "modules.rst").open("a") as index:
        index.write("\n.. Preserve this local index edit.\n")
    unchanged = {path: path.read_bytes() for path in docs.glob("*.rst") if path != page}

    build = run_docs(docs_checkout)
    rendered = page.read_text()
    for command in ("prune_websub_delivery_attempts", "websub_subscriptions"):
        assert rendered.count(f".. automodule:: indieweb.management.commands.{command}\n") == 1
    assert build.returncode == 0, build.stdout + build.stderr
    assert {path: path.read_bytes() for path in docs.glob("*.rst") if path != page} == unchanged

    rebuild = run_docs(docs_checkout)
    assert rebuild.returncode == 0, rebuild.stdout + rebuild.stderr
    assert page.read_text() == rendered
    assert {path: path.read_bytes() for path in docs.glob("*.rst") if path != page} == unchanged
