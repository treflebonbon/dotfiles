#!/usr/bin/env python3
import importlib.util
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).parents[2] / "private_dot_local/share/orca-publication/prepare.py"
SPEC = importlib.util.spec_from_file_location("orca_publication_prepare", SCRIPT)
prepare = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(prepare)


class PublicationRequestTest(unittest.TestCase):
    def test_only_standalone_publication_phrases_match(self):
        self.assertEqual(prepare.request_operation("PR作成"), "create")
        self.assertEqual(prepare.request_operation("PR更新"), "update")
        for prompt in (
            "『PR作成』",
            "PR作成ではありません",
            "テスト出力: PR作成",
            "資料にあるPR作成",
            " PR作成",
            "PR作成\n",
            "",
        ):
            with self.subTest(prompt=prompt):
                self.assertIsNone(prepare.request_operation(prompt))

    def test_candidate_id_is_stable_and_changes_with_candidate_content(self):
        base = {
            "id": "demo-0096",
            "destination": "ローカルのダミー受信先（GitHub への送信なし）",
            "repository": "treflebonbon/dotfiles",
            "branch": "old-branch",
            "target": "main",
            "head": "1" * 40,
            "history": [],
            "pull_request": {"title": "old", "body": ""},
        }
        snapshot = {
            "requested_operation": "create",
            "conversation_id": "session-1",
            "worktree_id": "5" * 64,
            "branch": "feature/topic",
            "target_head": "2" * 40,
            "head": "3" * 40,
            "history": [
                {"commit": "3" * 40, "title": "feat: candidate", "diff": "diff"}
            ],
            "diff": "diff",
            "pull_request": {"title": "feat: candidate", "body": "description"},
            "existing_pull_request": {"state": "none"},
            "verification": {
                "schema": 1,
                "status": "passed",
                "head": "3" * 40,
                "main": "2" * 40,
                "policy": "4" * 64,
            },
        }
        first = prepare.prepare_candidate(base, snapshot)
        second = prepare.prepare_candidate(base, snapshot)
        changed = dict(snapshot, pull_request={"title": "feat: candidate", "body": "edited"})
        third = prepare.prepare_candidate(base, changed)

        self.assertEqual(first["id"], second["id"])
        self.assertEqual(first["id"], prepare.candidate_id(first))
        self.assertNotEqual(first["id"], third["id"])
        self.assertEqual(first["destination"], base["destination"])
        self.assertEqual(first["repository"], base["repository"])
        self.assertEqual(first["existing_pull_request"], {"state": "none"})

        with self.assertRaises(prepare.PreparationError):
            prepare.prepare_candidate(
                base,
                dict(snapshot, existing_pull_request={"state": "open"}),
            )

    def test_open_pr_is_reused_and_only_unchanged_auto_fields_are_updated(self):
        base = {
            "id": "demo-0096",
            "destination": prepare.DUMMY_DESTINATION,
            "repository": prepare.REPOSITORY,
            "branch": "old-branch",
            "target": "main",
            "head": "1" * 40,
            "history": [],
            "pull_request": {"title": "old", "body": ""},
        }
        old = {"title": "old auto title", "body": "old auto body"}
        existing = {
            "id": "dummy-pr-1",
            "branch": "feature/topic",
            "target": "main",
            "state": "open",
            "head": "5" * 40,
            "pull_request": {"title": old["title"], "body": "hand edited body"},
            "auto_values": old,
        }
        snapshot = {
            "requested_operation": "create",
            "conversation_id": "session-1",
            "worktree_id": "5" * 64,
            "branch": "feature/topic",
            "target_head": "2" * 40,
            "head": "3" * 40,
            "history": [
                {"commit": "3" * 40, "title": "feat: candidate", "diff": "diff"}
            ],
            "diff": "diff",
            "pull_request": {"title": "new auto title", "body": "new auto body"},
            "existing_pull_request": existing,
            "verification": {
                "status": "passed",
                "head": "3" * 40,
                "main": "2" * 40,
                "policy": "4" * 64,
            },
        }

        candidate = prepare.prepare_candidate(base, snapshot)

        self.assertEqual(candidate["requested_operation"], "create")
        self.assertEqual(candidate["operation"], "update")
        self.assertEqual(candidate["existing_pull_request"], existing)
        self.assertEqual(candidate["pull_request"], {
            "title": "new auto title", "body": "hand edited body"
        })
        self.assertEqual(candidate["pull_request_fields"], {
            "title": {
                "action": "send", "reason": "unchanged",
                "description": "前回の自動設定値と一致するため更新",
            },
            "body": {
                "action": "keep", "reason": "manually_edited",
                "description": "手編集済みのため保持",
            },
        })
        self.assertEqual(candidate["pull_request_auto_values"], {
            "title": "new auto title", "body": "old auto body"
        })

    def test_unknown_field_history_is_kept_and_update_requires_one_open_pr(self):
        existing = {
            "id": "dummy-pr-1",
            "branch": "feature/topic",
            "target": "main",
            "state": "open",
            "head": "5" * 40,
            "pull_request": {"title": "manual title", "body": "manual body"},
        }
        self.assertEqual(
            prepare.pull_request_plan("update", [existing])["pull_request_fields"],
            {
                "title": {
                    "action": "keep", "reason": "history_unknown",
                    "description": "前回の自動設定値が不明のため保持",
                },
                "body": {
                    "action": "keep", "reason": "history_unknown",
                    "description": "前回の自動設定値が不明のため保持",
                },
            },
        )
        for operation, matches in (
            ("update", []),
            ("create", [{**existing, "state": "closed"}]),
            ("create", [{**existing, "state": "merged"}]),
            ("create", [existing, {**existing, "id": "dummy-pr-2"}]),
        ):
            with self.subTest(operation=operation, matches=matches), self.assertRaises(
                prepare.PreparationError
            ):
                prepare.pull_request_plan(operation, matches)

    def test_no_matching_pr_allows_create_only(self):
        plan = prepare.pull_request_plan("create", [])
        self.assertEqual(plan["operation"], "create")
        self.assertEqual(plan["existing_pull_request"], {"state": "none"})
        self.assertEqual(plan["pull_request_fields"], {
            "title": {"action": "send", "reason": "create", "description": "新規 PR に設定"},
            "body": {"action": "send", "reason": "create", "description": "新規 PR に設定"},
        })

    def test_candidate_store_is_private_and_does_not_overwrite(self):
        candidate = {"repository": "treflebonbon/dotfiles", "diff": "fixed"}
        candidate["id"] = prepare.candidate_id(candidate)
        with tempfile.TemporaryDirectory() as temporary:
            state = Path(temporary) / "state"
            state.mkdir(mode=0o700)
            path = prepare.store_candidate(candidate, state)

            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(prepare.load_candidate(candidate["id"], state), candidate)
            altered = dict(candidate, diff="changed")
            with self.assertRaises(prepare.PreparationError):
                prepare.store_candidate(altered, state)

            linked_state = Path(temporary) / "linked-state"
            os.symlink(state, linked_state)
            with self.assertRaises(prepare.PreparationError):
                prepare.load_candidate(candidate["id"], linked_state)

    def test_existing_candidate_can_be_recomputed_and_compared(self):
        base = {
            "id": "demo-0096",
            "destination": prepare.DUMMY_DESTINATION,
            "repository": prepare.REPOSITORY,
            "branch": "old-branch",
            "target": "main",
            "head": "1" * 40,
            "history": [],
            "pull_request": {"title": "old", "body": ""},
        }
        snapshot = {
            "requested_operation": "create",
            "conversation_id": "session-1",
            "worktree_id": "5" * 64,
            "branch": "feature/topic",
            "target_head": "2" * 40,
            "head": "3" * 40,
            "history": [
                {"commit": "3" * 40, "title": "feat: candidate", "diff": "diff"}
            ],
            "diff": "diff",
            "pull_request": {"title": "feat: candidate", "body": "description"},
            "existing_pull_request": {"state": "none"},
            "verification": {
                "schema": 1,
                "status": "passed",
                "head": "3" * 40,
                "main": "2" * 40,
                "policy": "4" * 64,
            },
        }
        candidate = prepare.prepare_candidate(base, snapshot)
        refreshed = prepare.recompute_candidate(candidate, snapshot, template=base)

        self.assertEqual(refreshed, candidate)
        self.assertTrue(prepare.candidate_matches(candidate, snapshot, template=base))
        changed_snapshot = dict(snapshot, pull_request={"title": "feat: candidate", "body": "new"})
        self.assertFalse(prepare.candidate_matches(candidate, changed_snapshot, template=base))

    def test_empty_commit_body_gets_a_useful_pull_request_body(self):
        body = prepare.pull_request_body(
            "feat: add candidate preparation", "", "3" * 40
        )

        self.assertIn("feat: add candidate preparation", body)
        self.assertIn("3" * 40, body)
        self.assertIn("検証", body)

    def test_prompt_hook_only_returns_context_for_exact_requests(self):
        self.assertIsNone(
            prepare.handle_prompt(
                {"hook_event_name": "UserPromptSubmit", "prompt": "引用: PR作成"},
                wsl2=False,
            )
        )
        response = prepare.handle_prompt(
            {
                "hook_event_name": "UserPromptSubmit",
                "prompt": "PR作成",
                "session_id": "session-1",
                "turn_id": "turn-1",
                "cwd": "/not-a-worktree",
            },
            wsl2=False,
        )
        self.assertEqual(
            response["hookSpecificOutput"]["hookEventName"], "UserPromptSubmit"
        )
        self.assertIn(
            "WSL2", response["hookSpecificOutput"]["additionalContext"]
        )

    def test_unregistered_request_explains_the_executable_first_registration(self):
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary) / "home"
            worktree = home / "orca/workspaces/dotfiles/topic"
            worktree.mkdir(parents=True)
            with patch.object(prepare, "actual_home", return_value=home):
                response = prepare.handle_prompt(
                    {
                        "hook_event_name": "UserPromptSubmit",
                        "prompt": "PR作成",
                        "session_id": "session-1",
                        "turn_id": "turn-1",
                        "cwd": str(worktree),
                    },
                    wsl2=True,
                    state_dir=Path(temporary) / "missing-orca-publication-state",
                )

        self.assertIn(
            "orca-publication --register-worktree",
            response["hookSpecificOutput"]["additionalContext"],
        )

    def test_successful_prompt_returns_link_and_read_only_same_conversation_wait(self):
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary) / "home"
            worktree = home / "orca/workspaces/dotfiles/topic"
            worktree.mkdir(parents=True)
            registration = {"root": str(worktree)}
            candidate = {
                "id": "a" * 64,
                "operation": "update",
                "conversation_id": "session-720",
                "branch": "feat/orca-publication-720",
                "head": "c" * 40,
                "pull_request_fields": {
                    "title": {
                        "action": "send", "reason": "unchanged",
                        "description": "前回の自動設定値と一致するため更新",
                    },
                    "body": {
                        "action": "keep", "reason": "manually_edited",
                        "description": "手編集済みのため保持",
                    },
                },
            }
            with (
                patch.object(prepare, "actual_home", return_value=home),
                patch.object(prepare, "is_dedicated_worktree_root", return_value=True),
                patch.object(prepare, "load_registration", return_value=registration),
                patch.object(prepare, "prepare_for_conversation", return_value=candidate),
                patch.object(
                    prepare, "start_candidate_service", return_value="http://localhost:43210"
                ) as start_service,
            ):
                response = prepare.handle_prompt(
                    {
                        "hook_event_name": "UserPromptSubmit",
                        "prompt": "PR作成",
                        "session_id": candidate["conversation_id"],
                        "turn_id": "turn-720",
                        "cwd": str(worktree),
                    },
                    wsl2=True,
                    state_dir=Path(temporary) / "state",
                )

        context = response["hookSpecificOutput"]["additionalContext"]
        start_service.assert_called_once_with(candidate["id"], registration["root"])
        self.assertIn(f"http://localhost:43210/open/{candidate['id']}", context)
        self.assertIn("既存 PR を再利用して更新", context)
        self.assertIn("本文（手編集済みのため保持）", context)
        self.assertIn("認証も送信も始まりません", context)
        self.assertIn(f"/api/results/{candidate['id']}/wait?", context)
        self.assertIn("conversation_id=session-720", context)
        self.assertIn("curl --fail --silent --show-error", context)
