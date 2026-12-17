#!/usr/bin/env python3
"""Remove only the dedicated Orca publication trial key and its local registration."""

import base64
import hashlib
import os
import re
import sqlite3
import stat
import subprocess
import sys
from contextlib import closing
from pathlib import Path

KEY_NAME = "OrcaPublicationTest714717724"
TEST_SESSION_ROOT = Path("/tmp/codex")
TEST_SESSION_NAME = re.compile(r"orca-publication-test\.[A-Za-z0-9]{6}\Z")
FINGERPRINT_RECORD_PREFIX = "OrcaPublicationTest714717724."
FINGERPRINT_RECORD_SUFFIX = ".sha256"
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
    if not rows:
        return None
    if len(rows) != 1 or rows[0][0] != KEY_NAME:
        raise ValueError("専用試験鍵の登録を一意に確認できません")
    return hashlib.sha256(bytes(rows[0][1])).hexdigest()


def windows_cleanup_script(session_name, database_hash=None):
    if not TEST_SESSION_NAME.fullmatch(session_name):
        raise ValueError("専用試験 session を確認できません")
    if database_hash is not None and not re.fullmatch(r"[0-9a-f]{64}", database_hash):
        raise ValueError("専用試験 database の fingerprint を確認できません")
    database_hash = database_hash or ""
    record_name = FINGERPRINT_RECORD_PREFIX + session_name + FINGERPRINT_RECORD_SUFFIX
    return f"""
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$keyName = '{KEY_NAME}'
$testSessionName = '{session_name}'
$databaseHash = '{database_hash}'
$recordName = '{record_name}'
$providerName = 'Microsoft Platform Crypto Provider'
$provider = [Security.Cryptography.CngProvider]::new($providerName)
$localAppData = [Environment]::GetFolderPath([Environment+SpecialFolder]::LocalApplicationData)
if ([string]::IsNullOrWhiteSpace($localAppData)) {{ throw 'Dedicated record path unavailable.' }}
$localAppData = [IO.Path]::GetFullPath($localAppData)
$rootItem = Get-Item -Force -LiteralPath $localAppData
if (($rootItem.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {{ throw 'Unexpected LocalApplicationData path.' }}
$recordPath = [IO.Path]::GetFullPath([IO.Path]::Combine($localAppData, $recordName))
if ([IO.Path]::GetDirectoryName($recordPath) -cne $localAppData -or [IO.Path]::GetFileName($recordPath) -cne $recordName) {{ throw 'Unexpected fingerprint record path.' }}
$currentSid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
$rootOwner = (Get-Acl -LiteralPath $localAppData).GetOwner([Security.Principal.SecurityIdentifier]).Value
if ($rootOwner -cne $currentSid) {{ throw 'LocalApplicationData owner mismatch.' }}
$recordExists = $true
try {{ $recordAttributes = [IO.File]::GetAttributes($recordPath) }}
catch [IO.FileNotFoundException] {{ $recordExists = $false }}
catch [IO.DirectoryNotFoundException] {{ $recordExists = $false }}
if (-not $recordExists) {{
  if ($databaseHash -ne '' -or [Security.Cryptography.CngKey]::Exists($keyName, $provider)) {{ throw 'Dedicated cleanup proof unavailable.' }}
  Write-Output 'TEST_KEY_ABSENT'
  return
}}
$recordItem = Get-Item -Force -LiteralPath $recordPath
if (($recordAttributes -band ([IO.FileAttributes]::Directory -bor [IO.FileAttributes]::ReparsePoint)) -ne 0 -or $recordItem.Length -ne 64) {{ throw 'Unexpected fingerprint record.' }}
$recordOwner = (Get-Acl -LiteralPath $recordPath).GetOwner([Security.Principal.SecurityIdentifier]).Value
if ($recordOwner -cne $currentSid) {{ throw 'Fingerprint record owner mismatch.' }}
$recordStream = [IO.File]::Open($recordPath, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
try {{
  if ($recordStream.Length -ne 64) {{ throw 'Fingerprint record size mismatch.' }}
  $recordBytes = New-Object byte[] 64
  if ($recordStream.Read($recordBytes, 0, 64) -ne 64) {{ throw 'Fingerprint record unreadable.' }}
  $recordHash = [Text.Encoding]::ASCII.GetString($recordBytes)
  if ($recordHash -cnotmatch '\\A[0-9a-f]{{64}}\\z') {{ throw 'Fingerprint record invalid.' }}
  if ($databaseHash -ne '' -and $recordHash -cne $databaseHash) {{ throw 'Database fingerprint mismatch.' }}
  if ([Security.Cryptography.CngKey]::Exists($keyName, $provider)) {{
    $key = [Security.Cryptography.CngKey]::Open($keyName, $provider, [Security.Cryptography.CngKeyOpenOptions]::Silent)
    try {{
      if ($key.KeyName -cne $keyName -or
          $key.Provider.Provider -cne $providerName -or
          $key.IsMachineKey -or
          $key.IsEphemeral -or
          $key.AlgorithmGroup.AlgorithmGroup -cne 'ECDSA' -or
          $key.KeyUsage -ne [Security.Cryptography.CngKeyUsages]::Signing -or
          $key.ExportPolicy -ne [Security.Cryptography.CngExportPolicies]::None) {{
        throw 'Dedicated key properties mismatch.'
      }}
      $curveBytes = $key.GetProperty('ECCCurveName', [Security.Cryptography.CngPropertyOptions]::None).GetValue()
      $curveName = [Text.Encoding]::Unicode.GetString($curveBytes).Trim([char]0)
      if ($curveName -cnotin @('nistP256', 'secP256r1')) {{ throw 'Dedicated key curve mismatch.' }}
      $blob = $key.Export([Security.Cryptography.CngKeyBlobFormat]::EccPublicBlob)
      if ($blob.Length -ne 72 -or
          [Text.Encoding]::ASCII.GetString($blob, 0, 4) -cne 'ECS1' -or
          [BitConverter]::ToUInt32($blob, 4) -ne 32) {{
        throw 'Dedicated key public blob mismatch.'
      }}
      $sha = [Security.Cryptography.SHA256]::Create()
      try {{ $actualHash = -join ($sha.ComputeHash($blob) | ForEach-Object {{ $_.ToString('x2') }}) }}
      finally {{ $sha.Dispose() }}
      if ($actualHash -cne $recordHash) {{ throw 'Dedicated key fingerprint mismatch.' }}
      $key.Delete()
    }} finally {{ $key.Dispose() }}
    if ([Security.Cryptography.CngKey]::Exists($keyName, $provider)) {{ throw 'Dedicated key still exists.' }}
    $status = 'TEST_KEY_REMOVED'
  }} else {{
    $status = 'TEST_KEY_ABSENT'
  }}
}} finally {{ $recordStream.Dispose() }}
$recordItemAfter = Get-Item -Force -LiteralPath $recordPath
if (($recordItemAfter.Attributes -band ([IO.FileAttributes]::Directory -bor [IO.FileAttributes]::ReparsePoint)) -ne 0 -or $recordItemAfter.Length -ne 64) {{ throw 'Fingerprint record changed.' }}
$recordOwnerAfter = (Get-Acl -LiteralPath $recordPath).GetOwner([Security.Principal.SecurityIdentifier]).Value
if ($recordOwnerAfter -cne $currentSid -or [IO.File]::ReadAllText($recordPath, [Text.Encoding]::ASCII) -cne $recordHash) {{ throw 'Fingerprint record changed.' }}
[IO.File]::Delete($recordPath)
if ([IO.File]::Exists($recordPath) -or [IO.Directory]::Exists($recordPath)) {{ throw 'Fingerprint record remains.' }}
Write-Output $status
"""


