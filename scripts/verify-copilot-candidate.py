#!/usr/bin/env python3
"""Verify one official Copilot release and print its proposed Nix pin."""

import argparse
import base64
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.request import urlopen

from verification_env import ensure_scratch_root


PLATFORMS = {
    "x86_64-linux": "linux-x64",
    "aarch64-linux": "linux-arm64",
    "aarch64-darwin": "darwin-arm64",
}
REGISTRY = "https://registry.npmjs.org"
MATRIX = """
  let
    flake = builtins.getFlake ("path:" + builtins.getEnv "COPILOT_CANDIDATE_SOURCE");
  in builtins.mapAttrs (_: shells:
    let candidates = builtins.filter (p: (p.pname or "") == "copilot-cli")
      shells.default.nativeBuildInputs;
    in assert builtins.length candidates == 1;
      let package = builtins.head candidates;
      in { inherit (package) version drvPath; }
  ) flake.devShells
"""


def nix_output(*args, env=None):
    return subprocess.check_output(["nix", *args], env=env, text=True).strip()


def verified_hash(platform, version):
    package = f"copilot-{platform}"
    url = f"{REGISTRY}/@github/{package}/-/{package}-{version}.tgz"
    with urlopen(f"{REGISTRY}/@github%2F{package}/{version}", timeout=30) as response:
        metadata = json.load(response)
    distribution = metadata["dist"]
    integrity = distribution["integrity"]
    if (
        metadata["name"] != f"@github/{package}"
        or metadata["version"] != version
        or distribution["tarball"] != url
        or not integrity.startswith("sha512-")
        or len(base64.b64decode(integrity.removeprefix("sha512-"), validate=True)) != 64
    ):
        raise ValueError(f"{platform}: 公式 npm メタデータが配布予定の版と一致しません")
    nix_output(
        "store",
        "prefetch-file",
        "--hash-type",
        "sha512",
        "--expected-hash",
        integrity,
        url,
    )
    print(f"{platform}: 公式 npm SHA-512 照合済み", file=sys.stderr)
    return integrity


def verify_candidate(staging, pin):
    source = Path(__file__).resolve().parent.parent / "private_dot_config/nix-devshell"
    candidate = staging / "nix-devshell"
    shutil.copytree(
        source,
        candidate,
        ignore=shutil.ignore_patterns(".git", ".direnv", "result", "result-*"),
    )
    (candidate / "packages/copilot-cli.json").write_text(
        json.dumps(pin), encoding="utf-8"
    )
    env = dict(os.environ, COPILOT_CANDIDATE_SOURCE=str(candidate))
    matrix = json.loads(
        nix_output("eval", "--impure", "--json", "--expr", MATRIX, env=env)
    )
    if set(matrix) != set(PLATFORMS) or {p["version"] for p in matrix.values()} != {
        pin["version"]
    }:
        raise ValueError("対応3 system の Nix 評価で候補版が一致しません")
    print("3 system: Nix 評価済み", file=sys.stderr)

    host = nix_output("eval", "--impure", "--raw", "--expr", "builtins.currentSystem")
    output = nix_output(
        "build", "--no-link", "--print-out-paths", matrix[host]["drvPath"] + "^out"
    )
    home = staging / "copilot-home"
    home.mkdir()
    result = subprocess.check_output(
        [f"{output}/bin/copilot", "--version"],
        env={
            "PATH": os.defpath,
            "HOME": str(home),
            "COPILOT_HOME": str(home),
            "XDG_CACHE_HOME": str(home / ".cache"),
        },
        text=True,
    )
    if f"GitHub Copilot CLI {pin['version']}." not in result.splitlines():
        raise ValueError(f"{host}: 起動した Copilot が候補版と一致しません")
    print(f"{host}: {output}/bin/copilot ({pin['version']}) 起動済み", file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version", help="公式の安定版番号 (例 1.0.125)")
    version = parser.parse_args().version
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        parser.error("安定版を X.Y.Z で指定してください")

    try:
        scratch = ensure_scratch_root()
        pin = {
            "version": version,
            "hashes": {p: verified_hash(p, version) for p in PLATFORMS.values()},
        }
        with tempfile.TemporaryDirectory(
            prefix="copilot-candidate.", dir=scratch
        ) as working:
            verify_candidate(Path(working), pin)
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        print(f"候補の検証に失敗しました: {error}", file=sys.stderr)
        return 1
    print(json.dumps(pin, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