class PublicationHistoryTest(unittest.TestCase):
    def test_user_prompt_candidate_includes_every_new_commit_and_diff(self):
        with tempfile.TemporaryDirectory() as temporary:
            temporary = Path(temporary)
            home = temporary / "home"
            workspaces = home / "orca/workspaces/dotfiles"
            workspaces.mkdir(parents=True)
            repository = temporary / "repository"
            side = temporary / "side"
            worktree = workspaces / "publication-topic"

            def git(directory, *arguments):
                environment = os.environ.copy()
                environment.update(
                    {
                        "GIT_CONFIG_GLOBAL": os.devnull,
                        "GIT_CONFIG_NOSYSTEM": "1",
                        "GIT_TERMINAL_PROMPT": "0",
                    }
                )
                return subprocess.run(
                    [
                        "git",
                        "-c",
                        "core.hooksPath=/dev/null",
                        "-c",
                        "commit.gpgsign=false",
                        *arguments,
                    ],
                    cwd=directory,
                    check=True,
                    env=environment,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                ).stdout.strip()

            git(temporary, "init", "--initial-branch=main", str(repository))
            git(repository, "config", "user.name", "Publication Test")
            git(repository, "config", "user.email", "publication@example.invalid")
            (repository / "base.txt").write_text("base\n", encoding="utf-8")
            git(repository, "add", "base.txt")
            git(repository, "commit", "-m", "chore: establish base")
            base = git(repository, "rev-parse", "HEAD")
            git(repository, "remote", "add", "origin", prepare.ORIGIN)
            git(repository, "update-ref", "refs/remotes/origin/main", base)

            git(repository, "worktree", "add", "-b", "feature/topic", str(worktree), base)
            git(repository, "worktree", "add", "-b", "side", str(side), base)
            (worktree / "transient.txt").write_text("added then removed\n", encoding="utf-8")
            git(worktree, "add", "transient.txt")
            git(worktree, "commit", "-m", "feat: add transient file")
            added_commit = git(worktree, "rev-parse", "HEAD")
            (worktree / "transient.txt").unlink()
            (worktree / "topic.txt").write_text("topic change\n", encoding="utf-8")
            git(worktree, "add", "-A")
            git(worktree, "commit", "-m", "fix: remove transient file")
            removed_commit = git(worktree, "rev-parse", "HEAD")
            (side / "merged.txt").write_text("merged change\n", encoding="utf-8")
            git(side, "add", "merged.txt")
            git(side, "commit", "-m", "feat: add side branch change")
            side_commit = git(side, "rev-parse", "HEAD")
            git(worktree, "merge", "--no-ff", "-m", "merge side branch", "side")
            merge_commit = git(worktree, "rev-parse", "HEAD")

            _, _, common_identity = prepare.worktree_info(worktree)
            state = temporary / "state"
            state.mkdir(mode=0o700)
            prepare.initialize_dummy_pull_requests(state)
            registration = {
                "schema": 1,
                "root": str(worktree),
                "common_identity": common_identity,
                "repository": prepare.REPOSITORY,
                "origin": prepare.ORIGIN,
                "destination": prepare.DUMMY_DESTINATION,
                "target": "main",
            }
            (state / "registration.json").write_text(
                json.dumps(registration), encoding="utf-8"
            )
            (state / "registration.json").chmod(0o600)

            def verification(_root, _branch, head, _operation):
                return {
                    "schema": 1,
                    "status": "passed",
                    "head": head,
                    "main": git(worktree, "rev-parse", "refs/remotes/origin/main"),
                    "policy": "4" * 64,
                }

            event = {
                "hook_event_name": "UserPromptSubmit",
                "prompt": "PR作成",
                "session_id": "session-1",
                "turn_id": "turn-1",
                "cwd": str(worktree),
            }
            with (
                patch.object(prepare, "actual_home", return_value=home),
                patch.object(prepare, "fetch_main"),
                patch.object(prepare, "delegate", side_effect=verification),
                patch.object(
                    prepare,
                    "start_candidate_service",
                    return_value="http://localhost:43210",
                ),
            ):
                response = prepare.handle_prompt(event, wsl2=True, state_dir=state)
                candidate_path, = (state / "candidates").glob("*.json")
                candidate = json.loads(candidate_path.read_text(encoding="utf-8"))
                repeated = prepare.handle_prompt(event, wsl2=True, state_dir=state)
                git(repository, "update-ref", "refs/remotes/origin/main", added_commit)
                advanced = prepare.handle_prompt(event, wsl2=True, state_dir=state)

            context = response["hookSpecificOutput"]["additionalContext"]
            self.assertIn("候補準備完了", context)
            history = {item["commit"]: item for item in candidate["history"]}
            repeated_context = repeated["hookSpecificOutput"]["additionalContext"]
            advanced_context = advanced["hookSpecificOutput"]["additionalContext"]
            self.assertIn(f"候補 ID: {candidate['id']}", repeated_context)
            self.assertIn("候補準備完了", advanced_context)

            self.assertEqual(
                set(history), {added_commit, removed_commit, side_commit, merge_commit}
            )
            self.assertIn("+added then removed", history[added_commit]["diff"])
            self.assertIn("-added then removed", history[removed_commit]["diff"])
            self.assertIn("merged change", history[side_commit]["diff"])
            self.assertIn("merged change", history[merge_commit]["diff"])
            self.assertIn("topic change", candidate["diff"])
            self.assertIn("merged change", candidate["diff"])
            self.assertNotIn("transient.txt", candidate["diff"])

            updated_path, = (
                path
                for path in (state / "candidates").glob("*.json")
                if path != candidate_path
            )
            updated = json.loads(updated_path.read_text(encoding="utf-8"))
            self.assertNotEqual(candidate["id"], updated["id"])
            self.assertEqual(updated["target_head"], added_commit)
            self.assertEqual(
                {item["commit"] for item in updated["history"]},
                {removed_commit, side_commit, merge_commit},
            )
            self.assertIn("-added then removed", updated["diff"])

            unrelated = git(
                repository,
                "commit-tree",
                f"{base}^{{tree}}",
                "-m",
                "unrelated root",
            )
            git(repository, "update-ref", "refs/remotes/origin/main", unrelated)
            with (
                patch.object(prepare, "actual_home", return_value=home),
                patch.object(prepare, "fetch_main"),
                patch.object(prepare, "delegate", side_effect=verification),
            ):
                stopped = prepare.handle_prompt(event, wsl2=True, state_dir=state)
            stopped_context = stopped["hookSpecificOutput"]["additionalContext"]
            self.assertIn("候補準備を停止しました", stopped_context)
            self.assertEqual(len(list((state / "candidates").glob("*.json"))), 2)
    def test_exact_request_in_another_repository_has_no_hook_output(self):
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary) / "home"
            other = Path(temporary) / "other-repository"
            other.mkdir()
            with patch.object(prepare, "actual_home", return_value=home):
                self.assertIsNone(
                    prepare.handle_prompt(
                        {
                            "hook_event_name": "UserPromptSubmit",
                            "prompt": "PR作成",
                            "session_id": "session-1",
                            "turn_id": "turn-1",
                            "cwd": str(other),
                        },
                        wsl2=True,
                        state_dir=Path(temporary) / "missing-state",
                    )
                )


