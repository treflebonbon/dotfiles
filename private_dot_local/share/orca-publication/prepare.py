#!/usr/bin/env python3
"""Prepare a verified Orca publication candidate for explicit local confirmation."""

import ast
import copy
import fcntl
import hashlib
import json
import os
import pwd
import re
import selectors
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote

REPOSITORY = "treflebonbon/dotfiles"
ORIGIN = "https://github.com/treflebonbon/dotfiles.git"
DUMMY_DESTINATION = "ローカルのダミー受信先（GitHub への送信なし）"
DUMMY_PR_STATE_FILE = "dummy-pull-requests.json"
DUMMY_PR_LOCK_FILE = "dummy-pull-requests.lock"
MAX_CANDIDATE_BYTES = 1024 * 1024
HOOK_COMMAND = '"$HOME/.local/bin/orca-publication" --hook'


class PreparationError(ValueError):
    pass


def private_directory(path, *, create=False):
    path = Path(path)
    if create:
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.absolute() != path.resolve(strict=True):
        raise PreparationError("公開状態の保存先にリンクがあります")
    metadata = path.lstat()
    if (
        not stat.S_ISDIR(metadata.st_mode)
        or metadata.st_uid != os.getuid()
        or metadata.st_mode & 0o077
    ):
        raise PreparationError("公開状態の保存先は本人専用にしてください")
    return path


def actual_home():
    return Path(pwd.getpwuid(os.getuid()).pw_dir)


def state_home(home=None):
    return (actual_home() if home is None else Path(home)) / ".local/state/orca-publication"


def read_private_file(path, limit):
    try:
        descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except FileNotFoundError:
        return None
    with os.fdopen(descriptor, "rb") as source:
        metadata = os.fstat(source.fileno())
        if (
            not stat.S_ISREG(metadata.st_mode)
            or metadata.st_uid != os.getuid()
            or metadata.st_mode & 0o077
            or metadata.st_size > limit
        ):
            raise PreparationError("公開状態ファイルが不正です")
        return source.read()


def write_private_once(path, encoded):
    path = Path(path)
    try:
        existing = read_private_file(path, MAX_CANDIDATE_BYTES)
    except OSError as error:
        raise PreparationError("公開状態ファイルを確認できません") from error
    if existing is not None:
        if existing != encoded:
            raise PreparationError("既存の公開状態を上書きしません")
        return
    descriptor, temporary_name = tempfile.mkstemp(prefix=".orca-publication-", dir=path.parent)
    temporary = Path(temporary_name)
    try:
        os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, "wb") as output:
            output.write(encoded)
            output.flush()
            os.fsync(output.fileno())
        try:
            os.link(temporary, path, follow_symlinks=False)
        except FileExistsError:
            if read_private_file(path, MAX_CANDIDATE_BYTES) != encoded:
                raise PreparationError("同じ識別子の保存内容が異なります")
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        temporary.unlink(missing_ok=True)


def validate_dummy_pull_requests(value):
    if (
        not isinstance(value, dict)
        or value.keys() != {"schema", "destination", "repository", "pull_requests"}
        or type(value.get("schema")) is not int
        or value.get("schema") != 1
        or value.get("destination") != DUMMY_DESTINATION
        or value.get("repository") != REPOSITORY
        or not isinstance(value.get("pull_requests"), list)
    ):
        raise PreparationError("ローカルのダミー PR 状態が不正です")
    identifiers = set()
    for entry in value["pull_requests"]:
        pull_request = entry.get("pull_request") if isinstance(entry, dict) else None
        auto_values = entry.get("auto_values") if isinstance(entry, dict) else None
        if (
            not isinstance(entry, dict)
            or not {"id", "branch", "target", "state", "head", "pull_request"}.issubset(entry)
            or entry.keys() - {"id", "branch", "target", "state", "head", "pull_request", "auto_values"}
            or not isinstance(entry.get("id"), str)
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", entry["id"])
            or entry["id"] in identifiers
            or not isinstance(entry.get("branch"), str)
            or not entry["branch"]
            or entry["branch"] == "main"
            or entry.get("target") != "main"
            or entry.get("state") not in ("open", "closed", "merged")
            or not isinstance(entry.get("head"), str)
            or not re.fullmatch(r"[0-9a-f]{40}", entry["head"])
            or not isinstance(pull_request, dict)
            or pull_request.keys() != {"title", "body"}
            or not isinstance(pull_request.get("title"), str)
            or not pull_request["title"]
            or not isinstance(pull_request.get("body"), str)
            or (
                "auto_values" in entry
                and (
                    not isinstance(auto_values, dict)
                    or auto_values.keys() - {"title", "body"}
                    or any(not isinstance(item, str) for item in auto_values.values())
                )
            )
        ):
            raise PreparationError("ローカルのダミー PR 記録が不正です")
        identifiers.add(entry["id"])
    return value["pull_requests"]


def load_dummy_pull_requests(state_home):
    state_home = private_directory(state_home)
    path = state_home / DUMMY_PR_STATE_FILE
    try:
        encoded = read_private_file(path, MAX_CANDIDATE_BYTES)
    except OSError as error:
        raise PreparationError("ローカルのダミー PR 状態を確認できません") from error
    if encoded is None:
        raise PreparationError("ローカルのダミー PR 状態が初期化されていません")
    try:
        state = json.loads(encoded)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise PreparationError("ローカルのダミー PR 状態を読めません") from error
    return validate_dummy_pull_requests(state)


