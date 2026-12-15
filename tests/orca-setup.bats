#!/usr/bin/env bats

load 'test_helper'

setup() {
  setup_test_env
  export HOME="$BATS_TEST_TMPDIR/home"
  mkdir "$HOME"
  SOURCE="$BATS_TEST_DIRNAME/.."
  mkdir "$BATS_TEST_TMPDIR/worktree"
  cd "$BATS_TEST_TMPDIR/worktree"
  git init --quiet
  printf '.codex\n' >.gitignore
  stub_cmd codex-git-read
  stub_cmd bun
  SETUP_COMMAND=$(sed -n 's/^  setup: //p' "$SOURCE/orca.yaml")
  mkdir scripts
  cp "$SOURCE/scripts/setup-orca-nix.py" "$SOURCE/scripts/verification_env.py" scripts/
  export PATH="$TEST_BIN_DIR:$PATH"
}

make_dedicated_store() {
  [ "$(uname -s)" = Linux ] || skip "Nix の専用ストアを使う Linux の setup が対象"
  store_root="$HOME/.local/share/nix/codex-dotfiles"
  mkdir -m 700 -p "$store_root"
  mkdir -p "$store_root/nix/store" "$store_root/nix/var/nix/db"
  touch "$store_root/nix/var/nix/db/db.sqlite"
}

@test "Orca setup は専用ストアの URI とそのパスの書き込み許可だけを追加する" {
  make_dedicated_store
  mkdir .codex
  printf '[permissions.dotfiles.filesystem]\n":root" = "deny"\n"~/.local/share/nix" = "read"\n' >.codex/config.toml
  run env -u NIX_REMOTE bash -e -c "$SETUP_COMMAND"
  assert_success
  assert_log_contains "bun install --frozen-lockfile"
  python3 -I -c 'import sys, tomllib
path = sys.argv[1]
with open(".codex/config.toml", "rb") as config:
    assert tomllib.load(config) == {
        "permissions": {"dotfiles": {"filesystem": {
            ":root": "deny", "~/.local/share/nix": "read", path: {".": "write"},
        }}},
        "shell_environment_policy": {"set": {"NIX_REMOTE": "local?root=" + path}},
    }' "$store_root"
  cp .codex/config.toml expected
  run env NIX_REMOTE="local?root=$store_root" bash -e -c "$SETUP_COMMAND"
  assert_success
  cmp expected .codex/config.toml
}

@test "Orca setup は専用ストアの自動設定より worktree とホストの明示指定を優先する" {
  make_dedicated_store
  mkdir .codex
  printf '[shell_environment_policy.set]\nNIX_REMOTE = "/chosen"\n' >expected
  cp expected .codex/config.toml
  run env -u NIX_REMOTE bash -e -c "$SETUP_COMMAND"
  assert_success
  cmp expected .codex/config.toml
  run env NIX_REMOTE=daemon bash -e -c "$SETUP_COMMAND"
  assert_success
  cmp expected .codex/config.toml
  run env NIX_REMOTE='/other' bash -e -c "$SETUP_COMMAND"
  assert_success
  sed 's|/chosen|/other|' expected >expected-other
  cmp expected-other .codex/config.toml
}

@test "Orca setup は専用ストアの既存の拒否設定を上書きしない" {
  make_dedicated_store
  mkdir .codex
  printf '[permissions.dotfiles.filesystem]\n"~/.local/share/nix/codex-dotfiles" = "deny"\n' >expected
  cp expected .codex/config.toml
  run env -u NIX_REMOTE bash -e -c "$SETUP_COMMAND"
  assert_failure
  cmp expected .codex/config.toml
  refute_log_contains "bun install"
}

@test "Orca setup は専用ストアを含む上位パスの拒否設定を上書きしない" {
  make_dedicated_store
  ln -s "$HOME" "$HOME-alias"
  export HOME="$HOME-alias"
  mkdir .codex
  for rule in \
    $'[permissions.dotfiles.filesystem]\n"~/.local/share/nix" = "deny"' \
    $'[permissions.dotfiles.filesystem."~/.local/share/nix"]\n"." = "deny"' \
    $'[permissions.dotfiles.filesystem."~/.local"]\n"share/nix" = "deny"' \
    $'[permissions.dotfiles.filesystem]\n"/" = "deny"'; do
    printf '%s\n' "$rule" >expected
    cp expected .codex/config.toml
    run env -u NIX_REMOTE bash -e -c "$SETUP_COMMAND"
    assert_failure
    cmp expected .codex/config.toml
    refute_log_contains "bun install"
  done
}

