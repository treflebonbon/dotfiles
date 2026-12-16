#!/usr/bin/env python3
import importlib.util
import json
import os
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
            "operation": "create",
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
            "operation": "create",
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
                "conversation_id": "session-720",
                "branch": "feat/orca-publication-720",
                "head": "c" * 40,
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
        self.assertIn("認証も送信も始まりません", context)
        self.assertIn(f"/api/results/{candidate['id']}/wait?", context)
        self.assertIn("conversation_id=session-720", context)
        self.assertIn("curl --fail --silent --show-error", context)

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
    def test_registration_initializes_empty_dummy_state_and_matching_pr_blocks_create(self):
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
