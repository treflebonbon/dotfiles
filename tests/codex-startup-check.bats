#!/usr/bin/env bats

setup() {
  STARTUP_CHECK="$BATS_TEST_DIRNAME/../private_dot_local/bin/executable_codex-startup-check"
  export HOME="$BATS_TEST_TMPDIR/home"
  unset NIX_REMOTE
}

@test "Codex の報告した権限モードを表示し、通常ツールに Git と Nix の確認を委ねる" {
  mkdir -p "$HOME/.local/bin"
  ln -s "$STARTUP_CHECK" "$HOME/.local/bin/codex-startup-check"
  local command
  command="$(jq -er '.hooks.SessionStart[] | select(.matcher == "^(startup|resume)$") | .hooks[0].command' \
    "$BATS_TEST_DIRNAME/../private_dot_config/codex/hooks.json")"
  for mode in default bypassPermissions; do
    run bash -c "$command" <<<"$(jq -nc --arg mode "$mode" --arg cwd "$HOME/orca/workspaces/test/main" \
      '{hook_event_name: "SessionStart", permission_mode: $mode, cwd: $cwd}')"
    [ "$status" -eq 0 ]
    jq -e --arg mode "$mode" '
      (.systemMessage | contains($mode)) and
      (.hookSpecificOutput.additionalContext | contains($mode)) and
      (.hookSpecificOutput.additionalContext | contains("通常のシェルツール")) and
      (.hookSpecificOutput.additionalContext | contains("Nix ローカルストア")) and
      (.hookSpecificOutput.additionalContext | contains("codex-startup-check"))
    ' <<<"$output"
  done
}

@test "標準の Orca worktree 配下の起動だけに表示する" {
  for cwd in "$HOME/orca/workspaces" "$HOME/orca/workspaces/../other-worktree" "/example/other-worktree"; do
    run python3 -I "$STARTUP_CHECK" <<<"$(jq -nc --arg cwd "$cwd" '{hook_event_name: "SessionStart", cwd: $cwd}')"
    [ "$status" -eq 0 ]
    [ -z "$output" ]
  done
}

@test "通常ツールでのチェックは Git が失敗しても Nix の結果を返す" {
  local bin="$BATS_TEST_TMPDIR/bin"
  mkdir "$bin"
  cat >"$bin/git" <<'SH'
#!/bin/sh
[ "$1" = "--no-optional-locks" ] && [ "$4" = "status" ] || exit 2
exit 128
SH
  cat >"$bin/nix" <<'SH'
#!/bin/sh
[ "$*" = "store info --store daemon --json" ]
SH
  chmod +x "$bin/git" "$bin/nix"
  export PATH="$bin:$PATH"

  run python3 -I "$STARTUP_CHECK" --check
  [ "$status" -eq 1 ]
  [ "${lines[0]}" = "Git 失敗（終了コード 128）" ]
  [ "${lines[1]}" = "Nix daemon 利用可" ]
  [ "${lines[2]}" = "Nix ローカルストア 未設定" ]
  [ "${#lines[@]}" -eq 3 ]
}

@test "専用の Nix ローカルストアを使う場合はホスト daemon の接続を要求しない" {
  local bin="$BATS_TEST_TMPDIR/bin" store
  export NIX_STORE_LOG="$BATS_TEST_TMPDIR/nix-store.log"
  mkdir "$bin"
  printf '#!/bin/sh\nexit 0\n' >"$bin/git"
  cat >"$bin/nix" <<'SH'
#!/bin/sh
[ "$1" = store ] && [ "$2" = info ] && [ "$3" = --store ] && [ "$5" = --json ] || exit 2
printf '%s\n' "$4" >>"$NIX_STORE_LOG"
case "$4" in
  daemon) exit 1 ;;
  'local?root=/test/store with space' | '/test/store with space' | '/test/store with space?require-sigs=true') exit 0 ;;
  'local://?root=/test/unavailable') exit 3 ;;
  *) exit 2 ;;
esac
SH
  chmod +x "$bin/git" "$bin/nix"

  for store in 'local?root=/test/store with space' '/test/store with space' '/test/store with space?require-sigs=true'; do
    : >"$NIX_STORE_LOG"
    run env PATH="$bin:$PATH" NIX_REMOTE="$store" python3 -I "$STARTUP_CHECK" --check
    [ "$status" -eq 0 ]
    [ "${lines[0]}" = "Git 利用可" ]
    [ "${lines[1]}" = "Nix ローカルストア 利用可" ]
    [ "${lines[2]}" = "Nix daemon 対象外（ローカルストアを使用）" ]
    [ "$(cat "$NIX_STORE_LOG")" = "$store" ]
  done

  : >"$NIX_STORE_LOG"
  run env PATH="$bin:$PATH" NIX_REMOTE='local://?root=/test/unavailable' python3 -I "$STARTUP_CHECK" --check
  [ "$status" -eq 1 ]
  [ "${lines[1]}" = "Nix ローカルストア 失敗（終了コード 3）" ]
  [ "$(cat "$NIX_STORE_LOG")" = "local://?root=/test/unavailable" ]

  : >"$NIX_STORE_LOG"
  run env PATH="$bin:$PATH" NIX_REMOTE=daemon python3 -I "$STARTUP_CHECK" --check
  [ "$status" -eq 1 ]
  [ "${lines[1]}" = "Nix daemon 失敗（終了コード 1）" ]
  [ "${lines[2]}" = "Nix ローカルストア 未設定" ]
  [ "$(cat "$NIX_STORE_LOG")" = "daemon" ]
}

@test "実行できないコマンドと見つからないコマンドを区別する" {
  local python bin="$BATS_TEST_TMPDIR/bin"
  python="$(command -v python3)"
  mkdir "$bin"
  printf 'invalid executable\n' >"$bin/git"
  chmod +x "$bin/git"

  run env PATH="$bin" "$python" -I "$STARTUP_CHECK" --check
  [ "$status" -eq 1 ]
  [ "${lines[0]}" = "Git 実行できません" ]
  [ "${lines[1]}" = "Nix daemon コマンドが見つかりません" ]
}

@test "Git がタイムアウトしても Nix のチェックを実行する" {
  local bin="$BATS_TEST_TMPDIR/bin"
  mkdir "$bin"
  printf '#!/bin/sh\nexec sleep 60\n' >"$bin/git"
  printf '#!/bin/sh\nexit 0\n' >"$bin/nix"
  chmod +x "$bin/git" "$bin/nix"

  run env PATH="$bin:$PATH" python3 -I "$STARTUP_CHECK" --check
  [ "$status" -eq 1 ]
  [ "${lines[0]}" = "Git タイムアウト" ]
  [ "${lines[1]}" = "Nix daemon 利用可" ]
}
