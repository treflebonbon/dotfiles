"""Orca の setup で、Codex の Nix ローカルストアを準備する。"""

import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
import tomllib
from urllib.parse import quote

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from verification_env import dedicated_store, selects_dedicated_store

SECTION = "shell_environment_policy.set"
KEY = "NIX_REMOTE"
BASIC_STRING = r'"(?:[^"\\\r\n]|\\.)*"'
LITERAL_STRING = r"'[^'\r\n]*'"
SECTION_HEADER = re.compile(
    r"^[ \t]*\[[ \t]*shell_environment_policy[ \t]*\.[ \t]*set[ \t]*\]"
    r"[ \t]*(?:#[^\r\n]*)?(?=\r?$)",
    re.MULTILINE,
)


def updated_config(original, store):
    expected = tomllib.loads(original)
    settings = expected.setdefault("shell_environment_policy", {}).setdefault("set", {})
    if settings.get(KEY) == store:
        return original
    replacement = json.dumps(store, ensure_ascii=False)
    newline = "\r\n" if "\r\n" in original else "\n"

    candidates = []
    if KEY in settings:
        assignment = re.compile(
            rf"""^[ \t]*(?:{KEY}|"{KEY}"|'{KEY}')[ \t]*=[ \t]*"""
            rf"(?P<value>{BASIC_STRING}|{LITERAL_STRING})(?=[ \t]*(?:#|\r?$))",
            re.MULTILINE,
        )
        for match in assignment.finditer(original):
            start, end = match.span("value")
            candidates.append(original[:start] + replacement + original[end:])
    else:
        assignment = f"{KEY} = {replacement}"
        for match in SECTION_HEADER.finditer(original):
            end = match.end()
            candidates.append(original[:end] + newline + assignment + original[end:])
        separator = newline if original and not original.endswith(newline) else ""
        candidates.append(original + separator + f"[{SECTION}]{newline}{assignment}{newline}")

    settings[KEY] = store
    # shortcut: 通常のテーブルと1行の文字列を扱う。別形式が必要になったら TOML 編集ライブラリを使う。
    return matching_config(candidates, expected, "NIX_REMOTE の行だけを安全に変更できません。")


def matching_config(candidates, expected, error):
    for candidate in candidates:
        try:
            if tomllib.loads(candidate) == expected:
                return candidate
        except tomllib.TOMLDecodeError:
            continue
    raise ValueError(error)


def read_config(path):
    try:
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as source:
            info = os.fstat(source.fileno())
            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_nlink != 1
                or info.st_uid != os.getuid()
            ):
                raise ValueError(".codex/config.toml は本人所有の通常ファイルが必要です。")
            return source.read(), stat.S_IMODE(info.st_mode)
    except FileNotFoundError:
        return None, 0o600


