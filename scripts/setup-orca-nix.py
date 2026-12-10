"""Orca の setup で、ホスト指定の Nix ローカルストアを Codex に渡す。"""

import json
import os
from pathlib import Path
import re
import stat
import subprocess
from tempfile import TemporaryDirectory
import tomllib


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


def main():
    store = os.environ.get(KEY, "")
    location = store.partition("?")[0]
    if location not in ("local", "local://") and not Path(location).is_absolute():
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
    updated = updated_config((original or b"").decode("utf-8"), store).encode("utf-8")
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
        raise SystemExit("Orca setup: .codex/config.toml の NIX_REMOTE を安全に更新できませんでした。") from None
