import hashlib
import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "scripts/orca-handoff.py"
sys.path.insert(0, str(ROOT / "scripts"))
from verification_env import new_runtime


class OrcaHandoffTests(unittest.TestCase):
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
            input=b"not json\n",
            capture_output=True,
            cwd=ROOT,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"manifest", result.stderr.lower())
        self.assertNotIn(b"missing/worktree", result.stderr)

    def test_publish_commits_once_and_resumes_after_verification_failure(self):
        runtime = new_runtime("test-orca-handoff.")
        self.addCleanup(shutil.rmtree, runtime)
        source = runtime / "source"
        source.mkdir()
        scripts = source / "scripts"
        scripts.mkdir()
        shutil.copy2(CLI, scripts / "orca-handoff.py")
        shutil.copy2(ROOT / "scripts/verification_env.py", scripts / "verification_env.py")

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
            "for key in ('GH_CONFIG_DIR', 'GH_TOKEN', 'GITHUB_TOKEN'): env.pop(key, None)\n"
            "env.update(HOME=str(private), GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1')\n"
            "for name in ('config', 'data', 'cache', 'state', 'runtime', 'tmp'):\n"
            "    path = private / name; path.mkdir(mode=0o700, exist_ok=True)\n"
            "    env['XDG_' + name.upper() + '_HOME'] = str(path)\n"
            "env['TMPDIR'] = env['XDG_TMP_HOME']\n"
            "with open(os.environ['HANDOFF_FIXTURE_VERIFY_LOG'], 'a') as log:\n"
            "    log.write(json.dumps({'command': command, 'cwd': str(source), 'credentials': credentials}) + '\\n')\n"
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

        (source / "docs").mkdir()
        (source / "docs/conventions.md").write_text("before\n")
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
        target = runtime / "task"
        self.git(source, "worktree", "add", "--quiet", "-b", "topic", str(target))
        head = self.git(target, "rev-parse", "HEAD")
        content = b"after\n"
        (target / "docs/conventions.md").write_bytes(content)

        binary = runtime / "bin"
        binary.mkdir()
        chezmoi = binary / "chezmoi"
        chezmoi.write_text("#!/bin/sh\nprintf '%s\\n' \"$HANDOFF_FIXTURE_SOURCE\"\n")
        chezmoi.chmod(0o755)
        private_home = runtime / "home"
        private_home.mkdir(mode=0o700)
        environment = os.environ.copy()
        environment.update(
            PATH=f"{binary}:{environment['PATH']}",
            HOME=str(private_home),
            HANDOFF_FIXTURE_SOURCE=str(source),
            HANDOFF_FIXTURE_HOME=str(runtime / "verified-home"),
            HANDOFF_FIXTURE_VERIFY_LOG=str(runtime / "verifier.jsonl"),
            HANDOFF_FIXTURE_TEST_LOG=str(runtime / "tests.jsonl"),
            HANDOFF_FIXTURE_TEST_FAIL="1",
            GH_CONFIG_DIR=str(runtime / "private-gh-config"),
            GH_TOKEN="fixture-token-value",
            GITHUB_TOKEN="fixture-github-token-value",
        )

        def publish():
            manifest = {
                "changes": [
                    {
                        "path": "docs/conventions.md",
                        "mode": "100644",
                        "sha256": hashlib.sha256(content).hexdigest(),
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
                    str(target),
                    "--branch",
                    "topic",
                    "--head",
                    head,
                    "--message",
                    "docs: update conventions",
                ],
                cwd=runtime,
                env=environment,
                input=json.dumps(manifest).encode(),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )

        failed = publish()
        self.assertEqual(failed.returncode, 1, failed.stderr.decode())
        committed = self.git(target, "rev-parse", "HEAD")
        self.assertNotEqual(committed, head)
        self.assertEqual(self.git(target, "show", "-s", "--format=%s", committed), "docs: update conventions")
        self.assertEqual(self.git(target, "rev-list", "--count", "HEAD"), "2")
        self.assertEqual(self.git(target, "status", "--porcelain"), "")

        environment.pop("HANDOFF_FIXTURE_TEST_FAIL")
        resumed = publish()
        self.assertEqual(resumed.returncode, 0, resumed.stderr.decode())
        self.assertEqual(self.git(target, "rev-parse", "HEAD"), committed)
        self.assertEqual(self.git(target, "rev-list", "--count", "HEAD"), "2")
        self.assertEqual(self.git(target, "status", "--porcelain"), "")
        verifier_rows = [json.loads(line) for line in (runtime / "verifier.jsonl").read_text().splitlines()]
        self.assertEqual(len(verifier_rows), 2)
        self.assertTrue(all(not row["credentials"] for row in verifier_rows))
        test_rows = [json.loads(line) for line in (runtime / "tests.jsonl").read_text().splitlines()]
        self.assertEqual(test_rows, [["docs/conventions.md"], ["docs/conventions.md"]])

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