def windows_cleanup_wrapper(script):
    if "'@" in script:
        raise ValueError("専用試験 cleanup script を安全に包めません")
    return f"""
$ErrorActionPreference = 'Stop'
$cleanupSource = @'
{script}
'@
$tokens = $null
$parseErrors = $null
[void][System.Management.Automation.Language.Parser]::ParseInput(
  $cleanupSource, [ref]$tokens, [ref]$parseErrors)
if ($parseErrors.Count -ne 0) {{ exit 65 }}
Invoke-Expression $cleanupSource
"""


def invoke_windows_cleanup(session_name, database_hash=None):
    script = windows_cleanup_wrapper(windows_cleanup_script(session_name, database_hash))
    encoded = base64.b64encode(script.encode("utf-16le")).decode("ascii")
    environment = {
        key: os.environ[key]
        for key in ("PATH", "WSL_INTEROP", "WSL_DISTRO_NAME", "LANG")
        if key in os.environ
    }
    try:
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
            env=environment,
            capture_output=True,
            check=False,
        )
    except OSError:
        raise RuntimeError("Windows test key cleanup could not start") from None
    if result.returncode != 0:
        raise RuntimeError("Windows test key cleanup failed")
    status = re.fullmatch(
        rb"(TEST_KEY_REMOVED|TEST_KEY_ABSENT)(?:\r?\n)?", result.stdout
    )
    if status is None:
        raise RuntimeError("Windows test key cleanup did not return a recognized result")
    return status.group(1).decode("ascii")


