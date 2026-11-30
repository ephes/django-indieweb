import os
import runpy
import shutil
import signal
import subprocess
import sys
from contextlib import suppress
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
    build.write_text(
        "#!/bin/sh\n"
        'mkdir -p "$5"\n'
        'echo "new preview" > "$5/index.html"\n'
        "if [ -f fail-build ]; then\n"
        '    echo "WARNING: simulated late warning" >&2\n'
        '    if [ "$1" = "-W" ]; then exit 7; fi\n'
        "fi\n"
    )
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


def test_docs_keeps_previous_preview_when_sphinx_warns(docs_checkout: Path) -> None:
    if not Path(sys.executable).with_name("sphinx-apidoc").is_file():
        pytest.skip("Sphinx is required to refresh the command page before building")
    preview = docs_checkout / "docs" / "_build" / "html"
    preview.mkdir(parents=True)
    index = preview / "index.html"
    index.write_text("previous preview\n")
    old_asset = preview / "old.js"
    old_asset.write_text("previous asset\n")
    browser = docs_checkout / "browser-opened"
    fail_build = docs_checkout / "fail-build"
    fail_build.touch()

    failed = run_docs(docs_checkout)
    assert failed.returncode != 0
    assert "WARNING: simulated late warning" in failed.stderr
    assert index.read_text() == "previous preview\n"
    assert old_asset.read_text() == "previous asset\n"
    assert not browser.exists()

    fail_build.unlink()
    succeeded = run_docs(docs_checkout)
    assert succeeded.returncode == 0, succeeded.stdout + succeeded.stderr
    assert index.read_text() == "new preview\n"
    assert not old_asset.exists()
    assert browser.read_text() == index.read_text()


