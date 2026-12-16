#!/usr/bin/env python3
"""Compile Windows clients and parse a synthetic candidate without opening a key."""

import base64
import os
from pathlib import Path
import shutil
import subprocess


ROOT = Path(__file__).resolve().parents[2]
SCRATCH = Path("/tmp/codex")


def windows_path(path):
    result = subprocess.run(
        ["wslpath", "-w", str(path)], capture_output=True, text=True, check=True
    )
    return result.stdout.rstrip("\n")


def main():
    if "microsoft" not in os.uname().release.lower():
        raise SystemExit("この build 確認は WSL2 専用です。")
    metadata = SCRATCH.lstat()
    if SCRATCH.is_symlink() or not SCRATCH.is_dir() or metadata.st_uid != os.getuid() or metadata.st_mode & 0o077:
        raise SystemExit("/tmp/codex は本人専用 directory である必要があります。")
    temp_dir = Path(subprocess.run(
        ["mktemp", "-d", str(SCRATCH / "orca-publication-build.XXXXXX")],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip())
    if temp_dir.parent != SCRATCH or temp_dir.is_symlink() or temp_dir.stat().st_uid != os.getuid():
        raise SystemExit("Windows build 用 temporary directory を確認できません。")
    try:
        values = [
            windows_path(ROOT / "private_dot_local/share/orca-publication/WindowsClient.cs"),
            windows_path(ROOT / "private_dot_local/share/orca-publication/WindowsBoundaryPeer.cs"),
            windows_path(ROOT / "tests/helpers/orca-publication-candidate-display-test.cs"),
            windows_path(temp_dir / "OrcaPublication.exe"),
            windows_path(temp_dir / "OrcaPublicationPeer.exe"),
            windows_path(temp_dir / "OrcaPublicationCandidateDisplayTest.exe"),
            windows_path(temp_dir),
        ]
        encoded_values = [
            base64.b64encode(value.encode("utf-8")).decode("ascii") for value in values
        ]
        script = f"""
$ErrorActionPreference = 'Stop'
$values = @({', '.join("[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('" + value + "'))" for value in encoded_values)})
$source, $peerSource, $candidateTestSource, $executable, $peerExecutable, $candidateTestExecutable, $tempDir = $values
$env:TEMP = $tempDir
$env:TMP = $tempDir
$compiler = @(
  "$env:WINDIR\\Microsoft.NET\\Framework64\\v4.0.30319\\csc.exe",
  "$env:WINDIR\\Microsoft.NET\\Framework\\v4.0.30319\\csc.exe"
) | Where-Object {{ Test-Path -LiteralPath $_ }} | Select-Object -First 1
if (-not $compiler) {{ throw 'Windows .NET Framework C# compiler is unavailable.' }}
& $compiler /nologo /codepage:65001 /target:winexe /out:$executable /r:System.Core.dll /r:System.Windows.Forms.dll /r:System.Drawing.dll /r:System.Web.Extensions.dll $source
if ($LASTEXITCODE -ne 0) {{ exit $LASTEXITCODE }}
& $compiler /nologo /codepage:65001 /target:exe /out:$peerExecutable /r:System.Core.dll $peerSource
if ($LASTEXITCODE -ne 0) {{ exit $LASTEXITCODE }}
& $compiler /nologo /codepage:65001 /target:exe /main:OrcaPublication.CandidateDisplayTest /out:$candidateTestExecutable /r:System.Core.dll /r:System.Windows.Forms.dll /r:System.Drawing.dll /r:System.Web.Extensions.dll $source $candidateTestSource
if ($LASTEXITCODE -ne 0) {{ exit $LASTEXITCODE }}
& $candidateTestExecutable
if ($LASTEXITCODE -ne 0) {{ exit $LASTEXITCODE }}
Write-Output 'WINDOWS_CLIENT_BUILD_OK'
"""
        encoded_script = base64.b64encode(script.encode("utf-16le")).decode("ascii")
        environment = {
            key: os.environ[key]
            for key in ("PATH", "WSL_INTEROP", "WSL_DISTRO_NAME", "LANG")
            if key in os.environ
        }
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded_script],
            env=environment,
            capture_output=True,
        )
        output = (result.stdout + result.stderr).decode("utf-8", errors="replace")
        for line in output.splitlines():
            if not line.startswith(("#< CLIXML", "<Objs ")):
                print(line)
        if result.returncode != 0:
            raise SystemExit("Windows build or synthetic candidate display check failed.")
        if any(
            not (temp_dir / name).is_file()
            for name in (
                "OrcaPublication.exe",
                "OrcaPublicationPeer.exe",
                "OrcaPublicationCandidateDisplayTest.exe",
            )
        ):
            raise RuntimeError("Windows compiler did not produce all executables")
    finally:
        if (
            temp_dir.parent == SCRATCH
            and not temp_dir.is_symlink()
            and temp_dir.is_dir()
            and temp_dir.stat().st_uid == os.getuid()
        ):
            shutil.rmtree(temp_dir)


if __name__ == "__main__":
    main()
