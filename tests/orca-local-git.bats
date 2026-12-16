#!/usr/bin/env bats

setup() {
  [ "$(uname -s)" = Linux ] || skip "Linux / WSL2 専用"
  export HOME="$BATS_TEST_TMPDIR/home"
  export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null
  server="$BATS_TEST_DIRNAME/../private_dot_local/bin/executable_codex-local-git"
  primary="$HOME/ghq/github.com/treflebonbon/dotfiles"
  task="$HOME/orca/workspaces/dotfiles/task"
  mkdir -p "$primary" "$HOME/.config/gh"
  printf 'fixture' >"$HOME/.config/gh/hosts.yml"
  git init -q -b main "$primary"
  cd "$primary"
  git config user.name Fixture
  git config user.email fixture@example.invalid
  git remote add origin https://github.com/treflebonbon/dotfiles.git
  echo base >file
  git add file
  git commit -qm "test: base"
  base=$(git rev-parse HEAD)
  git update-ref refs/remotes/origin/main "$base"
  git symbolic-ref refs/remotes/origin/HEAD refs/remotes/origin/main
  git worktree add -qb topic "$task"
  cd "$task"
}

rpc() {
  python3 -I "$server" --serve "$(stat -c '%d:%i' "$primary/.git")" <<<"$1"
}

call_tool() {
  local request reply
  request=$(jq -cn --arg name "$1" --argjson args "$2" \
    '{jsonrpc:"2.0",id:1,method:"tools/call",params:{name:$name,arguments:$args}}')
  reply=$(rpc "$request") || return 2
  jq -er '.result.content[0].text' <<<"$reply" || return 2
  jq -e '.result.isError == false' <<<"$reply" >/dev/null
}

@test "委譲は登録した dotfiles の Orca linked worktree だけで有効になり、公開や任意コマンドを受け付けない" {
  local list='{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
  local reply
  reply=$(rpc "$list")
  [ "$(jq -r '[.result.tools[].name]|sort|join(",")' <<<"$reply")" = "commit,start,verify" ]
  run call_tool push '{}'
  [ "$status" -eq 1 ]
  run call_tool verify "{\"head\":\"$base\",\"branch\":\"topic\",\"command\":\"true\"}"
  [ "$status" -eq 1 ]
  cd "$primary"
  reply=$(rpc "$list")
  [ "$(jq '.result.tools|length' <<<"$reply")" -eq 0 ]
  run call_tool verify "{\"head\":\"$base\",\"branch\":\"main\"}"
  [ "$status" -eq 1 ]
}

@test "別作業・HEAD のずれ・送信先の変更を検出したら fetch せずに止まる" {
  local args="{\"head\":\"$base\",\"branch\":\"topic\",\"topic\":\"feat/new\"}"
  echo another >unrelated
  run call_tool start "$args"
  [ "$status" -eq 1 ]
  [[ "$output" == *"別の作業"* ]]
  run call_tool start "${args/$base/0000000000000000000000000000000000000000}"
  [[ "$output" == *"HEAD"* ]]
  git remote set-url origin https://example.invalid/other
  run call_tool start "$args"
  [[ "$output" == *"origin"* ]]
  [ "$(git branch --show-current)" = topic ]
  [ "$(cat unrelated)" = another ]
}

@test "開始時に公開 main を取得して新規ブランチへ切り替える（通信だけローカルで代替）" {
  git -C "$primary" checkout -qb next
  echo updated >"$primary/file"
  git -C "$primary" commit -qam "test: upstream"
  upstream=$(git -C "$primary" rev-parse HEAD)
  git clone -q --bare "$primary" "$HOME/upstream"
  git --git-dir="$HOME/upstream" update-ref refs/heads/main "$upstream"
  python3 -I - "$server" "$(stat -c '%d:%i' "$primary/.git")" "$base" <<'PY'
import os, runpy, subprocess, sys
from pathlib import Path
from unittest.mock import patch
app = runpy.run_path(sys.argv[1])
real = subprocess.run
fetches = []
def transport(argv, **kw):
    if "fetch" in argv:
        assert app["ORIGIN"] in argv
        assert "GIT_ASKPASS" not in kw["env"] and "GH_TOKEN" not in kw["env"]
        fetches.append(1)
        argv = [str(Path.home() / "upstream") if arg == app["ORIGIN"] else arg for arg in argv]
    return real(argv, **kw)
with patch("subprocess.run", transport):
    result = app["respond"](sys.argv[2], "tools/call", {"name":"start", "arguments":{
        "branch":"topic", "topic":"feat/new", "head":sys.argv[3]}})
    assert not result["isError"], result
    assert len(fetches) == 1
PY
  [ "$(git branch --show-current)" = feat/new ]
  [ "$(git rev-parse HEAD)" = "$upstream" ]
  [ "$(git rev-parse origin/main)" = "$upstream" ]
  [ "$(cat file)" = updated ]
}

