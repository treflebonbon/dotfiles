"""検証コマンドを、一時 HOME と通常 HOME への書込み境界の内側で実行する。"""

import argparse
import atexit
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from urllib.parse import unquote_to_bytes


SCRATCH_ROOT = Path("/tmp/codex")


def ensure_scratch_root() -> Path:
    SCRATCH_ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    metadata = SCRATCH_ROOT.stat(follow_symlinks=False)
    if (
        SCRATCH_ROOT.is_symlink()
        or not stat.S_ISDIR(metadata.st_mode)
        or metadata.st_uid != os.getuid()
        or metadata.st_mode & 0o077
    ):
        raise ValueError("/tmp/codex は本人所有の private directory が必要です")
    return SCRATCH_ROOT


def new_runtime(prefix: str) -> Path:
    return Path(tempfile.mkdtemp(prefix=prefix, dir=ensure_scratch_root()))


def write_json(path: Path, value) -> None:
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as output:
        json.dump(value, output, ensure_ascii=False, indent=2)
        output.write("\n")
        output.flush()
        os.fsync(output.fileno())
        temporary = output.name
    os.replace(temporary, path)


def _git_environment() -> dict[str, str]:
    # Nix 前の bootstrap なので公開 package を import せず、固定版との同一性をテストする。
    return {
        key: value for key, value in os.environ.items() if not key.startswith("GIT_")
    }


def _browser_ownership_dir() -> str:
    return os.environ.get("BROWSER_OWNERSHIP_DIR") or str(
        Path(os.environ.get("XDG_RUNTIME_DIR") or os.environ.get("TMPDIR") or "/tmp")
        / "browser-ownership"
    )


def dedicated_store(home: Path) -> Path | None:
    try:
        root = home.resolve(strict=True) / ".local/share/nix/codex-dotfiles"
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


def selects_dedicated_store(store: str | None, root: Path) -> bool:
    if not isinstance(store, str):
        return False
    location, _, query = store.partition("?")
    key, _, value = query.partition("=")
    # 追加オプションでストアの配置が変わるため、root だけを指定する URI に限る。
    return (
        location in ("local", "local://")
        and not re.search(r"[&#]|%(?![0-9A-Fa-f]{2})", query)
        and unquote_to_bytes(key) == b"root"
        and Path(os.fsdecode(unquote_to_bytes(value))) == root
    )


def managed_browser_ownership(protected: tuple[Path, ...]) -> Path:
    # 共通記録だけを書込み可能にするため、作成や chmod の前に専用 directory か確かめる。
    # 相対指定は検査時の cwd と chdir 後の consumer で別 directory を指すため拒否する。
    configured = _browser_ownership_dir()
    # symlink の後の .. を検査前の正規化で消さない。
    ownership = Path(configured)
    try:
        metadata = ownership.stat(follow_symlinks=False)
        resolved = ownership.resolve(strict=True)
    except OSError:
        metadata = resolved = None
    if (
        not os.path.isabs(configured)
        or metadata is None
        or resolved != ownership
        or ownership.name != "browser-ownership"
        or not stat.S_ISDIR(metadata.st_mode)
        or metadata.st_uid != os.getuid()
        or stat.S_IMODE(metadata.st_mode) != 0o700
        or any(ownership == path or ownership in path.parents for path in protected)
    ):
        raise ValueError(
            "--managed-browser の BROWSER_OWNERSHIP_DIR は、絶対 path で本人所有・mode 700 の"
            f"既存 browser-ownership directory（symlink 不可）が必要です: {ownership}"
        )
    return ownership


def create_environment(runtime: Path) -> dict[str, str]:
    environment = _git_environment()
    environment["BROWSER_OWNERSHIP_DIR"] = _browser_ownership_dir()
    for key, name in (
        ("HOME", "home"),
        ("XDG_CONFIG_HOME", "config"),
        ("XDG_DATA_HOME", "data"),
        ("XDG_RUNTIME_DIR", "runtime"),
        ("XDG_CACHE_HOME", "cache"),
        ("XDG_STATE_HOME", "state"),
        ("TMPDIR", "tmp"),
    ):
        path = runtime / name
        path.mkdir(mode=0o700)
        environment[key] = str(path)
        atexit.register(shutil.rmtree, path, ignore_errors=True)
    for key in (
        "CODEX_HOME",
        "CLAUDE_CONFIG_DIR",
        "CLAUDE_CODE_PLUGIN_CACHE_DIR",
        "FORCE_COLOR",
    ):
        environment.pop(key, None)
    return environment