def with_store_permission(original, root):
    expected = tomllib.loads(original)
    if expected.get("default_permissions", "orca-nix") != "orca-nix":
        return original
    profiles = expected.setdefault("permissions", {})
    # 旧 setup が使った dotfiles の明示拒否は移行時にも尊重する。
    rules = profiles.get("dotfiles", {}).get("filesystem", {})
    for path, access in rules.items():
        base = Path(os.path.expanduser(path))
        # 管理プロファイルの :root は既定の拒否として使う。
        if not base.is_absolute():
            continue
        base = Path(os.path.realpath(base))
        scoped = access if isinstance(access, dict) else {".": access}
        if any(
            mode == "deny" and root.is_relative_to(Path(os.path.realpath(base / subpath)))
            for subpath, mode in scoped.items()
        ) or (base == root and scoped.get(".") != "write"):
            raise ValueError("専用ストアの既存の権限設定と衝突します。")
    profile = {"extends": ":workspace", "filesystem": {str(root): {".": "write"}}}
    newline = "\r\n" if "\r\n" in original else "\n"
    updated = original
    path = json.dumps(str(root), ensure_ascii=False)
    if "orca-nix" in profiles or "default_permissions" in expected:
        if profiles.get("orca-nix") != profile or expected.get("default_permissions") != "orca-nix":
            raise ValueError("既存の orca-nix 設定と衝突します。")
    else:
        expected["default_permissions"] = "orca-nix"
        profiles["orca-nix"] = profile
        updated = 'default_permissions = "orca-nix"' + newline + original + newline + newline.join((
            '[permissions.orca-nix]',
            'extends = ":workspace"',
            f'[permissions.orca-nix.filesystem.{path}]',
            '"." = "write"',
            "",
        ))

    # Orca Auto が workspace-write を明示すると、名前付きプロファイルは選択されない。
    sandbox = expected.get("sandbox_workspace_write")
    if sandbox is None:
        updated += newline + "[sandbox_workspace_write]" + newline
        sandbox = expected["sandbox_workspace_write"] = {}
    if not isinstance(sandbox, dict):
        raise ValueError("sandbox_workspace_write がテーブルではありません。")
    roots = sandbox.get("writable_roots", [])
    if not isinstance(roots, list) or not all(isinstance(item, str) for item in roots):
        raise ValueError("writable_roots がパスの配列ではありません。")
    candidates = []
    if "writable_roots" not in sandbox:
        assignment = f"writable_roots = [{path}]"
        key = r"""(?:sandbox_workspace_write|"sandbox_workspace_write"|'sandbox_workspace_write')"""
        header = rf"(?m)^[ \t]*\[[ \t]*{key}[ \t]*\][ \t]*(?:#[^\r\n]*)?(?=\r?$)"
        for match in re.finditer(header, updated):
            end = match.end()
            candidates.append(updated[:end] + newline + assignment + updated[end:])
        for match in re.finditer(rf"(?m)^[ \t]*{key}[ \t]*=[ \t]*\{{[ \t]*", updated):
            end = match.end()
            separator = ", " if sandbox else ""
            candidates.append(updated[:end] + assignment + separator + updated[end:])
        candidates.append(f"sandbox_workspace_write.{assignment}" + newline + updated)
        sandbox["writable_roots"] = [str(root)]
    elif str(root) not in roots:
        for match in re.finditer(r"(?m)(?:^|[.{,])[ \t]*writable_roots[ \t]*=[ \t]*\[", updated):
            end = match.end()
            candidates.append(updated[:end] + path + ("," if roots else "") + updated[end:])
        roots.insert(0, str(root))
    else:
        candidates.append(updated)
    return matching_config(candidates, expected, "専用ストアの書き込み許可だけを安全に追加できません。")


def configure_nix_store():
    explicit_store = os.environ.get(KEY, "")
    location = explicit_store.partition("?")[0]
    if explicit_store and location not in ("local", "local://") and not Path(location).is_absolute():
        return
    root = dedicated_store(Path.home()) if sys.platform == "linux" else None
    if not explicit_store and root is None:
        return

    path = Path(".codex/config.toml")
    if subprocess.run(
        ["git", "check-ignore", "-q", "--", str(path)], check=False
    ).returncode != 0:
        raise ValueError(".codex/config.toml が Git の無視対象であることを確認できません。")

    path.parent.mkdir(mode=0o700, exist_ok=True)
    folder = path.parent.lstat()
    if not stat.S_ISDIR(folder.st_mode) or folder.st_uid != os.getuid():
        raise ValueError(".codex は本人所有の通常ディレクトリが必要です。")
    previous = read_config(path)
    original, mode = previous
    text = (original or b"").decode("utf-8")
    store = explicit_store
    if not store:
        settings = tomllib.loads(text).get("shell_environment_policy", {}).get("set", {})
        store = settings.get(KEY, f"local?root={quote(str(root))}")
    use_dedicated_store = root is not None and selects_dedicated_store(store, root)
    if not explicit_store and not use_dedicated_store:
        return
    text = updated_config(text, store)
    if use_dedicated_store:
        text = with_store_permission(text, root)
    updated = text.encode("utf-8")
    if updated == original:
        return

    with TemporaryDirectory(dir=path.parent, prefix=".orca-nix-") as staging:
        candidate = Path(staging) / path.name
        candidate.write_bytes(updated)
        candidate.chmod(mode)
        if read_config(path) != previous:
            raise ValueError("処理中に .codex/config.toml が更新されました。")
        candidate.replace(path)


if __name__ == "__main__":
    try:
        configure_nix_store()
    except (OSError, ValueError, AttributeError):
        raise SystemExit("Orca setup: .codex/config.toml のストア設定を安全に更新できませんでした。") from None
