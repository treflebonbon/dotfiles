import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import textwrap
import unittest
from unittest.mock import patch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "scripts/orca-handoff.py"
sys.path.insert(0, str(ROOT / "scripts"))
from verification_env import new_runtime


class OrcaHandoffTests(unittest.TestCase):
    def setUp(self):
        settings = patch.dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        settings.start()
        self.addCleanup(settings.stop)

    def test_publish_rejects_invalid_manifest_before_checking_the_worktree(self):
        result = subprocess.run(
            [
                sys.executable,
                "-B",
                str(CLI),
                "publish",
                "--repo",
                "treflebonbon/dotfiles",
                "--worktree",
                "/missing/worktree",
                "--branch",
                "topic",
                "--head",
                "0" * 40,
                "--message",
                "fix: preserve the requested change",
            ],
            input=b'{"changes": []}',
            capture_output=True,
            cwd=ROOT,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"manifest", result.stderr.lower())
        self.assertNotIn(b"missing/worktree", result.stderr)

    def test_review_rejects_empty_selection_before_checking_the_worktree(self):
        result = subprocess.run(
            [
                sys.executable,
                "-B",
                str(CLI),
                "review",
                "--repo",
                "treflebonbon/dotfiles",
                "--worktree",
                "/missing/worktree",
                "--branch",
                "topic",
                "--head",
                "0" * 40,
                "--pr",
                "42",
            ],
            input=b'{"changes": [], "threads": []}',
            capture_output=True,
            cwd=ROOT,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"thread", result.stderr.lower())
        self.assertNotIn(b"missing/worktree", result.stderr)

    def test_review_commits_verifies_and_pushes_before_mixed_replies(self):
        fixture = self.make_review_fixture()
        content = b'after "quoted"\n$(touch should-not-run)\n'
        (fixture["worktree"] / "docs/review.md").write_bytes(content)
        manifest = {
            "changes": [
                {
                    "path": "docs/review.md",
                    "mode": "100644",
                    "sha256": hashlib.sha256(content).hexdigest(),
                }
            ],
            "threads": [
                {
                    "thread_id": "PRRT_FIX",
                    "kind": "fix",
                    "summary": '修正 "引用"\n$(touch should-not-run)',
                    "verification": "対象テスト成功。",
                },
                {
                    "thread_id": "PRRT_EXPLAIN",
                    "kind": "explanation-only",
                    "answer": "追加変更は不要です。",
                    "evidence": "既存仕様と一致します。\n---",
                },
            ],
        }

        result = self.review_call(fixture, manifest)

        self.assertEqual(result.returncode, 0, result.stderr.decode())
        head = self.git(fixture["worktree"], "rev-parse", "HEAD")
        self.assertEqual(
            self.git(fixture["worktree"], "show", "-s", "--format=%s", head),
            "fix: address PR review feedback",
        )
        self.assertEqual(self.git(fixture["worktree"], "rev-list", "--count", "HEAD"), "2")
        self.assertEqual(self.git(fixture["worktree"], "status", "--porcelain"), "")
        events = [json.loads(line) for line in fixture["events"].read_text().splitlines()]
        actions = [event["action"] for event in events]
        self.assertLess(actions.index("test"), actions.index("push"))
        self.assertLess(actions.index("push"), actions.index("reply"))
        self.assertEqual([event["action"] for event in events].count("push"), 1)
        replies = [event for event in events if event["action"] == "reply"]
        self.assertEqual(
            [event["body"] for event in replies],
            [
                f'対応しました（{head[:7]}）。修正 "引用"\n$(touch should-not-run)\n\n確認: 保護検証に成功しました。\n\n詳細: 対象テスト成功。',
                "確認しました。追加変更は不要です。\n\n根拠: 既存仕様と一致します。\n---",
            ],
        )
        self.assertEqual([event["reply"] for event in replies], ["created", "created"])
        self.assertFalse((fixture["worktree"] / "should-not-run").exists())
        verifier = [json.loads(line) for line in fixture["verify_log"].read_text().splitlines()]
        self.assertEqual(len(verifier), 1)
        self.assertFalse(verifier[0]["credentials"])
        self.assertIn("--trusted-source-root", verifier[0]["command"])
        self.assertIn(str(fixture["source"]), verifier[0]["command"])
        self.assertIn("--trusted-source-head", verifier[0]["command"])
        self.assertIn(fixture["head"], verifier[0]["command"])

    def test_review_reuses_resolved_replies_without_pushing_again(self):
        fixture = self.make_review_fixture()
        content = b"reviewed\n"
        (fixture["worktree"] / "docs/review.md").write_bytes(content)
        manifest = {
            "changes": [
                {
                    "path": "docs/review.md",
                    "mode": "100644",
                    "sha256": hashlib.sha256(content).hexdigest(),
                }
            ],
            "threads": [
                {
                    "thread_id": "PRRT_FIX",
                    "kind": "fix",
                    "summary": "修正しました。",
                    "verification": "テスト成功。",
                }
            ],
        }

        first = self.review_call(fixture, manifest)
        second = self.review_call(fixture, manifest)

        self.assertEqual(first.returncode, 0, first.stderr.decode())
        self.assertEqual(second.returncode, 0, second.stderr.decode())
        events = [json.loads(line) for line in fixture["events"].read_text().splitlines()]
        self.assertEqual([event["action"] for event in events].count("push"), 1)
        self.assertEqual([event["reply"] for event in events if event["action"] == "reply"], ["created"])

    def test_review_explanation_only_does_not_commit_push_or_verify(self):
        fixture = self.make_review_fixture()
        manifest = {
            "changes": [],
            "threads": [
                {
                    "thread_id": "PRRT_EXPLAIN",
                    "kind": "explanation-only",
                    "answer": "追加変更は不要です。",
                    "evidence": "仕様と一致します。",
                }
            ],
        }

        result = self.review_call(fixture, manifest)

        self.assertEqual(result.returncode, 0, result.stderr.decode())
        self.assertEqual(self.git(fixture["worktree"], "rev-parse", "HEAD"), fixture["head"])
        self.assertEqual(self.git(fixture["worktree"], "rev-list", "--count", "HEAD"), "1")
        self.assertFalse(fixture["test_log"].exists())
        actions = [json.loads(line)["action"] for line in fixture["events"].read_text().splitlines()]
        self.assertNotIn("push", actions)
        self.assertNotIn("test", actions)
        replies = [json.loads(line) for line in fixture["events"].read_text().splitlines() if '"action": "reply"' in line]
        self.assertEqual([row["kind"] for row in replies], ["explanation-only"])

    def test_review_continues_after_one_thread_reply_fails(self):
        fixture = self.make_review_fixture()
        content = b"after\n"
        (fixture["worktree"] / "docs/review.md").write_bytes(content)
        fixture["environment"]["HANDOFF_FIXTURE_REPLY_FAIL"] = "PRRT_FIX"
        manifest = {
            "changes": [
                {
                    "path": "docs/review.md",
                    "mode": "100644",
                    "sha256": hashlib.sha256(content).hexdigest(),
                }
            ],
            "threads": [
                {"thread_id": "PRRT_FIX", "kind": "fix", "summary": "修正しました。", "verification": "テスト成功。"},
                {"thread_id": "PRRT_EXPLAIN", "kind": "explanation-only", "answer": "追加変更は不要です。", "evidence": "仕様と一致します。"},
            ],
        }

        result = self.review_call(fixture, manifest)

        self.assertEqual(result.returncode, 1)
        receipt = json.loads(result.stdout)
        self.assertEqual(receipt["status"], "partial")
        self.assertEqual(
            {row["thread_id"]: row["status"] for row in receipt["threads"]},
            {"PRRT_FIX": "failed", "PRRT_EXPLAIN": "resolved"},
        )
        actions = [json.loads(line)["action"] for line in fixture["events"].read_text().splitlines()]
        self.assertIn("reply-failed", actions)
        self.assertEqual(actions.count("push"), 1)
        self.assertEqual(actions.count("test"), 1)

    def test_review_withholds_new_fix_batch_for_mismatched_thread_and_replies_to_explanation(self):
        for mismatch in ("absent", "resolved-by-other"):
            with self.subTest(mismatch=mismatch):
                fixture = self.make_review_fixture()
                content = b"after\n"
                (fixture["worktree"] / "docs/review.md").write_bytes(content)
                rows = [{"id": "PRRT_FIX", "isResolved": False}, {"id": "PRRT_EXPLAIN", "isResolved": False}]
                if mismatch == "resolved-by-other":
                    rows.append({"id": "PRRT_MISMATCH", "isResolved": True})
                    reply_state_path = Path(fixture["environment"]["HANDOFF_FIXTURE_REPLIES"])
                    reply_state = json.loads(reply_state_path.read_text())
                    reply_state["replies"].append({"thread_id": "PRRT_MISMATCH", "body": "別の返信です。", "author": "reviewer"})
                    reply_state["resolved"].append("PRRT_MISMATCH")
                    reply_state_path.write_text(json.dumps(reply_state))
                Path(fixture["environment"]["HANDOFF_FIXTURE_THREADS"]).write_text(json.dumps(rows))
                manifest = {
                    "changes": [
                        {
                            "path": "docs/review.md",
                            "mode": "100644",
                            "sha256": hashlib.sha256(content).hexdigest(),
                        }
                    ],
                    "threads": [
                        {"thread_id": "PRRT_FIX", "kind": "fix", "summary": "A を修正しました。", "verification": "テスト成功。"},
                        {"thread_id": "PRRT_MISMATCH", "kind": "fix", "summary": "B を修正しました。", "verification": "テスト成功。"},
                        {"thread_id": "PRRT_EXPLAIN", "kind": "explanation-only", "answer": "追加変更は不要です。", "evidence": "既存仕様と一致します。"},
                    ],
                }

                result = self.review_call(fixture, manifest)

                self.assertEqual(result.returncode, 1)
                self.assertEqual(self.git(fixture["worktree"], "rev-parse", "HEAD"), fixture["head"])
                receipt = json.loads(result.stdout)
                statuses = {row["thread_id"]: row["status"] for row in receipt["threads"]}
                self.assertEqual(statuses["PRRT_FIX"], "failed")
                self.assertEqual(statuses["PRRT_MISMATCH"], "failed")
                self.assertEqual(statuses["PRRT_EXPLAIN"], "resolved")
                actions = [json.loads(line)["action"] for line in fixture["events"].read_text().splitlines()]
                self.assertNotIn("push", actions)
                self.assertNotIn("test", actions)
                self.assertEqual(actions.count("reply"), 1)

    def test_review_resumes_published_fix_after_another_selected_thread_mismatches(self):
        fixture = self.make_review_fixture()
        content = b"after\n"
        (fixture["worktree"] / "docs/review.md").write_bytes(content)
        fixture["environment"]["HANDOFF_FIXTURE_INTERRUPT_AFTER_REPLY"] = "PRRT_FIX"
        fixture["environment"]["HANDOFF_FIXTURE_REPLY_FAIL"] = "PRRT_OTHER"
        fixture["environment"]["HANDOFF_FIXTURE_ADVANCE_PR_AFTER_PUSH"] = "1"
        Path(fixture["environment"]["HANDOFF_FIXTURE_THREADS"]).write_text(
            json.dumps([{"id": "PRRT_FIX", "isResolved": False}, {"id": "PRRT_OTHER", "isResolved": False}])
        )
        manifest = {
            "changes": [
                {
                    "path": "docs/review.md",
                    "mode": "100644",
                    "sha256": hashlib.sha256(content).hexdigest(),
                }
            ],
            "threads": [
                {"thread_id": "PRRT_FIX", "kind": "fix", "summary": "A を修正しました。", "verification": "テスト成功。"},
                {"thread_id": "PRRT_OTHER", "kind": "fix", "summary": "B を修正しました。", "verification": "テスト成功。"},
            ],
        }

        interrupted = self.review_call(fixture, manifest)
        reply_state_path = Path(fixture["environment"]["HANDOFF_FIXTURE_REPLIES"])
        reply_state = json.loads(reply_state_path.read_text())
        reply_state["replies"].append({"thread_id": "PRRT_OTHER", "body": "別の返信です。", "author": "reviewer"})
        reply_state["resolved"].append("PRRT_OTHER")
        reply_state_path.write_text(json.dumps(reply_state))
        resumed = self.review_call(fixture, manifest)

        self.assertEqual(interrupted.returncode, 1)
        self.assertEqual(resumed.returncode, 1)
        self.assertTrue(resumed.stdout, resumed.stderr.decode())
        receipt = json.loads(resumed.stdout.splitlines()[-1])
        statuses = {row["thread_id"]: row["status"] for row in receipt["threads"]}
        self.assertEqual(statuses, {"PRRT_OTHER": "failed", "PRRT_FIX": "resolved"})
        events = [json.loads(line) for line in fixture["events"].read_text().splitlines()]
        self.assertEqual([event["action"] for event in events].count("push"), 1)
        self.assertEqual([event["action"] for event in events].count("test"), 1)

    def test_review_resumes_unknown_reply_without_resending_after_pr_head_advances(self):
        fixture = self.make_review_fixture()
        content = b"after\n"
        (fixture["worktree"] / "docs/review.md").write_bytes(content)
        fixture["environment"]["HANDOFF_FIXTURE_INTERRUPT_AFTER_REPLY"] = "PRRT_FIX"
        fixture["environment"]["HANDOFF_FIXTURE_ADVANCE_PR_AFTER_PUSH"] = "1"
        manifest = {
            "changes": [
                {
                    "path": "docs/review.md",
                    "mode": "100644",
                    "sha256": hashlib.sha256(content).hexdigest(),
                }
            ],
            "threads": [
                {"thread_id": "PRRT_FIX", "kind": "fix", "summary": "修正しました。", "verification": "テスト成功。"},
            ],
        }

        interrupted = self.review_call(fixture, manifest)
        fixture["environment"].pop("HANDOFF_FIXTURE_INTERRUPT_AFTER_REPLY")
        resumed = self.review_call(fixture, manifest)

        self.assertEqual(interrupted.returncode, 1)
        self.assertEqual(resumed.returncode, 0, resumed.stderr.decode())
        events = [json.loads(line) for line in fixture["events"].read_text().splitlines()]
        self.assertEqual([event["action"] for event in events].count("push"), 1)
        self.assertEqual([event["reply"] for event in events if event["action"] == "reply"], ["created", "skipped"])
        self.assertEqual([event["action"] for event in events].count("resolved"), 1)
        viewers = [event for event in events if event["action"] == "viewer"]
        self.assertEqual(len(viewers), 1)
        self.assertIn("--author", viewers[0]["args"])
        self.assertIn("@me", viewers[0]["args"])
        inspections = [event for event in events if event["action"] == "inspect"]
        self.assertTrue(inspections)
        self.assertTrue(all(event["raw_json"] for event in inspections))
        self.assertEqual(json.loads(fixture["pr"].read_text())["headRefOid"], "f" * 40)

    def review_fix(self, fixture):
        content = b"after\n"
        (fixture["worktree"] / "docs/review.md").write_bytes(content)
        return {
            "changes": [{"path": "docs/review.md", "mode": "100644", "sha256": hashlib.sha256(content).hexdigest()}],
            "threads": [{"thread_id": "PRRT_FIX", "kind": "fix", "summary": "修正しました。", "verification": "検証成功。"}],
        }

    def test_review_deletion_requires_absence_even_when_parent_disappears(self):
        fixture = self.make_review_fixture()
        manifest = self.review_fix(fixture)
        manifest["changes"][0].update(mode="000000", sha256=None)
        self.git(fixture["worktree"], "commit", "-qam", "fix: address PR review feedback")
        self.assertNotEqual(self.review_call(fixture, manifest).returncode, 0)
        self.assertFalse(fixture["events"].exists())

        fixture = self.make_review_fixture()
        docs = fixture["worktree"] / "docs"
        (docs / "review.md").unlink()
        docs.rmdir()
        result = self.review_call(fixture, manifest)
        self.assertEqual(result.returncode, 0, result.stderr.decode())

    def test_review_retries_after_commit_fails_and_preserves_other_staging(self):
        for failure in ("reject", "stage-other"):
            fixture = self.make_review_fixture()
            manifest = self.review_fix(fixture)
            fixture["environment"]["HANDOFF_FIXTURE_COMMIT_FAIL"] = failure
            self.assertNotEqual(self.review_call(fixture, manifest).returncode, 0)
            staged = self.git(fixture["worktree"], "diff", "--cached", "--name-only")
            if failure == "stage-other":
                self.assertIn("other", staged)
                continue
            self.assertEqual(staged, "")
            del fixture["environment"]["HANDOFF_FIXTURE_COMMIT_FAIL"]
            resumed = self.review_call(fixture, manifest)
            self.assertEqual(resumed.returncode, 0, resumed.stderr.decode())

    def test_review_confirms_interrupted_push_from_advanced_pr_history(self):
        fixture = self.make_review_fixture()
        manifest = self.review_fix(fixture)
        env = fixture["environment"]
        env.update(HANDOFF_FIXTURE_ADVANCE_PR_AFTER_PUSH="1", HANDOFF_FIXTURE_PUSH_FAIL="1")
        self.assertEqual(self.review_call(fixture, manifest).returncode, 1)
        commits = Path(env["HANDOFF_FIXTURE_PR_COMMITS"])
        saved = commits.read_text()
        commits.write_text("[]")
        self.assertEqual(self.review_call(fixture, manifest).returncode, 1)
        commits.write_text(saved)
        result = self.review_call(fixture, manifest)
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        events = [json.loads(line)["action"] for line in fixture["events"].read_text().splitlines()]
        self.assertEqual(events.count("push"), 1)
        self.assertEqual(events.count("reply"), 1)

    def test_review_continues_explanations_if_worktree_changes_after_push(self):
        fixture = self.make_review_fixture()
        manifest = self.review_fix(fixture)
        manifest["threads"].append({
            "thread_id": "PRRT_EXPLAIN", "kind": "explanation-only", "answer": "仕様です。", "evidence": "仕様書",
        })
        fixture["environment"]["HANDOFF_FIXTURE_DIRTY_AFTER_PUSH"] = "1"
        result = self.review_call(fixture, manifest)
        self.assertEqual(result.returncode, 1)
        receipt = json.loads(result.stdout)
        self.assertEqual(receipt["status"], "partial")
        self.assertEqual([row["status"] for row in receipt["threads"]], ["failed", "resolved"])

    def make_review_fixture(self):
        runtime = new_runtime("test-orca-review.")
        self.addCleanup(shutil.rmtree, runtime)
        source = runtime / "source"
        scripts = source / "scripts"
        docs = source / "docs"
        scripts.mkdir(parents=True)
        docs.mkdir()
        shutil.copy2(CLI, scripts / "orca-handoff.py")
        shutil.copy2(ROOT / "scripts/verification_env.py", scripts / "verification_env.py")
        (docs / "review.md").write_text("before\n")

        events = runtime / "events.jsonl"
        remote_branch = runtime / "remote-branch"
        pr_path = runtime / "pr.json"
        pr_commits = runtime / "pr-commits.json"
        thread_path = runtime / "threads.json"
        reply_path = runtime / "review-state.json"
        verify_log = runtime / "verify.jsonl"
        test_log = runtime / "tests.jsonl"
        isolated_source = runtime / "isolated-source"
        isolated_source.mkdir()

        publication = scripts / "publish-topic.py"
        publication.write_text(
            textwrap.dedent(
                """\
                import json, os, subprocess, sys
                from pathlib import Path
                args = sys.argv[1:]
                if args[0] != "push": raise SystemExit(2)
                record = Path(args[args.index("--record") + 1])
                repo = args[args.index("--repo") + 1]
                head = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
                branch = subprocess.check_output(["git", "branch", "--show-current"], text=True).strip()
                assert args[args.index("--expected-branch") + 1] == branch
                assert args[args.index("--expected-head") + 1] == head
                (record / "publication.json").write_text(json.dumps({"repo": repo, "branch": branch, "head": head, "push": {"status": "succeeded"}}))
                Path(os.environ["HANDOFF_FIXTURE_REMOTE_BRANCH"]).write_text(head)
                Path(os.environ["HANDOFF_FIXTURE_PR_COMMITS"]).write_text(json.dumps([head]))
                if os.environ.get("HANDOFF_FIXTURE_ADVANCE_PR_AFTER_PUSH") == "1":
                    pr_path = Path(os.environ["HANDOFF_FIXTURE_PR"])
                    pr = json.loads(pr_path.read_text()); pr["headRefOid"] = "f" * 40
                    pr_path.write_text(json.dumps(pr))
                    Path(os.environ["HANDOFF_FIXTURE_REMOTE_BRANCH"]).write_text(pr["headRefOid"])
                with open(os.environ["HANDOFF_FIXTURE_EVENTS"], "a") as output: output.write(json.dumps({"action": "push"}) + "\\n")
                if os.environ.get("HANDOFF_FIXTURE_PUSH_FAIL"): raise SystemExit(1)
                if os.environ.get("HANDOFF_FIXTURE_DIRTY_AFTER_PUSH"): Path("other").touch()
                """
            )
        )

        verifier = scripts / "verify-ai-tools.py"
        verifier.write_text(
            textwrap.dedent(
                """\
                #!/usr/bin/env python3
                import json, os, subprocess, sys
                from pathlib import Path
                source = Path(sys.argv[1])
                command = sys.argv[sys.argv.index("--") + 1:]
                private = Path(os.environ["HANDOFF_FIXTURE_HOME"])
                private.mkdir(mode=0o700, parents=True, exist_ok=True)
                env = os.environ.copy()
                credentials = any(key in env for key in ("GH_CONFIG_DIR", "GH_TOKEN", "GITHUB_TOKEN"))
                for key in ("GH_CONFIG_DIR", "GH_TOKEN", "GITHUB_TOKEN"): env.pop(key, None)
                env.update(HOME=str(private), GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
                for name in ("config", "data", "cache", "state", "runtime", "tmp"):
                    path = private / name; path.mkdir(mode=0o700, exist_ok=True)
                    env["XDG_" + name.upper() + "_HOME"] = str(path)
                env["TMPDIR"] = env["XDG_TMP_HOME"]
                with open(os.environ["HANDOFF_FIXTURE_VERIFY_LOG"], "a") as log:
                    log.write(json.dumps({"command": command, "credentials": credentials}) + "\\n")
                result = subprocess.run(command, cwd=source, env=env, stdin=subprocess.DEVNULL)
                if result.returncode == 0:
                    with open(os.environ["HANDOFF_FIXTURE_EVENTS"], "a") as output:
                        output.write(json.dumps({"action": "verified"}) + "\\n")
                sys.exit(result.returncode)
                """
            )
        )
        verifier.chmod(0o755)

        docs_runner = scripts / "test-docs.sh"
        docs_runner.write_text(
            textwrap.dedent(
                """\
                #!/usr/bin/env python3
                import json, os, sys
                args = sys.argv[1:]
                if args and args[0] == "--plan":
                    paths = args[1:]
                    raise SystemExit(0 if paths and all(path.startswith("docs/") and path.endswith(".md") for path in paths) else 2)
                with open(os.environ["HANDOFF_FIXTURE_TEST_LOG"], "a") as output:
                    output.write(json.dumps(args) + "\\n")
                with open(os.environ["HANDOFF_FIXTURE_EVENTS"], "a") as output:
                    output.write(json.dumps({"action": "test"}) + "\\n")
                """
            )
        )
        docs_runner.chmod(0o755)

        pre_push = scripts / "pre-push.sh"
        pre_push.write_text(
            "#!/usr/bin/env python3\n"
            "import os, subprocess, sys\n"
            "if sys.argv[1:] != ['record']: raise SystemExit(2)\n"
            "tree = subprocess.check_output(['git', 'rev-parse', 'HEAD^{tree}'], text=True).strip()\n"
            "path = subprocess.check_output(['git', 'rev-parse', '--path-format=absolute', '--git-path', 'tested-trees'], text=True).strip()\n"
            "with open(path, 'a') as output: output.write(tree + '\\n')\n"
        )
        pre_push.chmod(0o755)

        bare = runtime / "origin.git"
        self.git(runtime, "init", "--bare", "--quiet", str(bare))
        self.git(source, "init", "--quiet", "--initial-branch=main")
        self.git(source, "config", "user.name", "Fixture")
        self.git(source, "config", "user.email", "fixture@example.invalid")
        self.git(source, "remote", "add", "origin", str(bare))
        self.git(source, "add", "scripts", "docs")
        self.git(source, "commit", "--quiet", "-m", "chore: fixture source")
        self.git(source, "push", "--quiet", "-u", "origin", "main")
        self.git(source, "remote", "set-url", "origin", "https://github.com/treflebonbon/dotfiles.git")
        worktree = runtime / "task"
        self.git(source, "worktree", "add", "--quiet", "-b", "topic", str(worktree))
        head = self.git(worktree, "rev-parse", "HEAD")
        remote_branch.write_text(head)

        pr_path.write_text(
            json.dumps(
                {
                    "number": 42,
                    "url": "https://github.com/treflebonbon/dotfiles/pull/42",
                    "state": "OPEN",
                    "headRefName": "topic",
                    "headRefOid": head,
                    "headRepository": {"name": "dotfiles"},
                    "headRepositoryOwner": {"login": "treflebonbon"},
                    "isCrossRepository": False,
                    "baseRefName": "main",
                }
            )
        )
        pr_commits.write_text("[]")
        thread_path.write_text(
            json.dumps(
                [
                    {"id": "PRRT_FIX", "isResolved": False},
                    {"id": "PRRT_EXPLAIN", "isResolved": False},
                ]
            )
        )
        reply_path.write_text(json.dumps({"replies": [], "resolved": []}))

        binary = runtime / "bin"
        binary.mkdir()
        real_git = shutil.which("git")
        git_wrapper = binary / "git"
        git_wrapper.write_text(
            textwrap.dedent(
                """\
                #!/usr/bin/env python3
                import os, subprocess, sys
                args = sys.argv[1:]
                failure = os.environ.get("HANDOFF_FIXTURE_COMMIT_FAIL")
                if failure and "commit" in args:
                    if failure == "stage-other":
                        open("other", "w").close()
                        subprocess.run([os.environ["HANDOFF_FIXTURE_REAL_GIT"], "add", "other"], check=True)
                    raise SystemExit(1)
                if "ls-remote" in args:
                    ref = args[-1]
                    value = os.environ["HANDOFF_FIXTURE_REMOTE_MAIN"] if ref == "refs/heads/main" else open(os.environ["HANDOFF_FIXTURE_REMOTE_BRANCH"]).read().strip()
                    print(value + "\\t" + ref)
                    raise SystemExit(0)
                os.execv(os.environ["HANDOFF_FIXTURE_REAL_GIT"], [os.environ["HANDOFF_FIXTURE_REAL_GIT"], *args])
                """
            )
        )
        git_wrapper.chmod(0o755)
        gh = binary / "gh"
        gh.write_text(
            textwrap.dedent(
                """\
                #!/usr/bin/env python3
                import json, os, sys
                args = sys.argv[1:]
                if args[:2] == ["pr", "list"]:
                    with open(os.environ["HANDOFF_FIXTURE_EVENTS"], "a") as output:
                        output.write(json.dumps({"action": "viewer", "args": args}) + "\\n")
                    print(json.dumps([{"author": {"login": "agent"}}]))
                    raise SystemExit(0)
                if args[:2] != ["pr", "view"]: raise SystemExit(2)
                with open(os.environ["HANDOFF_FIXTURE_EVENTS"], "a") as output:
                    output.write(json.dumps({"action": "pr-view"}) + "\\n")
                pr = json.load(open(os.environ["HANDOFF_FIXTURE_PR"]))
                if "commits" in args[-1].split(","):
                    pr["commits"] = [{"oid": oid} for oid in json.load(open(os.environ["HANDOFF_FIXTURE_PR_COMMITS"]))]
                print(json.dumps(pr))
                """
            )
        )
        gh.chmod(0o755)
        review_cli = binary / "gh-review-thread"
        review_cli.write_text(
            textwrap.dedent(
                """\
                #!/usr/bin/env python3
                import json, os, sys
                from pathlib import Path
                args = sys.argv[1:]
                events = Path(os.environ["HANDOFF_FIXTURE_EVENTS"])
                def record(action, **values):
                    with events.open("a") as output: output.write(json.dumps({"action": action, **values}) + "\\n")
                if args[0] == "inspect":
                    if "--plain" in args: raise SystemExit(2)
                    record("inspect", raw_json=True)
                    state = json.loads(Path(os.environ["HANDOFF_FIXTURE_REPLIES"]).read_text())
                    rows = json.loads(Path(os.environ["HANDOFF_FIXTURE_THREADS"]).read_text())
                    for row in rows:
                        comments = [item for item in state["replies"] if item["thread_id"] == row["id"]]
                        row["isResolved"] = row["id"] in state["resolved"]
                        row["comments"] = {"nodes": [{"body": item["body"].replace("\\n", "\\r\\n"), "author": {"login": item.get("author", "agent")}} for item in comments]}
                    print(json.dumps({"pull_request": json.loads(Path(os.environ["HANDOFF_FIXTURE_PR"]).read_text()),
                                      "review_threads": rows}))
                    raise SystemExit(0)
                thread_id = args[args.index("--thread-id") + 1]
                body = Path(args[args.index("--body-file") + 1]).read_text()
                if "--commit" in args:
                    commit = args[args.index("--commit") + 1]
                    commits = json.loads(Path(os.environ["HANDOFF_FIXTURE_PR_COMMITS"]).read_text())
                    if commit not in commits: raise SystemExit(8)
                if os.environ.get("HANDOFF_FIXTURE_REPLY_FAIL") == thread_id:
                    record("reply-failed", thread_id=thread_id)
                    raise SystemExit(9)
                state_path = Path(os.environ["HANDOFF_FIXTURE_REPLIES"])
                state = json.loads(state_path.read_text())
                duplicate = any(row["thread_id"] == thread_id and row["body"] == body for row in state["replies"])
                outcome = "skipped" if duplicate else "created"
                record("reply", thread_id=thread_id, body=body, reply=outcome,
                       kind="fix" if "--commit" in args else "explanation-only")
                if not duplicate: state["replies"].append({"thread_id": thread_id, "body": body})
                state_path.write_text(json.dumps(state))
                if os.environ.get("HANDOFF_FIXTURE_INTERRUPT_AFTER_REPLY") == thread_id and not duplicate:
                    raise SystemExit(10)
                state["resolved"].append(thread_id)
                state_path.write_text(json.dumps(state))
                record("resolved", thread_id=thread_id)
                print(json.dumps({"thread_id": thread_id, "reply": outcome, "resolve": "resolved"}))
                """
            )
        )
        review_cli.chmod(0o755)
        chezmoi = binary / "chezmoi"
        chezmoi.write_text(
            "#!/bin/sh\n"
            "if [ \"$HOME\" = \"$HANDOFF_FIXTURE_HOME\" ]; then\n"
            "  printf '%s\\n' \"$HANDOFF_FIXTURE_ISOLATED_SOURCE\"\n"
            "else\n"
            "  printf '%s\\n' \"$HANDOFF_FIXTURE_SOURCE\"\n"
            "fi\n"
        )
        chezmoi.chmod(0o755)

        environment = os.environ.copy()
        environment.update(
            PATH=f"{binary}:{environment['PATH']}",
            HOME=str(runtime / "home"),
            GH_CONFIG_DIR=str(runtime / "gh-config"),
            GH_TOKEN="fixture-token",
            GITHUB_TOKEN="fixture-github-token",
            HANDOFF_FIXTURE_REAL_GIT=real_git,
            HANDOFF_FIXTURE_SOURCE=str(source),
            HANDOFF_FIXTURE_ISOLATED_SOURCE=str(isolated_source),
            HANDOFF_FIXTURE_HOME=str(runtime / "verified-home"),
            HANDOFF_FIXTURE_VERIFY_LOG=str(verify_log),
            HANDOFF_FIXTURE_TEST_LOG=str(test_log),
            HANDOFF_FIXTURE_EVENTS=str(events),
            HANDOFF_FIXTURE_REMOTE_MAIN=head,
            HANDOFF_FIXTURE_REMOTE_BRANCH=str(remote_branch),
            HANDOFF_FIXTURE_PR=str(pr_path),
            HANDOFF_FIXTURE_PR_COMMITS=str(pr_commits),
            HANDOFF_FIXTURE_THREADS=str(thread_path),
            HANDOFF_FIXTURE_REPLIES=str(reply_path),
        )
        return {
            "runtime": runtime,
            "source": source,
            "worktree": worktree,
            "head": head,
            "environment": environment,
            "events": events,
            "verify_log": verify_log,
            "test_log": test_log,
            "pr": pr_path,
        }

    def review_call(self, fixture, manifest):
        return subprocess.run(
            [
                sys.executable,
                str(fixture["source"] / "scripts/orca-handoff.py"),
                "review",
                "--repo",
                "treflebonbon/dotfiles",
                "--worktree",
                str(fixture["worktree"]),
                "--branch",
                "topic",
                "--head",
                fixture["head"],
                "--pr",
                "42",
                "--shell",
                "default",
            ],
            input=json.dumps(manifest).encode(),
            capture_output=True,
            cwd=fixture["runtime"],
            env=fixture["environment"],
        )

    def test_publish_commits_once_and_resumes_after_verification_failure(self):
        runtime = new_runtime("test-orca-handoff.")
        self.addCleanup(shutil.rmtree, runtime)
        source = runtime / "source"
        source.mkdir()
        scripts = source / "scripts"
        scripts.mkdir()
        shutil.copy2(CLI, scripts / "orca-handoff.py")
        shutil.copy2(ROOT / "scripts/verification_env.py", scripts / "verification_env.py")

        publication_cli = (ROOT / "scripts/publish-topic.py").read_text()
        publication_cli = re.sub(
            r"class _GitContext:.*?(?=\ndef record_path)",
            "class _GitContext:\n"
            "    @staticmethod\n"
            "    def git_environment():\n"
            "        return {key: value for key, value in os.environ.items() if not key.startswith('GIT_')}\n\n"
            "    @staticmethod\n"
            "    def linked_root(source):\n"
            "        return Path(source)\n\n"
            "def dependencies():\n"
            "    return _GitContext, Path(os.environ['HANDOFF_FIXTURE_PUBLIC'])\n",
            publication_cli,
            flags=re.S,
            count=1,
        )
        (scripts / "publish-topic.py").write_text(publication_cli)

        trusted_verifier = scripts / "verify-ai-tools.py"
        trusted_verifier.write_text(
            "#!/usr/bin/env python3\n"
            "import json, os, subprocess, sys\n"
            "from pathlib import Path\n"
            "source = Path(sys.argv[1])\n"
            "command = sys.argv[sys.argv.index('--') + 1:]\n"
            "private = Path(os.environ['HANDOFF_FIXTURE_HOME'])\n"
            "private.mkdir(mode=0o700, exist_ok=True)\n"
            "env = os.environ.copy()\n"
            "credentials = any(key in env for key in ('GH_CONFIG_DIR', 'GH_TOKEN', 'GITHUB_TOKEN'))\n"
            "hooks_override = any(key in env for key in ('LEFTHOOK', 'LEFTHOOK_BIN', 'LEFTHOOK_VERBOSE'))\n"
            "for key in ('GH_CONFIG_DIR', 'GH_TOKEN', 'GITHUB_TOKEN'): env.pop(key, None)\n"
            "env.update(HOME=str(private), GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1')\n"
            "for name in ('config', 'data', 'cache', 'state', 'runtime', 'tmp'):\n"
            "    path = private / name; path.mkdir(mode=0o700, exist_ok=True)\n"
            "    env['XDG_' + name.upper() + '_HOME'] = str(path)\n"
            "env['TMPDIR'] = env['XDG_TMP_HOME']\n"
            "with open(os.environ['HANDOFF_FIXTURE_VERIFY_LOG'], 'a') as log:\n"
            "    log.write(json.dumps({'command': command, 'cwd': str(source), 'credentials': credentials, 'hooks_override': hooks_override}) + '\\n')\n"
            "result = subprocess.run(command, cwd=source, env=env, stdin=subprocess.DEVNULL)\n"
            "sys.exit(result.returncode)\n"
        )
        trusted_verifier.chmod(0o755)

        doc_runner = scripts / "test-docs.sh"
        doc_runner.write_text(
            "#!/usr/bin/env python3\n"
            "import json, os, sys\n"
            "from pathlib import Path\n"
            "arguments = sys.argv[1:]\n"
            "if arguments and arguments[0] == '--plan':\n"
            "    paths = arguments[1:]\n"
            "    raise SystemExit(0 if paths and all(p.startswith('docs/') and p.endswith('.md') for p in paths) else 2)\n"
            "with open(os.environ['HANDOFF_FIXTURE_TEST_LOG'], 'a') as log: log.write(json.dumps(arguments) + '\\n')\n"
            "if os.environ.get('HANDOFF_FIXTURE_TEST_FAIL') == '1': raise SystemExit(9)\n"
        )
        doc_runner.chmod(0o755)

        pre_push = scripts / "pre-push.sh"
        pre_push.write_text(
            "#!/usr/bin/env python3\n"
            "import json, os, subprocess, sys\n"
            "if sys.argv[1:] != ['record']: raise SystemExit(2)\n"
            "tree = subprocess.check_output(['git', 'rev-parse', 'HEAD^{tree}'], text=True).strip()\n"
            "path = subprocess.check_output(['git', 'rev-parse', '--git-path', 'tested-trees'], text=True).strip()\n"
            "if not os.path.isabs(path): path = os.path.join(subprocess.check_output(['git', 'rev-parse', '--show-toplevel'], text=True).strip(), path)\n"
            "with open(path, 'a') as output: output.write(tree + '\\n')\n"
        )
        pre_push.chmod(0o755)

        (source / "docs").mkdir()
        (source / "docs/conventions.md").write_text("before\n")
        (source / "lefthook.yml").write_text("accepted fixture hook config\n")
        remote_branches = runtime / "remote-branches.json"
        remote_branches.write_text("{}")
        bare = runtime / "origin.git"
        self.git(runtime, "init", "--bare", "--quiet", str(bare))
        public = runtime / "public"
        (public / "bin").mkdir(parents=True)
        git_push = public / "bin/git-push-topic"
        git_push.write_text(
            "#!/usr/bin/env python3\n"
            "import json, os, subprocess\n"
            "with open(os.environ['HANDOFF_FIXTURE_PUBLICATION_LOG'], 'a') as output:\n"
            "    output.write(json.dumps({'action': 'push', 'hooks_override': any(k in os.environ for k in ('LEFTHOOK', 'LEFTHOOK_BIN', 'LEFTHOOK_VERBOSE'))}) + '\\n')\n"
            "branch = subprocess.check_output(['git', 'branch', '--show-current'], text=True).strip()\n"
            "head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()\n"
            "path = os.environ['HANDOFF_FIXTURE_REMOTE_BRANCHES']\n"
            "with open(path, 'r+') as output:\n"
            "    branches = json.load(output); branches[branch] = head; output.seek(0); json.dump(branches, output); output.truncate()\n"
        )
        git_push.chmod(0o755)
        self.git(source, "init", "--quiet", "--initial-branch=main")
        self.git(source, "config", "user.name", "Fixture")
        self.git(source, "config", "user.email", "fixture@example.invalid")
        self.git(source, "remote", "add", "origin", str(bare))
        self.git(source, "add", "scripts", "docs", "lefthook.yml")
        self.git(source, "commit", "--quiet", "-m", "chore: fixture source")
        self.git(source, "push", "--quiet", "-u", "origin", "main")
        self.git(source, "remote", "set-url", "origin", "https://github.com/treflebonbon/dotfiles.git")
        target = runtime / "task"
        self.git(source, "worktree", "add", "--quiet", "-b", "topic", str(target))
        head = self.git(target, "rev-parse", "HEAD")
        content = b"after\n"
        (target / "docs/conventions.md").write_bytes(content)

        binary = runtime / "bin"
        binary.mkdir()
        real_git = shutil.which("git")
        git_wrapper = binary / "git"
        git_wrapper.write_text(
            "#!/usr/bin/env python3\n"
            "import json, os, subprocess, sys\n"
            "args = sys.argv[1:]\n"
            "if 'ls-remote' in args:\n"
            "    ref = args[-1]\n"
            "    if ref == 'refs/heads/main': print(os.environ['HANDOFF_FIXTURE_REMOTE_MAIN'] + '\\t' + ref)\n"
            "    elif ref.startswith('refs/heads/'):\n"
            "        from pathlib import Path\n"
            "        branches = json.loads(Path(os.environ['HANDOFF_FIXTURE_REMOTE_BRANCHES']).read_text())\n"
            "        branch = ref.removeprefix('refs/heads/')\n"
            "        if os.environ.get('HANDOFF_FIXTURE_DIRTY_BEFORE_PUSH'): Path('local-change').touch()\n"
            "        if branch in branches: print(branches[branch] + '\\t' + ref)\n"
            "    raise SystemExit(0)\n"
            "if 'switch' in args and ('--create' in args or '-c' in args) and os.environ.get('HANDOFF_FIXTURE_STOP_AFTER_BRANCH') == '1':\n"
            "    result = subprocess.run([os.environ['HANDOFF_FIXTURE_REAL_GIT'], *args])\n"
            "    if result.returncode == 0: os._exit(86)\n"
            "    raise SystemExit(result.returncode)\n"
            "os.execv(os.environ['HANDOFF_FIXTURE_REAL_GIT'], [os.environ['HANDOFF_FIXTURE_REAL_GIT'], *args])\n"
        )
        git_wrapper.chmod(0o755)
        gh = binary / "gh"
        gh.write_text(
            "#!/usr/bin/env python3\n"
            "import json, os, subprocess, sys\n"
            "from pathlib import Path\n"
            "args = sys.argv[1:]\n"
            "pr_file = Path(os.environ['HANDOFF_FIXTURE_PR'])\n"
            "events = Path(os.environ['HANDOFF_FIXTURE_PUBLICATION_LOG'])\n"
            "def record(action, **values):\n"
            "    with events.open('a') as output: output.write(json.dumps({'action': action, **values}) + '\\n')\n"
            "if args[:2] == ['pr', 'create']:\n"
            "    body = sys.stdin.read(); title = args[args.index('--title') + 1]\n"
            "    head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()\n"
            "    branch = args[args.index('--head') + 1]; number = 7 if not pr_file.exists() else json.loads(pr_file.read_text())['number'] + 1\n"
            "    pr = {'number': number, 'url': f'https://github.com/treflebonbon/dotfiles/pull/{number}', 'state': 'OPEN', 'headRefName': branch, 'headRefOid': head, 'headRepository': {'name': 'dotfiles'}, 'headRepositoryOwner': {'login': 'treflebonbon'}, 'isCrossRepository': False, 'baseRefName': 'main', 'title': title, 'body': body}\n"
            "    pr_file.write_text(json.dumps(pr)); record('create', args=args, body=body, title=title, has_auth=any(k in os.environ for k in ('GH_TOKEN', 'GITHUB_TOKEN')), has_config='GH_CONFIG_DIR' in os.environ)\n"
            "    print(pr['url'])\n"
            "    if os.environ.get('HANDOFF_FIXTURE_CREATE_LOST') == '1': raise SystemExit(1)\n"
            "elif args[:2] == ['pr', 'list']:\n"
            "    record('list', has_auth=any(k in os.environ for k in ('GH_TOKEN', 'GITHUB_TOKEN')), has_config='GH_CONFIG_DIR' in os.environ)\n"
            "    branch = args[args.index('--head') + 1]; pr = json.loads(pr_file.read_text()) if pr_file.exists() else None\n"
            "    print(json.dumps([pr] if pr and pr['headRefName'] == branch else []))\n"
            "elif args[:2] == ['pr', 'view']:\n"
            "    record('view', has_auth=any(k in os.environ for k in ('GH_TOKEN', 'GITHUB_TOKEN')), has_config='GH_CONFIG_DIR' in os.environ)\n"
            "    old_pr = os.environ['HANDOFF_FIXTURE_OLD_PR'] if args[2] == '42' else os.environ['HANDOFF_FIXTURE_CONFLICT_PR']\n"
            "    print(Path(old_pr).read_text() if args[2] in ('42', '43') else pr_file.read_text())\n"
            "else: raise SystemExit(2)\n"
        )
        gh.chmod(0o755)
        chezmoi = binary / "chezmoi"
        chezmoi.write_text("#!/bin/sh\nprintf '%s\\n' \"$HANDOFF_FIXTURE_SOURCE\"\n")
        chezmoi.chmod(0o755)
        private_home = runtime / "home"
        private_home.mkdir(mode=0o700)
        environment = os.environ.copy()
        environment.update(
            PATH=f"{binary}:{environment['PATH']}",
            HANDOFF_FIXTURE_REAL_GIT=real_git,
            HANDOFF_FIXTURE_REMOTE_BRANCHES=str(remote_branches),
            HOME=str(private_home),
            HANDOFF_FIXTURE_SOURCE=str(source),
            HANDOFF_FIXTURE_HOME=str(runtime / "verified-home"),
            HANDOFF_FIXTURE_VERIFY_LOG=str(runtime / "verifier.jsonl"),
            HANDOFF_FIXTURE_TEST_LOG=str(runtime / "tests.jsonl"),
            HANDOFF_FIXTURE_TEST_FAIL="1",
            HANDOFF_FIXTURE_PUBLICATION_LOG=str(runtime / "publication.jsonl"),
            HANDOFF_FIXTURE_PR=str(runtime / "pr.json"),
            HANDOFF_FIXTURE_OLD_PR=str(runtime / "old-pr.json"),
            HANDOFF_FIXTURE_CONFLICT_PR=str(runtime / "conflict-pr.json"),
            HANDOFF_FIXTURE_PUBLIC=str(public),
            GH_CONFIG_DIR=str(runtime / "private-gh-config"),
            GH_TOKEN="fixture-token-value",
            GITHUB_TOKEN="fixture-github-token-value",
            LEFTHOOK="0",
            LEFTHOOK_BIN="fixture-lefthook-override",
        )
        environment["HANDOFF_FIXTURE_REMOTE_MAIN"] = self.git(source, "rev-parse", "HEAD")

        def publish(
            worktree=target,
            branch="topic",
            expected_head=head,
            requested_content=content,
            merged_pr=None,
            old_branch=None,
            start_point=None,
            requested_path="docs/conventions.md",
        ):
            body = '本文 "引用\" を保つ\n---\n$(touch should-not-run)'
            manifest = {
                "body": body,
                "changes": [
                    {
                        "path": requested_path,
                        "mode": "100644",
                        "sha256": hashlib.sha256(requested_content).hexdigest(),
                    }
                ]
            }
            return subprocess.run(
                [
                    sys.executable,
                    str(scripts / "orca-handoff.py"),
                    "publish",
                    "--repo",
                    "treflebonbon/dotfiles",
                    "--worktree",
                    str(worktree),
                    "--branch",
                    branch,
                    "--head",
                    expected_head,
                    "--message",
                    "docs: update conventions",
                    *(
                        [
                            "--old-pr",
                            str(merged_pr),
                            "--old-branch",
                            old_branch,
                            "--start-point",
                            start_point,
                        ]
                        if merged_pr is not None
                        else []
                    ),
                ],
                cwd=runtime,
                env=environment,
                input=json.dumps(manifest).encode(),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )

        source_config = source / "docs/conventions.md"
        source_original = source_config.read_bytes()
        for flag, clear in (
            ("--assume-unchanged", "--no-assume-unchanged"),
            ("--skip-worktree", "--no-skip-worktree"),
        ):
            source_config.write_bytes(b"hidden source change\n")
            self.git(source, "update-index", flag, "docs/conventions.md")
            blocked = publish()
            self.assertNotEqual(blocked.returncode, 0)
            self.assertIn("index flag".encode(), blocked.stderr)
            self.assertEqual(self.git(target, "rev-parse", "HEAD"), head)
            self.git(source, "update-index", clear, "docs/conventions.md")
            source_config.write_bytes(source_original)

        setup_file = target / "lefthook.yml"
        setup_original = setup_file.read_bytes()
        setup_file.write_bytes(b"unaccepted fixture hook config\n")
        blocked = publish()
        self.assertNotEqual(blocked.returncode, 0)
        self.assertIn("未受入の検証起動".encode(), blocked.stderr)
        self.assertEqual(self.git(target, "rev-parse", "HEAD"), head)
        setup_file.write_bytes(setup_original)

        for flag, clear in (
            ("--assume-unchanged", "--no-assume-unchanged"),
            ("--skip-worktree", "--no-skip-worktree"),
        ):
            self.git(target, "update-index", flag, "docs/conventions.md")
            blocked = publish()
            self.assertNotEqual(blocked.returncode, 0)
            self.assertIn("index flag".encode(), blocked.stderr)
            self.assertEqual(self.git(target, "rev-parse", "HEAD"), head)
            self.git(target, "update-index", clear, "docs/conventions.md")

        filemode = self.git(source, "config", "--bool", "--get", "core.filemode")
        self.git(source, "config", "core.filemode", "false")
        blocked = publish()
        self.assertNotEqual(blocked.returncode, 0)
        self.assertIn("core.filemode=true".encode(), blocked.stderr)
        self.assertEqual(self.git(target, "rev-parse", "HEAD"), head)
        self.git(source, "config", "core.filemode", filemode)

        self.git(source, "config", "core.hooksPath", ".git/hooks")
        blocked = publish()
        self.assertNotEqual(blocked.returncode, 0)
        self.assertIn("未許可の local Git 設定".encode(), blocked.stderr)
        self.assertEqual(self.git(target, "rev-parse", "HEAD"), head)
        self.git(source, "config", "--unset", "core.hooksPath")

        hook_directory = Path(self.git(source, "rev-parse", "--path-format=absolute", "--git-path", "hooks"))
        untrusted_hook = hook_directory / "pre-push"
        untrusted_hook.write_text("#!/bin/sh\ntouch untrusted-hook-ran\n")
        untrusted_hook.chmod(0o755)
        blocked = publish()
        self.assertNotEqual(blocked.returncode, 0)
        self.assertIn("hook".encode(), blocked.stderr)
        self.assertEqual(self.git(target, "rev-parse", "HEAD"), head)
        self.assertFalse((runtime / "tests.jsonl").exists())
        untrusted_hook.unlink()

        environment["HANDOFF_FIXTURE_REMOTE_MAIN"] = "0" * 40
        stale_main = publish()
        self.assertNotEqual(stale_main.returncode, 0)
        self.assertEqual(self.git(target, "rev-parse", "HEAD"), head)
        self.assertEqual((target / "docs/conventions.md").read_bytes(), content)
        environment["HANDOFF_FIXTURE_REMOTE_MAIN"] = head
        failed = publish()
        self.assertEqual(failed.returncode, 1, failed.stderr.decode())
        committed = self.git(target, "rev-parse", "HEAD")
        self.assertNotEqual(committed, head, failed.stderr.decode())
        self.assertEqual(self.git(target, "show", "-s", "--format=%s", committed), "docs: update conventions")
        self.assertEqual(self.git(target, "rev-list", "--count", "HEAD"), "2")
        self.assertEqual(self.git(target, "status", "--porcelain"), "")

        environment.pop("HANDOFF_FIXTURE_TEST_FAIL")
        environment["HANDOFF_FIXTURE_DIRTY_BEFORE_PUSH"] = "1"
        blocked = publish()
        self.assertNotEqual(blocked.returncode, 0)
        self.assertIn("公開直前".encode(), blocked.stderr)
        (target / "local-change").unlink()
        del environment["HANDOFF_FIXTURE_DIRTY_BEFORE_PUSH"]
        environment["HANDOFF_FIXTURE_CREATE_LOST"] = "1"
        resumed = publish()
        self.assertEqual(resumed.returncode, 0, resumed.stderr.decode())
        self.assertEqual(self.git(target, "rev-parse", "HEAD"), committed)
        self.assertEqual(self.git(target, "rev-list", "--count", "HEAD"), "2")
        self.assertEqual(self.git(target, "status", "--porcelain"), "")
        tested_trees = Path(self.git(target, "rev-parse", "--path-format=absolute", "--git-path", "tested-trees"))
        tree = self.git(target, "rev-parse", "HEAD^{tree}")
        self.assertIn(tree, tested_trees.read_text().splitlines())
        tested_trees.unlink()
        repeated = publish()
        self.assertEqual(repeated.returncode, 0, repeated.stderr.decode())
        self.assertIn(tree, tested_trees.read_text().splitlines())
        log_path = re.search("記録: ([^\r\n]+)", repeated.stdout.decode())
        self.assertIsNotNone(log_path)
        self.assertFalse((Path(log_path.group(1)) / "publication" / "publication.json").exists())
        environment["HANDOFF_FIXTURE_REVERIFY"] = "1"
        reverified = publish()
        self.assertEqual(reverified.returncode, 0, reverified.stderr.decode())
        events = [json.loads(line) for line in (runtime / "publication.jsonl").read_text().splitlines()]
        self.assertEqual([row["action"] for row in events].count("push"), 1)
        self.assertEqual([row["action"] for row in events].count("create"), 1)
        self.assertTrue(all(not row.get("hooks_override", False) for row in events))
        pr_file = runtime / "pr.json"
        created = next(row for row in events if row["action"] == "create")
        self.assertEqual(created["title"], "docs: update conventions")
        self.assertEqual(created["body"], '本文 "引用" を保つ\n---\n$(touch should-not-run)')
        self.assertFalse(created["has_auth"])
        self.assertTrue(created["has_config"])
        self.assertIn("--body-file", created["args"])
        self.assertIn("-", created["args"])
        self.assertIn("--base", created["args"])
        self.assertIn("main", created["args"])
        self.assertTrue(all(row.get("has_config", True) for row in events if row["action"] in ("list", "view")))
        self.assertTrue(all(not row.get("has_auth", False) for row in events))
        self.assertFalse((target / "should-not-run").exists())
        verifier_rows = [json.loads(line) for line in (runtime / "verifier.jsonl").read_text().splitlines()]
        self.assertEqual(len(verifier_rows), 5)
        self.assertTrue(all(not row["credentials"] for row in verifier_rows))
        self.assertTrue(all(not row["hooks_override"] for row in verifier_rows))
        test_rows = [json.loads(line) for line in (runtime / "tests.jsonl").read_text().splitlines()]
        self.assertEqual(test_rows, [["docs/conventions.md"]] * 5)
        pr = json.loads(pr_file.read_text())
        pr["baseRefName"] = "develop"
        pr_file.write_text(json.dumps(pr))
        mismatched = publish()
        self.assertNotEqual(mismatched.returncode, 0)
        events = [json.loads(line) for line in (runtime / "publication.jsonl").read_text().splitlines()]
        self.assertEqual([row["action"] for row in events].count("push"), 1)
        self.assertEqual([row["action"] for row in events].count("create"), 1)

        old_target = runtime / "old-task"
        self.git(source, "worktree", "add", "--quiet", "-b", "old-topic", str(old_target))
        merged_content = b"merged old PR\n"
        (old_target / "docs/merged.md").write_bytes(merged_content)
        self.git(old_target, "add", "docs/merged.md")
        self.git(old_target, "commit", "--quiet", "-m", "docs: old PR change")
        old_head = self.git(old_target, "rev-parse", "HEAD")
        (source / "docs/merged.md").write_bytes(merged_content)
        (source / "docs/hidden.md").write_text("tracked on new main\n")
        self.git(source, "add", "docs/merged.md")
        self.git(source, "add", "docs/hidden.md")
        self.git(source, "commit", "--quiet", "-m", "docs: squash old PR")
        start_point = self.git(source, "rev-parse", "HEAD")
        self.git(source, "update-ref", "refs/remotes/origin/main", start_point)
        environment["HANDOFF_FIXTURE_REMOTE_MAIN"] = start_point
        exclude = Path(self.git(source, "rev-parse", "--git-path", "info/exclude"))
        if not exclude.is_absolute():
            exclude = source / exclude
        exclude.write_text(exclude.read_text() + "docs/hidden.md\n")
        old_pr = {
            "number": 42,
            "url": "https://github.com/treflebonbon/dotfiles/pull/42",
            "state": "CLOSED",
            "headRefName": "old-topic",
            "headRefOid": old_head,
            "headRepository": {"name": "dotfiles"},
            "headRepositoryOwner": {"login": "treflebonbon"},
            "isCrossRepository": False,
            "baseRefName": "main",
            "mergedAt": "2026-12-18T00:00:00Z",
        }
        old_pr_path = Path(environment["HANDOFF_FIXTURE_OLD_PR"])
        old_pr_path.write_text(json.dumps(old_pr))
        pending = b"new requested change\n"
        (old_target / "docs/conventions.md").write_bytes(pending)

        old_pr["state"] = "OPEN"
        old_pr["mergedAt"] = None
        old_pr_path.write_text(json.dumps(old_pr))
        unmerged = publish(old_target, "fresh-topic", old_head, pending, 42, "old-topic", start_point)
        self.assertNotEqual(unmerged.returncode, 0)
        self.assertEqual(self.git(old_target, "branch", "--show-current"), "old-topic")
        self.assertEqual((old_target / "docs/conventions.md").read_bytes(), pending)

        old_pr["state"] = "CLOSED"
        old_pr["mergedAt"] = "2026-12-18T00:00:00Z"
        old_pr_path.write_text(json.dumps(old_pr))
        closed = publish(old_target, "fresh-topic", old_head, pending, 42, "old-topic", start_point)
        self.assertNotEqual(closed.returncode, 0)
        old_pr["state"] = "MERGED"
        old_pr["headRefOid"] = "0" * 40
        old_pr_path.write_text(json.dumps(old_pr))
        mismatched_old_head = publish(old_target, "fresh-topic", old_head, pending, 42, "old-topic", start_point)
        self.assertNotEqual(mismatched_old_head.returncode, 0)
        self.assertEqual(self.git(old_target, "branch", "--show-current"), "old-topic")

        old_pr["headRefOid"] = old_head
        old_pr_path.write_text(json.dumps(old_pr))
        wrong_start = publish(old_target, "fresh-topic", old_head, pending, 42, "old-topic", "0" * 40)
        self.assertNotEqual(wrong_start.returncode, 0)
        self.assertEqual(self.git(old_target, "branch", "--show-current"), "old-topic")

        extra_path = old_target / "docs/unrequested.md"
        extra_path.write_text("keep me\n")
        extra_change = publish(old_target, "fresh-topic", old_head, pending, 42, "old-topic", start_point)
        self.assertNotEqual(extra_change.returncode, 0)
        self.assertEqual(self.git(old_target, "branch", "--show-current"), "old-topic")
        self.assertEqual(extra_path.read_text(), "keep me\n")
        extra_path.unlink()

        self.git(old_target, "branch", "fresh-topic", old_head)
        collision = publish(old_target, "fresh-topic", old_head, pending, 42, "old-topic", start_point)
        self.assertNotEqual(collision.returncode, 0)
        self.assertEqual(self.git(old_target, "branch", "--show-current"), "old-topic")
        self.git(old_target, "branch", "-D", "fresh-topic")

        hook = Path(self.git(old_target, "rev-parse", "--git-path", "hooks/post-checkout"))
        if not hook.is_absolute():
            hook = old_target / hook
        hook.write_text("#!/bin/sh\nexit 0\n")
        hook.chmod(0o700)
        untrusted_hook = publish(old_target, "fresh-topic", old_head, pending, 42, "old-topic", start_point)
        self.assertNotEqual(untrusted_hook.returncode, 0)
        self.assertEqual(self.git(old_target, "branch", "--show-current"), "old-topic")
        hook.unlink()

        hidden = old_target / "docs/hidden.md"
        hidden.write_text("keep ignored file\n")
        ignored_collision = publish(old_target, "fresh-topic", old_head, pending, 42, "old-topic", start_point)
        self.assertNotEqual(ignored_collision.returncode, 0)
        self.assertEqual(self.git(old_target, "branch", "--show-current"), "old-topic")
        self.assertEqual(hidden.read_text(), "keep ignored file\n")
        self.assertEqual(self.git(old_target, "for-each-ref", "--format=%(objectname)", "refs/heads/fresh-topic"), "")
        hidden.unlink()

        environment["HANDOFF_FIXTURE_STOP_AFTER_BRANCH"] = "1"
        stopped_after_branch = publish(old_target, "fresh-topic", old_head, pending, 42, "old-topic", start_point)
        self.assertNotEqual(stopped_after_branch.returncode, 0)
        self.assertEqual(
            self.git(old_target, "branch", "--show-current"),
            "fresh-topic",
            stopped_after_branch.stderr.decode(),
        )
        self.assertEqual(self.git(old_target, "rev-parse", "HEAD"), start_point)
        environment.pop("HANDOFF_FIXTURE_STOP_AFTER_BRANCH")
        environment["HANDOFF_FIXTURE_TEST_FAIL"] = "1"
        failed_after_commit = publish(old_target, "fresh-topic", old_head, pending, 42, "old-topic", start_point)
        self.assertEqual(failed_after_commit.returncode, 1, failed_after_commit.stderr.decode())
        new_head = self.git(old_target, "rev-parse", "HEAD")
        self.assertEqual(self.git(old_target, "rev-parse", "HEAD^"), start_point)
        self.assertEqual(self.git(old_target, "diff", "--name-only", start_point, new_head), "docs/conventions.md")
        self.assertNotEqual(
            subprocess.run(
                ["git", "merge-base", "--is-ancestor", old_head, new_head],
                cwd=old_target,
                check=False,
            ).returncode,
            0,
        )
        environment.pop("HANDOFF_FIXTURE_TEST_FAIL")
        resumed_merged = publish(old_target, "fresh-topic", old_head, pending, 42, "old-topic", start_point)
        self.assertEqual(resumed_merged.returncode, 0, resumed_merged.stderr.decode())
        repeated_merged = publish(old_target, "fresh-topic", old_head, pending, 42, "old-topic", start_point)
        self.assertEqual(repeated_merged.returncode, 0, repeated_merged.stderr.decode())
        self.assertEqual(self.git(old_target, "rev-parse", "HEAD"), new_head)
        self.assertEqual(self.git(old_target, "rev-list", "--count", "HEAD"), "3")
        self.assertEqual(self.git(old_target, "status", "--porcelain"), "")
        events = [json.loads(line) for line in (runtime / "publication.jsonl").read_text().splitlines()]
        self.assertEqual([row["action"] for row in events].count("push"), 2)
        self.assertEqual([row["action"] for row in events].count("create"), 2)
        published = json.loads(pr_file.read_text())
        self.assertEqual(published["headRefName"], "fresh-topic")
        self.assertEqual(published["headRefOid"], new_head)
        self.assertEqual(
            [json.loads(line) for line in (runtime / "tests.jsonl").read_text().splitlines()],
            test_rows + [["docs/conventions.md"]] * 2,
        )

        conflict_target = runtime / "conflict-task"
        self.git(source, "worktree", "add", "--quiet", "-b", "conflict-old", str(conflict_target))
        conflict_file = conflict_target / "docs/conflict.md"
        conflict_file.write_text("old branch content\n")
        self.git(conflict_target, "add", "docs/conflict.md")
        self.git(conflict_target, "commit", "--quiet", "-m", "docs: old conflicting change")
        conflict_head = self.git(conflict_target, "rev-parse", "HEAD")
        (source / "docs/conflict.md").write_text("merged main content\n")
        self.git(source, "add", "docs/conflict.md")
        self.git(source, "commit", "--quiet", "-m", "docs: merge conflicting change")
        conflict_start = self.git(source, "rev-parse", "HEAD")
        self.git(source, "update-ref", "refs/remotes/origin/main", conflict_start)
        environment["HANDOFF_FIXTURE_REMOTE_MAIN"] = conflict_start
        conflict_pending = b"keep local conflict\n"
        conflict_file.write_bytes(conflict_pending)
        conflict_pr = {
            **old_pr,
            "number": 43,
            "url": "https://github.com/treflebonbon/dotfiles/pull/43",
            "headRefName": "conflict-old",
            "headRefOid": conflict_head,
        }
        Path(environment["HANDOFF_FIXTURE_CONFLICT_PR"]).write_text(json.dumps(conflict_pr))
        conflict_result = publish(
            conflict_target,
            "conflict-new",
            conflict_head,
            conflict_pending,
            43,
            "conflict-old",
            conflict_start,
            "docs/conflict.md",
        )
        self.assertNotEqual(conflict_result.returncode, 0)
        self.assertEqual(self.git(conflict_target, "branch", "--show-current"), "conflict-old")
        self.assertEqual(self.git(conflict_target, "rev-parse", "HEAD"), conflict_head)
        self.assertEqual(conflict_file.read_bytes(), conflict_pending)
        conflict_status = subprocess.run(
            ["git", "status", "--porcelain"], cwd=conflict_target, check=True, capture_output=True, text=True
        ).stdout.rstrip("\n")
        self.assertEqual(conflict_status, " M docs/conflict.md")
        self.assertEqual(self.git(conflict_target, "for-each-ref", "--format=%(objectname)", "refs/heads/conflict-new"), "")

    def test_merge_advances_only_to_squash_after_known_excluded_predecessor(self):
        fixture = self.make_merge_fixture()
        result = self.merge_call(fixture)

        self.assertEqual(result.returncode, 0, result.stderr.decode())
        receipt = json.loads(result.stdout)
        self.assertEqual(receipt["status"], "excluded_only")
        self.assertEqual(receipt["source_before"], fixture["base"])
        self.assertEqual(receipt["source_after"], fixture["merge"])
        self.assertEqual(receipt["home_applied"], [])
        self.assertEqual(self.git(fixture["source"], "rev-parse", "HEAD"), fixture["merge"])
        self.assertEqual(self.git(fixture["source"], "status", "--porcelain"), "")
        self.assertEqual((fixture["home"] / "docs/architecture.md").read_text(), "user data\n")
        events = [json.loads(line) for line in fixture["events"].read_text().splitlines()]
        merges = [event for event in events if event["action"] == "merge"]
        self.assertEqual(len(merges), 1)
        self.assertIn("--match-head-commit", merges[0]["args"])
        match = merges[0]["args"].index("--match-head-commit")
        self.assertEqual(merges[0]["args"][match + 1], fixture["pr_head"])
        self.assertEqual([event["action"] for event in events].count("checks"), 1)

    def test_merge_rejects_unknown_local_git_configuration_before_merging(self):
        fixture = self.make_merge_fixture()
        self.git(fixture["source"], "config", "--local", "test.unknown", "enabled")

        result = self.merge_call(fixture)

        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.git(fixture["source"], "rev-parse", "HEAD"), fixture["base"])
        events = [json.loads(line) for line in fixture["events"].read_text().splitlines()]
        self.assertNotIn("merge", [event["action"] for event in events])

    def test_merge_allows_branch_configuration_with_unicode_branch_names(self):
        fixture = self.make_merge_fixture()
        self.git(fixture["source"], "config", "--local", "branch.作業.remote", "origin")

        result = self.merge_call(fixture)

        self.assertEqual(result.returncode, 0, result.stderr.decode())
        self.assertEqual(self.git(fixture["source"], "rev-parse", "HEAD"), fixture["merge"])

    def test_merge_stops_before_source_update_for_unknown_intervening_change(self):
        fixture = self.make_merge_fixture(intermediate_path="docs/conventions.md")
        result = self.merge_call(fixture)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("影響を判定できません".encode(), result.stderr)
        self.assertEqual(self.git(fixture["source"], "rev-parse", "HEAD"), fixture["base"])
        events = [json.loads(line) for line in fixture["events"].read_text().splitlines()]
        self.assertEqual([event["action"] for event in events].count("merge"), 0)

    def test_merge_rejects_manifest_mismatch_before_merging(self):
        fixture = self.make_merge_fixture()
        fixture["target_path"] = "docs/other.md"
        result = self.merge_call(fixture)
        self.assertEqual(result.returncode, 1)
        self.assertIn("manifest".encode(), result.stderr)
        self.assertNotIn('"action": "merge"', fixture["events"].read_text())

    def test_merge_checks_new_excluded_paths_in_updated_source(self):
        fixture = self.make_merge_fixture(target_path="scripts/new.sh")
        result = self.merge_call(fixture)
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        self.assertEqual(json.loads(result.stdout)["excluded_paths"], ["scripts/new.sh"])

    def test_merge_keeps_ignored_untracked_file_on_fast_forward(self):
        fixture = self.make_merge_fixture(target_path="scripts/new.sh")
        source = fixture["source"]
        (source / ".git/info/exclude").write_text("scripts/new.sh\n")
        (source / "scripts/new.sh").write_text("local")
        result = self.merge_call(fixture)
        self.assertEqual(result.returncode, 1)
        self.assertIn(b"fast-forward", result.stderr)
        self.assertEqual((source / "scripts/new.sh").read_text(), "local")
        self.assertEqual(self.git(source, "rev-parse", "HEAD"), fixture["base"])

    def test_merge_reports_partial_apply_and_resumes_from_verified_files(self):
        fixture = self.make_merge_fixture(target_path="dot_first", extra_paths=("dot_second", "dot_third"))
        fixture["environment"]["HANDOFF_FIXTURE_FAIL_TARGET"] = ".second"
        result = self.merge_call(fixture)
        self.assertEqual(result.returncode, 1, result.stderr.decode())
        receipt = json.loads(result.stdout)
        self.assertEqual(receipt["source_after"], fixture["merge"])
        self.assertEqual(receipt["home_applied"], ["dot_first"])
        self.assertEqual(receipt["failed_path"], "dot_second")
        self.assertEqual(receipt["home_unconfirmed"], ["dot_second"])
        self.assertEqual(receipt["home_unstarted"], ["dot_third"])
        del fixture["environment"]["HANDOFF_FIXTURE_FAIL_TARGET"]
        resumed = self.merge_call(fixture)
        self.assertEqual(resumed.returncode, 0, resumed.stderr.decode())
        self.assertEqual(json.loads(resumed.stdout)["home_applied"], ["dot_second", "dot_third"])

    def test_merge_applies_pinned_bytes_if_live_source_changes(self):
        fixture = self.make_merge_fixture(target_path="dot_pinned")
        fixture["environment"]["HANDOFF_FIXTURE_CHANGE_LIVE"] = "dot_pinned"
        result = self.merge_call(fixture)
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        self.assertEqual((fixture["source"] / "dot_pinned").read_text(), "later")
        self.assertEqual((fixture["home"] / ".pinned").read_text(), "after\n")

    def test_merge_applies_only_requested_regular_file_and_reports_codex_sync(self):
        fixture = self.make_merge_fixture(target_path="private_dot_config/codex/config.toml")

        result = self.merge_call(fixture)

        self.assertEqual(result.returncode, 2, result.stderr.decode())
        receipt = json.loads(result.stdout)
        self.assertEqual(receipt["status"], "deployment_incomplete")
        self.assertEqual(
            (fixture["home"] / ".config/codex/config.toml").read_text(),
            "after\n",
        )
        self.assertEqual(receipt["home_applied"], ["private_dot_config/codex/config.toml"])
        self.assertEqual(receipt["pending_follow_up"], ["sync-codex-managed-config"])
        self.assertEqual(
            receipt["unrelated_diffs"],
            [str(fixture["home"] / ".config/codex/unrelated.toml")],
        )
        self.assertFalse((fixture["home"] / ".config/codex/unrelated.toml").exists())

    def test_merge_resumes_without_reapplying_files_already_at_target_state(self):
        fixture = self.make_merge_fixture(target_path="private_dot_config/codex/config.toml")

        first = self.merge_call(fixture)
        second = self.merge_call(fixture)

        self.assertEqual(first.returncode, 2, first.stderr.decode())
        self.assertEqual(second.returncode, 2, second.stderr.decode())
        receipt = json.loads(second.stdout)
        self.assertEqual(receipt["home_applied"], [])
        self.assertEqual(receipt["home_verified"], ["private_dot_config/codex/config.toml"])
        self.assertEqual(receipt["status"], "manual_verification_required")
        self.assertEqual(receipt["pending_follow_up"], [])
        self.assertEqual(receipt["manual_verification_required"], ["sync-codex-managed-config"])
        applies = [
            json.loads(line)
            for line in fixture["events"].read_text().splitlines()
            if json.loads(line)["action"] == "chezmoi-apply"
        ]
        self.assertEqual(len(applies), 1)

    def test_merge_keeps_local_target_changes_without_force(self):
        fixture = self.make_merge_fixture(target_path="private_dot_config/codex/config.toml")
        local_target = fixture["home"] / ".config/codex/config.toml"
        local_target.parent.mkdir(parents=True)
        local_target.write_text("local change\n")

        result = self.merge_call(fixture)

        self.assertEqual(result.returncode, 2, result.stderr.decode())
        receipt = json.loads(result.stdout)
        self.assertEqual(receipt["home_applied"], [])
        self.assertEqual(receipt["home_unapplied"], ["private_dot_config/codex/config.toml"])
        self.assertEqual(local_target.read_text(), "local change\n")
        events = [json.loads(line) for line in fixture["events"].read_text().splitlines()]
        self.assertEqual([event["action"] for event in events].count("chezmoi-apply"), 0)

    def test_merge_keeps_a_managed_target_with_a_local_mode_change(self):
        fixture = self.make_merge_fixture(target_path="private_dot_config/codex/config.toml")
        target = fixture["home"] / ".config/codex/config.toml"
        target.parent.mkdir(parents=True)
        applied = subprocess.run(
            [
                "chezmoi",
                "--source",
                str(fixture["source"]),
                "--destination",
                str(fixture["home"]),
                "--no-pager",
                "--no-tty",
                "--refresh-externals=never",
                "apply",
                str(target),
            ],
            cwd=fixture["runtime"],
            env=fixture["environment"],
            capture_output=True,
        )
        self.assertEqual(applied.returncode, 0, applied.stderr.decode())
        target.chmod(0o600)

        result = self.merge_call(fixture)

        self.assertEqual(result.returncode, 2, result.stderr.decode())
        receipt = json.loads(result.stdout)
        self.assertEqual(receipt["home_unapplied"], ["private_dot_config/codex/config.toml"])
        self.assertEqual(target.read_text(), "before\n")
        self.assertEqual(target.stat().st_mode & 0o777, 0o600)

    def test_merge_rejects_a_symlinked_target_parent(self):
        fixture = self.make_merge_fixture(target_path="private_dot_config/codex/config.toml")
        outside = fixture["runtime"] / "outside-home"
        outside.mkdir()
        config = fixture["home"] / ".config"
        config.mkdir()
        (config / "codex").symlink_to(outside, target_is_directory=True)

        result = self.merge_call(fixture)

        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((outside / "config.toml").exists())
        self.assertEqual(
            [json.loads(line)["action"] for line in fixture["events"].read_text().splitlines()].count(
                "chezmoi-apply"
            ),
            0,
        )

    def test_merge_applies_with_the_callers_umask_and_private_directory_modes(self):
        fixture = self.make_merge_fixture(target_path="private_dot_config/codex/config.toml")

        result = self.merge_call(fixture, umask=0o027)

        self.assertEqual(result.returncode, 2, result.stderr.decode())
        self.assertEqual((fixture["home"] / ".config").stat().st_mode & 0o777, 0o700)
        self.assertEqual((fixture["home"] / ".config/codex").stat().st_mode & 0o777, 0o750)
        mode = (fixture["home"] / ".config/codex/config.toml").stat().st_mode & 0o777
        self.assertEqual(mode, 0o640)

    def test_merge_resumes_merged_pr_without_merging_twice(self):
        fixture = self.make_merge_fixture()
        first = self.merge_call(fixture)
        second = self.merge_call(fixture)

        self.assertEqual(first.returncode, 0, first.stderr.decode())
        self.assertEqual(second.returncode, 0, second.stderr.decode())
        self.assertEqual(self.git(fixture["source"], "rev-parse", "HEAD"), fixture["merge"])
        events = [json.loads(line) for line in fixture["events"].read_text().splitlines()]
        self.assertEqual([event["action"] for event in events].count("merge"), 1)

    def test_merge_does_not_retry_an_ambiguous_merge(self):
        fixture = self.make_merge_fixture()
        fixture["environment"]["HANDOFF_FIXTURE_MERGE_UNKNOWN"] = "1"
        first = self.merge_call(fixture)
        fixture["environment"].pop("HANDOFF_FIXTURE_MERGE_UNKNOWN")
        second = self.merge_call(fixture)

        self.assertNotEqual(first.returncode, 0)
        self.assertNotEqual(second.returncode, 0)
        self.assertIn("成否が不明".encode(), second.stderr)
        events = [json.loads(line) for line in fixture["events"].read_text().splitlines()]
        self.assertEqual([event["action"] for event in events].count("merge"), 1)

    def test_merge_keeps_source_when_it_already_contains_later_safe_commits(self):
        fixture = self.make_merge_fixture()
        self.git(fixture["source"], "fetch", "--quiet", "origin")
        self.git(fixture["source"], "merge", "--quiet", "--ff-only", "refs/remotes/origin/main")
        self.assertEqual(self.git(fixture["source"], "rev-parse", "HEAD"), fixture["latest"])

        result = self.merge_call(fixture)

        self.assertEqual(result.returncode, 0, result.stderr.decode())
        self.assertEqual(json.loads(result.stdout)["source_after"], fixture["latest"])
        self.assertEqual(self.git(fixture["source"], "rev-parse", "HEAD"), fixture["latest"])

    def test_merge_rejects_unexpected_pr_head_before_merging(self):
        fixture = self.make_merge_fixture()
        fixture["pr_head"] = "0" * 40
        result = self.merge_call(fixture)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("HEAD".encode(), result.stderr)
        events = [json.loads(line) for line in fixture["events"].read_text().splitlines()]
        self.assertEqual([event["action"] for event in events].count("merge"), 0)

    def test_merge_rejects_changes_to_its_own_execution_code(self):
        fixture = self.make_merge_fixture(
            target_path="scripts/orca-handoff.py",
            intermediate_path=None,
        )

        result = self.merge_call(fixture)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("実機引き継ぎの実行コード変更".encode(), result.stderr)
        events = [json.loads(line) for line in fixture["events"].read_text().splitlines()]
        self.assertEqual([event["action"] for event in events].count("merge"), 0)

    def test_merge_stops_for_assume_unchanged_and_skip_worktree_flags(self):
        for flag in ("--assume-unchanged", "--skip-worktree"):
            with self.subTest(flag=flag):
                fixture = self.make_merge_fixture()
                self.git(fixture["source"], "update-index", flag, "docs/architecture.md")
                result = self.merge_call(fixture)

                self.assertNotEqual(result.returncode, 0)
                self.assertIn("index flag".encode(), result.stderr)
                events = [json.loads(line) for line in fixture["events"].read_text().splitlines()]
                self.assertEqual([event["action"] for event in events].count("merge"), 0)

    def test_merge_allows_unrelated_hooks_and_skipped_required_checks(self):
        fixture = self.make_merge_fixture()
        hooks = Path(self.git(fixture["source"], "rev-parse", "--git-path", "hooks"))
        if not hooks.is_absolute():
            hooks = fixture["source"] / hooks
        for name in ("pre-commit", "commit-msg", "pre-push"):
            hook = hooks / name
            hook.write_text("#!/bin/sh\ntouch \"$HANDOFF_FIXTURE_RAN_HOOK\"\n")
            hook.chmod(0o755)
        fixture["environment"]["HANDOFF_FIXTURE_RAN_HOOK"] = str(fixture["runtime"] / "hook-ran")

        result = self.merge_call(fixture)

        self.assertEqual(result.returncode, 0, result.stderr.decode())
        self.assertFalse(Path(fixture["environment"]["HANDOFF_FIXTURE_RAN_HOOK"]).exists())
        events = [json.loads(line) for line in fixture["events"].read_text().splitlines()]
        checks = next(event for event in events if event["action"] == "checks")
        self.assertNotIn("--required", checks["args"])

    def test_merge_rejects_unresolved_threads_before_merging(self):
        fixture = self.make_merge_fixture(unresolved=True)
        result = self.merge_call(fixture)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("未解決".encode(), result.stderr)
        events = [json.loads(line) for line in fixture["events"].read_text().splitlines()]
        self.assertEqual([event["action"] for event in events].count("merge"), 0)

    def test_merge_rejects_draft_unapproved_or_failed_required_ci(self):
        for field, value in (
            ("isDraft", True),
            ("reviewDecision", "REVIEW_REQUIRED"),
            ("reviewDecision", "CHANGES_REQUESTED"),
            ("mergeable", "UNKNOWN"),
            ("checks", []),
            ("checks", [{"bucket": "skipping", "name": "optional-ci"}]),
            ("checks", [{"bucket": "pending", "name": "required-ci"}]),
            ("checks", [{"bucket": "fail", "name": "required-ci"}]),
        ):
            with self.subTest(field=field, value=value):
                fixture = self.make_merge_fixture()
                pr = json.loads(fixture["pr_path"].read_text())
                pr[field] = value
                fixture["pr_path"].write_text(json.dumps(pr))
                result = self.merge_call(fixture)

                self.assertNotEqual(result.returncode, 0)
                events = [json.loads(line) for line in fixture["events"].read_text().splitlines()]
                self.assertEqual([event["action"] for event in events].count("merge"), 0)

    def make_merge_fixture(
        self,
        *,
        intermediate_path=("scripts/orca-vm/sprites-remote.sh", "scripts/orca-vm/sprites-wsl.sh"),
        target_path="docs/architecture.md",
        extra_paths=(),
        pr_state="OPEN",
        unresolved=False,
    ):
        runtime = new_runtime("test-orca-merge.")
        self.addCleanup(shutil.rmtree, runtime)
        source = runtime / "source"
        source.mkdir()
        home = runtime / "home"
        home.mkdir()
        (home / "docs").mkdir()
        (home / "docs/architecture.md").write_text("user data\n")
        (source / "scripts/orca-vm").mkdir(parents=True)
        (source / "docs/research").mkdir(parents=True)
        (source / "private_dot_config/codex").mkdir(parents=True)
        (source / ".chezmoiignore").write_text("docs\ndocs/**\nscripts/**\ntests/**\n")
        (source / "docs/architecture.md").write_text("before\n")
        (source / "docs/conventions.md").write_text("before\n")
        (source / "scripts/orca-vm/sprites-remote.sh").write_text("before\n")
        (source / "scripts/orca-vm/sprites-wsl.sh").write_text("before\n")
        (source / "private_dot_config/codex/config.toml").write_text("before\n")
        (source / "private_dot_config/codex/unrelated.toml").write_text("unrelated source\n")
        scripts = source / "scripts"
        shutil.copy2(CLI, scripts / "orca-handoff.py")
        shutil.copy2(ROOT / "scripts/orca_handoff_merge.py", scripts / "orca_handoff_merge.py")
        shutil.copy2(ROOT / "scripts/verification_env.py", scripts / "verification_env.py")
        self.git(source, "init", "--quiet", "--initial-branch=main")
        self.git(source, "config", "user.name", "Handoff Test")
        self.git(source, "config", "user.email", "handoff@example.invalid")
        self.git(source, "add", ".")
        self.git(source, "commit", "--quiet", "-m", "chore: test source")
        base = self.git(source, "rev-parse", "HEAD")

        remote = runtime / "origin.git"
        self.git(runtime, "init", "--quiet", "--bare", "--initial-branch=main", str(remote))
        self.git(source, "remote", "add", "origin", str(remote))
        self.git(source, "push", "--quiet", "origin", "main")
        self.git(source, "update-ref", "refs/remotes/origin/main", base)

        events = runtime / "events.jsonl"
        events.write_text("")
        work = runtime / "remote-work"
        subprocess.run(["git", "clone", "--quiet", str(remote), str(work)], check=True, capture_output=True)
        self.git(work, "config", "user.name", "Merge Test")
        self.git(work, "config", "user.email", "merge@example.invalid")
        intermediate_paths = [] if intermediate_path is None else (
            [intermediate_path] if isinstance(intermediate_path, str) else list(intermediate_path)
        )
        for path in intermediate_paths:
            predecessor = work / path
            predecessor.parent.mkdir(parents=True, exist_ok=True)
            predecessor.write_text("known predecessor\n")
        if intermediate_paths:
            self.git(work, "add", "--", *intermediate_paths)
            self.git(work, "commit", "--quiet", "-m", "fix: update Orca VM helper")

        pr_head_work = runtime / "pr-head"
        subprocess.run(["git", "clone", "--quiet", str(remote), str(pr_head_work)], check=True, capture_output=True)
        self.git(pr_head_work, "config", "user.name", "PR Test")
        self.git(pr_head_work, "config", "user.email", "pr@example.invalid")
        target_content = b"after\n"
        for path in (target_path, *extra_paths):
            pr_file = pr_head_work / path
            pr_file.parent.mkdir(parents=True, exist_ok=True)
            pr_file.write_bytes(target_content)
        self.git(pr_head_work, "add", "--", target_path, *extra_paths)
        self.git(pr_head_work, "commit", "--quiet", "-m", "docs: change deployment source")
        pr_head = self.git(pr_head_work, "rev-parse", "HEAD")
        self.git(pr_head_work, "push", "--quiet", "origin", "HEAD:refs/pull/728/head")

        # Create the fixture's squash commit and a later main commit without moving source/main.
        merge_parent = self.git(work, "rev-parse", "HEAD")
        for path in (target_path, *extra_paths):
            target_file = work / path
            target_file.parent.mkdir(parents=True, exist_ok=True)
            target_file.write_bytes(target_content)
        self.git(work, "add", "--", target_path, *extra_paths)
        self.git(work, "commit", "--quiet", "-m", "docs: change deployment source")
        merge = self.git(work, "rev-parse", "HEAD")
        self.git(work, "push", "--quiet", str(remote), "HEAD:main")
        later = work / "scripts/orca-vm/sprites-wsl.sh"
        later.write_text("later known helper\n")
        self.git(work, "add", "--", "scripts/orca-vm/sprites-wsl.sh")
        self.git(work, "commit", "--quiet", "-m", "fix: update Orca VM helper again")
        latest = self.git(work, "rev-parse", "HEAD")
        self.git(work, "push", "--quiet", str(remote), "HEAD:main")

        pr_path = runtime / "pr.json"
        pr = {
            "number": 728,
            "url": "https://github.com/treflebonbon/dotfiles/pull/728",
            "state": pr_state,
            "isDraft": False,
            "headRefOid": pr_head,
            "baseRefOid": merge_parent,
            "headRefName": "update-deployment-source",
            "baseRefName": "main",
            "headRepository": {"name": "dotfiles"},
            "headRepositoryOwner": {"login": "treflebonbon"},
            "isCrossRepository": False,
            "reviewDecision": "",
            "mergeable": "MERGEABLE",
            "checks": [
                {"bucket": "pass", "name": "required-ci-1"},
                {"bucket": "pass", "name": "required-ci-2"},
                {"bucket": "skipping", "name": "optional-ci-1"},
                {"bucket": "skipping", "name": "optional-ci-2"},
            ],
            "mergedAt": "2026-12-18T00:00:00Z" if pr_state == "MERGED" else None,
            "mergeCommit": {"oid": merge},
        }
        pr_path.write_text(json.dumps(pr))

        binary = runtime / "bin"
        binary.mkdir()
        real_git = shutil.which("git")
        git_wrapper = binary / "git"
        git_wrapper.write_text(
            textwrap.dedent(
                f"""\
                #!/usr/bin/env python3
                import os, sys
                args = sys.argv[1:]
                index = 0
                while index < len(args) and args[index] == "-c": index += 2
                if args[index:index + 3] == ["remote", "get-url", "origin"]:
                    print("https://github.com/treflebonbon/dotfiles")
                    raise SystemExit(0)
                os.execv({real_git!r}, [{real_git!r}, *args])
                """
            )
        )
        git_wrapper.chmod(0o755)
        real_chezmoi = shutil.which("chezmoi")
        chezmoi_wrapper = binary / "chezmoi"
        chezmoi_wrapper.write_text(
            textwrap.dedent(
                f"""\
                #!/usr/bin/env python3
                import json, os, sys
                args = sys.argv[1:]
                if args == ["source-path"]:
                    print(os.environ["HANDOFF_FIXTURE_SOURCE"])
                    raise SystemExit(0)
                if "apply" in args:
                    if os.path.basename(args[-1]) == os.environ.get("HANDOFF_FIXTURE_FAIL_TARGET"):
                        raise SystemExit(1)
                    if os.environ.get("HANDOFF_FIXTURE_CHANGE_LIVE"):
                        with open(os.path.join(os.environ["HANDOFF_FIXTURE_SOURCE"], os.environ["HANDOFF_FIXTURE_CHANGE_LIVE"]), "w") as file:
                            file.write("later")
                    with open(os.environ["HANDOFF_FIXTURE_EVENTS"], "a") as output:
                        output.write(json.dumps({{"action": "chezmoi-apply", "args": args}}) + "\\n")
                os.execv({real_chezmoi!r}, [{real_chezmoi!r}, *args])
                """
            )
        )
        chezmoi_wrapper.chmod(0o755)
        gh = binary / "gh"
        gh.write_text(
            textwrap.dedent(
                """\
                #!/usr/bin/env python3
                import json, os, sys
                from pathlib import Path
                args = sys.argv[1:]
                events = Path(os.environ["HANDOFF_FIXTURE_EVENTS"])
                pr_path = Path(os.environ["HANDOFF_FIXTURE_PR"])
                pr = json.loads(pr_path.read_text())
                if args[:2] == ["pr", "view"]:
                    print(json.dumps(pr))
                    raise SystemExit(0)
                if args[:2] == ["pr", "checks"]:
                    with events.open("a") as output:
                        output.write(json.dumps({"action": "checks", "args": args}) + "\\n")
                    print(json.dumps(pr.get("checks", [])))
                    raise SystemExit(0)
                if args[:2] == ["pr", "merge"]:
                    with events.open("a") as output:
                        output.write(json.dumps({"action": "merge", "args": args}) + "\\n")
                    if "--match-head-commit" not in args or args[args.index("--match-head-commit") + 1] != pr["headRefOid"]:
                        raise SystemExit(8)
                    if os.environ.get("HANDOFF_FIXTURE_MERGE_UNKNOWN"):
                        raise SystemExit(9)
                    pr["state"] = "MERGED"
                    pr["mergedAt"] = "2026-12-18T00:00:00Z"
                    pr_path.write_text(json.dumps(pr))
                    raise SystemExit(0)
                raise SystemExit(2)
                """
            )
        )
        gh.chmod(0o755)
        review_cli = binary / "gh-review-thread"
        review_cli.write_text(
            textwrap.dedent(
                """\
                #!/usr/bin/env python3
                import json, os
                from pathlib import Path
                pr = json.loads(Path(os.environ["HANDOFF_FIXTURE_PR"]).read_text())
                pull = {key: pr[key] for key in ("number", "url", "state", "headRefName", "headRefOid", "baseRefName")}
                rows = [{"id": "PRRT_OPEN", "isResolved": False}] if os.environ.get("HANDOFF_FIXTURE_UNRESOLVED") else []
                print(json.dumps({"pull_request": pull, "review_threads": rows,
                                  "checks": {"head": pr["headRefOid"], "status": "passed",
                                              "github": {"status": "passed"}, "coderabbit": {"status": "passed"}}}))
                """
            )
        )
        review_cli.chmod(0o755)
        environment = os.environ.copy()
        xdg_config = runtime / "xdg/config"
        xdg_cache = runtime / "xdg/cache"
        xdg_data = runtime / "xdg/data"
        xdg_state = runtime / "xdg/state"
        for directory in (xdg_config, xdg_cache, xdg_data, xdg_state):
            directory.mkdir(parents=True, exist_ok=True)
        environment.update(
            PATH=f"{binary}:{os.environ['PATH']}",
            HOME=str(home),
            XDG_CONFIG_HOME=str(xdg_config),
            XDG_CACHE_HOME=str(xdg_cache),
            XDG_DATA_HOME=str(xdg_data),
            XDG_STATE_HOME=str(xdg_state),
            HANDOFF_FIXTURE_SOURCE=str(source),
            HANDOFF_FIXTURE_PR=str(pr_path),
            HANDOFF_FIXTURE_EVENTS=str(events),
        )
        if unresolved:
            environment["HANDOFF_FIXTURE_UNRESOLVED"] = "1"
        return {
            "runtime": runtime,
            "source": source,
            "home": home,
            "base": base,
            "merge_parent": merge_parent,
            "merge": merge,
            "latest": latest,
            "pr_path": pr_path,
            "pr_head": pr_head,
            "target_path": target_path,
            "extra_paths": extra_paths,
            "events": events,
            "environment": environment,
        }

    def merge_call(self, fixture, *, umask=None):
        manifest = json.dumps(
            {
                "changes": [
                    {
                        "path": path,
                        "mode": "100644",
                        "sha256": hashlib.sha256(b"after\n").hexdigest(),
                    }
                    for path in (fixture["target_path"], *fixture["extra_paths"])
                ]
            }
        ).encode()
        return subprocess.run(
            [
                sys.executable,
                "-I",
                "-B",
                str(fixture["source"] / "scripts/orca-handoff.py"),
                "merge",
                "--repo",
                "treflebonbon/dotfiles",
                "--pr",
                "728",
                "--head",
                fixture["pr_head"],
                "--base",
                fixture["base"],
            ],
            input=manifest,
            capture_output=True,
            cwd=fixture["runtime"],
            env=fixture["environment"],
            preexec_fn=(lambda: os.umask(umask)) if umask is not None else None,
        )

    def git(self, root, *arguments):
        return subprocess.run(
            ["git", *arguments],
            cwd=root,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()


if __name__ == "__main__":
    unittest.main()
