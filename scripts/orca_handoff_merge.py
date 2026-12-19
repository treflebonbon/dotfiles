"""Merge one reviewed PR and advance the live source only to its squash commit."""

from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys

REPOSITORY = "treflebonbon/dotfiles"
ORIGIN = "https://github.com/treflebonbon/dotfiles"
HEX40 = re.compile(r"[0-9a-f]{40}\Z")
SAFE_INTERVENING_PATHS = {
    "scripts/orca-vm/sprites-remote.sh",
    "scripts/orca-vm/sprites-wsl.sh",
}
FETCH_OR_MERGE_HOOKS = {"pre-fetch", "post-fetch", "post-merge", "reference-transaction"}
HANDOFF_EXECUTION_PATHS = {
    "scripts/orca-handoff.py",
    "scripts/orca_handoff_merge.py",
    "scripts/verification_env.py",
}


def run_json(command, *, cwd, environment, timeout=60):
    try:
        result = subprocess.run(
            command,
            cwd=cwd,
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise ValueError(f"{command[0]} の照合に失敗しました") from error
    if result.returncode:
        raise ValueError(f"{command[0]} の照合に失敗しました")
    try:
        value = json.loads(result.stdout)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError(f"{command[0]} の応答が不正です") from error
    if not isinstance(value, dict):
        raise ValueError(f"{command[0]} の応答が不正です")
    return value


def require_pr_identity(pr, number, head):
    if (
        type(pr.get("number")) is not int
        or pr["number"] != number
        or pr.get("url") != f"https://github.com/{REPOSITORY}/pull/{number}"
        or pr.get("headRefOid") != head
        or not isinstance(pr.get("headRefName"), str)
        or not pr["headRefName"]
        or pr.get("baseRefName") != "main"
        or not isinstance(pr.get("headRepository"), dict)
        or pr["headRepository"].get("name") != "dotfiles"
        or not isinstance(pr.get("headRepositoryOwner"), dict)
        or str(pr["headRepositoryOwner"].get("login", "")).casefold() != "treflebonbon"
        or pr.get("isCrossRepository") is not False
    ):
        raise ValueError("PR・変更元・マージ先・HEAD が指定対象と一致しません")


def inspect_pr(root, environment, number):
    fields = (
        "number,url,state,isDraft,headRefOid,headRefName,baseRefName,baseRefOid,headRepository,"
        "headRepositoryOwner,isCrossRepository,reviewDecision,mergeable,mergedAt,mergeCommit"
    )
    return run_json(
        ["gh", "pr", "view", str(number), "--repo", REPOSITORY, "--json", fields],
        cwd=root,
        environment=environment,
    )


def inspect_threads_and_checks(root, environment, number, expected_pr):
    observed = run_json(
        [
            "gh-review-thread",
            "inspect",
            "--repo",
            REPOSITORY,
            "--pr",
            str(number),
            "--no-diff",
            "--checks",
        ],
        cwd=root,
        environment=environment,
        timeout=300,
    )
    pull = observed.get("pull_request")
    rows = observed.get("review_threads")
    checks = observed.get("checks")
    if (
        not isinstance(pull, dict)
        or any(
            pull.get(key) != expected_pr.get(key)
            for key in ("number", "url", "state", "headRefName", "headRefOid", "baseRefName")
        )
        or not isinstance(rows, list)
        or any(
            not isinstance(row, dict)
            or not isinstance(row.get("id"), str)
            or not row["id"]
            or type(row.get("isResolved")) is not bool
            for row in rows
        )
        or len({row["id"] for row in rows}) != len(rows)
    ):
        raise ValueError("gh-review-thread inspect の PR・thread 応答が不正です")
    if any(row["isResolved"] is not True for row in rows):
        raise ValueError("未解決の review thread があります")
    if not isinstance(checks, dict) or checks.get("head") != expected_pr["headRefOid"]:
        raise ValueError("gh-review-thread inspect の対象 HEAD が一致しません")
    inspect_required_checks(root, environment, number)


def inspect_required_checks(root, environment, number):
    try:
        result = subprocess.run(
            [
                "gh",
                "pr",
                "checks",
                str(number),
                "--repo",
                REPOSITORY,
                "--json",
                "bucket,name,workflow,state",
            ],
            cwd=root,
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=60,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise ValueError("必要な CI の結果を確認できません") from error
    if result.returncode not in (0, 8):
        raise ValueError("必要な CI の結果を確認できません")
    try:
        checks = json.loads(result.stdout)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("必要な CI の応答が不正です") from error
    if not isinstance(checks, list) or any(
        not isinstance(check, dict)
        or check.get("bucket") not in ("pass", "skipping", "fail", "pending", "cancel")
        for check in checks
    ):
        raise ValueError("必要な CI の応答が不正です")
    if (
        result.returncode == 8
        or not any(check["bucket"] == "pass" for check in checks)
        or any(check["bucket"] not in ("pass", "skipping") for check in checks)
    ):
        raise ValueError("必要な CI が成功または通常 skip ではありません")


def validate_merge_eligibility(pr, number, head):
    require_pr_identity(pr, number, head)
    if pr.get("state") != "OPEN":
        raise ValueError("PR は open 状態ではありません")
    if pr.get("isDraft") is not False:
        raise ValueError("draft または draft 判定不能の PR はマージできません")
    if "reviewDecision" not in pr:
        raise ValueError("必要な承認状態を確認できません")
    if pr["reviewDecision"] not in (None, "", "APPROVED"):
        raise ValueError("変更要求または必要な承認待ちがあります")
    if pr.get("mergeable") != "MERGEABLE":
        raise ValueError("PR の mergeable 状態を確認できません")


def merged_commit(pr, number, head):
    require_pr_identity(pr, number, head)
    if pr.get("state") != "MERGED" or not isinstance(pr.get("mergedAt"), str) or not pr["mergedAt"]:
        raise ValueError("PR の merge 状態を確認できません")
    merge = pr.get("mergeCommit")
    oid = merge.get("oid") if isinstance(merge, dict) else None
    if not isinstance(oid, str) or not HEX40.fullmatch(oid):
        raise ValueError("PR の squash merge commit を確認できません")
    return oid


def git_bytes(root, safe_environment, *arguments):
    try:
        result = subprocess.run(
            ["git", "-c", "core.fsmonitor=false", "-c", "core.attributesFile=/dev/null", *arguments],
            cwd=root,
            env=safe_environment(),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=60,
            check=True,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise ValueError(f"Git 履歴の照合に失敗しました: {arguments[0]}") from error
    return result.stdout


def is_ancestor(root, safe_environment, ancestor, descendant):
    result = subprocess.run(
        ["git", "merge-base", "--is-ancestor", ancestor, descendant],
        cwd=root,
        env=safe_environment(),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    if result.returncode == 1:
        return False
    if result.returncode:
        raise ValueError("Git ancestry を照合できません")
    return True


def validate_git_configuration(root, git, validate_git_state):
    validate_git_state(root, validate_hooks=False)
    hooks = Path(
        git(root, "rev-parse", "--git-path", "hooks")
    )
    if not hooks.is_absolute():
        hooks = root / hooks
    if hooks.is_symlink():
        raise ValueError("Git hooks directory が symlink です")
    if hooks.is_dir():
        for hook in hooks.iterdir():
            if hook.name.endswith(".sample"):
                continue
            if hook.name not in FETCH_OR_MERGE_HOOKS:
                continue
            metadata = hook.lstat()
            if metadata.st_mode & 0o111 or not hook.is_file():
                raise ValueError("実行可能な Git hook があり、個別確認が必要です")


def changed_paths(root, safe_environment, parent, commit):
    raw = git_bytes(
        root,
        safe_environment,
        "diff-tree",
        "--no-commit-id",
        "--name-only",
        "--no-renames",
        "-r",
        "-z",
        parent,
        commit,
    )
    return [os.fsdecode(path) for path in raw.split(b"\0") if path]


def tree_change(root, safe_environment, commit, path):
    raw = git_bytes(
        root,
        safe_environment,
        "--literal-pathspecs",
        "ls-tree",
        "-r",
        "-z",
        "--full-tree",
        commit,
        "--",
        path,
    )
    entries = [item for item in raw.split(b"\0") if item]
    if not entries:
        return {"mode": "000000", "sha256": None}
    if len(entries) != 1 or b"\t" not in entries[0]:
        raise ValueError(f"Git tree の変更 path が不正です: {path}")
    metadata, actual_path = entries[0].split(b"\t", 1)
    fields = metadata.split()
    if len(fields) != 3 or os.fsdecode(actual_path) != path or fields[1] != b"blob":
        raise ValueError(f"Git tree の変更 path が不正です: {path}")
    mode = fields[0].decode("ascii")
    oid = fields[2].decode("ascii")
    content = git_bytes(root, safe_environment, "cat-file", "blob", oid)
    return {"mode": mode, "sha256": hashlib.sha256(content).hexdigest()}


def check_squash_change(root, safe_environment, merge_oid, expected):
    parents = git_bytes(
        root,
        safe_environment,
        "show",
        "-s",
        "--format=%P",
        merge_oid,
    ).decode().split()
    if len(parents) != 1:
        raise ValueError("squash commit の親を一意に照合できません")
    check_manifest(root, safe_environment, parents[0], merge_oid, expected)
    return parents[0]


def check_manifest(root, safe_environment, parent, tree, expected):
    actual_paths = set(changed_paths(root, safe_environment, parent, tree))
    if actual_paths != set(expected):
        raise ValueError("squash commit の path が承認済み manifest と一致しません")
    for path, value in expected.items():
        if tree_change(root, safe_environment, tree, path) != value:
            raise ValueError(f"squash commit の内容・Git mode が一致しません: {path}")


def check_handoff_execution_code(root, safe_environment, base, head):
    for path in HANDOFF_EXECUTION_PATHS:
        if tree_change(root, safe_environment, base, path) != tree_change(
            root, safe_environment, head, path
        ):
            raise ValueError(f"受入済み merge code が変化しています: {path}")


def linear_paths(root, safe_environment, start, end):
    if start == end:
        return []
    if not is_ancestor(root, safe_environment, start, end):
        raise ValueError("比較起点と更新先の履歴が分岐しています")
    commits = git_bytes(
        root,
        safe_environment,
        "rev-list",
        "--first-parent",
        "--reverse",
        f"{start}..{end}",
    ).decode().splitlines()
    previous = start
    paths = []
    for commit in commits:
        parents = git_bytes(root, safe_environment, "show", "-s", "--format=%P", commit).decode().split()
        if parents != [previous]:
            raise ValueError("比較範囲に merge commit または分岐があります")
        paths.extend(changed_paths(root, safe_environment, previous, commit))
        previous = commit
    return paths


def validate_intervening(paths, expected, ignored):
    if set(paths) & set(expected):
        raise ValueError("先行・後続 commit が承認済み配備範囲と重複しています")
    if any(path not in SAFE_INTERVENING_PATHS and not path.startswith("docs/research/") for path in paths):
        raise ValueError("先行・後続 commit の配備または実行手順への影響を判定できません")
    if any(path not in ignored for path in paths):
        raise ValueError("先行・後続 commit の変更が実機 chezmoi の配備除外ではありません")


def excluded_paths(root, safe_environment, paths):
    from verification_env import ensure_scratch_root, new_runtime

    ensure_scratch_root()
    runtime = new_runtime("orca-handoff-chezmoi.")
    home = runtime / "home"
    for name in ("home", "cache", "state"):
        (runtime / name).mkdir(mode=0o700)
    environment = safe_environment()
    environment["NO_COLOR"] = "1"
    try:
        result = subprocess.run(
            [
                "chezmoi",
                "--source",
                str(root),
                "--destination",
                str(home),
                "--cache",
                str(runtime / "cache"),
                "--persistent-state",
                str(runtime / "state/chezmoi.state.boltdb"),
                "--refresh-externals=never",
                "--no-pager",
                "ignored",
                "-0",
            ],
            cwd=root,
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=60,
            check=False,
        )
        if result.returncode:
            raise ValueError("隔離 HOME で chezmoi ignored を確認できません")
        roots = [os.fsdecode(path).rstrip("/") for path in result.stdout.split(b"\0") if path]
        return {
            path
            for path in paths
            if any(path == ignored_root or path.startswith(ignored_root + "/") for ignored_root in roots)
        }
    except (OSError, subprocess.SubprocessError) as error:
        raise ValueError("隔離 HOME で chezmoi ignored を確認できません") from error
    finally:
        shutil.rmtree(runtime)


def run_chezmoi(root, destination, safe_environment, *arguments, timeout=60):
    environment = safe_environment()
    environment["NO_COLOR"] = "1"
    try:
        return subprocess.run(
            [
                "chezmoi",
                "--source",
                str(root),
                "--destination",
                str(destination),
                "--refresh-externals=never",
                "--no-pager",
                "--no-tty",
                "--use-builtin-diff",
                *arguments,
            ],
            cwd=root,
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise ValueError(f"chezmoi {arguments[0]} を実行できません") from error


def chezmoi_status(root, destination, safe_environment):
    result = run_chezmoi(root, destination, safe_environment, "status", "--path-style=absolute")
    if result.returncode:
        raise ValueError("chezmoi status を確認できません")
    entries = {}
    for line in result.stdout.decode("utf-8").splitlines():
        if len(line) < 4 or line[2] != " " or any(char not in " ADM R" for char in line[:2]):
            raise ValueError("chezmoi status の形式が不正です")
        path = line[3:]
        if not path.startswith("/"):
            raise ValueError("chezmoi status の path が絶対 path ではありません")
        if line[:2] != "  ":
            entries[str(Path(path).resolve(strict=False))] = line[:2]
    return entries


def deployment_targets(root, destination, safe_environment, paths):
    targets = {}
    deferred = {}
    home = destination.resolve(strict=True)
    for path, change in paths.items():
        if change["mode"] == "000000" or change["mode"] == "120000":
            deferred[path] = "削除・symlink は自動配備しません"
            continue
        if (
            path.startswith((".chezmoidata/", ".chezmoitemplates/"))
            or Path(path).name.startswith("run_")
            or path.startswith("private_dot_config/orca/")
            or path.startswith("private_dot_claude/settings")
            or Path(path).name.startswith("encrypted_")
        ):
            deferred[path] = "追加処理またはローカル設定の保全を確認してください"
            continue
        result = run_chezmoi(root, destination, safe_environment, "target-path", str(root / path))
        if result.returncode:
            raise ValueError(f"chezmoi target-path を確認できません: {path}")
        outputs = result.stdout.decode("utf-8").splitlines()
        if len(outputs) != 1:
            raise ValueError(f"chezmoi target-path の応答が不正です: {path}")
        target = Path(outputs[0])
        if not target.is_absolute():
            raise ValueError(f"chezmoi target-path が絶対 path ではありません: {path}")
        absolute = Path(os.path.abspath(target))
        resolved = target.resolve(strict=False)
        if absolute != resolved:
            raise ValueError(f"配備先が symlink を含む path です: {path}")
        if resolved == home or not resolved.is_relative_to(home):
            raise ValueError(f"配備先が HOME の範囲外です: {path}")
        try:
            mode = target.lstat().st_mode
        except FileNotFoundError:
            pass
        else:
            if not stat.S_ISREG(mode):
                deferred[path] = "既存の配備先が通常ファイルではありません"
                continue
        targets[path] = resolved
    return targets, deferred


def managed_entry(root, destination, safe_environment, target):
    result = run_chezmoi(
        root,
        destination,
        safe_environment,
        "state",
        "get",
        "--bucket=entryState",
        f"--key={target}",
    )
    if result.returncode:
        raise ValueError("chezmoi entry state を確認できません")
    if not result.stdout.strip():
        return False
    try:
        value = json.loads(result.stdout)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("chezmoi entry state の形式が不正です") from error
    if not isinstance(value, dict):
        raise ValueError("chezmoi entry state の形式が不正です")
    return True


def has_local_changes(root, home, safe_environment, target, statuses):
    path = target
    while path != home:
        key = str(path)
        exists = path.exists()
        tracked = managed_entry(root, home, safe_environment, key)
        if (exists != tracked) or statuses.get(key, "  ")[0] != " ":
            return True
        path = path.parent
    return False


@contextmanager
def deployment_source(root, commit, safe_environment):
    from verification_env import new_runtime

    runtime = new_runtime("orca-handoff-source.")
    try:
        source = runtime / "source"
        source.mkdir()
        # live source の index や並行する fast-forward に依存しない。
        def snapshot_environment():
            return dict(safe_environment(), GIT_INDEX_FILE=str(runtime / "index"))

        git_bytes(root, snapshot_environment, "read-tree", commit)
        git_bytes(root, snapshot_environment, "checkout-index", "--all", f"--prefix={source}/")
        yield source
    finally:
        shutil.rmtree(runtime)


def deploy_home(root, expected, ignored, safe_environment, receipt):
    home_value = os.environ.get("HOME")
    if not home_value:
        raise ValueError("配備先 HOME を確認できません")
    try:
        home = Path(home_value).resolve(strict=True)
    except OSError as error:
        raise ValueError("配備先 HOME を確認できません") from error
    if not home.is_dir():
        raise ValueError("配備先 HOME が directory ではありません")

    requested = {path: expected[path] for path in sorted(set(expected) - ignored)}
    targets, deferred = deployment_targets(root, home, safe_environment, requested)
    statuses = chezmoi_status(root, home, safe_environment)
    requested_targets = {str(target) for target in targets.values()}
    requested_parents = {
        str(parent)
        for target in targets.values()
        for parent in target.parents
        if parent != home and parent.is_relative_to(home)
    }
    unrelated = sorted(set(statuses) - requested_targets - requested_parents)
    receipt["deferred_paths"] = [{"path": path, "reason": deferred[path]} for path in sorted(deferred)]
    receipt["unrelated_diffs"] = unrelated
    receipt["home_unstarted"] = list(targets)
    for path, target in targets.items():
        receipt["home_unstarted"].remove(path)
        receipt["failed_path"] = path
        target_key = str(target)
        diff = run_chezmoi(
            root,
            home,
            safe_environment,
            "diff",
            target_key,
        )
        if diff.returncode:
            raise ValueError(f"chezmoi diff に失敗しました: {path}")
        current = run_chezmoi(root, home, safe_environment, "verify", "--parent-dirs", target_key)
        if current.returncode == 0:
            receipt["home_verified"].append(path)
            continue
        if current.returncode != 1:
            raise ValueError(f"chezmoi verify を確認できません: {path}")
        latest_status = chezmoi_status(root, home, safe_environment)
        if has_local_changes(root, home, safe_environment, target, latest_status):
            receipt["home_unapplied"].append(path)
            continue
        receipt["home_unconfirmed"] = [path]
        result = run_chezmoi(
            root,
            home,
            safe_environment,
            "apply",
            "--parent-dirs",
            "--recursive=false",
            target_key,
            timeout=300,
        )
        if result.returncode:
            raise ValueError(f"chezmoi apply が失敗しました: {path}")
        verified_result = run_chezmoi(
            root,
            home,
            safe_environment,
            "verify",
            "--parent-dirs",
            target_key,
        )
        if verified_result.returncode:
            raise ValueError(f"chezmoi apply 後の verify に失敗しました: {path}")
        receipt["home_applied"].append(path)
        receipt["home_unconfirmed"].clear()
    receipt.pop("failed_path", None)


def follow_up(paths):
    actions = []
    if any(path.startswith("private_dot_config/nix-devshell/") for path in paths):
        actions.append("refresh_nix_devshell_cache")
    if any(path.startswith("private_dot_config/codex/") for path in paths):
        actions.append("sync-codex-managed-config")
    return actions


def fetch(root, publication_environment, *refs):
    environment = publication_environment()
    environment.update(
        GIT_CONFIG_COUNT="5",
        GIT_CONFIG_KEY_4="credential.https://github.com.helper",
        GIT_CONFIG_VALUE_4="!gh auth git-credential",
    )
    try:
        subprocess.run(
            ["git", "-c", "core.fsmonitor=false", "fetch", "--no-tags", "origin", *refs],
            cwd=root, env=environment, stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=300, check=True,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise ValueError("Git の fetch に失敗しました。source は更新していません") from error


def run_merge(
    arguments,
    expected,
    *,
    root,
    git,
    safe_environment,
    publication_environment,
    publication_lock,
    load_publication_state,
    validate_git_state,
):
    if (
        arguments.repo != REPOSITORY
        or arguments.pr < 1
        or not HEX40.fullmatch(arguments.head)
        or not HEX40.fullmatch(arguments.base)
    ):
        raise ValueError("merge の repository・PR・HEAD・比較起点が不正です")
    if set(expected) & HANDOFF_EXECUTION_PATHS:
        raise ValueError("実機引き継ぎの実行コード変更はこの merge 操作で配備できません")
    if ".chezmoiignore" in expected or any(path in (".gitattributes", ".gitmodules") for path in expected):
        raise ValueError("除外規則・Git attribute の変更は個別確認が必要です")

    top = Path(git(root, "rev-parse", "--show-toplevel")).resolve(strict=True)
    branch = git(root, "branch", "--show-current")
    origin = git(root, "remote", "get-url", "origin").removesuffix(".git").casefold()
    head_before = git(root, "rev-parse", "HEAD")
    upstream = git(root, "rev-parse", "refs/remotes/origin/main")
    if (
        top != root.resolve(strict=True)
        or branch != "main"
        or origin != ORIGIN.casefold()
        or not is_ancestor(root, safe_environment, head_before, upstream)
        or not is_ancestor(root, safe_environment, arguments.base, head_before)
        or git(root, "status", "--porcelain=v1", "-z", "--untracked-files=all")
    ):
        raise ValueError("配備元 main・比較起点・ローカル状態が指定対象と一致しません")
    check_handoff_execution_code(root, safe_environment, arguments.base, head_before)
    validate_git_configuration(root, git, validate_git_state)

    with publication_lock(
        root,
        REPOSITORY,
        "main",
        arguments.base,
        expected,
        purpose=f"merge-pr-{arguments.pr}-{arguments.head}",
    ) as state_path:
        if git(root, "branch", "--show-current") != "main" or git(root, "rev-parse", "HEAD") != head_before:
            raise ValueError("merge 待機中に配備元 main が変化しました")
        if git(root, "status", "--porcelain=v1", "-z", "--untracked-files=all"):
            raise ValueError("merge 待機中に配備元 main の作業内容が変化しました")
        validate_git_configuration(root, git, validate_git_state)
        from verification_env import write_json

        state = load_publication_state(state_path) or {
            "version": 1,
            "identity": {"pr": arguments.pr, "head": arguments.head, "base": arguments.base},
            "merge": "not_started",
        }
        if state.get("identity") != {"pr": arguments.pr, "head": arguments.head, "base": arguments.base}:
            raise ValueError("既存 merge 記録が PR・HEAD・比較起点と一致しません")
        environment = publication_environment()
        pr = inspect_pr(root, environment, arguments.pr)
        require_pr_identity(pr, arguments.pr, arguments.head)
        if pr.get("state") == "OPEN":
            if state.get("merge") == "started":
                raise ValueError("merge の成否が不明です。PR 状態を手動で確認してから再開してください")
            validate_merge_eligibility(pr, arguments.pr, arguments.head)
            inspect_threads_and_checks(root, environment, arguments.pr, pr)
            base = pr.get("baseRefOid")
            if not isinstance(base, str) or not HEX40.fullmatch(base):
                raise ValueError("PR の base commit を確認できません")
            fetch(root, publication_environment, base, arguments.head)
            predecessors = linear_paths(root, safe_environment, arguments.base, base)
            validate_intervening(predecessors, expected, excluded_paths(root, safe_environment, predecessors))
            preview = git(root, "merge-tree", "--write-tree", base, arguments.head)
            check_manifest(root, safe_environment, base, preview, expected)
            latest = inspect_pr(root, environment, arguments.pr)
            validate_merge_eligibility(latest, arguments.pr, arguments.head)
            if latest.get("baseRefOid") != base:
                raise ValueError("照合中にマージ先 main が変化しました")
            if (
                git(root, "branch", "--show-current") != "main"
                or git(root, "rev-parse", "HEAD") != head_before
                or git(root, "status", "--porcelain=v1", "-z", "--untracked-files=all")
            ):
                raise ValueError("PR 確認中に配備元 main または作業状態が変化しました")
            validate_git_configuration(root, git, validate_git_state)
            state["merge"] = "started"
            write_json(state_path, state)
            try:
                result = subprocess.run(
                    [
                        "gh",
                        "pr",
                        "merge",
                        str(arguments.pr),
                        "--repo",
                        REPOSITORY,
                        "--squash",
                        "--match-head-commit",
                        arguments.head,
                    ],
                    cwd=root,
                    env=environment,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=300,
                    check=False,
                )
            except (OSError, subprocess.SubprocessError) as error:
                raise ValueError("merge の成否を PR 状態から照合してください。自動再送しません") from error
            pr = inspect_pr(root, environment, arguments.pr)
            if result.returncode and pr.get("state") != "MERGED":
                raise ValueError("merge は失敗または成否不明です。PR 状態を確認してください")
        merge_oid = merged_commit(pr, arguments.pr, arguments.head)
        state.update(merge="verified", merge_commit=merge_oid)
        write_json(state_path, state)

        fetch(root, publication_environment, "refs/heads/main:refs/remotes/origin/main")
        remote_head = git(root, "rev-parse", "refs/remotes/origin/main")
        if git(root, "rev-parse", "FETCH_HEAD") != remote_head:
            raise ValueError("FETCH_HEAD と fetch 済み origin/main が一致しません")
        if not is_ancestor(root, safe_environment, merge_oid, remote_head):
            raise ValueError("squash commit が fetch 済み origin/main に含まれていません")

        merge_parent = check_squash_change(root, safe_environment, merge_oid, expected)
        if not is_ancestor(root, safe_environment, arguments.base, merge_parent):
            raise ValueError("squash commit が指定比較起点の後続ではありません")
        if not is_ancestor(root, safe_environment, head_before, merge_oid) and not is_ancestor(
            root, safe_environment, merge_oid, head_before
        ):
            raise ValueError("配備元 main と対象 squash commit の履歴が分岐しています")
        base_paths = linear_paths(root, safe_environment, arguments.base, merge_parent)
        later_paths = []
        if is_ancestor(root, safe_environment, merge_oid, head_before):
            later_paths = linear_paths(root, safe_environment, merge_oid, head_before)
        ignored = excluded_paths(root, safe_environment, set(base_paths) | set(later_paths))
        validate_intervening(base_paths, expected, ignored)
        validate_intervening(later_paths, expected, ignored)

        if (
            git(root, "branch", "--show-current") != "main"
            or git(root, "rev-parse", "HEAD") != head_before
            or git(
                root, "status", "--porcelain=v1", "-z", "--untracked-files=all"
            )
        ):
            raise ValueError("fetch 中に配備元 main または作業状態が変化しました")
        if not is_ancestor(root, safe_environment, head_before, merge_oid):
            # The target commit is already in a later accepted source head.
            updated = head_before
        else:
            validate_git_configuration(root, git, validate_git_state)
            try:
                subprocess.run(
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
                        "-c",
                        "merge.autoStash=false",
                        "merge",
                        "--ff-only",
                        "--no-overwrite-ignore",
                        merge_oid,
                    ],
                    cwd=root,
                    env=safe_environment(),
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=300,
                    check=True,
                )
            except (OSError, subprocess.SubprocessError) as error:
                raise ValueError("配備元 main の fast-forward に失敗しました") from error
            updated = git(root, "rev-parse", "HEAD")
            if (
                updated != merge_oid
                or git(root, "branch", "--show-current") != "main"
                or git(root, "status", "--porcelain=v1", "-z", "--untracked-files=all")
            ):
                raise ValueError("配備元 main が対象 squash commit 以外へ進みました")

        receipt = {
            "status": "deployment_failed",
            "repo": REPOSITORY,
            "pr": arguments.pr,
            "head": arguments.head,
            "base": arguments.base,
            "merge_commit": merge_oid,
            "source_before": head_before,
            "source_after": updated,
            "home_applied": [],
            "home_verified": [],
            "home_unapplied": [],
            "home_unconfirmed": [],
            "home_unstarted": sorted(expected),
            "deferred_paths": [],
            "unrelated_diffs": [],
        }
        try:
            with deployment_source(root, updated, safe_environment) as source:
                ignored = excluded_paths(source, safe_environment, expected)
                receipt["excluded_paths"] = sorted(ignored)
                receipt["regular_deploy_paths"] = sorted(set(expected) - ignored)
                receipt["home_unstarted"] = receipt["regular_deploy_paths"].copy()
                if receipt["regular_deploy_paths"]:
                    deploy_home(source, expected, ignored, safe_environment, receipt)
            if git(root, "rev-parse", "HEAD") != updated or git(root, "branch", "--show-current") != "main":
                raise ValueError("配備中に live source が変化しました。配備した版を確認してください")
        finally:
            pending = follow_up(receipt["home_applied"])
            manual = [item for item in follow_up(receipt["home_verified"]) if item not in pending]
            receipt.update(pending_follow_up=pending, manual_verification_required=manual)
            if sys.exc_info()[0] is not None:
                print(json.dumps(receipt, ensure_ascii=False))
        if receipt["home_unapplied"] or receipt["deferred_paths"] or pending:
            receipt["status"] = "deployment_incomplete"
        elif manual:
            receipt["status"] = "manual_verification_required"
        else:
            receipt["status"] = "deployed" if receipt["regular_deploy_paths"] else "excluded_only"
        print(json.dumps(receipt, ensure_ascii=False))
        return 2 if receipt["status"] in ("deployment_incomplete", "manual_verification_required") else 0