def initialize_dummy_pull_requests(state_home):
    state_home = private_directory(state_home)
    path = state_home / DUMMY_PR_STATE_FILE
    try:
        existing = read_private_file(path, MAX_CANDIDATE_BYTES)
    except OSError as error:
        raise PreparationError("ローカルのダミー PR 状態を確認できません") from error
    if existing is None:
        initial = {
            "schema": 1,
            "destination": DUMMY_DESTINATION,
            "repository": REPOSITORY,
            "pull_requests": [],
        }
        try:
            write_private_once(
                path,
                (json.dumps(initial, ensure_ascii=False, sort_keys=True) + "\n").encode(
                    "utf-8"
                ),
            )
        except OSError as error:
            raise PreparationError("ローカルのダミー PR 状態を初期化できません") from error
    entries = load_dummy_pull_requests(state_home)
    try:
        write_private_once(
            state_home / DUMMY_PR_LOCK_FILE,
            b"",
        )
    except OSError as error:
        raise PreparationError("ローカルのダミー PR lock を初期化できません") from error
    return entries


def _replace_dummy_pull_requests(state_home, pull_requests):
    state_home = private_directory(state_home)
    path = state_home / DUMMY_PR_STATE_FILE
    state = {
        "schema": 1,
        "destination": DUMMY_DESTINATION,
        "repository": REPOSITORY,
        "pull_requests": pull_requests,
    }
    validate_dummy_pull_requests(state)
    load_dummy_pull_requests(state_home)
    encoded = (json.dumps(state, ensure_ascii=False, sort_keys=True) + "\n").encode(
        "utf-8"
    )
    if len(encoded) > MAX_CANDIDATE_BYTES:
        raise PreparationError("ローカルのダミー PR 状態が上限を超えています")
    descriptor, temporary_name = tempfile.mkstemp(prefix=".dummy-prs-", dir=state_home)
    temporary = Path(temporary_name)
    try:
        os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, "wb") as output:
            output.write(encoded)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, path)
        directory = os.open(state_home, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        temporary.unlink(missing_ok=True)
    return path


@contextmanager
def dummy_pull_request_transaction(state_home):
    state_home = private_directory(state_home)
    lock_path = state_home / DUMMY_PR_LOCK_FILE
    try:
        descriptor = os.open(
            lock_path, os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
        )
    except OSError as error:
        raise PreparationError("ローカルのダミー PR lock を確認できません") from error
    try:
        metadata = os.fstat(descriptor)
        if (
            not stat.S_ISREG(metadata.st_mode)
            or metadata.st_uid != os.getuid()
            or metadata.st_mode & 0o077
            or metadata.st_size != 0
        ):
            raise PreparationError("ローカルのダミー PR lock が不正です")
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        pull_requests = load_dummy_pull_requests(state_home)
        try:
            yield pull_requests
        except BaseException:
            raise
        else:
            _replace_dummy_pull_requests(state_home, pull_requests)
    finally:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_UN)
        finally:
            os.close(descriptor)


def find_dummy_pull_requests(state_home, branch, target="main"):
    if (
        not isinstance(branch, str)
        or not branch
        or target != "main"
    ):
        raise PreparationError("対象外のダミー受信先です")
    return [
        entry
        for entry in load_dummy_pull_requests(state_home)
        if entry["branch"] == branch and entry["target"] == target
    ]


def pull_request_plan(requested_operation, matches, desired=None):
    if requested_operation not in ("create", "update") or not isinstance(matches, list):
        raise PreparationError("PR 操作または照合結果が不正です")
    if len(matches) > 1:
        raise PreparationError("同じブランチとマージ先に複数の PR があり停止しました")
    if not matches:
        if requested_operation != "create":
            raise PreparationError("更新対象の開いた PR がありません")
        fields = {
            name: {
                "action": "send",
                "reason": "create",
                "description": "新規 PR に設定",
            }
            for name in ("title", "body")
        }
        return {
            "operation": "create",
            "existing_pull_request": {"state": "none"},
            "pull_request_fields": fields,
            "pull_request": None if desired is None else copy.deepcopy(desired),
            "pull_request_auto_values": {} if desired is None else copy.deepcopy(desired),
        }

    existing = matches[0]
    if not isinstance(existing, dict) or existing.get("state") != "open":
        raise PreparationError("一致する PR が閉鎖済み、マージ済み、または照合不能のため停止しました")
    current = existing.get("pull_request")
    previous_auto_values = existing.get("auto_values", {})
    if (
        not isinstance(current, dict)
        or current.keys() != {"title", "body"}
        or not isinstance(previous_auto_values, dict)
    ):
        raise PreparationError("既存 PR のタイトル・本文の履歴を照合できません")

    fields = {}
    effective = {}
    next_auto_values = {}
    for name in ("title", "body"):
        if name not in previous_auto_values:
            action, reason = "keep", "history_unknown"
        elif current[name] != previous_auto_values[name]:
            action, reason = "keep", "manually_edited"
        else:
            action, reason = "send", "unchanged"
        descriptions = {
            "unchanged": "前回の自動設定値と一致するため更新",
            "manually_edited": "手編集済みのため保持",
            "history_unknown": "前回の自動設定値が不明のため保持",
        }
        fields[name] = {
            "action": action,
            "reason": reason,
            "description": descriptions[reason],
        }
        if action == "send":
            if desired is not None:
                effective[name] = desired[name]
                next_auto_values[name] = desired[name]
        else:
            if desired is not None:
                effective[name] = current[name]
            if name in previous_auto_values:
                next_auto_values[name] = previous_auto_values[name]
    return {
        "operation": "update",
        "existing_pull_request": copy.deepcopy(existing),
        "pull_request_fields": fields,
        "pull_request": None if desired is None else effective,
        "pull_request_auto_values": next_auto_values,
    }