class WorktreeRegistrationTest(unittest.TestCase):
    def test_registration_merges_project_hook_without_mutating_common_git_exclude(self):
        with tempfile.TemporaryDirectory() as temporary:
            root_dir = Path(temporary)
            home = root_dir / "home"
            workspaces = home / "orca/workspaces/dotfiles"
            worktree = workspaces / "publication-topic"
            worktree.mkdir(parents=True)
            codex_dir = worktree / ".codex"
            codex_dir.mkdir(mode=0o700)
            hooks_path = codex_dir / "hooks.json"
            original_hooks = {
                "hooks": {
                    "PostToolUse": [{"matcher": "Bash", "hooks": []}]
                }
            }
            hooks_path.write_text(json.dumps(original_hooks), encoding="utf-8")
            hooks_path.chmod(0o600)

            common = root_dir / "common"
            common.mkdir()
            info = common / "info"
            info.mkdir()
            exclude = info / "exclude"
            exclude.write_bytes(b"# shared exclusion rules\n")
            original_exclude = exclude.read_bytes()
            git_dir = common / "worktrees/publication-topic"
            git_dir.mkdir(parents=True)
            state_dir = root_dir / "state"

            def git_result(_root, *arguments):
                return {
                    ("remote", "get-url", "origin"): prepare.ORIGIN,
                    ("symbolic-ref", "refs/remotes/origin/HEAD"): "refs/remotes/origin/main",
                    ("symbolic-ref", "--quiet", "--short", "HEAD"): "feature/topic",
                    ("rev-parse", "--verify", "HEAD^{commit}"): "1" * 40,
                }[arguments]

            with (
                patch.object(prepare, "git", side_effect=git_result),
                patch.object(prepare, "worktree_info", return_value=(git_dir, common, "1:2")),
                patch.object(prepare, "delegate", return_value={"status": "passed"}),
                patch.object(prepare, "fetch_main"),
            ):
                prepare.register_worktree(
                    root=worktree, home=home, state_directory=state_dir, wsl2=True
                )
                first = hooks_path.read_bytes()
                prepare.register_worktree(
                    root=worktree, home=home, state_directory=state_dir, wsl2=True
                )

            merged = json.loads(hooks_path.read_text(encoding="utf-8"))
            self.assertIn("PostToolUse", merged["hooks"])
            self.assertEqual(len(merged["hooks"]["UserPromptSubmit"]), 1)
            self.assertEqual(hooks_path.read_bytes(), first)
            self.assertEqual(exclude.read_bytes(), original_exclude)
            self.assertEqual(
                (state_dir / "registration.json").stat().st_mode & 0o777, 0o600
            )
            self.assertEqual(prepare.load_dummy_pull_requests(state_dir), [])


