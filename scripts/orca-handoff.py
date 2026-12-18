"""受入済み dotfiles source から指定変更を commit して検証する。"""

import argparse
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

REPOSITORY = "treflebonbon/dotfiles"
ORIGIN = "https://github.com/treflebonbon/dotfiles"
HEX40 = re.compile(r"[0-9a-f]{40}\Z")
HEX64 = re.compile(r"[0-9a-f]{64}\Z")
MODES = {"100644", "100755", "120000", "000000"}
SENSITIVE_PATHS = {".gitattributes", ".gitmodules"}


def safe_environment(*, verification=False):
    environment = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("GIT_")
        and key not in {"GH_CONFIG_DIR", "GH_TOKEN", "GITHUB_TOKEN"}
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


def parse_manifest(stream):
    try:
        raw = stream.read()
        value = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("manifest は UTF-8 JSON が必要です") from error
    if not isinstance(value, dict) or set(value) != {"changes"}:
        raise ValueError("manifest の形式が不正です")
    changes = value["changes"]
    if not isinstance(changes, list) or not changes:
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
    branch = git(root, "branch", "--show-current")
    origin = git(root, "remote", "get-url", "origin").removesuffix(".git").casefold()
    head = git(root, "rev-parse", "HEAD")
    if branch != "main" or origin != ORIGIN.casefold():
        raise ValueError("配備元は指定 repository の main branch が必要です")
    if git(root, "rev-parse", "refs/remotes/origin/main") != head:
        raise ValueError("配備元 main は受入済み origin/main と一致しません")
    config = subprocess.run(
        ["git", "config", "--local", "--name-only", "--list", "-z"],
        cwd=root,
        env=safe_environment(),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    ).stdout.split(b"\0")
    if any(item.decode("ascii", "ignore").startswith("filter.") for item in config):
        raise ValueError("配備元 Git filter 設定は個別確認が必要です")
    if git(root, "status", "--porcelain=v1", "-z", "--untracked-files=all"):
        raise ValueError("配備元 source にローカル変更があります")
    return {"root": root, "head": head}


