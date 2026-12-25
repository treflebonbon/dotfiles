"""gh-write-guard の判定表。使い方: gh-write-guard-cases.py HOOK WORKDIR（own・fork・none の repo を置いた場所）"""

import json
import subprocess
import sys

HOOK, WORK = sys.argv[1:]
CASES = [
    ("deny", "own", "timeout 10 gh issue create -R stranger/app -t a"),
    ("deny", "own", "nohup gh issue create -R stranger/app -t a"),
    ("deny", "own", "nice gh issue create -R stranger/app -t a"),
    ("deny", "own", "sudo -u x gh issue create -R stranger/app -t a"),
    ("deny", "own", "echo 1 | xargs gh issue comment -R stranger/app -b x"),
    ("deny", "own", "eval 'gh issue create -R stranger/app -t a'"),
    ("deny", "outside", "gh issue close 1 -c https://github.com/my-org/app/issues/2"),
    ("deny", "outside", "gh pr create -a https://github.com/my-org/app -t x"),
    ("deny", "own", "gh pr create -dR stranger/app -t a -b b"),
    ("deny", "own", "gh pr create -dRstranger/app -t a"),
    ("deny", "own", "gh issue create -wR stranger/app"),
    ("deny", "own", "gh pr merge 1 -sdR stranger/app"),
    ("deny", "own", "gh issue transfer 1 stranger/app"),
    ("deny", "own", "gh issue transfer 1 my-org/app"),
    ("deny", "own", "timeout 10 gh issue create -R my-org/app -t a"),
    ("pass", "own", "grep 'gh issue create' README.md"),
    ("pass", "own", 'rg "gh pr"'),
    ("pass", "own", "git commit -m 'docs: explain gh issue create'"),
    ("pass", "own", "timeout 60 gh pr checks 5 --watch"),
    ("pass", "own", "timeout 60 gh search issues 'gh issue create'"),
    ("deny", "own", "env GH_CONFIG_DIR=~/.config/gh-human gh pr list"),
    ("pass", "own", "gh issue close 1 -c https://github.com/stranger/app/issues/2"),
    ("pass", "outside", "gh pr create -dRmy-org/app -t a -b b"),
    ("pass", "outside", "gh pr review -c -R my-org/app -b ok"),
    ("pass", "own", "gh issue create -t a -b b 2>&1"),
    ("deny", "outside", "gh issue list -R my-org/app; gh issue create -t a -b b"),
    ("deny", "outside", "gh issue create -t a -b 'see --repo my-org/app'"),
    ("deny", "outside", "gh api -X GET user; gh api -X POST repos/stranger/app/issues -f title=x"),
    ("deny", "outside", "gh api graphql -f query=q; gh api repos/stranger/app/issues -f title=x"),
    ("deny", "own", "gh issue list && gh issue create -R my-org/app --body-file issue.md"),
    ("deny", "own", "gh issue create '--repo=someone/app' -t t"),
    ("deny", "own", "gh issue create --repo 'someone/app' -t t"),
    ("deny", "own", "gh issue create --repo my-org/app -R my-account/app"),
    ("pass", "outside", "gh issue create --repo 'My-Org/app' -t 'a b' --body-file text.md"),
    ("pass", "outside", "gh issue create '--repo=my-org/app' --body 'see --repo someone/app'"),
    ("pass", "own", "gh issue create -t t -b 'gh issue create --repo someone/app'"),
    ("pass", "own", "gh search code 'gh-human' --repo my-org/app"),
    ("pass", "own", "gh search code 'GH_CONFIG_DIR=~/.config/gh-human'"),
    ("pass", "own", "gh issue create -t test -b 'GH_CONFIG_DIR=~/.config/gh-human'"),
    ("pass", "own", "gh search issues 'gh issue create --repo someone/app'"),
    ("pass", "own", "gh api -X POST graphql -f 'query=query { viewer { login } }'"),
    ("pass", "own", "gh issue list -R stranger/app && gh pr list -R my-org/app"),
    ("pass", "own", "gh issue create --body-file - <<'EOF'\nsee --repo someone/app\nEOF"),
    ("pass", "own", "gh issue create --title t --body b"),
    ("pass", "own", "gh pr create --title t --body b"),
    ("pass", "own", "gh pr view 1 --repo someone/app"),
    ("pass", "own", "gh issue list -R someone/app"),
    ("pass", "own", "gh search issues foo --repo someone/app"),
    ("pass", "own", "gh issue create --title t --body \"see https://github.com/someone/app/issues/1 for detail\""),
    ("pass", "own", "gh issue comment 5 --body \"https://github.com/someone/app/issues/1\""),
    ("pass", "own", "gh issue create --body \"$(cat <<'EOF'\nit is https://github.com/someone/app/issues/1 ok\nEOF\n)\""),
    ("pass", "own", "gh api repos/someone/app/issues/1"),
    ("pass", "own", "gh api -X GET search/issues -f q=foo"),
    ("pass", "own", "gh api graphql -f query=\"query{viewer{login}}\""),
    ("pass", "own", "gh api -X POST repos/my-org/app/issues/1/sub_issues -F sub_issue_id=1"),
    ("pass", "fork", "gh pr create --repo my-account/app --title t"),
    ("pass", "own", "git push origin HEAD"),
    ("pass", "own", "npm test"),
    ("deny", "own", "gh issue create --repo someone/app --title t --body b"),
    ("deny", "own", "gh issue create -R someone/app --title t"),
    ("deny", "own", "gh issue create -Rsomeone/app --title t"),
    ("deny", "own", "gh -R someone/app issue create --title t"),
    ("deny", "own", "gh issue --repo=someone/app create --title t"),
    ("deny", "own", "GH_REPO=someone/app gh issue create --title t"),
    ("deny", "own", "bash -c 'gh issue create --repo someone/app --title t'"),
    ("deny", "own", "env gh pr create --repo https://github.com/upstream/app --title t"),
    ("deny", "own", "gh issue comment https://github.com/someone/app/issues/1 --body hi"),
    ("deny", "own", "gh issue comment --body hi https://github.com/someone/app/issues/1"),
    ("deny", "own", "bash -c 'gh pr comment --body hi https://github.com/someone/app/pull/1'"),
    ("deny", "own", "gh api repos/someone/app/issues -f title=t"),
    ("deny", "own", "gh api --method POST /repos/someone/app/issues --input x.json"),
    ("deny", "own", "gh repo fork someone/app"),
    ("deny", "own", "cd /tmp/x && gh issue create --title t"),
    ("deny", "fork", "gh pr create --title t --body b"),
    ("deny", "none", "gh issue create --title t"),
    ("deny", "own", "gh issue create --repo my-org/app -t a && gh issue create --repo someone/app -t b"),
    ("deny", "own", "gh issue create \\\n  --repo someone/app --title t"),
    ("deny", "own", "GH_CONFIG_DIR=~/.config/gh-human gh pr merge 1"),
    ("deny", "own", "gh-human issue create --repo someone/app"),
    ("pass", "own", "cat docs/gh-readme.md"),
]

failed = 0
for want, repo, command in CASES:
    event = {"tool_name": "Bash", "cwd": f"{WORK}/{repo}", "tool_input": {"command": command}}
    result = subprocess.run([HOOK], input=json.dumps(event), capture_output=True, text=True)
    got = "deny" if '"permissionDecision": "deny"' in result.stdout else "pass"
    if got != want or result.returncode or result.stderr:
        failed += 1
        print(f"want={want} got={got} repo={repo}: {command!r} {result.stdout}{result.stderr}")
print(f"{len(CASES)} cases, {failed} failed")
sys.exit(bool(failed))
