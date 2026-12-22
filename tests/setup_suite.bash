#!/usr/bin/env bash
# Bats が各 suite の開始前に自動で読む。継承した GIT_DIR / GIT_WORK_TREE 等は fixture の git を
# 実 repo へ向けるため、scripts/test.sh を通らない直接の bats 実行でもここで外す。

setup_suite() {
  local git_vars git_var
  git_vars=$(git rev-parse --local-env-vars) || return 1
  while IFS= read -r git_var; do unset "$git_var"; done <<<"$git_vars"
  # テストの codex は隔離用の Nix 版に揃える。普段使いの standalone 版は版が固定されない（ADR-0097）。
  if [ -x "${NIX_DEVSHELL_CODEX_BIN:-}" ]; then
    export PATH="${NIX_DEVSHELL_CODEX_BIN%/*}:$PATH"
  else
    # Codex を使わないテストは止めず、使うテストだけを理由付きで失敗させる。
    mkdir -p "$BATS_SUITE_TMPDIR/no-codex"
    printf '#!/bin/sh\necho "テストの codex は隔離用の Nix 版です。ユーザー devShell で NIX_DEVSHELL_CODEX_BIN を読み込んでください。" >&2\nexit 127\n' \
      >"$BATS_SUITE_TMPDIR/no-codex/codex"
    chmod +x "$BATS_SUITE_TMPDIR/no-codex/codex"
    export PATH="$BATS_SUITE_TMPDIR/no-codex:$PATH"
  fi
}
