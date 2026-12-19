"""受入済み dotfiles source から指定変更を commit して検証する。"""

import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

REPOSITORY = "treflebonbon/dotfiles"
ORIGIN = "https://github.com/treflebonbon/dotfiles"
HEX40 = re.compile(r"[0-9a-f]{40}\Z")
HEX64 = re.compile(r"[0-9a-f]{64}\Z")
MODES = {"100644", "100755", "120000", "000000"}
SENSITIVE_PATHS = {".gitattributes", ".gitmodules"}
UNSET = object()
LEFTHOOK_HOOK_DIGESTS = {
    "pre-commit": "33803ab2d5e1636ac85ca03bd7e6741d994dd76c19a9d883baa899076ea44488",
    "commit-msg": "92e11c939e48a73dc6a8144d1e3217f383333f4befaf2f6f668078ac623a6d6d",
    "pre-push": "f2c830ba604cf63eba8fddcf08b6848b63cb34a33dd2c8a3aae374dbec5212eb",
}
# Pin the generated wrappers; only the per-host Nix store hash varies.
LEFTHOOK_STORE_PATH = re.compile(rb"/nix/store/[0-9a-z]{32}-lefthook-[0-9.]+/bin/lefthook")
VERIFICATION_STARTUP_PATHS = (
    "flake.nix",
    "flake.lock",
    "lefthook.yml",
    "package.json",
    "bun.lock",
    "bun.lockb",
    "private_dot_config/nix-devshell/flake.nix",
    "private_dot_config/nix-devshell/flake.lock",
    "private_dot_config/nix-devshell/skills-plugin.json",
    "scripts/pre-push.sh",
    "scripts/runtime_test_checks.py",
    "scripts/scratch-tmpdir.sh",
    "scripts/test-docs.sh",
    "scripts/test.sh",
    "scripts/verification_env.py",
    "scripts/verify-ai-tools.py",
)


def safe_environment(*, verification=False):
    environment = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("GIT_")
        and key not in {"GH_CONFIG_DIR", "GH_TOKEN", "GITHUB_TOKEN"}
        and not key.startswith("LEFTHOOK")
    }
    environment.update(
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_CONFIG_NOSYSTEM="1",
        GIT_OPTIONAL_LOCKS="0",
        GIT_TERMINAL_PROMPT="0",
        GIT_CONFIG_COUNT="4",
        GIT_CONFIG_KEY_0="credential.helper",
        GIT_CONFIG_VALUE_0="",
        GIT_CONFIG_KEY_1="credential.https://github.com.helper",
        GIT_CONFIG_VALUE_1="",
        GIT_CONFIG_KEY_2="core.attributesFile",
        GIT_CONFIG_VALUE_2=os.devnull,
        GIT_CONFIG_KEY_3="core.autocrlf",
        GIT_CONFIG_VALUE_3="false",
        GIT_ATTR_NOSYSTEM="1",
    )
    if verification:
        for key in ("GH_CONFIG_DIR", "GH_TOKEN", "GITHUB_TOKEN"):
            environment.pop(key, None)
    return environment


def git(root, *arguments, capture=True):
    try:
        result = subprocess.run(
            [
                "git",
                "-c",
                "core.fsmonitor=false",
                "-c",
                "core.attributesFile=/dev/null",
                "-c",
                "core.autocrlf=false",
                "-c",
                "diff.external=",
                *arguments,
            ],
            cwd=root,
            env=safe_environment(),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE if capture else None,
            stderr=subprocess.PIPE if capture else None,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError) as error:
        raise ValueError(f"Git 照合に失敗しました: {arguments[0]}") from error
    return result.stdout.decode("utf-8", "surrogateescape").strip() if capture else ""


def parse_manifest(stream, *, require_body=False):
    try:
        raw = stream.read()
        value = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("manifest は UTF-8 JSON が必要です") from error
    expected_keys = {"changes", "body"} if require_body else {"changes"}
    if not isinstance(value, dict) or set(value) != expected_keys:
        raise ValueError("manifest の形式が不正です")
    body = value.get("body")
    if require_body and (
        not isinstance(body, str)
        or "\x00" in body
        or not _is_utf8(body)
    ):
        raise ValueError("manifest の body は NUL を含まない UTF-8 文字列が必要です")
    changes = value["changes"]
    parsed = parse_changes(changes)
    return (body, parsed) if require_body else parsed


def parse_changes(changes, *, allow_empty=False):
    if not isinstance(changes, list) or not changes:
        if not (allow_empty and changes == []):
            raise ValueError("manifest に変更が必要です")
    parsed = {}
    for change in changes:
        if not isinstance(change, dict) or set(change) != {"path", "mode", "sha256"}:
            raise ValueError("manifest の変更項目が不正です")
        path, mode, digest = change["path"], change["mode"], change["sha256"]
        try:
            path.encode("utf-8")
        except (AttributeError, UnicodeEncodeError) as error:
            raise ValueError("manifest の path は UTF-8 が必要です") from error
        if (
            not isinstance(path, str)
            or not path
            or "\x00" in path
            or "\\" in path
            or any(ord(character) < 32 or ord(character) == 127 for character in path)
            or PurePosixPath(path).is_absolute()
            or any(part in ("", ".", "..") for part in path.split("/"))
            or path == ".git"
            or path.startswith(".git/")
            or not isinstance(mode, str)
            or mode not in MODES
            or (mode == "000000" and digest is not None)
            or (mode != "000000" and (not isinstance(digest, str) or not HEX64.fullmatch(digest)))
            or path in parsed
        ):
            raise ValueError("manifest の path・mode・sha256 が不正です")
        parsed[path] = {"mode": mode, "sha256": digest}
    return parsed


def _is_utf8(value):
    try:
        value.encode("utf-8")
        return True
    except UnicodeEncodeError:
        return False


def parse_review_manifest(stream):
    try:
        value = json.loads(stream.read())
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("review manifest は UTF-8 JSON が必要です") from error
    if not isinstance(value, dict) or set(value) != {"changes", "threads"}:
        raise ValueError("review manifest の形式が不正です")
    changes = parse_changes(value["changes"], allow_empty=True)
    threads = value["threads"]
    if not isinstance(threads, list) or not threads:
        raise ValueError("review manifest に thread が必要です")
    parsed = []
    seen = set()
    for thread in threads:
        if not isinstance(thread, dict) or not isinstance(thread.get("thread_id"), str):
            raise ValueError("review manifest の thread が不正です")
        thread_id = thread["thread_id"]
        if not thread_id or any(
            character.isspace() or ord(character) < 32 or ord(character) == 127
            for character in thread_id
        ):
            raise ValueError("review manifest の thread_id が不正です")
        try:
            thread_id.encode("utf-8")
        except UnicodeEncodeError as error:
            raise ValueError("review manifest の thread_id は UTF-8 が必要です") from error
        if thread_id in seen:
            raise ValueError("review manifest に重複した thread があります")
        seen.add(thread_id)
        kind = thread.get("kind")
        fields = {
            "fix": {"thread_id", "kind", "summary", "verification"},
            "explanation-only": {"thread_id", "kind", "answer", "evidence"},
        }.get(kind)
        if fields is None or set(thread) != fields:
            raise ValueError("review manifest の thread kind または項目が不正です")
        for name in fields - {"thread_id", "kind"}:
            content = thread[name]
            if not isinstance(content, str) or not content.strip() or "\x00" in content or not _is_utf8(content):
                raise ValueError(f"review thread の {name} は空でない UTF-8 文字列が必要です")
        separator = "\n\n確認:" if kind == "fix" else "\n\n根拠:"
        content_name = "summary" if kind == "fix" else "answer"
        if separator in thread[content_name]:
            raise ValueError(f"review thread の {content_name} に返信区切りを含められません")
        parsed.append(thread)
    has_fix = any(thread["kind"] == "fix" for thread in parsed)
    if has_fix != bool(changes):
        raise ValueError("review の fix thread と changes を一致させてください")
    return parsed, changes


def source_root():
    script = Path(__file__)
    resolved = script.resolve(strict=True)
    root = resolved.parents[1]
    if not root.is_dir() or script.is_symlink():
        raise ValueError("配備元の物理 source path が不正です")
    return root


def validate_deployed_source(root):
    try:
        output = subprocess.run(
            ["chezmoi", "source-path"],
            cwd=root,
            env=safe_environment(),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            check=True,
            timeout=30,
        ).stdout.strip()
        deployed = Path(output).resolve(strict=True)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        raise ValueError("chezmoi source-path を確認できません") from error
    if deployed != root.resolve(strict=True):
        raise ValueError("CLI の物理 path が配備元 source と一致しません")


def repository_identity(root):
    top = Path(git(root, "rev-parse", "--show-toplevel")).resolve(strict=True)
    if top != root.resolve(strict=True):
        raise ValueError("物理 repository root が一致しません")
    validate_git_state(root)
    branch = git(root, "branch", "--show-current")
    origin = git(root, "remote", "get-url", "origin").removesuffix(".git").casefold()
    head = git(root, "rev-parse", "HEAD")
    if branch != "main" or origin != ORIGIN.casefold():
        raise ValueError("配備元は指定 repository の main branch が必要です")
    if git(root, "rev-parse", "refs/remotes/origin/main") != head:
        raise ValueError("配備元 main は受入済み origin/main と一致しません")
    if git(root, "status", "--porcelain=v1", "-z", "--untracked-files=all"):
        raise ValueError("配備元 source にローカル変更があります")
    return {"root": root, "head": head}