@test "Orca setup は専用ストアのパスを Nix URI のクエリ値として符号化する" {
  export HOME="$BATS_TEST_TMPDIR/alice & bob+%20=?#"
  make_dedicated_store
  run env -u NIX_REMOTE bash -e -c "$SETUP_COMMAND"
  assert_success
  python3 -I -c 'import sys, tomllib
from urllib.parse import parse_qs, urlsplit
path = sys.argv[1]
with open(".codex/config.toml", "rb") as config:
    data = tomllib.load(config)
uri = data["shell_environment_policy"]["set"]["NIX_REMOTE"]
assert parse_qs(urlsplit(uri).query, strict_parsing=True) == {"root": [path]}, uri
assert data["permissions"]["dotfiles"]["filesystem"] == {path: {".": "write"}}' "$store_root"
}

@test "Orca setup は空白を含む専用ストアの明示 URI をそのまま使う" {
  export HOME="$BATS_TEST_TMPDIR/alice smith+bob"
  make_dedicated_store
  local host_store="local?root=$store_root"
  local worktree_store="local://?root=${store_root// /%20}"
  run env NIX_REMOTE="$host_store" bash -e -c "$SETUP_COMMAND"
  assert_success
  cp .codex/config.toml host-config.toml

  printf '[shell_environment_policy.set]\nNIX_REMOTE = "%s"\n' "$worktree_store" >.codex/config.toml
  run env -u NIX_REMOTE bash -e -c "$SETUP_COMMAND"
  assert_success
  python3 -I -c 'import sys, tomllib
root, host_store, worktree_store = sys.argv[1:]
for config, store in [("host-config.toml", host_store), (".codex/config.toml", worktree_store)]:
    with open(config, "rb") as file:
        data = tomllib.load(file)
    assert data["shell_environment_policy"]["set"]["NIX_REMOTE"] == store
    assert data["permissions"]["dotfiles"]["filesystem"] == {root: {".": "write"}}' \
    "$store_root" "$host_store" "$worktree_store"
}

@test "Orca setup は別の設定を含む明示 URI に専用ストアの書き込み許可を追加しない" {
  make_dedicated_store
  local query store
  for query in "root=$store_root&state=/other" "root=/other&root=$store_root"; do
    store="local?$query"
    run env NIX_REMOTE="$store" bash -e -c "$SETUP_COMMAND"
    assert_success
    printf '[shell_environment_policy.set]\nNIX_REMOTE = "%s"\n' "$store" >expected
    cmp expected .codex/config.toml
  done
}

@test "Orca setup は未初期化の専用ストアや symlink の参照先を自動登録しない" {
  make_dedicated_store
  mv "$store_root" "$store_root.other"
  ln -s "$store_root.other" "$store_root"
  run env -u NIX_REMOTE bash -e -c "$SETUP_COMMAND"
  assert_success
  [ ! -e .codex ]
  rm "$store_root"
  mkdir -m 700 "$store_root"
  run env -u NIX_REMOTE bash -e -c "$SETUP_COMMAND"
  assert_success
  [ ! -e .codex ]
}

@test "Orca setup はローカルストアと Git の設定を準備してから依存を導入する" {
  run env TREFLEBONBON_SKILLS_LIB=/fixture/lib/bun NIX_REMOTE='local?root=/test/store with space' \
    bash -e -c "$SETUP_COMMAND"
  assert_success
  assert_log_contains "codex-git-read"
  assert_log_contains "bun install --frozen-lockfile"
  [ "$(cat .codex/config.toml)" = $'[shell_environment_policy.set]\nNIX_REMOTE = "local?root=/test/store with space"' ]
  grep -Fxq 'setupAgentStartupPolicy: wait-for-setup' "$SOURCE/orca.yaml"
}

@test "Orca setup は Git の登録に失敗した場合に依存を導入しない" {
  stub_cmd codex-git-read 1
  run env TREFLEBONBON_SKILLS_LIB=/fixture/lib/bun NIX_REMOTE=daemon bash -e -c "$SETUP_COMMAND"
  assert_failure
  assert_log_contains "codex-git-read"
  refute_log_contains "bun install"
}