def sandbox_prefix(
    source: Path,
    runtime: Path,
    original_home: Path,
    *,
    read_only: Path | None = None,
    managed_browser: bool = False,
    allow_dedicated_store_write: bool = False,
) -> list[str]:
    if sys.platform != "linux":
        raise ValueError("書込み保護付き検証は Linux / WSL2 が必要です")
    launcher = shutil.which("bwrap")
    if not launcher:
        raise ValueError("書込み保護に必要な bwrap がありません")
    bwrap = str(Path(launcher).resolve(strict=True))
    if Path(bwrap).parts[:3] != ("/", "nix", "store"):
        raise ValueError("Nix store の bwrap が必要です")
    scratch = SCRATCH_ROOT.resolve(strict=True)
    metadata = SCRATCH_ROOT.stat(follow_symlinks=False)
    if (
        SCRATCH_ROOT.is_symlink()
        or not stat.S_ISDIR(metadata.st_mode)
        or metadata.st_uid != os.getuid()
        or metadata.st_mode & 0o077
        or not runtime.resolve(strict=True).is_relative_to(scratch)
    ):
        raise ValueError("検証用の一時領域が不正です")
    source = source.resolve(strict=True)
    original_home = original_home.resolve(strict=True)
    git_env = _git_environment()
    git_env.update(
        GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0"
    )
    paths = subprocess.check_output(
        [
            "git",
            "rev-parse",
            "--path-format=absolute",
            "--show-toplevel",
            "--git-dir",
            "--git-common-dir",
        ],
        cwd=source,
        env=git_env,
        text=True,
    ).splitlines()
    if len(paths) != 3:
        raise ValueError("task worktree の Git metadata を解決できません")
    top, git_dir, common = (Path(path).resolve(strict=True) for path in paths)
    if (
        top != source
        or not (source / ".git").is_file()
        or git_dir.parent != common / "worktrees"
        or Path((git_dir / "gitdir").read_text().strip()).resolve(strict=True)
        != source / ".git"
    ):
        raise ValueError("検証は linked task worktree から実行してください")
    writable = (source, common, git_dir)
    if allow_dedicated_store_write:
        root = dedicated_store(original_home)
        if root is not None and selects_dedicated_store(os.environ.get("NIX_REMOTE"), root):
            writable += (root,)
    if any(path == original_home or path in original_home.parents for path in writable):
        raise ValueError("通常 HOME 全体への書込みは許可できません")
    if read_only is not None:
        read_only = read_only.resolve(strict=True)
        if any(path.is_relative_to(read_only) for path in (*writable, runtime)):
            raise ValueError("読み取り専用入力が必須の書込み先を覆っています")
    ownership = Path(os.path.abspath(_browser_ownership_dir()))
    if ownership == Path("/tmp"):
        raise ValueError("BROWSER_OWNERSHIP_DIR に /tmp 全体は指定できません")
    if managed_browser:
        ownership = managed_browser_ownership(
            (original_home, scratch, runtime.resolve(strict=True), *writable)
        )
    # 所有権記録の caller PID はホストの /proc で照合されるため、明示モードはホストの PID namespace を使う。
    pid_namespace = [] if managed_browser else ["--unshare-pid"]
    procfs = [] if managed_browser else ["--proc", "/proc"]
    prefix = [
        bwrap,
        "--unshare-user",
        *pid_namespace,
        "--unshare-ipc",
        "--unshare-uts",
        "--die-with-parent",
        "--new-session",
        "--cap-drop",
        "ALL",
        "--ro-bind",
        "/",
        "/",
        "--tmpfs",
        "/tmp",
    ]
    prefix.extend(["--dev", "/dev", *procfs, "--bind", str(scratch), str(scratch)])
    # /tmp を固定利用する CLI へ private 領域を与え、既存の所有権記録は隠さない。
    if (
        not managed_browser
        and ownership.is_relative_to("/tmp")
        and not ownership.is_relative_to(scratch)
    ):
        prefix.extend(["--ro-bind-try", str(ownership), str(ownership)])
    prefix.extend(
        [
            "--ro-bind",
            str(original_home),
            str(original_home),
        ]
    )
    for path in writable:
        prefix.extend(["--bind", str(path), str(path)])
    if managed_browser:
        prefix.extend(["--bind", str(ownership), str(ownership)])
    if read_only is not None:
        prefix.extend(["--ro-bind", str(read_only), str(read_only)])
    prefix.extend(["--chdir", str(source), "--"])
    (runtime / "boundary.json").write_text(
        json.dumps(
            {
                "source": str(source),
                "original_home": str(original_home),
                "writable_paths": [str(path) for path in writable],
                "scratch": str(scratch),
                "private_tmp": "/tmp",
                "read_only_input": str(read_only) if read_only is not None else None,
                "protection": "read-only-host-filesystem",
                "managed_browser_ownership": str(ownership) if managed_browser else None,
                "pid_namespace": "host" if managed_browser else "private",
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n"
    )
    return prefix


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--managed-browser",
        action="store_true",
        help="共通の Managed Chrome 所有権記録だけを書込み可能にし、ホストの PID namespace を使う",
    )
    parser.add_argument("source", type=Path)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        parser.error("-- の後に検証コマンドを指定してください")
    runtime = new_runtime("verification-env.")
    print(f"検証ログ: {runtime}", file=sys.stderr, flush=True)
    try:
        prefix = sandbox_prefix(
            args.source,
            runtime,
            Path(os.environ["HOME"]),
            managed_browser=args.managed_browser,
        )
        environment = create_environment(runtime)
        result = subprocess.run([*prefix, *command], env=environment)
        status = (
            result.returncode if result.returncode >= 0 else 128 - result.returncode
        )
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"検証環境の起動を拒否しました: {error}", file=sys.stderr)
        status = 1
    (runtime / "exit-code").write_text(f"{status}\n")
    return status


if __name__ == "__main__":
    raise SystemExit(main())
