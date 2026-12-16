#!/usr/bin/env python3
"""Remove only the dedicated Orca publication trial key and its local registration."""

import base64
import hashlib
import os
import re
import shutil
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

KEY_NAME = "OrcaPublicationTest714717724"
TEST_SESSION_ROOT = Path("/tmp/codex")
TEST_SESSION_NAME = re.compile(r"orca-publication-test\.[A-Za-z0-9]{6}\Z")
SQLITE_FILES = {
    "publication.sqlite3",
    "publication.sqlite3-journal",
    "publication.sqlite3-shm",
    "publication.sqlite3-wal",
    "dummy-receiver.sqlite3",
    "dummy-receiver.sqlite3-journal",
    "dummy-receiver.sqlite3-shm",
    "dummy-receiver.sqlite3-wal",
}
PUBLICATION_TABLES = {"registration", "send_progress", "publication_requests"}


def validate_session_dir(path):
    path = Path(path)
    root = TEST_SESSION_ROOT
    try:
        root_info = root.lstat()
        path_info = path.lstat()
    except OSError as error:
        raise ValueError("専用試験 directory を確認できません") from error
    if (
        root.is_symlink()
        or not root.is_dir()
        or root_info.st_uid != os.getuid()
        or root_info.st_mode & 0o077
        or path.parent != root
        or not TEST_SESSION_NAME.fullmatch(path.name)
        or path.is_symlink()
        or not path.is_dir()
        or path_info.st_uid != os.getuid()
        or path_info.st_mode & 0o077
    ):
        raise ValueError("削除対象は /tmp/codex の本人専用試験 directory に限定してください")
    for entry in path.iterdir():
        metadata = entry.lstat()
        if (
            entry.name not in SQLITE_FILES
            or entry.is_symlink()
            or not entry.is_file()
            or metadata.st_uid != os.getuid()
        ):
            raise ValueError("専用試験 directory に想定外の内容があります")
    db_path = path / "publication.sqlite3"
    metadata = db_path.lstat()
    if db_path.is_symlink() or not db_path.is_file() or metadata.st_mode & 0o077:
        raise ValueError("専用試験のローカル登録 database を確認できません")
    return path, db_path


def registered_key_hash(db_path):
    with closing(sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True)) as connection:
        tables = connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        ).fetchall()
        if {row[0] for row in tables} - PUBLICATION_TABLES or not any(
            row[0] == "registration" for row in tables
        ):
            raise ValueError("専用試験 database に想定外の table があります")
        rows = connection.execute(
            "SELECT key_name, windows_public_key FROM registration WHERE singleton = 1"
        ).fetchall()
    if len(rows) != 1 or rows[0][0] != KEY_NAME:
        raise ValueError("専用試験鍵の登録を一意に確認できません")
    return hashlib.sha256(bytes(rows[0][1])).hexdigest()


def validate_dummy_receiver(state_dir):
    db_path = state_dir / "dummy-receiver.sqlite3"
    if not db_path.exists():
        return
    metadata = db_path.lstat()
    if (
        db_path.is_symlink()
        or not db_path.is_file()
        or metadata.st_uid != os.getuid()
        or metadata.st_mode & 0o077
    ):
        raise ValueError("専用試験 receiver database が不正です")
    with closing(sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True)) as connection:
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
    if tables != {"receipts"}:
        raise ValueError("専用試験 receiver database に想定外の table があります")


def remove_test_session(path):
    state_dir, db_path = validate_session_dir(path)
    public_key_hash = registered_key_hash(db_path)
    validate_dummy_receiver(state_dir)
    script = f"""
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$keyName = '{KEY_NAME}'
$expectedHash = '{public_key_hash}'
$provider = [Security.Cryptography.CngProvider]::new('Microsoft Platform Crypto Provider')
if ([Security.Cryptography.CngKey]::Exists($keyName, $provider)) {{
  $key = [Security.Cryptography.CngKey]::Open($keyName, $provider)
  try {{
    $blob = $key.Export([Security.Cryptography.CngKeyBlobFormat]::EccPublicBlob)
    $sha = [Security.Cryptography.SHA256]::Create()
    try {{ $actualHash = -join ($sha.ComputeHash($blob) | ForEach-Object {{ $_.ToString('x2') }}) }}
    finally {{ $sha.Dispose() }}
    if ($actualHash -cne $expectedHash) {{ throw 'Dedicated key fingerprint mismatch.' }}
    $key.Delete()
  }} finally {{ $key.Dispose() }}
  if ([Security.Cryptography.CngKey]::Exists($keyName, $provider)) {{ throw 'Dedicated key still exists.' }}
  Write-Output 'TEST_KEY_REMOVED'
}} else {{
  Write-Output 'TEST_KEY_ABSENT'
}}
"""
    encoded = base64.b64encode(script.encode("utf-16le")).decode("ascii")
    environment = {
        key: os.environ[key]
        for key in ("PATH", "WSL_INTEROP", "WSL_DISTRO_NAME", "LANG")
        if key in os.environ
    }
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        env=environment,
        capture_output=True,
        text=True,
        check=True,
    )
    status = next(
        (line.strip() for line in result.stdout.splitlines() if line.strip() in {"TEST_KEY_REMOVED", "TEST_KEY_ABSENT"}),
        None,
    )
    if status is None:
        raise RuntimeError("Windows test key cleanup did not return a recognized result")
    shutil.rmtree(state_dir)
    return status


def main(arguments=None):
    arguments = sys.argv[1:] if arguments is None else arguments
    if len(arguments) != 2 or arguments[0] != "--remove-test-session":
        raise SystemExit(
            "使用方法: python3 tests/helpers/orca-publication-test-cleanup.py --remove-test-session /tmp/codex/orca-publication-test.XXXXXX"
        )
    try:
        result = remove_test_session(arguments[1])
    except (OSError, sqlite3.Error, ValueError, subprocess.SubprocessError, RuntimeError) as error:
        raise SystemExit(str(error)) from None
    print(f"専用試験鍵: {result}")
    print("専用のローカル登録を削除しました。")


if __name__ == "__main__":
    main()