prepare_checks() {
  mkdir -p scripts tests
  cat >scripts/verify-ai-tools.py <<'PY'
import os, sys
assert sys.argv[1] == os.getcwd()
assert sys.argv[2] == "--shell" and sys.argv[4:6] == ["--no-codex-build","--"]
os.execvp(sys.argv[6], sys.argv[6:])
PY
  for path in scripts/test.sh scripts/scratch-tmpdir.sh scripts/verification_env.py tests/setup_suite.bash; do
    printf '# fixture %s\n' "$path" >"$path"
  done
  printf '#!/bin/sh\nexit 1\n' >scripts/test-docs.sh
  chmod +x scripts/test-docs.sh
  echo '{"name":"fixture","private":true}' >package.json
  cat >lefthook.yml <<'YAML'
pre-commit:
  jobs:
    - run: bash check.sh && touch hook-ran
test:
  jobs:
    - run: bash check.sh && test -e hook-ran
YAML
  cat >check.sh <<'SH'
set -eu
test -z "${GH_TOKEN:-}${GITHUB_TOKEN:-}${SSH_AUTH_SOCK:-}${ORCA_AGENT_SESSION_ID:-}"
test ! -e .env
test ! -e "$HOME/.config/gh/hosts.yml"
test ! -e "$HOME/.codex/auth.json"
test -d /run
test "$(whoami)" = worker
test "$(id -gn)" = worker
test "$(cat file)" = updated
SH
  printf 'test ! -e %q && test ! -e %q\n' "$HOME/.config/gh/hosts.yml" "$primary/.git" >>check.sh
  git add scripts tests package.json lefthook.yml check.sh
  git commit -qm "test: checking hooks"
  base=$(git rev-parse HEAD)
  git update-ref refs/remotes/origin/main "$base"
  echo ignored >.env
  echo .env >>"$primary/.git/info/exclude"
  echo updated >file
  export GH_TOKEN=synthetic GITHUB_TOKEN=synthetic SSH_AUTH_SOCK=synthetic ORCA_AGENT_SESSION_ID=synthetic
  args=$(jq -cn --arg head "$base" '{head:$head,branch:"topic",paths:["file"],message:"test: local"}')
}

@test "隔離した実行先で hook と検証を通し、指定分だけコミットする" {
  prepare_checks
  run call_tool commit "$args"
  echo "$output"
  [ "$status" -eq 0 ]
  [ "$(git log -1 --format=%s)" = "test: local" ]
  [ "$(git rev-parse HEAD^)" = "$base" ]
  [ "$(git diff-tree --no-commit-id --name-only -r HEAD)" = file ]
  [ -z "$(git status --porcelain)" ]
  [ ! -e hook-ran ]
  [ "$(cat .env)" = ignored ]
}

@test "初回に生成する MCP 設定は対象リポジトリを固定し、Git の操作を3つだけ提示する" {
  mkdir -p "$HOME/.local/bin"
  install -m 755 "$server" "$HOME/.local/bin/codex-local-git"
  python3 -I "$HOME/.local/bin/codex-local-git" --print-config >"$HOME/registration.toml"
  python3 -I - <<'PY'
import json, subprocess, tomllib
from pathlib import Path
config = tomllib.loads((Path.home()/"registration.toml").read_text())["mcp_servers"]["orca_local_git"]
assert "cwd" not in config and sorted(config["tools"]) == ["commit","start","verify"]
rpc = [{"method": "initialize"}, {"method": "tools/list"}]
reply = subprocess.check_output([config["command"], *config["args"]],
    input="".join(json.dumps({"jsonrpc":"2.0","id":i,**msg})+"\n" for i,msg in enumerate(rpc)),text=True)
init, listing = [json.loads(line)["result"] for line in reply.splitlines()]
assert "tools" in init["capabilities"]
assert sorted(t["name"] for t in listing["tools"]) == ["commit","start","verify"]
PY
  run python3 -I "$server" --serve "0:0" <<<'{"id":1,"method":"tools/list"}'
  [ "$(jq '.result.tools|length' <<<"$output")" -eq 0 ]
}