def validate_empty_test_database(db_path):
    with closing(sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True)) as connection:
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        if tables != PUBLICATION_TABLES:
            raise ValueError("専用試験 database の table を確認できません")
        if any(
            connection.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone()
            for table in PUBLICATION_TABLES
        ):
            raise ValueError("空の専用試験 database を確認できません")


def validate_dummy_receiver(state_dir, require_empty=False):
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
    if require_empty:
        with closing(sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True)) as connection:
            if connection.execute("SELECT 1 FROM receipts LIMIT 1").fetchone():
                raise ValueError("空の専用試験 receiver を確認できません")


def directory_identity(metadata):
    return (
        metadata.st_dev,
        metadata.st_ino,
        metadata.st_uid,
        stat.S_IFMT(metadata.st_mode),
        stat.S_IMODE(metadata.st_mode),
    )


def file_identity(metadata):
    return directory_identity(metadata) + (
        metadata.st_size,
        metadata.st_mtime_ns,
        metadata.st_ctime_ns,
    )


def open_session_snapshot(state_dir):
    flags = os.O_RDONLY | os.O_DIRECTORY | getattr(os, "O_NOFOLLOW", 0)
    root_fd = os.open(TEST_SESSION_ROOT, flags)
    try:
        state_fd = os.open(state_dir.name, flags, dir_fd=root_fd)
        try:
            identity = directory_identity(os.fstat(state_fd))
            entries = {
                name: file_identity(os.stat(name, dir_fd=state_fd, follow_symlinks=False))
                for name in os.listdir(state_fd)
            }
            return root_fd, state_fd, identity, entries
        except BaseException:
            os.close(state_fd)
            raise
    except BaseException:
        os.close(root_fd)
        raise


def verify_session_snapshot(root_fd, state_fd, state_dir, identity, entries):
    try:
        path_identity = directory_identity(
            os.stat(state_dir.name, dir_fd=root_fd, follow_symlinks=False)
        )
        descriptor_identity = directory_identity(os.fstat(state_fd))
        current_entries = {
            name: file_identity(os.stat(name, dir_fd=state_fd, follow_symlinks=False))
            for name in os.listdir(state_fd)
        }
    except OSError as error:
        raise ValueError("専用試験 directory が削除中に変更されました") from error
    if (
        path_identity != identity
        or descriptor_identity != identity
        or current_entries != entries
    ):
        raise ValueError("専用試験 directory が削除中に変更されました")


