import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from tests.module_loader import REPO_ROOT, load_module

hook_common = load_module("hook_common", "packages/core/hooks/hook_common.py")


def test_safe_read_returns_regular_file_bytes(tmp_path: Path) -> None:
    directory = tmp_path / "source"
    directory.mkdir()
    content = "本文".encode()
    (directory / "file.txt").write_bytes(content)

    with hook_common.open_directory_nofollow(str(tmp_path), ("source",)) as directory_fd:
        assert (
            hook_common.read_regular_file_bytes(directory_fd, "file.txt", len(content)) == content
        )


def test_safe_read_rejects_leaf_symlink(tmp_path: Path) -> None:
    target = tmp_path / "target.txt"
    target.write_bytes(b"content")
    (tmp_path / "link.txt").symlink_to(target)

    with hook_common.open_directory_nofollow(tmp_path, ()) as directory_fd:
        with pytest.raises(OSError):
            hook_common.read_regular_file_bytes(directory_fd, "link.txt", 20)


def test_safe_read_rejects_symlinked_intermediate_directory(tmp_path: Path) -> None:
    target = tmp_path / "target"
    (target / "source").mkdir(parents=True)
    (tmp_path / "link").symlink_to(target, target_is_directory=True)

    with pytest.raises(OSError), hook_common.open_directory_nofollow(tmp_path, ("link", "source")):
        pytest.fail("シンボリックリンクを経由したディレクトリを開きました")


def test_safe_read_rejects_fifo_without_blocking(tmp_path: Path) -> None:
    os.mkfifo(tmp_path / "pipe")
    script = """
import sys

from tests.module_loader import load_module

hook_common = load_module("hook_common", "packages/core/hooks/hook_common.py")
with hook_common.open_directory_nofollow(sys.argv[1], ()) as directory_fd:
    try:
        hook_common.read_regular_file_bytes(directory_fd, "pipe", 20)
    except ValueError:
        sys.exit(0)
sys.exit(1)
"""
    subprocess.run(
        [sys.executable, "-c", script, str(tmp_path)], cwd=REPO_ROOT, timeout=5, check=True
    )


def test_safe_read_rejects_directory(tmp_path: Path) -> None:
    (tmp_path / "directory").mkdir()

    with hook_common.open_directory_nofollow(tmp_path, ()) as directory_fd:
        with pytest.raises(ValueError):
            hook_common.read_regular_file_bytes(directory_fd, "directory", 20)


def test_safe_read_rejects_file_over_byte_limit(tmp_path: Path) -> None:
    (tmp_path / "file.txt").write_bytes(b"content")

    with hook_common.open_directory_nofollow(tmp_path, ()) as directory_fd:
        with pytest.raises(ValueError):
            hook_common.read_regular_file_bytes(directory_fd, "file.txt", 6)


def test_safe_read_propagates_file_not_found(tmp_path: Path) -> None:
    with hook_common.open_directory_nofollow(tmp_path, ()) as directory_fd:
        with pytest.raises(FileNotFoundError):
            hook_common.read_regular_file_bytes(directory_fd, "missing.txt", 20)


def test_safe_read_can_create_missing_directories_with_owner_only_permissions(
    tmp_path: Path,
) -> None:
    first = tmp_path / "first"
    second = first / "second"

    with hook_common.open_directory_nofollow(tmp_path, ("first", "second"), create=True) as fd:
        assert os.fstat(fd).st_ino == second.stat().st_ino
    assert stat.S_IMODE(first.stat().st_mode) == 0o700
    assert stat.S_IMODE(second.stat().st_mode) == 0o700