@test "検証入口がコマンドを実行せず成功しても変更を取り込まない" {
  prepare_checks
  echo 'raise SystemExit(0)' >scripts/verify-ai-tools.py
  git commit -qm "test: incomplete verifier" -- scripts/verify-ai-tools.py
  base=$(git rev-parse HEAD)
  run call_tool commit "$(jq --arg head "$base" '.head=$head' <<<"$args")"
  [ "$status" -eq 1 ]
  [ "$(git rev-parse HEAD)" = "$base" ]
  git diff --cached --quiet
}

@test "hook の拒否・検証失敗で HEAD、index、作業ファイルを保持する" {
  prepare_checks
  for failure in pre-commit test; do
    printf '%s:\n  jobs:\n    - run: exit 1\n' "$failure" >lefthook.yml
    git commit -qm "test: reject $failure" -- lefthook.yml
    base=$(git rev-parse HEAD)
    run call_tool commit "$(jq --arg head "$base" '.head=$head' <<<"$args")"
    [ "$status" -eq 1 ]
    [[ "$output" == *"失敗"* ]]
    [ "$(git rev-parse HEAD)" = "$base" ]
    git diff --cached --quiet
    [ "$(cat file)" = updated ]
  done
}

@test "ステージ済み・無関係な変更・リンク・機密名・パス指定の展開を拒否する" {
  prepare_checks
  echo extra >other
  run call_tool commit "$args"
  [ "$status" -eq 1 ]
  [[ "$output" == *"別の作業"* ]]
  git add other
  run call_tool commit "$(jq '.paths += ["other"]' <<<"$args")"
  [ "$status" -eq 1 ]
  ln -s "$HOME/.config/gh/hosts.yml" link
  for path in link .env .env.local nested/credentials.dev.json ../file .git/HEAD; do
    run call_tool commit "$(jq --arg path "$path" '.paths=[$path]' <<<"$args")"
    [ "$status" -eq 1 ]
    [[ "$output" == *"リンク"* || "$output" == *"機密"* || "$output" == *"作業外"* ]]
  done
  run call_tool commit "$(jq '.paths=[":(glob)*"]' <<<"$args")"
  [ "$status" -eq 1 ]
  [ "$(git diff --cached --name-only)" = other ]
  [ "$(git rev-parse HEAD)" = "$base" ]
}

@test "Nix のツールが解決できないときは worktree の git を起動しない" {
  printf '#!/bin/sh\n: >called\n' >git
  chmod +x git
  local py
  py=$(command -v python3)
  run env PATH=/usr/bin "$py" -I "$server" --serve "$(stat -c '%d:%i' "$primary/.git")" <<<'{"id":1,"method":"tools/list"}'
  [ "$status" -eq 0 ]
  [ ! -e called ]
  [ "$(jq '.result.tools|length' <<<"$output")" -eq 0 ]
}

@test "verify は確定済みの HEAD で実行し、余分な入力と index の変更を残さない" {
  prepare_checks
  printf 'test:\n  jobs:\n    - run: bash check.sh && touch artifact\n' >lefthook.yml
  git add file lefthook.yml
  git commit -qm "test: prepare"
  local head
  head=$(git rev-parse HEAD)
  run call_tool verify "{\"head\":\"$head\",\"branch\":\"topic\"}"
  echo "$output"
  [ "$status" -eq 0 ]
  [[ "$output" == *"$head"* ]]
  [ ! -e artifact ]
  [ "$(git rev-parse HEAD)" = "$head" ]
  git diff --cached --quiet
}

