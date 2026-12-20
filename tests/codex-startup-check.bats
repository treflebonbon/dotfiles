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
      (.hookSpecificOutput.additionalContext | contains("起動確認に限り")) and
      (.hookSpecificOutput.additionalContext | contains("Git 管理領域")) and
      (.hookSpecificOutput.additionalContext | contains("Nix ローカルストア")) and
      (.hookSpecificOutput.additionalContext | contains("読み取り専用なら、出力された対処方法")) and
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
  [ "${lines[0]}" = "Git 参照 失敗（終了コード 128）" ]
  [ "${lines[1]}" = "Nix daemon 情報取得 成功" ]
  [ "${lines[2]}" = "Nix ローカルストア 未設定" ]
  [ "${lines[3]}" = "起動時の Git 管理領域の書き込み 判定不能" ]
  [ "${lines[4]}" = "コミット・保護付き検証・GitHub 公開は未確認" ]
}

@test "Git が参照できても worktree と共通の管理領域のどちらかが読み取り専用なら書き込み不可" {
  local bin="$BATS_TEST_TMPDIR/bin" dir
  mkdir "$bin" "$HOME" "$HOME/git dir" "$HOME/common"
  cat >"$bin/git" <<'SH'
#!/bin/sh
case "$*" in
  *"status "*) exit 0 ;;
  "rev-parse --path-format=absolute --git-dir --git-common-dir")
    printf '%s\n' "$HOME/git dir" "$HOME/common"
    exit "${REV_PARSE_STATUS:-0}" ;;
  *) exit 2 ;;
esac
SH
  printf '#!/bin/sh\nexit 0\n' >"$bin/nix"
  chmod +x "$bin/git" "$bin/nix"
  export PATH="$bin:$PATH"

  run python3 -I "$STARTUP_CHECK" --check
  [ "$status" -eq 0 ]
  [ "${lines[3]}" = "起動時の Git 管理領域の書き込み 権限あり" ]
  [ "${lines[4]}" = "コミット・保護付き検証・GitHub 公開は未確認" ]

  run env REV_PARSE_STATUS=128 python3 -I "$STARTUP_CHECK" --check
  [ "$status" -eq 0 ]
  [ "${lines[3]}" = "起動時の Git 管理領域の書き込み 判定不能" ]

  for dir in "$HOME/git dir" "$HOME/common"; do
    chmod u-w "$dir"
    run python3 -I "$STARTUP_CHECK" --check
    chmod u+w "$dir"
    [ "$status" -eq 0 ]
    [ "${lines[0]}" = "Git 参照 成功" ]
    [ "${lines[3]}" = "起動時の Git 管理領域の書き込み 不可" ]
  done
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
    [ "${lines[0]}" = "Git 参照 成功" ]
    [ "${lines[1]}" = "Nix ローカルストア 情報取得 成功" ]
    [ "${lines[2]}" = "Nix daemon 対象外（ローカルストアを使用）" ]
    [ "${lines[3]}" = "起動時の Git 管理領域の書き込み 判定不能" ]
    [ "$(cat "$NIX_STORE_LOG")" = "$store" ]
  done

  : >"$NIX_STORE_LOG"
  run env PATH="$bin:$PATH" NIX_REMOTE='local://?root=/test/unavailable' python3 -I "$STARTUP_CHECK" --check
  [ "$status" -eq 1 ]
  [ "${lines[1]}" = "Nix ローカルストア 情報取得 失敗（終了コード 3）" ]
  [ "$(cat "$NIX_STORE_LOG")" = "local://?root=/test/unavailable" ]

  : >"$NIX_STORE_LOG"
  run env PATH="$bin:$PATH" NIX_REMOTE=daemon python3 -I "$STARTUP_CHECK" --check
  [ "$status" -eq 1 ]
  [ "${lines[1]}" = "Nix daemon 情報取得 失敗（終了コード 1）" ]
  [ "${lines[2]}" = "Nix ローカルストア 未設定" ]
  [ "$(cat "$NIX_STORE_LOG")" = "daemon" ]
}

@test "専用ストアの DB が読み取り専用で情報取得に失敗したときだけ新規セッションを案内する" {
  [ "$(uname -s)" = Linux ] || skip "Orca の専用ストアは Linux 用"
  local bin="$BATS_TEST_TMPDIR/bin" root="$HOME/.local/share/nix/codex-dotfiles"
  mkdir -p "$bin" "$root"
  printf '#!/bin/sh\nexit 0\n' >"$bin/git"
  printf '#!/bin/sh\nexit "${NIX_STATUS:-1}"\n' >"$bin/nix"
  chmod +x "$bin/git" "$bin/nix"
  export PATH="$bin:$PATH" NIX_REMOTE="local?root=$root"
  local -a readonly_fs=(bwrap --unshare-user --ro-bind / / --dev /dev --proc /proc --)

  run "${readonly_fs[@]}" python3 -I "$STARTUP_CHECK" --check
  [ "$status" -eq 1 ]
  [[ "$output" != *"新しい Codex セッション"* ]]
  [[ "$output" == *"コミット・保護付き検証・GitHub 公開は未確認" ]]

  mkdir -p "$root/nix/var/nix/db"
  local store
  for store in "$NIX_REMOTE" "$NIX_REMOTE/" "local://?root=${root//\//%2F}"; do
    run "${readonly_fs[@]}" env NIX_REMOTE="$store" python3 -I "$STARTUP_CHECK" --check
    [ "$status" -eq 1 ]
    [[ "$output" == *"専用ストアの DB は読み取り専用"* ]]
    [[ "$output" == *"新しい Codex セッション"* ]]
    [[ "$output" != *"$root"* ]]
  done

  run python3 -I "$STARTUP_CHECK" --check
  [ "$status" -eq 1 ]
  [[ "$output" != *"新しい Codex セッション"* ]]

  run "${readonly_fs[@]}" env NIX_STATUS=0 python3 -I "$STARTUP_CHECK" --check
  [ "$status" -eq 0 ]
  [[ "$output" != *"新しい Codex セッション"* ]]

  for store in "local?root=$root&read-only=true" "local?root=$HOME/other"; do
    run "${readonly_fs[@]}" env NIX_REMOTE="$store" python3 -I "$STARTUP_CHECK" --check
    [ "$status" -eq 1 ]
    [[ "$output" != *"新しい Codex セッション"* ]]
  done
}

@test "実行できないコマンドと見つからないコマンドを区別する" {
  local python bin="$BATS_TEST_TMPDIR/bin"
  python="$(command -v python3)"
  mkdir "$bin"
  printf 'invalid executable\n' >"$bin/git"
  chmod +x "$bin/git"

  run env PATH="$bin" "$python" -I "$STARTUP_CHECK" --check
  [ "$status" -eq 1 ]
  [ "${lines[0]}" = "Git 参照 実行できません" ]
  [ "${lines[1]}" = "Nix daemon 情報取得 コマンドが見つかりません" ]
}

@test "Git がタイムアウトしても Nix のチェックを実行する" {
  local bin="$BATS_TEST_TMPDIR/bin"
  mkdir "$bin"
  printf '#!/bin/sh\nexec sleep 60\n' >"$bin/git"
  printf '#!/bin/sh\nexit 0\n' >"$bin/nix"
  chmod +x "$bin/git" "$bin/nix"

  run env PATH="$bin:$PATH" python3 -I "$STARTUP_CHECK" --check
  [ "$status" -eq 1 ]
  [ "${lines[0]}" = "Git 参照 タイムアウト" ]
  [ "${lines[1]}" = "Nix daemon 情報取得 成功" ]
}