def assert_dummy_pull_request_unchanged(state_home, candidate):
    matches = find_dummy_pull_requests(
        state_home, candidate["branch"], candidate["target"]
    )
    expected = candidate["existing_pull_request"]
    if candidate["operation"] == "create":
        unchanged = expected == {"state": "none"} and not matches
    else:
        unchanged = (
            len(matches) == 1
            and expected.get("state") == "open"
            and matches[0] == expected
        )
    if not unchanged:
        raise PreparationError("PR 状態が候補準備後に変わりました。候補を作り直してください")
    return None if not matches else copy.deepcopy(matches[0])


def apply_dummy_pull_request(state_home, candidate, new_id):
    if not isinstance(new_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", new_id):
        raise PreparationError("ダミー PR 識別子が不正です")
    with dummy_pull_request_transaction(state_home) as pull_requests:
        matches = [
            item
            for item in pull_requests
            if item["branch"] == candidate["branch"]
            and item["target"] == candidate["target"]
        ]
        expected = candidate["existing_pull_request"]
        if candidate["operation"] == "create":
            if expected != {"state": "none"} or matches:
                raise PreparationError("PR 状態が候補準備後に変わりました。候補を作り直してください")
            result = {
                "id": new_id,
                "branch": candidate["branch"],
                "target": candidate["target"],
                "state": "open",
                "head": candidate["head"],
                "pull_request": copy.deepcopy(candidate["pull_request"]),
                "auto_values": copy.deepcopy(candidate["pull_request_auto_values"]),
            }
            pull_requests.append(result)
        else:
            if len(matches) != 1 or matches[0] != expected or expected.get("state") != "open":
                raise PreparationError("PR 状態が候補準備後に変わりました。候補を作り直してください")
            result = copy.deepcopy(matches[0])
            for name in ("title", "body"):
                if candidate["pull_request_fields"][name]["action"] == "send":
                    result["pull_request"][name] = candidate["pull_request"][name]
            result["head"] = candidate["head"]
            if candidate["pull_request_auto_values"]:
                result["auto_values"] = copy.deepcopy(candidate["pull_request_auto_values"])
            else:
                result.pop("auto_values", None)
            pull_requests[pull_requests.index(matches[0])] = result
    return copy.deepcopy(result)


def load_registration(directory=None):
    directory = state_home() if directory is None else Path(directory)
    try:
        private_directory(directory)
    except FileNotFoundError:
        return None
    encoded = read_private_file(directory / "registration.json", 16384)
    if encoded is None:
        return None
    try:
        registration = json.loads(encoded)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise PreparationError("専用 worktree の登録を読めません") from error
    required = {
        "schema",
        "root",
        "common_identity",
        "repository",
        "origin",
        "destination",
        "target",
    }
    if (
        not isinstance(registration, dict)
        or registration.keys() != required
        or registration.get("schema") != 1
        or registration.get("repository") != REPOSITORY
        or registration.get("origin") != ORIGIN
        or registration.get("destination") != DUMMY_DESTINATION
        or registration.get("target") != "main"
        or not isinstance(registration.get("root"), str)
        or not isinstance(registration.get("common_identity"), str)
    ):
        raise PreparationError("専用 worktree の登録内容が不正です")
    return registration


def trusted_path():
    paths = []
    for value in os.environ.get("PATH", "").split(os.pathsep):
        path = Path(value)
        if re.fullmatch(r"/nix/store/[\w.+-]+/bin", value) and path.resolve() == path:
            paths.append(value)
        elif value in ("/usr/bin", "/bin") and path.is_dir():
            paths.append(value)
    nix_profile = Path("/nix/var/nix/profiles/default/bin")
    try:
        resolved_nix_profile = nix_profile.resolve(strict=True)
    except OSError:
        resolved_nix_profile = None
    if (
        resolved_nix_profile is not None
        and resolved_nix_profile.is_relative_to("/nix/store")
        and resolved_nix_profile.name == "bin"
    ):
        paths.append(str(resolved_nix_profile))
    return os.pathsep.join(dict.fromkeys(paths))


def command_environment(home=None, *, git_home=False):
    return {
        "HOME": "/nonexistent" if git_home else str(actual_home() if home is None else home),
        "PATH": trusted_path(),
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_NO_REPLACE_OBJECTS": "1",
        "GIT_OPTIONAL_LOCKS": "0",
        "NIX_REMOTE": "daemon",
    }


def start_candidate_service(candidate_id, root):
    executable = shutil.which("uv", path=trusted_path())
    if executable is None:
        raise PreparationError("信頼済み uv を起動できません")
    environment = command_environment()
    for name in ("WSL_INTEROP", "WSL_DISTRO_NAME"):
        if name in os.environ:
            environment[name] = os.environ[name]
    try:
        process = subprocess.Popen(
            [
                executable,
                "run",
                "--script",
                str(Path(__file__).with_name("server.py")),
                "--",
                "--serve",
                candidate_id,
            ],
            cwd=root,
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            start_new_session=True,
        )
    except OSError as error:
        raise PreparationError("候補確認サービスを起動できません") from error

    started = False
    try:
        with selectors.DefaultSelector() as selector:
            selector.register(process.stdout, selectors.EVENT_READ)
            if not selector.select(timeout=45):
                raise PreparationError("候補確認サービスの起動が時間切れです")
            line = process.stdout.readline()
        response = json.loads(line)
        origin = response.get("origin") if isinstance(response, dict) else None
        if (
            response.get("candidate_id") != candidate_id
            or not isinstance(origin, str)
            or not re.fullmatch(r"http://localhost:[1-9][0-9]{0,4}", origin)
            or process.poll() is not None
        ):
            raise PreparationError("候補確認サービスの起動結果が不正です")
        started = True
        return origin
    except (OSError, ValueError, json.JSONDecodeError, AttributeError) as error:
        raise PreparationError("候補確認サービスの起動結果を読めません") from error
    finally:
        process.stdout.close()
        if not started and process.poll() is None:
            try:
                os.killpg(process.pid, signal.SIGTERM)
                process.wait(timeout=5)
            except (OSError, subprocess.TimeoutExpired):
                pass


def git(root, *arguments):
    executable = shutil.which("git", path=trusted_path())
    if executable is None:
        raise PreparationError("信頼済み Git を起動できません")
    try:
        result = subprocess.run(
            [
                executable,
                "-c",
                "core.fsmonitor=false",
                "-c",
                "core.hooksPath=/dev/null",
                *arguments,
            ],
            cwd=root,
            env=command_environment(git_home=True),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            check=True,
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise PreparationError("Git の状態を照合できません") from error
    return result.stdout.rstrip("\n")


def delegate(root, branch, head, operation):
    home = actual_home()
    executable = home / ".local/bin/codex-local-git"
    try:
        metadata = executable.lstat()
    except OSError as error:
        raise PreparationError("配備済み Git 委譲を確認できません") from error
    if (
        not stat.S_ISREG(metadata.st_mode)
        or metadata.st_uid != os.getuid()
        or metadata.st_mode & 0o022
    ):
        raise PreparationError("配備済み Git 委譲が信頼できません")
    if operation not in ("query", "verify"):
        raise PreparationError("対象外の公開操作です")
    flag = (
        "--query-public-verification"
        if operation == "query"
        else "--verify-publication-candidate"
    )
    try:
        result = subprocess.run(
            [sys.executable, "-I", str(executable), flag, branch, head],
            cwd=root,
            env=command_environment(home),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            check=True,
            timeout=900 if operation == "verify" else 30,
        )
        response = json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError) as error:
        raise PreparationError("公開用の検証結果を照会できません") from error
    if not isinstance(response, dict):
        raise PreparationError("公開用の検証結果が不正です")
    return response


def worktree_info(root):
    root = Path(root)
    link = root / ".git"
    try:
        metadata = link.lstat()
    except OSError as error:
        raise PreparationError("linked worktree を確認できません") from error
    if not stat.S_ISREG(metadata.st_mode) or link.is_symlink():
        raise PreparationError("linked worktree が必要です")
    pointer = link.read_text(encoding="utf-8").rstrip("\n")
    git_dir = Path(pointer.removeprefix("gitdir: "))
    if (
        pointer != f"gitdir: {git_dir}"
        or not git_dir.is_absolute()
        or git_dir.resolve(strict=True) != git_dir
    ):
        raise PreparationError("worktree の Git 所属が不正です")
    common = Path(
        git(root, "rev-parse", "--path-format=absolute", "--git-common-dir")
    )
    if (
        git_dir.parent != common / "worktrees"
        or (git_dir / "gitdir").read_text(encoding="utf-8").strip() != str(link)
        or common.resolve(strict=True) != common
    ):
        raise PreparationError("worktree の Git 所属が一致しません")
    info = common.stat()
    identity = f"{info.st_dev}:{info.st_ino}"
    return git_dir, common, identity


def fetch_main(root):
    executable = shutil.which("git", path=trusted_path())
    if executable is None:
        raise PreparationError("信頼済み Git を起動できません")
    try:
        subprocess.run(
            [
                executable,
                "-c",
                "core.fsmonitor=false",
                "-c",
                "core.hooksPath=/dev/null",
                "-c",
                "credential.helper=",
                "-c",
                "http.followRedirects=false",
                "fetch",
                "--no-tags",
                "--no-recurse-submodules",
                "--no-auto-maintenance",
                "--no-write-fetch-head",
                ORIGIN,
                "refs/heads/main:refs/remotes/origin/main",
            ],
            cwd=root,
            env=command_environment(git_home=True),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise PreparationError("公開 main を匿名で更新できません") from error


def candidate_template(server_path=None):
    path = Path(server_path) if server_path is not None else Path(__file__).with_name("server.py")
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in tree.body:
            if isinstance(node, ast.Assign) and any(
                isinstance(target, ast.Name) and target.id == "CANDIDATE"
                for target in node.targets
            ):
                value = ast.literal_eval(node.value)
                if isinstance(value, dict):
                    return value
    except (OSError, SyntaxError, ValueError) as error:
        raise PreparationError("公開候補の基準データを確認できません") from error
    raise PreparationError("公開候補の基準データがありません")


def owned_directory(path, *, create=False):
    path = Path(path)
    if create:
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.absolute() != path.resolve(strict=True):
        raise PreparationError("登録先にリンクがあります")
    metadata = path.lstat()
    if (
        not stat.S_ISDIR(metadata.st_mode)
        or metadata.st_uid != os.getuid()
        or metadata.st_mode & 0o022
    ):
        raise PreparationError("登録先の directory が不正です")
    return path


def wsl2_orca():
    return (
        sys.platform == "linux"
        and "microsoft" in os.uname().release.lower()
        and os.environ.get("WSL_INTEROP")
    )


def publication_hook():
    return {
        "hooks": [
            {
                "type": "command",
                "command": HOOK_COMMAND,
                "timeout": 900,
            }
        ]
    }


def read_project_hooks(path):
    try:
        descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except FileNotFoundError:
        return {"hooks": {}}, None
    with os.fdopen(descriptor, "rb") as source:
        metadata = os.fstat(source.fileno())
        if (
            not stat.S_ISREG(metadata.st_mode)
            or metadata.st_uid != os.getuid()
            or metadata.st_mode & 0o022
            or metadata.st_size > MAX_CANDIDATE_BYTES
        ):
            raise PreparationError("project hooks.json が不正です")
        try:
            value = json.loads(source.read())
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise PreparationError("project hooks.json を読めません") from error
    if not isinstance(value, dict) or not isinstance(value.get("hooks"), dict):
        raise PreparationError("project hooks.json の形式が不正です")
    return value, stat.S_IMODE(metadata.st_mode)


def write_project_hooks(path, value, mode):
    encoded = (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    if len(encoded) > MAX_CANDIDATE_BYTES:
        raise PreparationError("project hooks.json が上限を超えています")
    descriptor, temporary_name = tempfile.mkstemp(prefix=".hooks-", dir=path.parent)
    temporary = Path(temporary_name)
    try:
        os.fchmod(descriptor, 0o600 if mode is None else mode)
        with os.fdopen(descriptor, "wb") as output:
            output.write(encoded)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        temporary.unlink(missing_ok=True)


def install_project_hook(root):
    codex_dir = owned_directory(Path(root) / ".codex", create=True)
    hook_path = codex_dir / "hooks.json"
    config, mode = read_project_hooks(hook_path)
    hooks = config["hooks"]
    events = hooks.setdefault("UserPromptSubmit", [])
    if not isinstance(events, list):
        raise PreparationError("project UserPromptSubmit hook が不正です")
    entry = publication_hook()
    if not any(
        isinstance(group, dict)
        and isinstance(group.get("hooks"), list)
        and any(
            isinstance(hook, dict)
            and hook.get("type") == "command"
            and hook.get("command") == HOOK_COMMAND
            for hook in group["hooks"]
        )
        for group in events
    ):
        events.append(entry)
        write_project_hooks(hook_path, config, mode)


def register_worktree(
    root=None, home=None, state_directory=None, *, wsl2=None
):
    if wsl2 is None:
        wsl2 = wsl2_orca()
    if not wsl2:
        raise PreparationError("WSL2 の Orca worktree から登録してください")

    home = actual_home() if home is None else Path(home).resolve(strict=True)
    root = Path.cwd() if root is None else Path(root)
    root = root.resolve(strict=True)
    workspaces = home / "orca/workspaces/dotfiles"
    if root.parent != workspaces.resolve(strict=True):
        raise PreparationError("dotfiles 専用 worktree の root が必要です")
    _, _, common_identity = worktree_info(root)
    if git(root, "remote", "get-url", "origin") != ORIGIN:
        raise PreparationError("origin が dotfiles repository ではありません")
    if git(root, "symbolic-ref", "refs/remotes/origin/HEAD") != "refs/remotes/origin/main":
        raise PreparationError("既定ブランチが main ではありません")
    branch = git(root, "symbolic-ref", "--quiet", "--short", "HEAD")
    head = git(root, "rev-parse", "--verify", "HEAD^{commit}")
    if branch == "main":
        raise PreparationError("topic branch の worktree が必要です")

    prior = delegate(root, branch, head, "query")
    if prior.get("status") not in ("passed", "missing"):
        raise PreparationError("公開用の検証条件を確認できません")
    fetch_main(root)
    current = delegate(root, branch, head, "query")
    if current.get("status") not in ("passed", "missing"):
        raise PreparationError("公開用の検証条件が変わりました")

    registration = {
        "schema": 1,
        "root": str(root),
        "common_identity": common_identity,
        "repository": REPOSITORY,
        "origin": ORIGIN,
        "destination": DUMMY_DESTINATION,
        "target": "main",
    }
    directory = private_directory(
        state_home(home) if state_directory is None else state_directory, create=True
    )
    existing = load_registration(directory)
    if existing is not None and existing != registration:
        raise PreparationError("別の worktree が既に登録されています")
    initialize_dummy_pull_requests(directory)
    write_private_once(
        directory / "registration.json",
        (json.dumps(registration, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8"),
    )
    install_project_hook(root)
    return registration


def candidate_path(candidate_id_value, state_home, *, create=False):
    if not isinstance(candidate_id_value, str) or not re.fullmatch(
        r"[0-9a-f]{64}", candidate_id_value
    ):
        raise PreparationError("公開候補の識別子が不正です")
    state_home = private_directory(state_home)
    directory = state_home / "candidates"
    if create:
        try:
            directory.mkdir(mode=0o700)
        except FileExistsError:
            pass
    elif not directory.exists():
        return None
    directory = private_directory(directory)
    return directory / f"{candidate_id_value}.json"


def load_candidate(candidate_id_value, state_home):
    path = candidate_path(candidate_id_value, state_home)
    if path is None:
        return None
    try:
        descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except FileNotFoundError:
        return None
    with os.fdopen(descriptor, "rb") as source:
        metadata = os.fstat(source.fileno())
        if (
            not stat.S_ISREG(metadata.st_mode)
            or metadata.st_uid != os.getuid()
            or metadata.st_mode & 0o077
            or metadata.st_size > MAX_CANDIDATE_BYTES
        ):
            raise PreparationError("保存済み公開候補が不正です")
        try:
            candidate = json.loads(source.read())
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise PreparationError("保存済み公開候補を読めません") from error
    if not isinstance(candidate, dict) or candidate_id(candidate) != candidate_id_value:
        raise PreparationError("保存済み公開候補の内容が一致しません")
    return candidate


def store_candidate(candidate, state_home):
    if not isinstance(candidate, dict) or candidate.get("id") != candidate_id(candidate):
        raise PreparationError("公開候補の内容と識別子が一致しません")
    encoded = canonical_candidate(candidate)
    if len(encoded) > MAX_CANDIDATE_BYTES:
        raise PreparationError("公開候補が表示上限を超えています")
    path = candidate_path(candidate["id"], state_home, create=True)
    descriptor, temporary_name = tempfile.mkstemp(prefix=".candidate-", dir=path.parent)
    temporary = Path(temporary_name)
    try:
        os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, "wb") as output:
            output.write(encoded)
            output.flush()
            os.fsync(output.fileno())
        try:
            os.link(temporary, path, follow_symlinks=False)
        except FileExistsError:
            if canonical_candidate(load_candidate(candidate["id"], state_home)) != encoded:
                raise PreparationError("同じ識別子の保存内容が異なります")
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        temporary.unlink(missing_ok=True)
    return path


def request_operation(prompt):
    if prompt == "PR作成":
        return "create"
    if prompt == "PR更新":
        return "update"
    return None


def pull_request_body(subject, body, head):
    if body.strip():
        return body
    return (
        "## 概要\n\n"
        f"{subject}\n\n"
        "## 検証\n\n"
        "公開用の隔離検証に成功しました。\n\n"
        f"対象 HEAD: `{head}`"
    )


def is_dedicated_worktree_root(path):
    try:
        root = Path(path).resolve(strict=True)
        expected_parent = (actual_home() / "orca/workspaces/dotfiles").resolve(
            strict=True
        )
    except (OSError, TypeError, ValueError):
        return False
    return root.parent == expected_parent


def hook_context(message):
    return {
        "hookSpecificOutput": {
            "hookEventName": "UserPromptSubmit",
            "additionalContext": (
                f"Orca 公開候補の準備結果: {message} "
                "この内容を同じ会話で利用者へ報告してください。認証や送信は開始しません。"
            ),
        }
    }


def git_snapshot(root):
    branch = git(root, "symbolic-ref", "--quiet", "--short", "HEAD")
    head = git(root, "rev-parse", "--verify", "HEAD^{commit}")
    target_head = git(root, "rev-parse", "--verify", "refs/remotes/origin/main^{commit}")
    if branch == "main" or git(root, "status", "--porcelain=v1", "--untracked-files=all"):
        raise PreparationError("クリーンな topic worktree が必要です")
    commits = git(
        root, "rev-list", "--reverse", "--topo-order", f"{target_head}..{head}"
    ).splitlines()
    if not commits or commits[-1] != head:
        raise PreparationError("公開するコミット履歴を確認できません")
    history = []
    for commit in commits:
        parents = git(root, "rev-list", "--parents", "--no-walk", commit).split()
        if len(parents) < 2:
            raise PreparationError("公開するコミットの親を確認できません")
        title = git(root, "show", "-s", "--format=%s", commit)
        commit_diff = git(
            root,
            "diff",
            "--no-ext-diff",
            "--no-textconv",
            "--no-color",
            "--binary",
            parents[1],
            commit,
        )
        if not title:
            raise PreparationError("コミットのタイトルを確認できません")
        history.append({"commit": commit, "title": title, "diff": commit_diff})
    subject = git(root, "show", "-s", "--format=%s", head)
    body = git(root, "show", "-s", "--format=%b", head)
    diff = git(
        root,
        "diff",
        "--no-ext-diff",
        "--no-textconv",
        "--no-color",
        "--binary",
        f"{target_head}...{head}",
    )
    if not subject or not diff:
        raise PreparationError("コミットのタイトルまたは差分を確認できません")
    return {
        "branch": branch,
        "head": head,
        "target_head": target_head,
        "history": history,
        "diff": diff,
        "pull_request": {
            "title": subject,
            "body": pull_request_body(subject, body, head),
        },
    }


def prepare_for_conversation(event, registration, state_home, requested_operation="create"):
    home = actual_home()
    root = Path(event["cwd"]).resolve(strict=True)
    expected_parent = home / "orca/workspaces/dotfiles"
    if (
        root != Path(registration["root"])
        or root.parent != expected_parent.resolve(strict=True)
    ):
        raise PreparationError("登録済みの Orca worktree と一致しません")
    _, _, common_identity = worktree_info(root)
    if common_identity != registration["common_identity"]:
        raise PreparationError("登録済み repository が変わりました")

    branch = git(root, "symbolic-ref", "--quiet", "--short", "HEAD")
    head = git(root, "rev-parse", "--verify", "HEAD^{commit}")
    delegate(root, branch, head, "query")
    initial_matches = find_dummy_pull_requests(state_home, branch, "main")
    pull_request_plan(requested_operation, initial_matches)
    fetch_main(root)
    before = git_snapshot(root)
    verification = delegate(root, before["branch"], before["head"], "query")
    if verification.get("status") == "missing":
        delegate(root, before["branch"], before["head"], "verify")
        verification = delegate(root, before["branch"], before["head"], "query")
    if verification.get("status") != "passed":
        raise PreparationError("公開用の隔離検証が成功していません")
    fetch_main(root)
    after = git_snapshot(root)
    if before != after:
        raise PreparationError("検証中に作業先または対象コミットが変わりました")
    if find_dummy_pull_requests(state_home, before["branch"], "main") != initial_matches:
        raise PreparationError("候補準備中にダミー受信先の PR 状態が変わりました")
    if verification.get("head") != before["head"] or verification.get("main") != before["target_head"]:
        raise PreparationError("検証記録の対象が候補と一致しません")

    _, _, final_identity = worktree_info(root)
    if final_identity != registration["common_identity"]:
        raise PreparationError("候補準備中に repository が変わりました")
    worktree_id = hashlib.sha256(
        f"{root}\0{final_identity}".encode("utf-8")
    ).hexdigest()
    snapshot = {
        **before,
        "requested_operation": requested_operation,
        "conversation_id": event["session_id"],
        "worktree_id": worktree_id,
        "existing_pull_request": (
            {"state": "none"} if not initial_matches else initial_matches[0]
        ),
        "verification": verification,
    }
    candidate = prepare_candidate(candidate_template(), snapshot)
    if find_dummy_pull_requests(state_home, before["branch"], "main") != initial_matches:
        raise PreparationError("候補準備中にダミー受信先の PR 状態が変わりました")
    store_candidate(candidate, state_home)
    return candidate


def handle_prompt(event, *, wsl2=None, state_dir=None, listener_start=None):
    if not isinstance(event, dict) or event.get("hook_event_name") != "UserPromptSubmit":
        return None
    operation = request_operation(event.get("prompt"))
    if operation is None:
        return None
    if wsl2 is None:
        wsl2 = "microsoft" in os.uname().release.lower() and bool(
            os.environ.get("WSL_INTEROP")
        )
    if not wsl2:
        return hook_context("WSL2 の Orca からのみ準備できます。")
    if not all(
        isinstance(event.get(field), str) and event[field]
        for field in ("session_id", "turn_id", "cwd")
    ):
        return hook_context("会話または作業先を確認できません。")
    if not is_dedicated_worktree_root(event["cwd"]):
        return None
    directory = state_home() if state_dir is None else Path(state_dir)
    try:
        registration = load_registration(directory)
        if registration is None:
            return hook_context(
                "専用 worktree が未登録です。WSL2 の Orca 端末で対象 worktree の root に移動し、"
                "`orca-publication --register-worktree` を実行して初回登録してください。"
            )
        if registration["root"] != str(Path(event["cwd"]).resolve(strict=True)):
            return None
        candidate = prepare_for_conversation(
            event, registration, directory, operation
        )
        origin = (listener_start or start_candidate_service)(
            candidate["id"], registration["root"]
        )
    except PreparationError as error:
        return hook_context(f"候補準備を停止しました。理由: {error}")
    except (OSError, subprocess.SubprocessError, ValueError, KeyError):
        return hook_context("候補準備中に状態を確認できず停止しました。")
    wait_query = (
        f"conversation_id={quote(candidate['conversation_id'], safe='')}"
        "&timeout=30"
    )
    wait_url = f"{origin}/api/results/{candidate['id']}/wait?{wait_query}"
    wait_command = f"curl --fail --silent --show-error --max-time 35 '{wait_url}'"
    exclusions = [
        f"{'タイトル' if name == 'title' else '本文'}（{field['description']}）"
        for name, field in candidate["pull_request_fields"].items()
        if field["action"] == "keep"
    ]
    exclusion_summary = (
        "送信から除外して保持する項目: " + "、".join(exclusions) + "。"
        if exclusions
        else "PR タイトルと本文を更新対象に含めます。"
    )
    action = "新規 PR を作成" if candidate["operation"] == "create" else "既存 PR を再利用して更新"
    return hook_context(
        f"候補準備完了。候補 ID: {candidate['id']}。"
        f"ブランチ: {candidate['branch']}。HEAD: {candidate['head']}。"
        f"操作: {action}。{exclusion_summary}"
        f"本人確認リンク: {origin}/open/{candidate['id']}。"
        "リンクを開くと Windows の確認アプリだけが起動し、認証も送信も始まりません。"
        "本人が表示内容を確認して明示的に確定し、パスキー認証が成功した場合だけ、"
        "WSL2 内のローカル・ダミー受信先へ push と PR 操作を各1件送ります。"
        "GitHub には書き込みません。結果を返すときは、元の会話で次の読み取り専用 GET を実行してください: "
        f"{wait_command}。pending の場合は同じ URL を必要に応じて再照会します。"
    )


def canonical_candidate(candidate):
    return json.dumps(
        candidate, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def candidate_id(candidate):
    payload = dict(candidate)
    payload.pop("id", None)
    return hashlib.sha256(canonical_candidate(payload)).hexdigest()


def recompute_candidate(candidate, snapshot, *, template=None):
    if (
        not isinstance(candidate, dict)
        or not isinstance(candidate.get("id"), str)
        or candidate.get("id") != candidate_id(candidate)
    ):
        raise PreparationError("既存候補の内容と識別子が一致しません")
    return prepare_candidate(
        candidate_template() if template is None else template, snapshot
    )


def candidate_matches(candidate, snapshot, *, template=None):
    try:
        refreshed = recompute_candidate(candidate, snapshot, template=template)
    except PreparationError:
        return False
    return candidate["id"] == refreshed["id"]


def prepare_candidate(template, snapshot):
    if not isinstance(template, dict) or not isinstance(snapshot, dict):
        raise PreparationError("公開候補の形式が不正です")
    if (
        template.get("repository") != REPOSITORY
        or template.get("destination") != DUMMY_DESTINATION
        or template.get("target") != "main"
    ):
        raise PreparationError("承認済みの送信先条件と一致しません")
    commit = snapshot.get("head")
    target_head = snapshot.get("target_head")
    history = snapshot.get("history")
    diff = snapshot.get("diff")
    pull_request = snapshot.get("pull_request")
    existing_pull_request = snapshot.get("existing_pull_request")
    requested_operation = snapshot.get("requested_operation")
    verification = snapshot.get("verification")
    if (
        not isinstance(commit, str)
        or not re.fullmatch(r"[0-9a-f]{40}", commit)
        or not isinstance(target_head, str)
        or not re.fullmatch(r"[0-9a-f]{40}", target_head)
        or not isinstance(snapshot.get("branch"), str)
        or not snapshot["branch"]
        or snapshot["branch"] == "main"
        or not isinstance(snapshot.get("conversation_id"), str)
        or not snapshot["conversation_id"]
        or not isinstance(snapshot.get("worktree_id"), str)
        or not re.fullmatch(r"[0-9a-f]{64}", snapshot["worktree_id"])
        or not isinstance(diff, str)
        or not diff
        or len(diff.encode("utf-8")) > MAX_CANDIDATE_BYTES
        or not isinstance(history, list)
        or not history
        or any(
            not isinstance(item, dict)
            or not isinstance(item.get("commit"), str)
            or not re.fullmatch(r"[0-9a-f]{40}", item["commit"])
            or not isinstance(item.get("title"), str)
            or not item["title"]
            or not isinstance(item.get("diff"), str)
            for item in history
        )
        or history[-1]["commit"] != commit
        or len({item["commit"] for item in history}) != len(history)
        or not isinstance(pull_request, dict)
        or not isinstance(pull_request.get("title"), str)
        or not pull_request["title"]
        or not isinstance(pull_request.get("body"), str)
        or requested_operation not in ("create", "update")
        or not isinstance(existing_pull_request, dict)
        or not isinstance(verification, dict)
        or verification.get("status") != "passed"
        or verification.get("head") != commit
        or verification.get("main") != target_head
        or not isinstance(verification.get("policy"), str)
        or not re.fullmatch(r"[0-9a-f]{64}", verification["policy"])
    ):
        raise PreparationError("候補の履歴または検証記録を確認できません")

    if existing_pull_request == {"state": "none"}:
        matches = []
    else:
        try:
            validate_dummy_pull_requests(
                {
                    "schema": 1,
                    "destination": DUMMY_DESTINATION,
                    "repository": REPOSITORY,
                    "pull_requests": [existing_pull_request],
                }
            )
        except PreparationError:
            raise PreparationError("既存 PR の状態を照合できません") from None
        if (
            existing_pull_request["branch"] != snapshot["branch"]
            or existing_pull_request["target"] != "main"
        ):
            raise PreparationError("既存 PR のブランチまたはマージ先が一致しません")
        matches = [existing_pull_request]
    plan = pull_request_plan(requested_operation, matches, pull_request)

    candidate = copy.deepcopy(template)
    candidate.update(
        {
            "requested_operation": requested_operation,
            "operation": plan["operation"],
            "conversation_id": snapshot["conversation_id"],
            "worktree_id": snapshot["worktree_id"],
            "branch": snapshot["branch"],
            "target_head": target_head,
            "head": commit,
            "history": history,
            "diff": diff,
            "pull_request": plan["pull_request"],
            "pull_request_fields": plan["pull_request_fields"],
            "pull_request_auto_values": plan["pull_request_auto_values"],
            "existing_pull_request": plan["existing_pull_request"],
            "verification": verification,
        }
    )
    candidate["id"] = candidate_id(candidate)
    return candidate


def main(arguments=None):
    arguments = sys.argv[1:] if arguments is None else arguments
    if arguments == ["--register-worktree"]:
        try:
            register_worktree()
        except (PreparationError, OSError, subprocess.SubprocessError) as error:
            print(f"公開候補の初回登録を停止しました: {error}", file=sys.stderr)
            return 1
        print(
            "専用 worktree を登録しました。Codex で新しい会話を開き、"
            "project UserPromptSubmit hook の追加を確認してください。"
        )
        print(
            "同じ worktree を開いた別の Codex と Orca の起源は区別できません。"
            "hook は完全一致の PR作成で候補を準備するだけで、認証や送信はしません。"
        )
        return 0
    if arguments == ["--hook"]:
        try:
            encoded = sys.stdin.buffer.read(MAX_CANDIDATE_BYTES + 1)
            if len(encoded) > MAX_CANDIDATE_BYTES:
                raise PreparationError("hook event が上限を超えています")
            event = json.loads(encoded)
            response = handle_prompt(event)
        except (PreparationError, OSError, ValueError, json.JSONDecodeError):
            response = hook_context("候補準備に失敗したため停止しました。")
        if response is not None:
            print(json.dumps(response, ensure_ascii=False, separators=(",", ":")))
        return 0
    print("使用方法: prepare.py --register-worktree | --hook", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
