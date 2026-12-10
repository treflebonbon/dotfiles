#!/usr/bin/env bats

load 'test_helper'

setup() {
  setup_test_env
  SOURCE="$BATS_TEST_DIRNAME/.."
  mkdir "$BATS_TEST_TMPDIR/worktree"
  cd "$BATS_TEST_TMPDIR/worktree"
  git init --quiet
  printf '.codex\n' >.gitignore
  stub_cmd bun
  SETUP_COMMAND=$(sed -n 's/^  setup: //p' "$SOURCE/orca.yaml")
  mkdir scripts
  cp "$SOURCE/scripts/setup-orca-nix.py" scripts/
  export PATH="$TEST_BIN_DIR:$PATH"
}

@test "Orca setup はローカルストアの設定を新規作成してから依存を導入する" {
  run env NIX_REMOTE='local?root=/test/store with space' bash -e -c "$SETUP_COMMAND"
  assert_success
  assert_log_contains "bun install --frozen-lockfile"
  [ "$(cat .codex/config.toml)" = $'[shell_environment_policy.set]\nNIX_REMOTE = "local?root=/test/store with space"' ]
  grep -Fxq 'setupAgentStartupPolicy: wait-for-setup' "$SOURCE/orca.yaml"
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