def test_docs_preserves_sphinx_status_when_stage_cleanup_fails(
    docs_checkout: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    docs = docs_checkout / "docs"
    build_dir = docs / "_build"
    index = build_dir / "html" / "index.html"
    stage = build_dir / ".html-stage"
    index.parent.mkdir(parents=True)
    index.write_text("previous preview\n")
    fail_build = docs_checkout / "fail-build"
    fail_build.touch()
    monkeypatch.chdir(docs_checkout)
    monkeypatch.setenv("PATH", str(docs_checkout / "bin"), prepend=os.pathsep)
    build_preview = runpy.run_path(str(docs / "build_preview.py"))["main"]

    def fail_cleanup(path: Path) -> None:
        assert path == stage
        raise PermissionError("synthetic cleanup failure")

    with monkeypatch.context() as patch:
        patch.setattr(shutil, "rmtree", fail_cleanup)
        assert build_preview() == 7
    assert ".html-stage" in capsys.readouterr().err
    assert index.read_text() == "previous preview\n"
    staged_asset = stage / "failed.js"
    staged_asset.touch()

    fail_build.unlink()
    assert build_preview() == 0
    assert index.read_text() == "new preview\n"
    assert not (index.parent / staged_asset.name).exists()
    assert not stage.exists()


def test_docs_rejects_a_linked_preview_index(docs_checkout: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    docs = docs_checkout / "docs"
    build_dir = docs / "_build"
    index = build_dir / "html" / "index.html"
    index.parent.mkdir(parents=True)
    index.write_text("previous preview\n")
    external = docs_checkout / "external.html"
    external.write_text("temporary index\n")
    builder = docs_checkout / "bin" / "sphinx-build"
    regular_build = builder.read_text()
    builder.write_text('#!/bin/sh\nln -s "$PWD/external.html" "$5/index.html"\n')
    monkeypatch.chdir(docs_checkout)
    monkeypatch.setenv("PATH", str(builder.parent), prepend=os.pathsep)
    build_preview = runpy.run_path(str(docs / "build_preview.py"))["main"]

    with pytest.raises(SystemExit, match=r"regular index\.html.*\.html-stage"):
        build_preview()
    external.unlink()
    stage = build_dir / ".html-stage"
    assert (stage / "index.html").is_symlink()
    assert index.read_text() == "previous preview\n"

    builder.write_text(regular_build)
    assert build_preview() == 0
    assert index.read_text() == "new preview\n"
    assert not stage.exists()


def test_docs_reports_promotion_error_when_restore_fails(docs_checkout: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    docs = docs_checkout / "docs"
    build_dir = docs / "_build"
    preview = build_dir / "html"
    previous = build_dir / ".html-previous"
    preview.mkdir(parents=True)
    (preview / "index.html").write_text("previous preview\n")
    monkeypatch.chdir(docs_checkout)
    monkeypatch.setenv("PATH", str(docs_checkout / "bin"), prepend=os.pathsep)
    build_preview = runpy.run_path(str(docs / "build_preview.py"))["main"]

    promotion_error = OSError("candidate rename failed")
    restore_error = OSError("previous rename failed")
    rename = Path.rename
    restored = False

    def fail_promotion_and_restore(source: Path, target: Path) -> Path:
        if target == preview:
            if source == previous:
                raise restore_error
            raise promotion_error
        return rename(source, target)

    def track_restore(source: Path, target: Path) -> Path:
        nonlocal restored
        moved = rename(source, target)
        if source == previous and target == preview:
            assert (preview / "index.html").read_text() == "previous preview\n"
            restored = True
        return moved

    with monkeypatch.context() as patch:
        patch.setattr(Path, "rename", fail_promotion_and_restore)
        with pytest.raises(OSError) as failed:
            build_preview()

    assert failed.value is promotion_error
    assert any(str(previous) in note and str(restore_error) in note for note in failed.value.__notes__)
    assert not preview.exists()
    assert (previous / "index.html").read_text() == "previous preview\n"

    monkeypatch.setattr(Path, "rename", track_restore)
    assert build_preview() == 0
    assert restored
    assert (preview / "index.html").read_text() == "new preview\n"
    assert not previous.exists()


def test_docs_reclaims_stage_after_interrupted_build(docs_checkout: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fcntl = pytest.importorskip("fcntl")
    docs = docs_checkout / "docs"
    build_dir = docs / "_build"
    preview = build_dir / "html"
    previous = build_dir / ".html-previous"
    previous.mkdir(parents=True)
    (previous / "index.html").write_text("previous preview\n")
    unrelated = build_dir / ".html-unrelated"
    unrelated.mkdir()
    (unrelated / "keep").touch()

    sphinx = docs_checkout / "bin" / "sphinx-build"
    successful_build = sphinx.read_text()
    sphinx.write_text(
        f"#!{sys.executable}\n"
        "import os, signal, sys\n"
        "from pathlib import Path\n"
        "stage = Path(sys.argv[-1])\n"
        "(stage / 'index.html').write_text('incomplete preview')\n"
        "(stage / 'partial.js').touch()\n"
        "Path('abandoned-stage').write_text(str(stage))\n"
        "os.kill(os.getppid(), signal.SIGKILL)\n"
        "signal.pause()\n"
    )
    monkeypatch.setenv("PATH", str(sphinx.parent), prepend=os.pathsep)
    command = [sys.executable, str(docs / "build_preview.py")]
    # Kill the preview parent first, then check the lock while Sphinx is still alive.
    with subprocess.Popen(command, cwd=docs_checkout, start_new_session=True) as interrupted:
        try:
            assert interrupted.wait(timeout=15) == -signal.SIGKILL
            with (build_dir / ".preview.lock").open("a") as lock:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    stage_locked = True
                else:
                    stage_locked = False
        finally:
            with suppress(ProcessLookupError):
                os.killpg(interrupted.pid, signal.SIGKILL)
    abandoned = Path((docs_checkout / "abandoned-stage").read_text())
    assert (abandoned / "partial.js").is_file()
    assert (preview / "index.html").read_text() == "previous preview\n"
    assert not previous.exists()

    sphinx.write_text(successful_build)
    restarted = subprocess.run(command, cwd=docs_checkout, capture_output=True, timeout=15, check=False)
    assert restarted.returncode == 0, restarted.stderr
    assert (preview / "index.html").read_text() == "new preview\n"
    assert not abandoned.exists()
    assert not (preview / "partial.js").exists()
    assert not previous.exists()
    assert (unrelated / "keep").is_file()
    assert stage_locked
