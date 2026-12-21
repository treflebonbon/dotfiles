#!/usr/bin/env bats

@test "pinned skills package exposes the Product Guide studio TypeScript consumer assets" {
  local skills_root="$(cd "${TREFLEBONBON_SKILLS_LIB:?run tests in the pinned skills-plugin devShell}/../.." && pwd)"
  local skill="$skills_root/skills/product-guide/studio"
  local pinned installed
  pinned="$(jq -er '.version | select(type == "string" and length > 0)' "$BATS_TEST_DIRNAME/../private_dot_config/nix-devshell/skills-plugin.json")"
  installed="$(jq -er '.version | select(type == "string" and length > 0)' "$skills_root/.claude-plugin/plugin.json")"
  [ "$installed" = "$pinned" ] || skip "devShell が固定版 $pinned の plugin をまだ指していない（配備後に実行）"
  local file

  for file in \
    scripts/extract-typescript.ts \
    references/typescript-evidence.md \
    references/rop-semantics.md \
    references/effect-ts.md \
    references/rust.md; do
    [ -f "$skill/$file" ]
  done
  run bun run --config=/dev/null --no-env-file "$skill/scripts/extract-typescript.ts" --help
  [ "$status" -eq 0 ]
}