@test "検証中に外部の変更が割り込んだら既存の index とファイルを保持する" {
  prepare_checks
  python3 -I - "$server" "$(stat -c '%d:%i' "$primary/.git")" "$args" <<'PY'
import json, runpy, subprocess, sys
from pathlib import Path
from unittest.mock import patch
app = runpy.run_path(sys.argv[1])
real = subprocess.run
def concurrent_edit(argv, **kw):
    result = real(argv, **kw)
    if argv[0] == "bwrap":
        assert result.returncode == 0
        Path("file").write_text("other")
    return result
with patch("subprocess.run", concurrent_edit):
    result = app["respond"](sys.argv[2], "tools/call", {"name":"commit","arguments":json.loads(sys.argv[3])})
    assert result["isError"] and "検証中" in result["content"][0]["text"], result
PY
  [ "$(git rev-parse HEAD)" = "$base" ]
  [ "$(cat file)" = other ]
  git diff --cached --quiet
}

@test "main のコミット、未解決のマージ、すでに存在するブランチへの切り替えを拒否する" {
  local start="{\"head\":\"$base\",\"branch\":\"topic\",\"topic\":\"topic\"}"
  run call_tool start "$start"
  [ "$status" -eq 1 ]
  [[ "$output" == *"既存ブランチ"* ]]
  echo "$base" >"$(git rev-parse --git-path MERGE_HEAD)"
  run call_tool verify "{\"head\":\"$base\",\"branch\":\"topic\"}"
  [ "$status" -eq 1 ]
  [[ "$output" == *"進行中"* ]]
  git -C "$primary" switch -q -c another
  git -C "$primary" worktree add -q "$task-main" main
  cd "$task-main"
  echo change >file
  run call_tool commit "{\"head\":\"$base\",\"branch\":\"main\",\"paths\":[\"file\"],\"message\":\"test: reject\"}"
  [ "$status" -eq 1 ]
  [[ "$output" == *"作業ブランチ"* ]]
  [ "$(git rev-parse HEAD)" = "$base" ]
}

@test "新しい公開ソースは追加でき、未登録の入力形式は Git オブジェクトに取り込まない" {
  prepare_checks
  echo fixture >unregistered
  run call_tool commit "$(jq '.paths += ["unregistered"]' <<<"$args")"
  [ "$status" -eq 1 ]
  [[ "$output" == *"許可"* ]]
  [ "$(git rev-parse HEAD)" = "$base" ]
  mkdir docs
  mv unregistered "docs/example file.md"
  run call_tool commit "$(jq '.paths += ["docs/example file.md"]' <<<"$args")"
  echo "$output"
  [ "$status" -eq 0 ]
  [ "$(git show "HEAD:docs/example file.md")" = fixture ]
}

@test "検査後に .git の参照元が変わっても別の管理領域を操作しない" {
  python3 -I - "$server" "$(stat -c '%d:%i' "$primary/.git")" "$primary" <<'PY'
import runpy, sys
from pathlib import Path
app = runpy.run_path(sys.argv[1])
app["check_worktree"](sys.argv[2])
link = Path(".git")
link.write_text("gitdir: " + sys.argv[3] + "/.git\n")
assert app["git"]("symbolic-ref", "HEAD") == "refs/heads/topic"
try:
    app["check_worktree"](sys.argv[2])
except ValueError:
    pass
else:
    raise AssertionError("参照先の変更が検出されていない")
PY
}

@test "公開準備は信頼済み CLI が直接照会した成功検証記録だけを使える" {
  prepare_checks
  touch hook-ran
  git add file
  git add hook-ran
  git commit -qm "test: clean fixture" -- file hook-ran
  base=$(git rev-parse HEAD)
  git update-ref refs/remotes/origin/main "$base"
  local head
  head=$(git rev-parse HEAD)
  run call_tool verify "{\"head\":\"$head\",\"branch\":\"topic\"}"
  [ "$status" -eq 0 ]

  mkdir -p "$HOME/.local/bin"
  install -m 755 "$server" "$HOME/.local/bin/codex-local-git"
  run python3 -I "$HOME/.local/bin/codex-local-git" --query-public-verification topic "$head"
  [ "$status" -eq 0 ]
  [ "$(jq -r '.status' <<<"$output")" = passed ]
  [ "$(jq -r '.head' <<<"$output")" = "$head" ]
  [ "$(jq -r '.check_mode' <<<"$output")" = full ]
  local next_main tree
  tree=$(git rev-parse "$head^{tree}")
  next_main=$(git commit-tree "$tree" -p "$head" -m "test: advance main")
  git update-ref refs/remotes/origin/main "$next_main"
  run python3 -I "$HOME/.local/bin/codex-local-git" --query-public-verification topic "$head"
  [ "$status" -eq 0 ]
  [ "$(jq -r '.status' <<<"$output")" = conditions_changed ]
  run python3 -I "$HOME/.local/bin/codex-local-git" --verify-publication-candidate topic "$head"
  [ "$status" -eq 0 ]
  run python3 -I "$HOME/.local/bin/codex-local-git" --query-public-verification topic "$head"
  [ "$status" -eq 0 ]
  [ "$(jq -r '.status' <<<"$output")" = passed ]
  run python3 -I "$HOME/.local/bin/codex-local-git" --query-public-verification topic "0000000000000000000000000000000000000000"
  [ "$status" -eq 1 ]
  run python3 -I "$server" --query-public-verification topic "$head"
  [ "$status" -eq 1 ]
}

