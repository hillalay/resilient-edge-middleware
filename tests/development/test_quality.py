import subprocess
from pathlib import Path

import pytest
from scripts import quality

pytestmark = pytest.mark.unit


@pytest.fixture
def repository(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "tracked.py").write_text("value = 1\n")
    (tmp_path / "removed.py").write_text("value = 2\n")
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=Quality Test",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "-qm",
            "baseline",
        ],
        cwd=tmp_path,
        check=True,
    )
    monkeypatch.setattr(quality, "ROOT", tmp_path)
    return tmp_path


def test_changed_and_untracked_python_are_enforced(repository: Path) -> None:
    (repository / "tracked.py").write_text("value = 3\n")
    (repository / "new file.py").write_text("value = 4\n")
    (repository / "removed.py").unlink()
    (repository / "notes.md").write_text("notes\n")
    assert quality.python_files("HEAD") == ["new file.py", "tracked.py"]


def test_all_scope_includes_unchanged_legacy_files(repository: Path) -> None:
    assert quality.python_files("HEAD", all_files=True) == ["removed.py", "tracked.py"]


def test_initial_push_checks_every_python_file(repository: Path) -> None:
    assert quality.python_files("0" * 40) == ["removed.py", "tracked.py"]


def test_real_ruff_failure_is_propagated(repository: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (repository / "bad.py").write_text("import os\n")
    monkeypatch.setattr("sys.argv", ["quality.py", "lint", "--base", "HEAD"])
    assert quality.main() != 0