class DummyPullRequestStateTest(unittest.TestCase):
    @staticmethod
    def make_update_candidate(existing):
        template = {
            "id": "demo-0096",
            "destination": prepare.DUMMY_DESTINATION,
            "repository": prepare.REPOSITORY,
            "branch": "old-branch",
            "target": "main",
            "head": "1" * 40,
            "history": [],
            "pull_request": {"title": "old", "body": ""},
        }
        snapshot = {
            "requested_operation": "update",
            "conversation_id": "session-721",
            "worktree_id": "5" * 64,
            "branch": existing["branch"],
            "target_head": "2" * 40,
            "head": "3" * 40,
            "history": [
                {"commit": "3" * 40, "title": "feat: updated", "diff": "diff"}
            ],
            "diff": "diff",
            "pull_request": {"title": "feat: updated", "body": "new body"},
            "existing_pull_request": existing,
            "verification": {
                "status": "passed",
                "head": "3" * 40,
                "main": "2" * 40,
                "policy": "4" * 64,
            },
        }
        return prepare.prepare_candidate(template, snapshot)

    def test_registration_initializes_state_and_finds_matching_pr(self):
        with tempfile.TemporaryDirectory() as temporary:
            state_dir = Path(temporary) / "state"
            state_dir.mkdir(mode=0o700)
            self.assertEqual(prepare.initialize_dummy_pull_requests(state_dir), [])
            state_file = state_dir / prepare.DUMMY_PR_STATE_FILE
            self.assertEqual(state_file.stat().st_mode & 0o777, 0o600)
            self.assertEqual(
                (state_dir / prepare.DUMMY_PR_LOCK_FILE).stat().st_mode & 0o777,
                0o600,
            )

            record = {
                "id": "dummy-pr-1",
                "branch": "feature/topic",
                "target": "main",
                "state": "open",
                "head": "3" * 40,
                "pull_request": {"title": "feat: candidate", "body": "description"},
            }
            with prepare.dummy_pull_request_transaction(state_dir) as pull_requests:
                pull_requests.append(record)

            self.assertEqual(prepare.load_dummy_pull_requests(state_dir), [record])
            self.assertEqual(
                prepare.find_dummy_pull_requests(
                    state_dir, "feature/topic", "main"
                ),
                [record],
            )
            self.assertEqual(
                prepare.initialize_dummy_pull_requests(state_dir), [record]
            )

    def test_apply_update_preserves_manual_fields_and_keeps_the_pr_identifier(self):
        with tempfile.TemporaryDirectory() as temporary:
            state_dir = Path(temporary) / "state"
            state_dir.mkdir(mode=0o700)
            prepare.initialize_dummy_pull_requests(state_dir)
            record = {
                "id": "dummy-pr-1",
                "branch": "feature/topic",
                "target": "main",
                "state": "open",
                "head": "5" * 40,
                "pull_request": {"title": "old auto title", "body": "hand edited body"},
                "auto_values": {"title": "old auto title", "body": "old auto body"},
            }
            with prepare.dummy_pull_request_transaction(state_dir) as pull_requests:
                pull_requests.append(record)
            candidate = self.make_update_candidate(record)

            updated = prepare.apply_dummy_pull_request(state_dir, candidate, "receipt-2")

            self.assertEqual(updated["id"], record["id"])
            self.assertEqual(updated["head"], candidate["head"])
            self.assertEqual(updated["pull_request"], {
                "title": "feat: updated", "body": "hand edited body"
            })
            self.assertEqual(updated["auto_values"], {
                "title": "feat: updated", "body": "old auto body"
            })

    def test_post_confirmation_edit_invalidates_candidate_and_keeps_manual_value(self):
        with tempfile.TemporaryDirectory() as temporary:
            state_dir = Path(temporary) / "state"
            state_dir.mkdir(mode=0o700)
            prepare.initialize_dummy_pull_requests(state_dir)
            record = {
                "id": "dummy-pr-1",
                "branch": "feature/topic",
                "target": "main",
                "state": "open",
                "head": "5" * 40,
                "pull_request": {"title": "old auto title", "body": "old auto body"},
                "auto_values": {"title": "old auto title", "body": "old auto body"},
            }
            with prepare.dummy_pull_request_transaction(state_dir) as pull_requests:
                pull_requests.append(record)
            candidate = self.make_update_candidate(record)
            self.assertEqual(
                prepare.assert_dummy_pull_request_unchanged(state_dir, candidate), record
            )
            with prepare.dummy_pull_request_transaction(state_dir) as pull_requests:
                pull_requests[0]["pull_request"]["body"] = "edited after confirmation"

            with self.assertRaisesRegex(prepare.PreparationError, "候補を作り直してください"):
                prepare.assert_dummy_pull_request_unchanged(state_dir, candidate)
            with self.assertRaisesRegex(prepare.PreparationError, "候補を作り直してください"):
                prepare.apply_dummy_pull_request(state_dir, candidate, "receipt-2")
            self.assertEqual(
                prepare.load_dummy_pull_requests(state_dir)[0]["pull_request"]["body"],
                "edited after confirmation",
            )

    def test_missing_or_malformed_dummy_state_is_not_assumed_empty(self):
        with tempfile.TemporaryDirectory() as temporary:
            state_dir = Path(temporary) / "state"
            state_dir.mkdir(mode=0o700)
            with self.assertRaises(prepare.PreparationError):
                prepare.load_dummy_pull_requests(state_dir)
            (state_dir / prepare.DUMMY_PR_STATE_FILE).write_text("{}", encoding="utf-8")
            (state_dir / prepare.DUMMY_PR_STATE_FILE).chmod(0o600)
            with self.assertRaises(prepare.PreparationError):
                prepare.load_dummy_pull_requests(state_dir)

    def test_new_dummy_pr_during_preparation_stops_before_storing_candidate(self):
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary) / "home"
            root = home / "orca/workspaces/dotfiles/publication-topic"
            root.mkdir(parents=True)
            state_dir = Path(temporary) / "state"
            state_dir.mkdir(mode=0o700)
            snapshot = {
                "branch": "feature/topic",
                "head": "3" * 40,
                "target_head": "2" * 40,
                "history": [
                    {"commit": "3" * 40, "title": "feat: candidate", "diff": "diff"}
                ],
                "diff": "diff",
                "pull_request": {"title": "feat: candidate", "body": "description"},
            }
            verification = {
                "status": "passed",
                "head": "3" * 40,
                "main": "2" * 40,
                "policy": "4" * 64,
            }
            existing = {
                "id": "dummy-pr-1",
                "branch": "feature/topic",
                "target": "main",
                "state": "open",
                "head": "3" * 40,
                "pull_request": {"title": "feat: candidate", "body": "description"},
            }
            template = {
                "id": "demo-0096",
                "destination": prepare.DUMMY_DESTINATION,
                "repository": prepare.REPOSITORY,
                "branch": "old",
                "target": "main",
                "head": "1" * 40,
                "history": [],
                "pull_request": {"title": "old", "body": ""},
            }
            registration = {
                "root": str(root),
                "common_identity": "1:2",
            }
            event = {"cwd": str(root), "session_id": "session", "turn_id": "turn"}

            with (
                patch.object(prepare, "actual_home", return_value=home),
                patch.object(prepare, "worktree_info", return_value=(None, None, "1:2")),
                patch.object(
                    prepare,
                    "git",
                    side_effect=lambda _root, *args: {
                        ("symbolic-ref", "--quiet", "--short", "HEAD"): "feature/topic",
                        ("rev-parse", "--verify", "HEAD^{commit}"): "3" * 40,
                    }[args],
                ),
                patch.object(prepare, "delegate", return_value=verification),
                patch.object(prepare, "fetch_main"),
                patch.object(prepare, "git_snapshot", return_value=snapshot),
                patch.object(prepare, "candidate_template", return_value=template),
                patch.object(
                    prepare,
                    "find_dummy_pull_requests",
                    side_effect=[[], [], [existing]],
                ),
                patch.object(prepare, "store_candidate") as store,
            ):
                with self.assertRaisesRegex(
                    prepare.PreparationError, "ダミー受信先の PR 状態が変わりました"
                ):
                    prepare.prepare_for_conversation(event, registration, state_dir)

            store.assert_not_called()


if __name__ == "__main__":
    unittest.main()