@test "公開記録の不足は信頼済み CLI から隔離再検証して照会できる" {
  prepare_checks
  touch hook-ran
  git add file hook-ran
  git commit -qm "test: clean fixture" -- file hook-ran
  base=$(git rev-parse HEAD)
  git update-ref refs/remotes/origin/main "$base"
  local head
  head=$(git rev-parse HEAD)
  mkdir -p "$HOME/.local/bin"
  install -m 755 "$server" "$HOME/.local/bin/codex-local-git"

  run python3 -I "$HOME/.local/bin/codex-local-git" --query-public-verification topic "$head"
  [ "$status" -eq 0 ]
  [ "$(jq -r '.status' <<<"$output")" = missing ]
  run python3 -I "$HOME/.local/bin/codex-local-git" --verify-publication-candidate topic "$head"
  [ "$status" -eq 0 ]
  [ "$(jq -r '.status' <<<"$output")" = verification_completed ]
  run python3 -I "$HOME/.local/bin/codex-local-git" --query-public-verification topic "$head"
  [ "$status" -eq 0 ]
  [ "$(jq -r '.status' <<<"$output")" = passed ]
}

@test "検証条件が変更されてもローカル commit は通し、公開照会では拒否する" {
  prepare_checks
  printf 'pre-commit:\n  jobs:\n    - run: bash check.sh && touch hook-ran\ntest:\n  jobs:\n    - run: "true"\n' >lefthook.yml
  git add lefthook.yml
  git commit -qm "test: disable verification checks" -- lefthook.yml
  local head
  head=$(git rev-parse HEAD)
  args=$(jq --arg head "$head" '.head=$head' <<<"$args")
  run call_tool commit "$args"
  [ "$status" -eq 0 ]
  [[ "$output" == *"検証成功"* ]]
  [[ "$output" == *"公開用の検証記録なし"* ]]
  [ "$(git rev-parse HEAD)" != "$head" ]

  mkdir -p "$HOME/.local/bin"
  install -m 755 "$server" "$HOME/.local/bin/codex-local-git"
  head=$(git rev-parse HEAD)
  run python3 -I "$HOME/.local/bin/codex-local-git" --query-public-verification topic "$head"
  [ "$status" -eq 0 ]
  [ "$(jq -r '.status' <<<"$output")" = conditions_changed ]
}

@test "空の lefthook.yml は検査を省けても公開記録にできない" {
  prepare_checks
  touch hook-ran
  git add file hook-ran
  git commit -qm "test: clean fixture" -- file hook-ran
  base=$(git rev-parse HEAD)
  git update-ref refs/remotes/origin/main "$base"
  : >lefthook.yml
  git add lefthook.yml
  git commit -qm "test: remove checks" -- lefthook.yml
  local head
  head=$(git rev-parse HEAD)
  run call_tool verify "{\"head\":\"$head\",\"branch\":\"topic\"}"

  mkdir -p "$HOME/.local/bin"
  install -m 755 "$server" "$HOME/.local/bin/codex-local-git"
  run python3 -I "$HOME/.local/bin/codex-local-git" --query-public-verification topic "$head"
  [ "$status" -eq 0 ]
  [ "$(jq -r '.status' <<<"$output")" = conditions_changed ]
}