def git_commit_settings(root):
    # user.name/email を保護起動前に読み、commit 子プロセスへ値だけ渡す。
    environment = {
        key: value for key, value in os.environ.items() if not key.startswith("GIT_")
    }
    environment.update(GIT_TERMINAL_PROMPT="0")

    def config(name, *, boolean=False):
        command = ["git", "-c", "core.fsmonitor=false", "config"]
        if boolean:
            command.append("--bool")
        command.extend(("--get", name))
        result = subprocess.run(
            command,
            cwd=root,
            env=environment,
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

    name = config("user.name")
    email = config("user.email")
    hooks_path = config("core.hooksPath")
    if not name or not email or any(character in name + email for character in "\r\n\x00"):
        raise ValueError("Git user.name と user.email が必要です")
    if config("commit.gpgsign", boolean=True) == "true":
        raise ValueError("署名付き commit は保護検証内で扱えません")
    if config("core.attributesFile") or config("core.autocrlf", boolean=True) == "true":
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
    if hooks_path and any(character in hooks_path for character in "\r\n\x00"):
        raise ValueError("Git hooksPath が不正です")
    return name, email, hooks_path


def worktree_identity(source, worktree, repo, branch):
    if repo != REPOSITORY:
        raise ValueError("repository は treflebonbon/dotfiles が必要です")
    root = worktree.resolve(strict=True)
    if root == source["root"]:
        raise ValueError("task worktree と配備元 source は別の checkout が必要です")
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
    if origin != ORIGIN.casefold() or actual_branch != branch or branch in ("main", "master"):
        raise ValueError("task worktree の repository・origin・branch が一致しません")
    if git(root, "rev-parse", "refs/remotes/origin/main") != source["head"]:
        raise ValueError("task worktree の比較元が配備元 main と一致しません")
    return root


def status_entries(root):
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
    for part in relative.split("/")[:-1]:
        current = current / part
        metadata = current.lstat()
        if not stat.S_ISDIR(metadata.st_mode):
            raise ValueError(f"変更 path の親 directory が不正です: {relative}")
    try:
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
        if value["mode"] == "000000":
            continue
        tree_entry = git(root, "ls-tree", "-r", "--full-tree", head, "--", path)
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

    if SENSITIVE_PATHS.intersection(expected):
        raise ValueError(".gitattributes と .gitmodules の変更は個別確認が必要です")
    if git(root, "branch", "--show-current") != branch:
        raise ValueError("protected commit 時に branch が変化しました")
    head = git(root, "rev-parse", "HEAD")
    if head == expected_head:
        check_pending_changes(root, expected)
        validate_raw_git_blobs(root, expected)
        git(root, "--literal-pathspecs", "add", "--", *expected.keys(), capture=False)
        try:
            command = ["git", "-c", f"user.name={author_name}", "-c", f"user.email={author_email}"]
            if hooks_path:
                command.extend(("-c", f"core.hooksPath={hooks_path}"))
            command.extend(("--literal-pathspecs", "commit", "--only", "-m", message, "--", *expected.keys()))
            subprocess.run(command, cwd=root, env=safe_environment(), stdin=subprocess.DEVNULL, check=True, timeout=180)
        except (OSError, subprocess.SubprocessError) as error:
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
    write_json(Path(receipt_path), {"status": "verified", "head": head, "tree": tree, "test": "docs" if docs else "bats"})
    return head


def run_publish(arguments, expected):
    source_root_path = source_root()
    source = repository_identity(source_root_path)
    validate_deployed_source(source_root_path)
    from verification_env import new_runtime, write_json

    worktree = worktree_identity(source, arguments.worktree, arguments.repo, arguments.branch)
    if not HEX40.fullmatch(arguments.head):
        raise ValueError("--head は40桁の commit OID が必要です")
    if not re.fullmatch(r"(?:feat|fix|docs|refactor|test|build|ci|chore|perf|revert)(?:\([a-z0-9.-]+\))?: .+", arguments.message):
        raise ValueError("--message は Conventional Commits 形式が必要です")
    if SENSITIVE_PATHS.intersection(expected):
        raise ValueError(".gitattributes と .gitmodules の変更は個別確認が必要です")
    author_name, author_email, hooks_path = git_commit_settings(worktree)
    paths = list(expected)
    test_paths = list(dict.fromkeys([*branch_changed_paths(worktree, source["head"], arguments.head), *paths]))
    logs = new_runtime("orca-handoff.")
    manifest_path = logs / "manifest.json"
    write_json(manifest_path, {"changes": [{"path": path, **expected[path]} for path in paths]})
    test_paths_path = logs / "test-paths.json"
    write_json(test_paths_path, test_paths)
    docs = docs_only(source_root_path, worktree, test_paths, logs)
    receipt_path = logs / "protected-receipt.json"
    script = Path(__file__).resolve()
    inner = [
        sys.executable,
        str(script),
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
        return 1
    try:
        protected = json.loads(receipt_path.read_text())
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"保護検証の証跡がありません。記録: {logs}") from error
    if protected.get("status") != "verified":
        raise ValueError(f"検証後の commit 照合に失敗しました。記録: {logs}")
    head = git(worktree, "rev-parse", "HEAD")
    tree = git(worktree, "rev-parse", "HEAD^{tree}")
    if head != protected.get("head") or tree != protected.get("tree"):
        raise ValueError(f"検証後に HEAD または tree が変化しました。記録: {logs}")
    write_json(
        logs / "receipt.json",
        {
            "status": "verified",
            "repo": arguments.repo,
            "source_head": source["head"],
            "branch": arguments.branch,
            "parent": arguments.head,
            "head": head,
            "tree": tree,
            "test": "docs" if docs else "bats",
            "log": str(logs),
        },
    )
    print(f"commit と検証を確認しました: {head} / 記録: {logs}", flush=True)
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    publish = commands.add_parser("publish", help="指定変更を commit して保護検証する")
    publish.add_argument("--repo", required=True)
    publish.add_argument("--worktree", required=True, type=Path)
    publish.add_argument("--branch", required=True)
    publish.add_argument("--head", required=True)
    publish.add_argument("--message", required=True)
    publish.add_argument("--shell", choices=("default", "wsl"), default="default")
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
    internal.add_argument("--hooks-path")
    internal.add_argument("--receipt", required=True, type=Path)
    arguments = parser.parse_args()
    try:
        if arguments.command == "publish":
            expected = parse_manifest(sys.stdin.buffer)
            return run_publish(arguments, expected)
        with arguments.manifest.open("rb") as manifest_stream:
            changes = parse_manifest(manifest_stream)
        test_paths = json.loads(arguments.test_paths.read_text())
        if not isinstance(test_paths, list) or not all(
            isinstance(path, str) and path and "\x00" not in path for path in test_paths
        ):
            raise ValueError("test path 記録の形式が不正です")
        head = protected_commit_and_test(
            arguments.worktree.resolve(strict=True),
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
