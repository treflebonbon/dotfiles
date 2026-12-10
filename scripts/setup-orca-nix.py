"""Orca の setup で、ホストの Nix ローカルストアを Codex に渡す。"""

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
    for candidate in candidates:
        try:
            if tomllib.loads(candidate) == expected:
                return candidate
        except tomllib.TOMLDecodeError:
            continue
    raise ValueError("NIX_REMOTE の行だけを安全に変更できません。")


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


def dedicated_store():
    try:
        root = Path.home().resolve(strict=True) / ".local/share/nix/codex-dotfiles"
        store = root / "nix/store"
        database = root / "nix/var/nix/db/db.sqlite"
        info = root.lstat()
        if (
            stat.S_ISDIR(info.st_mode)
            and info.st_uid == os.getuid()
            and stat.S_IMODE(info.st_mode) == 0o700
            and store.resolve(strict=True) == store
            and store.is_dir()
            and database.resolve(strict=True) == database
            and database.is_file()
        ):
            return root
    except (OSError, RuntimeError):
        return None


def with_store_permission(original, root):
    expected = tomllib.loads(original)
    rules = expected.setdefault("permissions", {}).setdefault("dotfiles", {}).setdefault("filesystem", {})
    registered = False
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
        registered = registered or base == root
    if registered:
        return original

    rules[str(root)] = {".": "write"}
    newline = "\r\n" if "\r\n" in original else "\n"
    updated = original + newline + newline.join((
        f'[permissions."dotfiles".filesystem.{json.dumps(str(root), ensure_ascii=False)}]',
        '"." = "write"',
        "",
    ))
    if tomllib.loads(updated) != expected:
        raise ValueError("専用ストアの書き込み許可だけを安全に追加できません。")
    return updated


def main():
    store = os.environ.get(KEY, "")
    location = store.partition("?")[0]
    if store and location not in ("local", "local://") and not Path(location).is_absolute():
        return
    root = dedicated_store() if sys.platform == "linux" else None
    if not store and root is None:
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
    uri = f"local?root={quote(str(root))}" if root is not None else None
    if not store:
        settings = tomllib.loads(text).get("shell_environment_policy", {}).get("set", {})
        if KEY in settings and settings[KEY] != uri:
            return
        store = uri
    text = updated_config(text, store)
    if root is not None and store == uri:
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
        main()
    except (OSError, ValueError, AttributeError):
        raise SystemExit("Orca setup: .codex/config.toml のストア設定を安全に更新できませんでした。") from None
