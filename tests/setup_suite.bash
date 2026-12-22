#!/usr/bin/env bash
# Bats が各 suite の開始前に自動で読む。継承した GIT_DIR / GIT_WORK_TREE 等は fixture の git を
# 実 repo へ向けるため、scripts/test.sh を通らない直接の bats 実行でもここで外す。

setup_suite() {
  local git_vars git_var
  git_vars=$(git rev-parse --local-env-vars) || return 1
  while IFS= read -r git_var; do unset "$git_var"; done <<<"$git_vars"
  # テストの codex は PATH の版（公式の standalone 版、ADR-0097）。版は固定されない。
  if ! command -v codex >/dev/null 2>&1; then
    # Codex を使わないテストは止めず、使うテストだけを理由付きで失敗させる。
    mkdir -p "$BATS_SUITE_TMPDIR/no-codex"
    printf '#!/bin/sh\necho "テストには codex が必要です。公式の installer で導入して PATH に加えてください。" >&2\nexit 127\n' \
      >"$BATS_SUITE_TMPDIR/no-codex/codex"
    chmod +x "$BATS_SUITE_TMPDIR/no-codex/codex"
    export PATH="$BATS_SUITE_TMPDIR/no-codex:$PATH"
  fi
  # standalone 版は /nix/store の外にある。Codex は sandbox 内で自分を再実行するが、HOME を差し替えた
  # fixture の profile は実 package の読取りを許可しないので、sandbox の起動時だけその package の read を足す。
  local codex_real
  codex_real=$(readlink -f -- "$(command -v codex)")
  export DOTFILES_TEST_CODEX="$codex_real"
  if [[ "$codex_real" != /nix/store/* && "$codex_real" == */bin/codex ]]; then
    mkdir -p "$BATS_SUITE_TMPDIR/codex-bin"
    cat >"$BATS_SUITE_TMPDIR/codex-bin/codex" <<SH
#!/usr/bin/env bash
real=$(printf '%q' "$codex_real")
[[ \${1-} == sandbox ]] || exec "\$real" "\$@"
shift
args=("\$@")
profile= previous=
for argument; do
  [[ \$previous != -P ]] || { profile=\$argument; break; }
  previous=\$argument
done
# 組み込み profile（:workspace など）は root を読めるうえ、上書きできない。
[[ -n \$profile && \$profile != :* ]] || exec "\$real" sandbox "\$@"
key="permissions.\$profile.filesystem={"
grant="\"\${real%/bin/codex}\"=\"read\""
# テスト自身が同じ表を -c で渡すと後勝ちで消えるため、その表へ足す。
for index in "\${!args[@]}"; do
  [[ \${args[index]} == "\$key"* ]] || continue
  args[index]="\$key\$grant,\${args[index]#"\$key"}"
  exec "\$real" sandbox "\${args[@]}"
done
exec "\$real" sandbox -c "\$key\$grant}" "\${args[@]}"
SH
    chmod +x "$BATS_SUITE_TMPDIR/codex-bin/codex"
    export PATH="$BATS_SUITE_TMPDIR/codex-bin:$PATH"
  fi
}
