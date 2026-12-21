#!/usr/bin/env bats

load 'test_helper'

@test "status だけが毎回実行する2件を隠し、他の変更と全体 apply の動作は保つ" {
  local src="$BATS_TEST_TMPDIR/source" name
  export HOME="$BATS_TEST_TMPDIR/home"
  mkdir -p "$src" "$HOME"
  cp "$BATS_TEST_DIRNAME/../.chezmoiignore" "$src/"
  local -a cm=(chezmoi --source "$src" --destination "$HOME" --no-tty --color=false
    --persistent-state "$BATS_TEST_TMPDIR/state")
  for name in 00-refresh-nix-devshell-cache.sh setup-gh.sh; do
    printf '#!/bin/sh\necho %s >>"$HOME/runs"\n' "$name" >"$src/run_after_$name"
  done
  printf '#!/bin/sh\nexit 0\n' >"$src/run_onchange_after_apm-install.sh"
  echo original >"$src/dot_sample"

  "${cm[@]}" apply
  run "${cm[@]}" status
  assert_success
  assert_output ""

  run "${cm[@]}" diff --include=scripts --use-builtin-diff --no-pager
  assert_success
  assert_line "+++ b/00-refresh-nix-devshell-cache.sh"
  assert_line "+++ b/setup-gh.sh"

  echo updated >"$src/dot_sample"
  echo '# changed' >>"$src/run_onchange_after_apm-install.sh"
  run "${cm[@]}" status
  assert_success
  assert_output $' M .sample\n R apm-install.sh'
  "${cm[@]}" apply
  run cat "$HOME/runs"
  assert_success
  assert_output $'00-refresh-nix-devshell-cache.sh\nsetup-gh.sh\n00-refresh-nix-devshell-cache.sh\nsetup-gh.sh'
}