def remove_session_files(root_fd, state_fd, state_dir, identity, entries):
    remaining = dict(entries)
    names = sorted(remaining, key=lambda name: name == "publication.sqlite3")
    for name in names:
        verify_session_snapshot(root_fd, state_fd, state_dir, identity, remaining)
        os.unlink(name, dir_fd=state_fd)
        del remaining[name]
    verify_session_snapshot(root_fd, state_fd, state_dir, identity, remaining)
    os.rmdir(state_dir.name, dir_fd=root_fd)


def remove_test_session(path):
    state_dir, db_path = validate_session_dir(path)
    root_fd, state_fd, identity, entries = open_session_snapshot(state_dir)
    try:
        verify_session_snapshot(root_fd, state_fd, state_dir, identity, entries)
        public_key_hash = registered_key_hash(db_path)
        if public_key_hash is None:
            validate_empty_test_database(db_path)
        validate_dummy_receiver(state_dir, require_empty=public_key_hash is None)
        verify_session_snapshot(root_fd, state_fd, state_dir, identity, entries)
    except Exception:
        os.close(state_fd)
        os.close(root_fd)
        raise
    try:
        status = invoke_windows_cleanup(state_dir.name, public_key_hash)
        verify_session_snapshot(root_fd, state_fd, state_dir, identity, entries)
        remove_session_files(root_fd, state_fd, state_dir, identity, entries)
        return status
    finally:
        os.close(state_fd)
        os.close(root_fd)


def validate_lost_session_path(path):
    state_dir = Path(path)
    root = TEST_SESSION_ROOT
    if (
        not state_dir.is_absolute()
        or state_dir.parent != root
        or not TEST_SESSION_NAME.fullmatch(state_dir.name)
    ):
        raise ValueError("専用試験 session の指定を確認できません")
    try:
        root_info = root.lstat()
    except FileNotFoundError:
        root_info = None
    if root_info is not None and (
        root.is_symlink()
        or not root.is_dir()
        or root_info.st_uid != os.getuid()
        or root_info.st_mode & 0o077
    ):
        raise ValueError("/tmp/codex の本人専用 directory を確認できません")
    try:
        state_dir.lstat()
    except FileNotFoundError:
        return state_dir
    raise ValueError("専用試験 state がまだ存在するため復旧 cleanup を中止しました")


def remove_test_session_after_wsl_reset(path):
    state_dir = validate_lost_session_path(path)
    return invoke_windows_cleanup(state_dir.name)


def main(arguments=None):
    arguments = sys.argv[1:] if arguments is None else arguments
    if len(arguments) != 2 or arguments[0] not in {
        "--remove-test-session",
        "--remove-test-session-after-wsl-reset",
    }:
        raise SystemExit(
            "使用方法: python3 tests/helpers/orca-publication-test-cleanup.py --remove-test-session <専用state-directory> | --remove-test-session-after-wsl-reset <消失した専用state-directory>"
        )
    try:
        if arguments[0] == "--remove-test-session":
            result = remove_test_session(arguments[1])
            message = (
                "一致した専用 Windows key と fingerprint record を削除し、ローカル試験状態を片付けました。"
                if result == "TEST_KEY_REMOVED"
                else "専用 Windows key と fingerprint record の不存在を確認し、ローカル試験状態を片付けました。"
            )
        else:
            result = remove_test_session_after_wsl_reset(arguments[1])
            message = (
                "一致した専用 Windows key と fingerprint record を削除しました。"
                if result == "TEST_KEY_REMOVED"
                else "指定 session の専用 Windows key と fingerprint record は見つかりませんでした。"
            )
    except (OSError, sqlite3.Error, ValueError, subprocess.SubprocessError, RuntimeError) as error:
        raise SystemExit(str(error)) from None
    print(f"専用試験鍵: {result}")
    print(message)


if __name__ == "__main__":
    main()