def local_git_config_keys(root):
    try:
        result = subprocess.run(
            ["git", "config", "--local", "--name-only", "--list", "-z"],
            cwd=root,
            env=safe_environment(),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise ValueError("local Git 設定を照合できません") from error
    try:
        return {item.decode("utf-8").casefold() for item in result.stdout.split(b"\0") if item}
    except UnicodeDecodeError as error:
        raise ValueError("local Git 設定名を照合できません") from error


def check_hidden_index_flags(root):
    try:
        result = subprocess.run(
            ["git", "-c", "core.fsmonitor=false", "ls-files", "-v", "-z"],
            cwd=root,
            env=safe_environment(),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise ValueError("Git index flag を照合できません") from error
    for entry in result.stdout.split(b"\0"):
        if entry[:1] == b"S" or entry[:1].islower():
            raise ValueError("assume-unchanged / skip-worktree の Git index flag を解除してください")


def validate_git_hooks(root):
    hooks = Path(git(root, "rev-parse", "--path-format=absolute", "--git-path", "hooks"))
    try:
        metadata = hooks.lstat()
    except FileNotFoundError:
        return
    if not stat.S_ISDIR(metadata.st_mode) or metadata.st_uid != os.getuid():
        raise ValueError("Git hooks directory が本人所有の通常 directory ではありません")
    lefthook_binary = None
    for hook in hooks.iterdir():
        if hook.name.endswith(".sample"):
            continue
        if hook.name not in LEFTHOOK_HOOK_DIGESTS:
            raise ValueError(f"未受入の Git hook があるため停止します: {hook.name}")
        try:
            hook_metadata = hook.lstat()
        except OSError as error:
            raise ValueError(f"Git hook を照合できません: {hook.name}") from error
        if not stat.S_ISREG(hook_metadata.st_mode) or hook_metadata.st_uid != os.getuid() or not hook_metadata.st_mode & 0o111:
            raise ValueError(f"未受入の Git hook 種別または権限のため停止します: {hook.name}")
        try:
            content = hook.read_bytes()
        except OSError as error:
            raise ValueError(f"Git hook を読み取れません: {hook.name}") from error
        hook_paths = LEFTHOOK_STORE_PATH.findall(content)
        normalized, replacements = LEFTHOOK_STORE_PATH.subn(b"<lefthook>", content)
        if (
            replacements != 2
            or len(set(hook_paths)) != 1
            or hashlib.sha256(normalized).hexdigest() != LEFTHOOK_HOOK_DIGESTS[hook.name]
        ):
            raise ValueError(f"未受入の Git hook 内容のため停止します: {hook.name}")
        binary = hook_paths[0].decode("ascii")
        if lefthook_binary not in (None, binary):
            raise ValueError("Git hooks が異なる Lefthook binary を選択しています")
        lefthook_binary = binary
    return lefthook_binary


def validate_git_state(root, *, validate_hooks=True):
    keys = local_git_config_keys(root)
    allowed_keys = {
        "core.bare",
        "core.filemode",
        "core.repositoryformatversion",
        "core.logallrefupdates",
        "user.name",
        "user.email",
        "remote.origin.url",
        "remote.origin.fetch",
        "merge.autostash",
        "push.autosetupremote",
    }
    if any(
        key not in allowed_keys
        and re.fullmatch(r"branch\..+\.(?:base|merge|remote|vscode-merge-base)", key) is None
        for key in keys
    ):
        raise ValueError("未許可の local Git 設定は個別確認が必要です")
    filemode = subprocess.run(
        ["git", "config", "--bool", "--get", "core.filemode"],
        cwd=root,
        env=safe_environment(),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    if filemode.returncode or filemode.stdout.strip() != b"true":
        raise ValueError("core.filemode=true を確認できません")
    check_hidden_index_flags(root)
    return validate_git_hooks(root) if validate_hooks else None


def tested_tree_recorded(root, tree):
    path = Path(git(root, "rev-parse", "--path-format=absolute", "--git-path", "tested-trees"))
    git_dir = Path(git(root, "rev-parse", "--path-format=absolute", "--git-dir")).resolve(strict=True)
    try:
        parent = path.parent.lstat()
    except OSError as error:
        raise ValueError("検証済み tree 記録先を照合できません") from error
    if not stat.S_ISDIR(parent.st_mode) or parent.st_uid != os.getuid() or path.parent.resolve(strict=True) != git_dir:
        raise ValueError("検証済み tree 記録先が worktree Git directory 外です")
    try:
        metadata = path.lstat()
    except FileNotFoundError:
        return False
    if not stat.S_ISREG(metadata.st_mode) or metadata.st_uid != os.getuid() or stat.S_IMODE(metadata.st_mode) & 0o022:
        raise ValueError("検証済み tree 記録が通常 file ではありません")
    try:
        return tree.encode("ascii") in path.read_bytes().splitlines()
    except OSError as error:
        raise ValueError("検証済み tree 記録を読み取れません") from error


def startup_file_state(root, relative):
    path = root / relative
    try:
        metadata = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(metadata.st_mode):
        raise ValueError(f"検証起動 path は通常 file が必要です: {relative}")
    mode = "100755" if metadata.st_mode & 0o111 else "100644"
    return {"mode": mode, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def validate_verification_setup(source, worktree):
    for relative in VERIFICATION_STARTUP_PATHS:
        if startup_file_state(source["root"], relative) != startup_file_state(worktree, relative):
            raise ValueError(f"未受入の検証起動・固定版設定を検出しました: {relative}")


def git_commit_settings(root):
    # user.name/email を保護起動前に読み、commit 子プロセスへ値だけ渡す。
    base_environment = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("GIT_")
        and key not in {"GH_CONFIG_DIR", "GH_TOKEN", "GITHUB_TOKEN"}
        and not key.startswith("LEFTHOOK")
    }
    environment = dict(base_environment)
    environment.update(
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_CONFIG_NOSYSTEM="1",
        GIT_TERMINAL_PROMPT="0",
    )

    def config(name, *, boolean=False, env=environment):
        command = ["git", "-c", "core.fsmonitor=false", "config"]
        if boolean:
            command.append("--bool")
        command.extend(("--get", name))
        result = subprocess.run(
            command,
            cwd=root,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            check=False,
        )
        if result.returncode == 1:
            return None
        if result.returncode:
            raise ValueError(f"Git setting を読めません: {name}")
        return result.stdout.rstrip("\n")

    global_environment = {**base_environment, "GIT_CONFIG_NOSYSTEM": "1"}
    name = config("user.name") or config("user.name", env=global_environment)
    email = config("user.email") or config("user.email", env=global_environment)
    hooks_path = config("core.hooksPath")
    if not name or not email or any(character in name + email for character in "\r\n\x00"):
        raise ValueError("Git user.name と user.email が必要です")
    if config("commit.gpgsign", boolean=True) == "true":
        raise ValueError("署名付き commit は保護検証内で扱えません")
    if (
        config("core.attributesFile")
        or config("core.autocrlf", boolean=True) == "true"
    ):
        raise ValueError("Git attributes/autocrlf 設定は個別確認が必要です")
    keys = subprocess.run(
        ["git", "config", "--name-only", "--list", "-z"],
        cwd=root,
        env=environment,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        check=True,
    ).stdout.split(b"\0")
    if any(key.decode("ascii", "ignore").startswith("filter.") for key in keys):
        raise ValueError("Git filter 設定は個別確認が必要です")
    if hooks_path:
        raise ValueError("core.hooksPath の上書きは個別確認が必要です")
    return name, email, hooks_path


def worktree_identity(source, worktree, repo, branch, *, old_branch=None):
    if repo != REPOSITORY:
        raise ValueError("repository は treflebonbon/dotfiles が必要です")
    root = worktree.resolve(strict=True)
    if root == source["root"]:
        raise ValueError("task worktree と配備元 source は別の checkout が必要です")
    validate_git_state(root)
    top = Path(git(root, "rev-parse", "--show-toplevel")).resolve(strict=True)
    git_dir = Path(git(root, "rev-parse", "--path-format=absolute", "--git-dir")).resolve(strict=True)
    common_dir = Path(git(root, "rev-parse", "--path-format=absolute", "--git-common-dir")).resolve(strict=True)
    source_common = Path(git(source["root"], "rev-parse", "--path-format=absolute", "--git-common-dir")).resolve(strict=True)
    backlink = git_dir / "gitdir"
    if (
        top != root
        or not (root / ".git").is_file()
        or common_dir != source_common
        or git_dir.parent != common_dir / "worktrees"
        or not backlink.is_file()
        or Path(backlink.read_text().strip()).resolve(strict=True) != (root / ".git").resolve(strict=True)
    ):
        raise ValueError("配備元と対応する linked task worktree が必要です")
    origin = git(root, "remote", "get-url", "origin").removesuffix(".git").casefold()
    actual_branch = git(root, "branch", "--show-current")
    if (
        origin != ORIGIN.casefold()
        or actual_branch not in (branch, old_branch)
        or actual_branch in ("main", "master")
    ):
        raise ValueError("task worktree の repository・origin・branch が一致しません")
    if git(root, "rev-parse", "refs/remotes/origin/main") != source["head"]:
        raise ValueError("task worktree の比較元が配備元 main と一致しません")
    return root


def status_entries(root):
    check_hidden_index_flags(root)
    result = subprocess.run(
        ["git", "-c", "core.fsmonitor=false", "status", "--porcelain=v1", "-z", "--untracked-files=all"],
        cwd=root,
        env=safe_environment(),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    ).stdout
    entries = []
    fields = result.split(b"\0")
    index = 0
    while index < len(fields) - 1:
        field = fields[index]
        index += 1
        if len(field) < 4 or field[2:3] != b" ":
            raise ValueError("Git status の応答形式が不正です")
        status = field[:2].decode("ascii")
        path = os.fsdecode(field[3:])
        if "R" in status or "C" in status:
            if index >= len(fields) - 1:
                raise ValueError("Git rename の応答形式が不正です")
            previous = os.fsdecode(fields[index])
            index += 1
            entries.extend(((status, previous), (status, path)))
        else:
            entries.append((status, path))
    return entries


def file_state(root, relative):
    path = root.joinpath(*relative.split("/"))
    current = root
    try:
        for part in relative.split("/")[:-1]:
            current = current / part
            metadata = current.lstat()
            if not stat.S_ISDIR(metadata.st_mode):
                raise ValueError(f"変更 path の親 directory が不正です: {relative}")
        metadata = path.lstat()
    except FileNotFoundError:
        return {"mode": "000000", "sha256": None}
    if stat.S_ISLNK(metadata.st_mode):
        content = os.fsencode(os.readlink(path))
        mode = "120000"
    elif stat.S_ISREG(metadata.st_mode):
        content = path.read_bytes()
        mode = "100755" if metadata.st_mode & 0o111 else "100644"
    else:
        raise ValueError(f"変更 path は通常 file または symlink が必要です: {relative}")
    return {"mode": mode, "sha256": hashlib.sha256(content).hexdigest()}


def check_pending_changes(root, expected):
    entries = status_entries(root)
    if any(status[0] not in (" ", "?") for status, _ in entries):
        raise ValueError("index に先行変更があります")
    actual = {path for _, path in entries}
    if actual != set(expected):
        raise ValueError("task worktree の変更 path が manifest と一致しません")
    for path, value in expected.items():
        if file_state(root, path) != value:
            raise ValueError(f"task worktree の内容・mode が一致しません: {path}")


def commit_matches(root, branch, parent, message, expected):
    if git(root, "branch", "--show-current") != branch:
        return False
    head = git(root, "rev-parse", "HEAD")
    parents = git(root, "show", "-s", "--format=%P", head).split()
    if parents != [parent] or git(root, "show", "-s", "--format=%s", head) != message:
        return False
    try:
        status = status_entries(root)
    except (OSError, subprocess.SubprocessError, ValueError):
        return False
    if status:
        return False
    changed = subprocess.run(
        ["git", "-c", "diff.external=", "diff-tree", "--no-commit-id", "--name-status", "-r", "-M", "-z", parent, head],
        cwd=root,
        env=safe_environment(),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    ).stdout
    fields = changed.split(b"\0")
    paths = set()
    index = 0
    while index < len(fields) - 1:
        status = fields[index].decode("ascii")
        index += 1
        if status.startswith(("R", "C")):
            paths.add(os.fsdecode(fields[index]))
            index += 1
        paths.add(os.fsdecode(fields[index]))
        index += 1
    if paths != set(expected):
        return False
    for path, value in expected.items():
        tree_entry = git(root, "--literal-pathspecs", "ls-tree", "--full-tree", head, "--", path)
        if value["mode"] == "000000":
            if tree_entry:
                return False
            continue
        if not tree_entry:
            return False
        mode, object_type, oid = tree_entry.split(maxsplit=3)[:3]
        if object_type != "blob":
            return False
        raw = subprocess.run(
            ["git", "cat-file", "blob", oid],
            cwd=root,
            env=safe_environment(),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True,
        ).stdout
        if mode != value["mode"] or hashlib.sha256(raw).hexdigest() != value["sha256"]:
            return False
    return True


def docs_only(source, root, paths, directory):
    result = subprocess.run(
        [str(source / "scripts/test-docs.sh"), "--plan", *paths],
        cwd=root,
        env=safe_environment(),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=60,
    )
    (directory / "test-plan.log").write_bytes(result.stdout)
    if result.returncode not in (0, 2):
        raise ValueError("文書テストの対象分類に失敗しました")
    return result.returncode == 0


def branch_changed_paths(root, main_head, task_head):
    base = git(root, "merge-base", main_head, task_head)
    fields = subprocess.run(
        ["git", "diff-tree", "--no-commit-id", "--name-status", "-r", "-M", "-z", base, task_head],
        cwd=root,
        env=safe_environment(),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    ).stdout.split(b"\0")
    paths = []
    index = 0
    while index < len(fields) - 1:
        status = fields[index].decode("ascii")
        index += 1
        if status.startswith(("R", "C")):
            paths.append(os.fsdecode(fields[index]))
            index += 1
        paths.append(os.fsdecode(fields[index]))
        index += 1
    return paths


def validate_raw_git_blobs(root, expected):
    algorithm = git(root, "rev-parse", "--show-object-format")
    if algorithm not in ("sha1", "sha256"):
        raise ValueError("Git object format は sha1 または sha256 が必要です")
    for path in expected:
        if expected[path]["mode"] == "000000":
            continue
        file = root.joinpath(*path.split("/"))
        content = os.fsencode(os.readlink(file)) if file.is_symlink() else file.read_bytes()
        raw_oid = hashlib.new(
            algorithm, f"blob {len(content)}\0".encode() + content
        ).hexdigest()
        filtered_oid = subprocess.run(
            ["git", "hash-object", f"--path={path}", "--stdin"],
            cwd=root,
            env=safe_environment(),
            input=content,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True,
        ).stdout.decode().strip()
        if raw_oid != filtered_oid:
            raise ValueError(f"Git attribute/filter が変更内容を変換します: {path}")


def protected_commit_and_test(
    root,
    expected_head,
    branch,
    message,
    expected,
    docs,
    test_paths,
    author_name,
    author_email,
    hooks_path,
    receipt_path,
):
    from verification_env import write_json

    hook_binary = validate_git_state(root)
    selected_lefthook = shutil.which("lefthook")
    if hook_binary and (
        selected_lefthook is None
        or Path(selected_lefthook).resolve(strict=True) != Path(hook_binary).resolve(strict=True)
    ):
        raise ValueError("Lefthook hook binary と受入済み devShell の選択が一致しません")
    if hooks_path:
        raise ValueError("core.hooksPath の上書きは個別確認が必要です")
    if SENSITIVE_PATHS.intersection(expected):
        raise ValueError(".gitattributes と .gitmodules の変更は個別確認が必要です")
    if git(root, "branch", "--show-current") != branch:
        raise ValueError("protected commit 時に branch が変化しました")
    head = git(root, "rev-parse", "HEAD")
    if head == expected_head:
        check_pending_changes(root, expected)
        validate_raw_git_blobs(root, expected)
        git(root, "--literal-pathspecs", "add", "--", *expected.keys(), capture=False)
        staged = git(root, "write-tree")
        try:
            command = ["git", "-c", f"user.name={author_name}", "-c", f"user.email={author_email}"]
            if hooks_path:
                command.extend(("-c", f"core.hooksPath={hooks_path}"))
            command.extend(("--literal-pathspecs", "commit", "--only", "-m", message, "--", *expected.keys()))
            subprocess.run(command, cwd=root, env=safe_environment(), stdin=subprocess.DEVNULL, check=True, timeout=180)
        except (OSError, subprocess.SubprocessError) as error:
            if (
                git(root, "branch", "--show-current") == branch
                and git(root, "rev-parse", "HEAD") == head
                and git(root, "write-tree") == staged
            ):
                git(root, "--literal-pathspecs", "restore", "--staged", f"--source={head}", "--", *expected)
            raise ValueError("指定変更の commit に失敗しました") from error
    elif not commit_matches(root, branch, expected_head, message, expected):
        raise ValueError("既存 HEAD は指定変更の単一 commit と一致しません")
    if not commit_matches(root, branch, expected_head, message, expected):
        raise ValueError("commit 後の branch・差分・mode・clean 状態が一致しません")
    head = git(root, "rev-parse", "HEAD")
    tree = git(root, "rev-parse", "HEAD^{tree}")
    command = ["scripts/test-docs.sh", *test_paths] if docs else ["lefthook", "run", "test"]
    try:
        result = subprocess.run(
            command,
            cwd=root,
            env=safe_environment(),
            stdin=subprocess.DEVNULL,
            timeout=7200,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise ValueError("検証の起動に失敗しました") from error
    if result.returncode != 0:
        write_json(Path(receipt_path), {"status": "failed", "head": head, "tree": tree, "exit_code": result.returncode})
        raise ValueError(f"検証に失敗しました（exit {result.returncode}）")
    if git(root, "rev-parse", "HEAD") != head or git(root, "rev-parse", "HEAD^{tree}") != tree or status_entries(root):
        write_json(Path(receipt_path), {"status": "invalidated", "head": head, "tree": tree})
        raise ValueError("検証中に HEAD・tree・作業内容が変化しました")
    if docs and not tested_tree_recorded(root, tree):
        try:
            result = subprocess.run(
                ["scripts/pre-push.sh", "record"],
                cwd=root,
                env=safe_environment(),
                stdin=subprocess.DEVNULL,
                timeout=300,
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as error:
            raise ValueError("文書検証済み tree を記録できません") from error
        if result.returncode:
            raise ValueError("文書検証済み tree を記録できません")
    if not tested_tree_recorded(root, tree):
        raise ValueError("pre-push が使う検証済み tree の証跡がありません")
    write_json(
        Path(receipt_path),
        {"status": "verified", "head": head, "tree": tree, "test": "docs" if docs else "bats", "hook_binary": hook_binary},
    )
    return head


def publication_environment(*, hook_binary=None):
    environment = safe_environment()
    if "GH_CONFIG_DIR" in os.environ:
        environment["GH_CONFIG_DIR"] = os.environ["GH_CONFIG_DIR"]
    if hook_binary:
        environment["LEFTHOOK_BIN"] = hook_binary
    return environment


def verification_fingerprint(shell, hook_binary):
    value = safe_environment(verification=True)
    value["shell"] = shell
    value["hook_binary"] = hook_binary
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


@contextmanager
def publication_lock(root, repo, branch, parent, expected, *, purpose="publish"):
    common = Path(git(root, "rev-parse", "--path-format=absolute", "--git-common-dir")).resolve(strict=True)
    directory = common / "orca-handoff"
    try:
        directory.mkdir(mode=0o700)
    except FileExistsError:
        pass
    metadata = directory.lstat()
    if (
        not stat.S_ISDIR(metadata.st_mode)
        or metadata.st_uid != os.getuid()
        or stat.S_IMODE(metadata.st_mode) != 0o700
    ):
        raise ValueError("公開操作の共有 directory は本人所有・mode 700 が必要です")
    lock_key = hashlib.sha256(f"{repo}\0{branch}".encode()).hexdigest()
    identity = {"repo": repo, "branch": branch, "parent": parent, "changes": expected}
    if purpose != "publish":
        identity["purpose"] = purpose
    target = json.dumps(identity, sort_keys=True)
    state_key = hashlib.sha256(target.encode()).hexdigest()
    state_path = directory / f"{lock_key}-{state_key}.json"
    descriptor = os.open(
        directory / f"{lock_key}.lock",
        os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0),
        0o600,
    )
    try:
        lock = os.fstat(descriptor)
        if (
            not stat.S_ISREG(lock.st_mode)
            or lock.st_uid != os.getuid()
            or stat.S_IMODE(lock.st_mode) & 0o077
        ):
            raise ValueError("公開操作の lock file が不正です")
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        yield state_path
    finally:
        os.close(descriptor)


def load_publication_state(path):
    try:
        metadata = path.lstat()
    except FileNotFoundError:
        return None
    if (
        not stat.S_ISREG(metadata.st_mode)
        or metadata.st_uid != os.getuid()
        or stat.S_IMODE(metadata.st_mode) & 0o077
    ):
        raise ValueError("公開操作の永続記録が不正です")
    try:
        state = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError("公開操作の永続記録を読み取れません") from error
    if not isinstance(state, dict) or state.get("version") != 1:
        raise ValueError("公開操作の永続記録の形式が不正です")
    return state


def publication_git_environment():
    environment = publication_environment()
    environment.update(
        GIT_CONFIG_COUNT="5",
        GIT_CONFIG_KEY_4="credential.https://github.com.helper",
        GIT_CONFIG_VALUE_4="!gh auth git-credential",
    )
    return environment


def remote_branch_head(root, branch):
    try:
        result = subprocess.run(
            ["git", "ls-remote", "origin", f"refs/heads/{branch}"],
            cwd=root,
            env=publication_git_environment(),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise ValueError("origin の topic branch を照合できません") from error
    rows = result.stdout.splitlines()
    if not rows:
        return None
    if len(rows) != 1:
        raise ValueError("origin の topic branch 応答が曖昧です")
    fields = rows[0].split()
    if len(fields) != 2 or fields[1] != f"refs/heads/{branch}" or not HEX40.fullmatch(fields[0]):
        raise ValueError("origin の topic branch 応答が不正です")
    return fields[0]


def run_topic_helper(script, worktree, environment, *arguments, timeout=300):
    try:
        return subprocess.run(
            [sys.executable, str(script), *arguments],
            cwd=worktree,
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise ValueError(f"publish-topic {arguments[0]} を実行できません") from error


def inspect_publication(script, worktree, environment, repo, branch, head):
    result = run_topic_helper(script, worktree, environment, "inspect", "--repo", repo)
    try:
        inspected = json.loads(result.stdout)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("publish-topic inspect の応答を読み取れません") from error
    if (
        not isinstance(inspected, dict)
        or inspected.get("repo") != repo
        or inspected.get("branch") != branch
        or inspected.get("head") != head
        or inspected.get("status") not in ("not_created", "confirmed")
        or result.returncode != 0
    ):
        raise ValueError("PR 候補が不一致・複数・照合不能です")
    observations = inspected.get("observations")
    if inspected["status"] == "not_created":
        if observations != []:
            raise ValueError("PR 候補の応答が不正です")
        return None
    if (
        not isinstance(observations, list)
        or len(observations) != 1
        or not isinstance(observations[0], dict)
        or type(observations[0].get("number")) is not int
        or observations[0]["number"] < 1
    ):
        raise ValueError("PR 候補の応答が不正です")
    return observations[0]["number"]


def verify_publication(script, worktree, environment, record, number):
    result = run_topic_helper(
        script,
        worktree,
        environment,
        "verify",
        str(record),
        "--pr",
        str(number),
    )
    if result.returncode != 0:
        raise ValueError("push 済み commit の PR 照合を完了できません")


def inspect_pr(number, worktree, environment, repo, branch, head, message, body):
    fields = "number,url,state,headRefName,headRefOid,headRepository,headRepositoryOwner,isCrossRepository,baseRefName,title,body"
    try:
        result = subprocess.run(
            ["gh", "pr", "view", str(number), "--repo", repo, "--json", fields],
            cwd=worktree,
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=30,
            check=True,
        )
        pr = json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError) as error:
        raise ValueError("PR の詳細を照合できません") from error
    if (
        not isinstance(pr, dict)
        or pr.get("number") != number
        or pr.get("url") != f"https://github.com/{repo}/pull/{number}"
        or pr.get("state") != "OPEN"
        or pr.get("headRefName") != branch
        or pr.get("headRefOid") != head
        or not isinstance(pr.get("headRepository"), dict)
        or pr["headRepository"].get("name") != "dotfiles"
        or not isinstance(pr.get("headRepositoryOwner"), dict)
        or not isinstance(pr["headRepositoryOwner"].get("login"), str)
        or pr["headRepositoryOwner"]["login"].casefold() != "treflebonbon"
        or pr.get("isCrossRepository") is not False
        or pr.get("baseRefName") != "main"
        or pr.get("title") != message
        or pr.get("body") != body
    ):
        raise ValueError("PR の repository・branch・base・HEAD・state・本文が一致しません")
    return pr["url"]


def inspect_merged_pr(number, worktree, repo, branch, head):
    if type(number) is not int or number < 1:
        raise ValueError("旧 PR 番号は正の整数が必要です")
    fields = "number,url,state,headRefName,headRefOid,headRepository,headRepositoryOwner,isCrossRepository,baseRefName,mergedAt"
    try:
        result = subprocess.run(
            ["gh", "pr", "view", str(number), "--repo", repo, "--json", fields],
            cwd=worktree,
            env=publication_environment(),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=30,
            check=False,
        )
        pr = json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError) as error:
        raise ValueError("旧 PR を照合できません") from error
    if (
        result.returncode != 0
        or not isinstance(pr, dict)
        or type(pr.get("number")) is not int
        or pr.get("number") != number
        or pr.get("url") != f"https://github.com/{repo}/pull/{number}"
        or pr.get("state") != "MERGED"
        or not isinstance(pr.get("mergedAt"), str)
        or not pr["mergedAt"]
        or pr.get("headRefName") != branch
        or pr.get("headRefOid") != head
        or not isinstance(pr.get("headRepository"), dict)
        or pr["headRepository"].get("name") != "dotfiles"
        or not isinstance(pr.get("headRepositoryOwner"), dict)
        or not isinstance(pr["headRepositoryOwner"].get("login"), str)
        or pr["headRepositoryOwner"]["login"].casefold() != "treflebonbon"
        or pr.get("isCrossRepository") is not False
        or pr.get("baseRefName") != "main"
    ):
        raise ValueError("旧 PR の repository・branch・HEAD・merge 状態が一致しません")


def branch_head(root, branch):
    result = subprocess.run(
        ["git", "for-each-ref", "--format=%(objectname)", f"refs/heads/{branch}"],
        cwd=root,
        env=safe_environment(),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if result.returncode != 0:
        raise ValueError("local branch を照合できません")
    heads = result.stdout.decode().splitlines()
    if not heads:
        return None
    if len(heads) != 1:
        raise ValueError("local branch の応答が曖昧です")
    head = heads[0]
    if not HEX40.fullmatch(head):
        raise ValueError("local branch の OID が不正です")
    return head


def check_branch_switch_hooks(root):
    for name in ("reference-transaction", "post-checkout"):
        hook = Path(git(root, "rev-parse", "--git-path", f"hooks/{name}"))
        if not hook.is_absolute():
            hook = root / hook
        try:
            metadata = hook.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISREG(metadata.st_mode) or metadata.st_mode & 0o111:
            raise ValueError(f"{name} hook の内容を受け入れていないため branch 切替を保留します")


def prepare_merged_pr_publish(arguments, expected, worktree, source):
    if (
        arguments.old_pr is None
        or not arguments.old_branch
        or not arguments.start_point
        or arguments.old_branch == arguments.branch
        or not HEX40.fullmatch(arguments.head)
        or not HEX40.fullmatch(arguments.start_point)
        or arguments.start_point != source["head"]
    ):
        raise ValueError("旧 PR・旧 branch・新しい start point の指定が不正です")
    if arguments.branch in ("main", "master") or arguments.old_branch in ("main", "master"):
        raise ValueError("main から別の topic branch への引き継ぎだけを扱います")
    git(worktree, "check-ref-format", "--branch", arguments.branch)
    git(worktree, "check-ref-format", "--branch", arguments.old_branch)
    old_head = arguments.head
    current_branch = git(worktree, "branch", "--show-current")
    current_head = git(worktree, "rev-parse", "HEAD")
    if branch_head(worktree, arguments.old_branch) != old_head:
        raise ValueError("旧 branch の HEAD が指定値と一致しません")
    inspect_merged_pr(arguments.old_pr, worktree, arguments.repo, arguments.old_branch, old_head)

    if current_branch == arguments.old_branch:
        if current_head != old_head:
            raise ValueError("旧 branch の現在 HEAD が指定値と一致しません")
        if branch_head(worktree, arguments.branch) is not None:
            raise ValueError("新 branch 名がすでに使われています")
        if remote_branch_head(worktree, arguments.branch) is not None:
            raise ValueError("新 branch 名が origin ですでに使われています")
        check_pending_changes(worktree, expected)
        try:
            changed = subprocess.run(
                ["git", "diff", "--name-only", "-z", old_head, arguments.start_point],
                cwd=worktree,
                env=safe_environment(),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=True,
            ).stdout
        except (OSError, subprocess.SubprocessError) as error:
            raise ValueError("旧 branch と start point の変更 path を照合できません") from error
        collisions = {os.fsdecode(path) for path in changed.split(b"\0") if path} & set(expected)
        if collisions:
            raise ValueError("旧 branch の未 commit 変更が start point と衝突するため切り替えません")
        check_branch_switch_hooks(worktree)
        pending_before = status_entries(worktree)
        try:
            git(
                worktree,
                "switch",
                "--create",
                arguments.branch,
                arguments.start_point,
                "--no-overwrite-ignore",
                capture=False,
            )
        except ValueError as error:
            if git(worktree, "branch", "--show-current") != arguments.old_branch or git(
                worktree, "rev-parse", "HEAD"
            ) != old_head:
                raise ValueError("branch 作成失敗後の worktree 状態を確認できません") from error
            if status_entries(worktree) != pending_before or any(
                file_state(worktree, path) != value for path, value in expected.items()
            ):
                raise ValueError("branch 作成失敗後の worktree 状態を確認できません") from error
            raise ValueError("新 branch を作成できません。旧 branch の変更は保持されています") from error
    elif current_branch != arguments.branch:
        raise ValueError("worktree は指定した旧 branch または再開対象 branch が必要です")

    if (
        git(worktree, "branch", "--show-current") != arguments.branch
        or git(worktree, "rev-parse", "refs/remotes/origin/main") != arguments.start_point
    ):
        raise ValueError("新 branch または origin/main の start point が一致しません")
    if git(worktree, "rev-parse", "HEAD") == arguments.start_point:
        check_pending_changes(worktree, expected)
    elif not commit_matches(
        worktree,
        arguments.branch,
        arguments.start_point,
        arguments.message,
        expected,
    ):
        raise ValueError("新 branch の状態は指定変更の未 commit または commit と一致しません")
    arguments.head = arguments.start_point


def run_publish(arguments, expected, body):
    source_root_path = source_root()
    source = repository_identity(source_root_path)
    validate_deployed_source(source_root_path)
    merged_pr_mode = any(
        value is not None for value in (arguments.old_pr, arguments.old_branch, arguments.start_point)
    )
    worktree = worktree_identity(
        source,
        arguments.worktree,
        arguments.repo,
        arguments.branch,
        old_branch=arguments.old_branch if merged_pr_mode else None,
    )
    validate_verification_setup(source, worktree)
    if not HEX40.fullmatch(arguments.head):
        raise ValueError("--head は40桁の commit OID が必要です")
    if not re.fullmatch(r"(?:feat|fix|docs|refactor|test|build|ci|chore|perf|revert)(?:\([a-z0-9.-]+\))?: .+", arguments.message):
        raise ValueError("--message は Conventional Commits 形式が必要です")
    if SENSITIVE_PATHS.intersection(expected):
        raise ValueError(".gitattributes と .gitmodules の変更は個別確認が必要です")
    if remote_branch_head(worktree, "main") != source["head"]:
        raise ValueError("origin/main が受入済み source HEAD と一致しません。main を取得して再開してください")
    author_name, author_email, hooks_path = git_commit_settings(worktree)
    original_head = arguments.head
    with publication_lock(worktree, arguments.repo, arguments.branch, original_head, expected) as state_path:
        if merged_pr_mode:
            prepare_merged_pr_publish(arguments, expected, worktree, source)
        return run_publish_locked(
            arguments,
            expected,
            body,
            source,
            source_root_path,
            worktree,
            author_name,
            author_email,
            hooks_path,
            state_path,
        )


def commit_and_verify(
    arguments,
    expected,
    input_digest,
    source,
    source_root_path,
    worktree,
    author_name,
    author_email,
    hooks_path,
    state_path,
    *,
    purpose,
):
    from verification_env import new_runtime, write_json

    hook_binary = validate_git_hooks(worktree)
    paths = list(expected)
    test_paths = list(dict.fromkeys([*branch_changed_paths(worktree, source["head"], arguments.head), *paths]))
    logs = new_runtime("orca-handoff.")
    manifest_path = logs / "manifest.json"
    write_json(manifest_path, {"changes": [{"path": path, **expected[path]} for path in paths]})
    test_paths_path = logs / "test-paths.json"
    write_json(test_paths_path, test_paths)
    docs = docs_only(source_root_path, worktree, test_paths, logs)
    head = git(worktree, "rev-parse", "HEAD")
    tree = git(worktree, "rev-parse", "HEAD^{tree}")
    identity = {
        "repo": arguments.repo,
        "source_head": source["head"],
        "branch": arguments.branch,
        "parent": arguments.head,
        "head": head,
        "tree": tree,
        "message": arguments.message,
        "body_sha256": input_digest,
        "changes": [{"path": path, **expected[path]} for path in paths],
        "test_paths": test_paths,
        "test": "docs" if docs else "bats",
        "shell": arguments.shell,
        "hook_binary": hook_binary,
        "environment": verification_fingerprint(arguments.shell, hook_binary),
    }
    if purpose != "publish":
        identity["purpose"] = purpose
    state = load_publication_state(state_path)
    reuse_verification = False
    if state is not None:
        if not commit_matches(worktree, arguments.branch, arguments.head, arguments.message, expected):
            raise ValueError("保存済み検証の対象 commit と worktree が一致しません")
        previous = state.get("identity")
        if not isinstance(previous, dict) or {
            key: value for key, value in previous.items() if key not in ("environment", "hook_binary")
        } != {key: value for key, value in identity.items() if key not in ("environment", "hook_binary")}:
            raise ValueError("同じ branch に別の公開対象・本文が記録されています")
        if state.get("push") not in ("not_started", "started", "succeeded") or state.get("pr") not in ("not_started", "started", "confirmed"):
            raise ValueError("公開操作の永続記録の状態が不正です")
        reuse_verification = (
            state.get("verification") == "verified"
            and previous.get("environment") == identity["environment"]
            and tested_tree_recorded(worktree, tree)
        )
    if reuse_verification:
        print(f"検証証跡を再利用します: {head}", flush=True)
    else:
        receipt_path = logs / "protected-receipt.json"
        inner = [
            sys.executable,
            str(Path(__file__).resolve()),
            "_commit-and-test",
            "--worktree",
            str(worktree),
            "--head",
            arguments.head,
            "--branch",
            arguments.branch,
            "--message",
            arguments.message,
            "--manifest",
            str(manifest_path),
            "--test-paths",
            str(test_paths_path),
            "--docs",
            "yes" if docs else "no",
            "--author-name",
            author_name,
            "--author-email",
            author_email,
            "--trusted-source-root",
            str(source_root_path),
            "--trusted-source-head",
            source["head"],
            "--receipt",
            str(receipt_path),
        ]
        if hooks_path:
            inner.extend(("--hooks-path", hooks_path))
        verifier = [
            sys.executable,
            str(source_root_path / "scripts/verify-ai-tools.py"),
            str(worktree),
            "--shell",
            arguments.shell,
            "--no-codex-build",
            "--",
            *inner,
        ]
        validate_verification_setup(source, worktree)
        with (logs / "verification.log").open("wb") as output:
            try:
                result = subprocess.run(
                    verifier,
                    cwd=worktree,
                    env=safe_environment(verification=True),
                    stdin=subprocess.DEVNULL,
                    stdout=output,
                    stderr=subprocess.STDOUT,
                    timeout=7200,
                    check=False,
                )
            except (OSError, subprocess.SubprocessError) as error:
                raise ValueError(f"検証起動に失敗しました。記録: {logs}") from error
        if result.returncode != 0:
            print(f"検証失敗: exit {result.returncode} / 記録: {logs}", file=sys.stderr)
            return None
        try:
            protected = json.loads(receipt_path.read_text())
        except (OSError, json.JSONDecodeError) as error:
            raise ValueError(f"保護検証の証跡がありません。記録: {logs}") from error
        if protected.get("status") != "verified":
            raise ValueError(f"検証後の commit 照合に失敗しました。記録: {logs}")
        if protected.get("hook_binary") != hook_binary:
            raise ValueError("検証済み hook binary の選択が一致しません")
        head = git(worktree, "rev-parse", "HEAD")
        tree = git(worktree, "rev-parse", "HEAD^{tree}")
        if head != protected.get("head") or tree != protected.get("tree"):
            raise ValueError(f"検証後に HEAD または tree が変化しました。記録: {logs}")
        if not commit_matches(worktree, arguments.branch, arguments.head, arguments.message, expected):
            raise ValueError("検証後に branch・差分・mode・clean 状態が変化しました")
        identity.update(head=head, tree=tree)
        if state is None:
            state = {"version": 1, "push": "not_started", "pr": "not_started"}
        state.update(identity=identity, verification="verified")
        write_json(state_path, state)

    return head, tree, identity, logs, state


def run_publish_locked(
    arguments,
    expected,
    body,
    source,
    source_root_path,
    worktree,
    author_name,
    author_email,
    hooks_path,
    state_path,
):
    from verification_env import write_json

    prepared = commit_and_verify(
        arguments,
        expected,
        hashlib.sha256(body.encode("utf-8")).hexdigest(),
        source,
        source_root_path,
        worktree,
        author_name,
        author_email,
        hooks_path,
        state_path,
        purpose="publish",
    )
    if prepared is None:
        return 1
    head, tree, identity, logs, state = prepared

    publication_script = source_root_path / "scripts/publish-topic.py"
    environment = publication_environment(hook_binary=identity["hook_binary"])
    publication_record = logs / "publication"
    publication_record.mkdir(mode=0o700)
    number = inspect_publication(
        publication_script,
        worktree,
        environment,
        arguments.repo,
        arguments.branch,
        head,
    )
    if number is not None:
        pass
    else:
        if state["pr"] in ("started", "confirmed"):
            raise ValueError("PR 作成の成否が不明です。二重作成を避けて再送を停止しました")
        if state["push"] == "started":
            remote = remote_branch_head(worktree, arguments.branch)
            if remote != head:
                raise ValueError("push の成否が不明です。remote で確認できず再送を停止しました")
            state["push"] = "succeeded"
            write_json(state_path, state)
        elif state["push"] == "not_started":
            remote = remote_branch_head(worktree, arguments.branch)
            if remote not in (None, head):
                raise ValueError("origin の branch が公開対象 HEAD と一致しません")
            if remote is None:
                check_publish_target(
                    worktree,
                    arguments.branch,
                    head,
                    tree,
                    expected_hook_binary=identity["hook_binary"],
                )
                state["push"] = "started"
                write_json(state_path, state)
                result = run_topic_helper(
                    publication_script,
                    worktree,
                    environment,
                    "push",
                    "--expected-branch", arguments.branch,
                    "--expected-head", head,
                    "--repo",
                    arguments.repo,
                    "--record",
                    str(publication_record),
                    timeout=1860,
                )
                if result.returncode != 0:
                    raise ValueError("push に失敗または中断しました。再送はしません")
                try:
                    pushed = json.loads((publication_record / "publication.json").read_text())
                except (OSError, json.JSONDecodeError) as error:
                    raise ValueError("push 記録がありません。再送はしません") from error
                if (
                    pushed.get("repo") != arguments.repo
                    or pushed.get("branch") != arguments.branch
                    or pushed.get("head") != head
                    or pushed.get("push", {}).get("status") != "succeeded"
                ):
                    raise ValueError("push 記録と公開対象が一致しません。再送はしません")
            state["push"] = "succeeded"
            write_json(state_path, state)
        if state["push"] != "succeeded":
            raise ValueError("push 状態を確定できません")
        check_publish_target(worktree, arguments.branch, head, tree)
        number = inspect_publication(
            publication_script,
            worktree,
            environment,
            arguments.repo,
            arguments.branch,
            head,
        )
        if number is None:
            state["pr"] = "started"
            write_json(state_path, state)
            try:
                created = subprocess.run(
                    [
                        "gh",
                        "pr",
                        "create",
                        "--repo",
                        arguments.repo,
                        "--base",
                        "main",
                        "--head",
                        arguments.branch,
                        "--title",
                        arguments.message,
                        "--body-file",
                        "-",
                    ],
                    cwd=worktree,
                    env=environment,
                    input=body.encode("utf-8"),
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    timeout=300,
                    check=False,
                )
            except (OSError, subprocess.SubprocessError) as error:
                raise ValueError("PR 作成の成否が不明です。再送はしません") from error
            match = re.search(
                rb"https://github\.com/treflebonbon/dotfiles/pull/([1-9][0-9]*)",
                created.stdout,
            )
            if created.returncode == 0 and match:
                number = int(match.group(1))
            else:
                number = inspect_publication(
                    publication_script,
                    worktree,
                    environment,
                    arguments.repo,
                    arguments.branch,
                    head,
                )
                if number is None:
                    raise ValueError("PR 作成の成否が不明です。二重作成を避けて再送を停止しました")
    publication_receipt = publication_record / "publication.json"
    try:
        receipt_metadata = publication_receipt.lstat()
    except FileNotFoundError:
        if remote_branch_head(worktree, arguments.branch) != head:
            raise ValueError("再開時に公開対象の remote branch HEAD を確認できません")
    else:
        if (
            not stat.S_ISREG(receipt_metadata.st_mode)
            or receipt_metadata.st_uid != os.getuid()
            or stat.S_IMODE(receipt_metadata.st_mode) & 0o077
        ):
            raise ValueError("公開記録の file 種別または権限が不正です")
        verify_publication(
            publication_script,
            worktree,
            environment,
            publication_record,
            number,
        )
    check_publish_target(worktree, arguments.branch, head, tree)
    url = inspect_pr(
        number,
        worktree,
        environment,
        arguments.repo,
        arguments.branch,
        head,
        arguments.message,
        body,
    )
    state.update(push="succeeded", pr="confirmed", number=number, url=url)
    write_json(state_path, state)
    write_json(
        logs / "receipt.json",
        {
            "status": "published",
            "repo": arguments.repo,
            "branch": arguments.branch,
            "head": head,
            "url": url,
            "test": identity["test"],
            "log": str(logs),
        },
    )
    print(f"PR を確認しました: {url} / HEAD: {head} / 記録: {logs}", flush=True)
    return 0


def inspect_review_target(worktree, environment, repo, branch, parent, pr_number, *, allow_advanced):
    fields = "number,url,state,headRefName,headRefOid,headRepository,headRepositoryOwner,isCrossRepository,baseRefName"
    if allow_advanced:
        fields += ",commits"
    try:
        result = subprocess.run(
            ["gh", "pr", "view", str(pr_number), "--repo", repo, "--json", fields],
            cwd=worktree,
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=30,
            check=True,
        )
        pr = json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError) as error:
        raise ValueError("Review Round の PR を照合できません") from error
    head = pr.get("headRefOid") if isinstance(pr, dict) else None
    if (
        not isinstance(pr, dict)
        or type(pr.get("number")) is not int
        or pr.get("number") != pr_number
        or pr.get("url") != f"https://github.com/{repo}/pull/{pr_number}"
        or pr.get("state") != "OPEN"
        or pr.get("headRefName") != branch
        or not isinstance(head, str)
        or not HEX40.fullmatch(head)
        or (head != parent and not allow_advanced)
        or not isinstance(pr.get("headRepository"), dict)
        or pr["headRepository"].get("name") != "dotfiles"
        or not isinstance(pr.get("headRepositoryOwner"), dict)
        or not isinstance(pr["headRepositoryOwner"].get("login"), str)
        or pr["headRepositoryOwner"]["login"].casefold() != "treflebonbon"
        or pr.get("isCrossRepository") is not False
        or pr.get("baseRefName") != "main"
    ):
        raise ValueError("Review Round の PR・変更元・マージ先・HEAD が一致しません")
    return pr


def inspect_review_threads(worktree, environment, repo, pr_number, expected_pr, threads):
    try:
        # 本文の同一判定には表示用変換前の JSON が必要。
        result = subprocess.run(
            [
                "gh-review-thread",
                "inspect",
                "--repo",
                repo,
                "--pr",
                str(pr_number),
                "--no-diff",
            ],
            cwd=worktree,
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=300,
            check=False,
        )
        payload = json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError) as error:
        raise ValueError("gh-review-thread inspect を完了できません") from error
    pull = payload.get("pull_request") if isinstance(payload, dict) else None
    rows = payload.get("review_threads") if isinstance(payload, dict) else None
    if (
        result.returncode != 0
        or not isinstance(pull, dict)
        or not isinstance(rows, list)
        or any(not isinstance(row, dict) or not isinstance(row.get("id"), str) for row in rows)
    ):
        raise ValueError("gh-review-thread inspect の応答が不正です")
    if any(
        pull.get(key) != expected_pr.get(key)
        for key in ("number", "url", "state", "headRefName", "headRefOid", "baseRefName")
    ):
        raise ValueError("gh-review-thread inspect が別の PR を返しました")
    selected = {row["id"]: row for row in rows}
    if len(selected) != len(rows):
        raise ValueError("gh-review-thread inspect の thread ID が重複しています")
    active = []
    failed = []
    for item in threads:
        row = selected.get(item["thread_id"])
        if row is None:
            failed.append({"thread_id": item["thread_id"], "status": "failed", "reason": "PR に thread がありません"})
        else:
            active.append((item, row))
    return active, failed


def github_viewer(worktree, environment):
    try:
        result = subprocess.run(
            [
                "gh",
                "pr",
                "list",
                "--repo",
                REPOSITORY,
                "--author",
                "@me",
                "--state",
                "all",
                "--limit",
                "1",
                "--json",
                "author",
            ],
            cwd=worktree,
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    try:
        rows = json.loads(result.stdout)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    row = rows[0] if result.returncode == 0 and isinstance(rows, list) and len(rows) == 1 else None
    author = row.get("author") if isinstance(row, dict) else None
    login = author.get("login") if isinstance(author, dict) else None
    return login if isinstance(login, str) and re.fullmatch(r"[A-Za-z0-9-]+", login) else None


def review_reply_body(thread, commit):
    if thread["kind"] == "fix":
        return (
            f"対応しました（{commit[:7]}）。{thread['summary']}"
            f"\n\n確認: 保護検証に成功しました。\n\n詳細: {thread['verification']}"
        )
    return f"確認しました。{thread['answer']}\n\n根拠: {thread['evidence']}"


def matching_review_reply(row, body, viewer):
    if viewer is None:
        return False, False
    comments = row.get("comments")
    nodes = comments.get("nodes") if isinstance(comments, dict) else None
    if not isinstance(nodes, list):
        return False, False
    def normalize(text):
        return text.replace("\r\n", "\n").replace("\r", "\n").rstrip("\n")

    indexes = [
        index
        for index, comment in enumerate(nodes)
        if isinstance(comment, dict)
        and isinstance(comment.get("author"), dict)
        and comment["author"].get("login") == viewer
        and isinstance(comment.get("body"), str)
        and normalize(comment["body"]) == normalize(body)
    ]
    if not indexes:
        return False, False
    index = indexes[-1]
    duplicate = all(
        isinstance(comment, dict)
        and isinstance(comment.get("author"), dict)
        and comment["author"].get("login") == viewer
        for comment in nodes[index + 1 :]
    )
    return True, duplicate


def load_review_thread_state(path, digest):
    state = load_publication_state(path)
    if state is None:
        return {"version": 1, "digest": digest, "threads": {}}
    rows = state.get("threads")
    if (
        state.get("digest") != digest
        or not isinstance(rows, dict)
        or any(not isinstance(thread_id, str) or not isinstance(row, dict) for thread_id, row in rows.items())
    ):
        raise ValueError("保存済み Review Round の thread 記録が一致しません")
    return state


def classify_review_threads(active, state, viewer, commit):
    actions = []
    results = []
    for thread, row in active:
        thread_id = thread["thread_id"]
        previous = state["threads"].get(thread_id)
        body = review_reply_body(thread, commit) if commit is not None or thread["kind"] != "fix" else None
        body_digest = hashlib.sha256(body.encode("utf-8")).hexdigest() if body is not None else None
        if previous is not None:
            if (
                body_digest is None
                or previous.get("kind") != thread["kind"]
                or previous.get("body_sha256") != body_digest
                or previous.get("status") not in ("started", "resolved")
            ):
                raise ValueError("保存済み thread の返信内容が再開入力と一致しません")
        if row.get("isResolved") not in (True, False):
            results.append({"thread_id": thread_id, "status": "failed", "reason": "thread 状態を照合できません"})
            continue
        if body is None:
            if row["isResolved"]:
                results.append({"thread_id": thread_id, "status": "failed", "reason": "既解決 thread の返信を照合できません"})
            else:
                actions.append(thread)
            continue
        matched, duplicate = matching_review_reply(row, body, viewer)
        if row["isResolved"] and matched and duplicate:
            state["threads"][thread_id] = {
                "kind": thread["kind"],
                "body_sha256": body_digest,
                "status": "resolved",
                "reply": "skipped",
            }
            results.append({"thread_id": thread_id, "status": "resolved", "reply": "skipped"})
        elif previous is not None and previous["status"] == "started" and not matched:
            results.append({"thread_id": thread_id, "status": "failed", "reason": "返信の成否が不明で再送しません"})
        elif previous is not None and previous["status"] == "resolved" and not matched:
            results.append({"thread_id": thread_id, "status": "failed", "reason": "保存済み返信を確認できません"})
        elif row["isResolved"] and not matched and previous is None:
            results.append({"thread_id": thread_id, "status": "failed", "reason": "別の返信で解決済みです"})
        else:
            actions.append(thread)
    return actions, results


def review_commit_visible(pr, remote, head):
    commits = pr.get("commits")
    return remote == head or (
        remote == pr["headRefOid"]
        and isinstance(commits, list)
        and any(isinstance(row, dict) and row.get("oid") == head for row in commits)
    )


def push_review_commit(source_root_path, worktree, environment, repo, branch, parent, head, tree, state, state_path, logs, pr):
    from verification_env import write_json

    if state.get("push") == "succeeded":
        return True, None
    if state.get("push") not in ("not_started", "started"):
        raise ValueError("Review Round の push 状態が不正です")
    remote = remote_branch_head(worktree, branch)
    if review_commit_visible(pr, remote, head):
        state["push"] = "succeeded"
        write_json(state_path, state)
        return True, None
    if state["push"] == "started":
        return False, "push の成否が不明なため再送しません"
    if remote != parent:
        return False, "origin の branch が期待 HEAD から進んでいるため push しません"

    identity = state.get("identity")
    if not isinstance(identity, dict) or identity.get("hook_binary") != validate_git_hooks(worktree):
        raise ValueError("検証後に Review Round の Git hook が変化しました")
    environment = publication_environment(hook_binary=identity["hook_binary"])
    check_publish_target(
        worktree,
        branch,
        head,
        tree,
        expected_hook_binary=identity["hook_binary"],
    )
    publication_script = source_root_path / "scripts/publish-topic.py"
    record = logs / "review-publication"
    record.mkdir(mode=0o700)
    state["push"] = "started"
    write_json(state_path, state)
    result = run_topic_helper(
        publication_script,
        worktree,
        environment,
        "push",
        "--expected-branch", branch,
        "--expected-head", head,
        "--repo",
        repo,
        "--record",
        str(record),
        timeout=1860,
    )
    if result.returncode != 0:
        return False, "push に失敗または中断しました。再送しません"
    try:
        pushed = json.loads((record / "publication.json").read_text())
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError("push 記録がありません。再送しません") from error
    if (
        not isinstance(pushed, dict)
        or pushed.get("repo") != repo
        or pushed.get("branch") != branch
        or pushed.get("head") != head
        or not isinstance(pushed.get("push"), dict)
        or pushed["push"].get("status") != "succeeded"
    ):
        raise ValueError("push 記録と Review Round の commit が一致しません")
    state["push"] = "succeeded"
    write_json(state_path, state)
    return True, None


def reply_to_review_thread(worktree, environment, repo, pr_number, thread, commit, logs, index):
    body = review_reply_body(thread, commit)
    path = logs / f"reply-{index:04d}.md"
    descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as output:
            output.write(body)
        command = [
            "gh-review-thread",
            "reply-resolve",
            "--repo",
            repo,
            "--pr",
            str(pr_number),
            "--thread-id",
            thread["thread_id"],
        ]
        command.extend(("--commit", commit) if thread["kind"] == "fix" else ("--explanation-only",))
        command.extend(("--body-file", str(path)))
        try:
            result = subprocess.run(
                command,
                cwd=worktree,
                env=environment,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=300,
                check=False,
            )
            response = json.loads(result.stdout)
        except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
            return {"thread_id": thread["thread_id"], "status": "failed", "reason": "返信または解決を照合できません"}
        if (
            result.returncode != 0
            or not isinstance(response, dict)
            or response.get("thread_id") != thread["thread_id"]
            or response.get("reply") not in ("created", "skipped")
            or response.get("resolve") != "resolved"
        ):
            return {"thread_id": thread["thread_id"], "status": "failed", "reason": "返信または解決に失敗しました"}
        return {"thread_id": thread["thread_id"], "status": "resolved", "reply": response["reply"]}
    finally:
        try:
            path.unlink()
        except FileNotFoundError:
            pass


def run_review(arguments, threads, expected):
    from verification_env import new_runtime, write_json

    if arguments.repo != REPOSITORY or arguments.pr < 1 or not HEX40.fullmatch(arguments.head):
        raise ValueError("Review Round の repo・PR・HEAD が不正です")
    if SENSITIVE_PATHS.intersection(expected):
        raise ValueError(".gitattributes と .gitmodules の変更は個別確認が必要です")
    source_root_path = source_root()
    source = repository_identity(source_root_path)
    validate_deployed_source(source_root_path)
    worktree = worktree_identity(source, arguments.worktree, arguments.repo, arguments.branch)
    validate_verification_setup(source, worktree)
    if remote_branch_head(worktree, "main") != source["head"]:
        raise ValueError("origin/main が受入済み source HEAD と一致しません")
    arguments.message = "fix: address PR review feedback"
    author_name, author_email, hooks_path = git_commit_settings(worktree) if expected else (None, None, None)
    round_identity = {
        "repo": arguments.repo,
        "pr": arguments.pr,
        "branch": arguments.branch,
        "parent": arguments.head,
        "changes": [{"path": path, **expected[path]} for path in expected],
        "threads": threads,
    }
    digest = hashlib.sha256(
        json.dumps(round_identity, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    results = []
    with publication_lock(
        worktree,
        arguments.repo,
        arguments.branch,
        arguments.head,
        expected,
        purpose="review",
    ) as state_path:
        local_head = git(worktree, "rev-parse", "HEAD")
        resumed_commit = bool(expected) and commit_matches(
            worktree, arguments.branch, arguments.head, arguments.message, expected
        )
        if expected and local_head != arguments.head and not resumed_commit:
            raise ValueError("task worktree の HEAD は指定親または Review Round commit と一致しません")
        if not expected and (local_head != arguments.head or status_entries(worktree)):
            raise ValueError("説明のみの Review Round では指定 HEAD の clean な worktree が必要です")
        thread_state_path = state_path.with_name(f"{state_path.stem}-threads.json")
        thread_state = load_review_thread_state(thread_state_path, digest)
        prior_threads = thread_state["threads"]
        environment = publication_environment()
        pr = inspect_review_target(
            worktree,
            environment,
            arguments.repo,
            arguments.branch,
            arguments.head,
            arguments.pr,
            allow_advanced=resumed_commit or bool(prior_threads),
        )
        active, failed = inspect_review_threads(
            worktree, environment, arguments.repo, arguments.pr, pr, threads
        )
        results.extend(failed)
        needs_viewer = any(
            row.get("isResolved") is True or thread["thread_id"] in prior_threads
            for thread, row in active
        )
        viewer = github_viewer(worktree, environment) if needs_viewer else None
        inspection_commit = local_head if resumed_commit else None
        actions, classified = classify_review_threads(active, thread_state, viewer, inspection_commit)
        results.extend(classified)
        write_json(thread_state_path, thread_state)
        fixes = [thread for thread in actions if thread["kind"] == "fix"]
        explanations = [thread for thread in actions if thread["kind"] == "explanation-only"]
        commit = local_head if resumed_commit else arguments.head
        tree = git(worktree, "rev-parse", "HEAD^{tree}")
        logs = new_runtime("orca-review.")
        published = False
        selected_fix_ids = {thread["thread_id"] for thread in threads if thread["kind"] == "fix"}
        failed_fix_ids = {
            row["thread_id"]
            for row in [*failed, *classified]
            if row["status"] == "failed" and row["thread_id"] in selected_fix_ids
        }
        if fixes and failed_fix_ids:
            previous = load_publication_state(state_path)
            already_published = resumed_commit and isinstance(previous, dict) and previous.get("push") == "succeeded"
            if resumed_commit and not already_published:
                already_published = review_commit_visible(
                    pr, remote_branch_head(worktree, arguments.branch), local_head
                )
            if not already_published:
                results.extend(
                    {
                        "thread_id": thread["thread_id"],
                        "status": "failed",
                        "reason": "選択した fix thread の照合不一致により、一括公開を保留しました",
                    }
                    for thread in fixes
                )
                fixes = []
        if fixes:
            prepared = commit_and_verify(
                arguments,
                expected,
                digest,
                source,
                source_root_path,
                worktree,
                author_name,
                author_email,
                hooks_path,
                state_path,
                purpose="review",
            )
            if prepared is not None:
                commit, tree, identity, logs, state = prepared
                published, push_error = push_review_commit(
                    source_root_path,
                    worktree,
                    environment,
                    arguments.repo,
                    arguments.branch,
                    arguments.head,
                    commit,
                    tree,
                    state,
                    state_path,
                    logs,
                    pr,
                )
            else:
                push_error = "検証に失敗しました"
            if not published:
                results.extend(
                    {
                        "thread_id": thread["thread_id"],
                        "status": "failed",
                        "reason": push_error,
                    }
                    for thread in fixes
                )

        actions = fixes if published else []
        actions = [*actions, *explanations]
        for index, thread in enumerate(actions, 1):
            if thread["kind"] == "fix":
                try:
                    check_publish_target(worktree, arguments.branch, commit, tree)
                except (OSError, ValueError, subprocess.SubprocessError):
                    results.append({
                        "thread_id": thread["thread_id"], "status": "failed",
                        "reason": "公開後に対象を再照合できず、返信と resolve を保留しました",
                    })
                    continue
            body = review_reply_body(thread, commit)
            thread_state["threads"][thread["thread_id"]] = {
                "kind": thread["kind"],
                "body_sha256": hashlib.sha256(body.encode("utf-8")).hexdigest(),
                "status": "started",
            }
            write_json(thread_state_path, thread_state)
            result = reply_to_review_thread(
                worktree,
                environment,
                arguments.repo,
                arguments.pr,
                thread,
                commit,
                logs,
                index,
            )
            if result["status"] == "resolved":
                thread_state["threads"][thread["thread_id"]].update(
                    status="resolved", reply=result["reply"]
                )
                write_json(thread_state_path, thread_state)
            results.append(result)
    status = "complete" if all(row["status"] == "resolved" for row in results) else "partial"
    receipt = {
        "status": status,
        "repo": arguments.repo,
        "pr": arguments.pr,
        "branch": arguments.branch,
        "head": commit,
        "threads": results,
        "log": str(logs),
    }
    write_json(logs / "receipt.json", receipt)
    print(json.dumps(receipt, ensure_ascii=False))
    return 0 if status == "complete" else 1


def check_publish_target(root, branch, head, tree, *, expected_hook_binary=UNSET):
    hook_binary = validate_git_state(root)
    if expected_hook_binary is not UNSET and hook_binary != expected_hook_binary:
        raise ValueError("公開直前に Git hook の選択が変化しました")
    if (
        git(root, "branch", "--show-current") != branch
        or git(root, "rev-parse", "HEAD") != head
        or git(root, "rev-parse", "HEAD^{tree}") != tree
        or status_entries(root)
    ):
        raise ValueError("公開直前に branch・HEAD・tree・作業内容が変化しました")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    publish = commands.add_parser("publish", help="指定変更を commit・検証して push と PR 作成を行う")
    publish.add_argument("--repo", required=True)
    publish.add_argument("--worktree", required=True, type=Path)
    publish.add_argument("--branch", required=True)
    publish.add_argument("--head", required=True)
    publish.add_argument("--old-pr", type=int)
    publish.add_argument("--old-branch")
    publish.add_argument("--start-point")
    publish.add_argument("--message", required=True)
    publish.add_argument("--shell", choices=("default", "wsl"), default="default")
    review = commands.add_parser("review", help="Review Round を検証・公開して返信する")
    review.add_argument("--repo", required=True)
    review.add_argument("--worktree", required=True, type=Path)
    review.add_argument("--branch", required=True)
    review.add_argument("--head", required=True)
    review.add_argument("--pr", required=True, type=int)
    review.add_argument("--shell", choices=("default", "wsl"), default="default")
    merge = commands.add_parser("merge", help="対象 PR を確認して squash merge と配備除外の反映を行う")
    merge.add_argument("--repo", required=True)
    merge.add_argument("--pr", required=True, type=int)
    merge.add_argument("--head", required=True)
    merge.add_argument("--base", required=True, help="承認済みの配備元 main 比較起点")
    internal = commands.add_parser("_commit-and-test", help=argparse.SUPPRESS)
    internal.add_argument("--worktree", required=True, type=Path)
    internal.add_argument("--head", required=True)
    internal.add_argument("--branch", required=True)
    internal.add_argument("--message", required=True)
    internal.add_argument("--manifest", required=True, type=Path)
    internal.add_argument("--test-paths", required=True, type=Path)
    internal.add_argument("--docs", choices=("yes", "no"), required=True)
    internal.add_argument("--author-name", required=True)
    internal.add_argument("--author-email", required=True)
    internal.add_argument("--trusted-source-root", required=True, type=Path)
    internal.add_argument("--trusted-source-head", required=True)
    internal.add_argument("--hooks-path")
    internal.add_argument("--receipt", required=True, type=Path)
    arguments = parser.parse_args()
    try:
        if arguments.command == "publish":
            body, expected = parse_manifest(sys.stdin.buffer, require_body=True)
            return run_publish(arguments, expected, body)
        if arguments.command == "review":
            threads, expected = parse_review_manifest(sys.stdin.buffer)
            return run_review(arguments, threads, expected)
        if arguments.command == "merge":
            from orca_handoff_merge import run_merge

            expected = parse_manifest(sys.stdin.buffer)
            root = source_root()
            validate_git_state(root, validate_hooks=False)
            validate_deployed_source(root)
            return run_merge(
                arguments,
                expected,
                root=root,
                git=git,
                safe_environment=safe_environment,
                publication_environment=publication_environment,
                publication_lock=publication_lock,
                load_publication_state=load_publication_state,
                validate_git_state=validate_git_state,
            )
        trusted_root = source_root()
        trusted_source = repository_identity(trusted_root)
        if (
            not arguments.trusted_source_root.is_absolute()
            or arguments.trusted_source_root.resolve(strict=True) != trusted_root
            or trusted_source["head"] != arguments.trusted_source_head
        ):
            raise ValueError("保護検証の起動元が受入済み source と一致しません")
        trusted_worktree = worktree_identity(
            trusted_source, arguments.worktree, REPOSITORY, arguments.branch
        )
        validate_verification_setup(trusted_source, trusted_worktree)
        with arguments.manifest.open("rb") as manifest_stream:
            changes = parse_manifest(manifest_stream)
        test_paths = json.loads(arguments.test_paths.read_text())
        if not isinstance(test_paths, list) or not all(
            isinstance(path, str) and path and "\x00" not in path for path in test_paths
        ):
            raise ValueError("test path 記録の形式が不正です")
        head = protected_commit_and_test(
            trusted_worktree,
            arguments.head,
            arguments.branch,
            arguments.message,
            changes,
            arguments.docs == "yes",
            test_paths,
            arguments.author_name,
            arguments.author_email,
            arguments.hooks_path,
            arguments.receipt,
        )
        print(f"protected commit verified: {head}", flush=True)
        return 0
    except (OSError, ValueError, TypeError, json.JSONDecodeError, subprocess.SubprocessError) as error:
        print(f"公開準備を停止しました: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