@test "Orca setup は codex-git-read が未導入の環境でも依存を導入する" {
  mv "$TEST_BIN_DIR/codex-git-read" "$BATS_TEST_TMPDIR/"
  ln -s "$(command -v python3)" "$TEST_BIN_DIR/python3"
  run env PATH="$TEST_BIN_DIR" TREFLEBONBON_SKILLS_LIB=/fixture/lib/bun NIX_REMOTE=daemon \
    "$(command -v bash)" -e -c "$SETUP_COMMAND"
  assert_success
  assert_log_contains "bun install --frozen-lockfile"
}

@test "Orca setup は固定版ライブラリの指定がなければ Git 登録を省略して依存を導入する" {
  cp "$SOURCE/private_dot_local/bin/executable_codex-git-read" "$TEST_BIN_DIR/codex-git-read"
  run env -u TREFLEBONBON_SKILLS_LIB NIX_REMOTE=daemon bash -e -c "$SETUP_COMMAND"
  assert_success
  run env TREFLEBONBON_SKILLS_LIB= NIX_REMOTE=daemon bash -e -c "$SETUP_COMMAND"
  assert_success
  [ ! -e .codex ]
  [ "$(grep -Fxc -- "$TEST_BIN_DIR/bun install --frozen-lockfile" "$TEST_LOG")" -eq 2 ]
}

@test "Orca setup は既存の TOML の対象キーと同じ行の値だけを更新する" {
  mkdir .codex
  cat >.codex/config.toml <<'TOML'
# Local configuration
[shell_environment_policy.set]
PATH = "/example"
NIX_REMOTE = 'local?root=/before' # Keep this comment

[permissions.dotfiles.filesystem]
"/test" = "read"
TOML
  sed "s|'local?root=/before'|\"/new store\"|" .codex/config.toml >expected
  run env NIX_REMOTE='/new store' bash -e -c "$SETUP_COMMAND"
  assert_success
  cmp expected .codex/config.toml
  run env NIX_REMOTE='/new store' bash -e -c "$SETUP_COMMAND"
  assert_success
  cmp expected .codex/config.toml
}

@test "Orca setup は既存の set テーブルへ NIX_REMOTE を挿入する" {
  mkdir .codex
  printf '[shell_environment_policy.set] # local\nKEEP = "unchanged"\n' >.codex/config.toml
  run env NIX_REMOTE='local' bash -e -c "$SETUP_COMMAND"
  assert_success
  [ "$(cat .codex/config.toml)" = $'[shell_environment_policy.set] # local\nNIX_REMOTE = "local"\nKEEP = "unchanged"' ]
}

@test "Orca setup はローカルストアの指定がなければ Codex 設定を作らない" {
  for store in '' daemon; do
    run env NIX_REMOTE="$store" bash -e -c "$SETUP_COMMAND"
    assert_success
    [ ! -e .codex ]
  done
  assert_log_contains "bun install --frozen-lockfile"
}

@test "Orca setup は既存の内容を安全に更新できない場合に依存の導入前に停止する" {
  mkdir .codex
  printf 'shell_environment_policy = { set = { NIX_REMOTE = "local" } }\n' >expected
  cp expected .codex/config.toml
  run env NIX_REMOTE='/test/store' bash -e -c "$SETUP_COMMAND"
  assert_failure
  assert_output --partial "安全に更新できませんでした"
  cmp expected .codex/config.toml
  refute_log_contains "bun install"
}

@test "Orca setup は追跡された設定や設定ファイルの symlink を変更しない" {
  mkdir .codex
  printf '# existing\n' >expected
  cp expected .codex/config.toml
  git add -f .codex/config.toml
  run env NIX_REMOTE=local bash -e -c "$SETUP_COMMAND"
  assert_failure
  cmp expected .codex/config.toml
  git rm -f --cached --quiet .codex/config.toml
  mv .codex/config.toml saved
  ln -s ../saved .codex/config.toml
  run env NIX_REMOTE=local bash -e -c "$SETUP_COMMAND"
  assert_failure
  [ -L .codex/config.toml ]
  cmp expected saved
  refute_log_contains "bun install"
}
