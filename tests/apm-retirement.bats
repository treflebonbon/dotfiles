#!/usr/bin/env bats

setup() {
  PROJECT_ROOT="$(cd "$BATS_TEST_DIRNAME/.." && pwd)"
  FIXTURE="$BATS_TEST_TMPDIR/retirement"
  RUNTIME="$FIXTURE/home"
  mkdir -p "$RUNTIME" "$FIXTURE/source"
  APM="$(command -v apm)"
  CHEZMOI="$(command -v chezmoi)"
}

install_retired_skill() {
  # APM 1.0 は lock だけを配備の証拠にしない。実際に配備して同じ HOME に記録を残す。
  mkdir -p "$RUNTIME/packages/retired"
  printf '%s\n' '---' 'name: retired' 'description: Retirement fixture' '---' >"$RUNTIME/packages/retired/SKILL.md"
  cat >"$RUNTIME/apm.yml" <<'YAML'
name: retirement-fixture
version: 1.0.0
targets: [claude, codex]
dependencies:
  apm: [./packages/retired]
YAML
  run_apm install --target claude,codex --https
  cp "$RUNTIME/apm.lock.yaml" "$FIXTURE/old-lock.yaml"
  local target
  for target in .agents .claude; do
    [ -f "$RUNTIME/$target/skills/retired/SKILL.md" ]
    mkdir -p "$RUNTIME/$target/skills/unmanaged"
    printf 'Keep unknown bytes\n' >"$RUNTIME/$target/skills/unmanaged/keep"
  done
  sed 's/^  apm:.*/  apm: []/' "$RUNTIME/apm.yml" >"$FIXTURE/source/apm.yml"
  cat >"$FIXTURE/source/apm.lock.yaml" <<'YAML'
lockfile_version: '2'
apm_version: 1.0.0
manifest_targets: [claude, codex]
dependencies: []
deployments: []
YAML
}

apply_accepted() {
  "$CHEZMOI" --source "$FIXTURE/source" --destination "$RUNTIME" \
    --config /dev/null --config-format toml --cache "$FIXTURE/cache" \
    --persistent-state "$FIXTURE/chezmoi-state" apply --force \
    "$RUNTIME/apm.yml" "$RUNTIME/apm.lock.yaml"
}

run_apm() {
  (cd "$RUNTIME" && HOME="$RUNTIME" XDG_CACHE_HOME="$RUNTIME/.cache" "$APM" "$@")
}

@test "APM invocation isolates HOME and cache while preserving caller and arguments" {
  local caller_home="$HOME" caller_cache="${XDG_CACHE_HOME-}" caller_pwd="$PWD"
  APM="$FIXTURE/apm-probe"
  cat >"$APM" <<'SH'
#!/usr/bin/env bash
printf '%s\n' "$HOME" "${XDG_CACHE_HOME-}" "$PWD" "$@"
SH
  chmod +x "$APM"

  run_apm prune --dry-run >"$FIXTURE/probe.output"

  [ "$HOME" = "$caller_home" ]
  [ "${XDG_CACHE_HOME-}" = "$caller_cache" ]
  [ "$PWD" = "$caller_pwd" ]
  run cat "$FIXTURE/probe.output"

  [ "$status" -eq 0 ]
  [ "${lines[0]}" = "$RUNTIME" ]
  [ "${lines[1]}" = "$RUNTIME/.cache" ]
  [ "${lines[2]}" = "$RUNTIME" ]
  [ "${lines[3]}" = prune ]
  [ "${lines[4]}" = --dry-run ]
}

@test "APM old-ledger prune preserves a modified retired skill" {
  install_retired_skill
  run apply_accepted
  [ "$status" -eq 0 ]
  printf 'User modification\n' >>"$RUNTIME/.agents/skills/retired/SKILL.md"
  cp "$RUNTIME/.agents/skills/retired/SKILL.md" "$FIXTURE/modified.md"
  cp "$FIXTURE/old-lock.yaml" "$RUNTIME/apm.lock.yaml"
  run run_apm prune
  [ "$status" -eq 0 ]

  cmp "$FIXTURE/modified.md" "$RUNTIME/.agents/skills/retired/SKILL.md"
  [ ! -e "$RUNTIME/.claude/skills/retired" ]
  [ "$(cat "$RUNTIME/.agents/skills/unmanaged/keep")" = 'Keep unknown bytes' ]
}

@test "APM frozen install rejects a new lock that drops recorded deployments" {
  install_retired_skill
  run apply_accepted
  [ "$status" -eq 0 ]
  run run_apm install --frozen --target claude,codex --https
  [ "$status" -ne 0 ]
  for target in .agents .claude; do
    [[ "$output" == *"orphaned: $target/skills/retired/SKILL.md"* ]]
    cmp "$RUNTIME/packages/retired/SKILL.md" "$RUNTIME/$target/skills/retired/SKILL.md"
  done
}

@test "APM new-lock install and prune leave previously owned skills without receipts on disk" {
  install_retired_skill
  mkdir "$FIXTURE/relocated"
  cp -R "$RUNTIME/.agents" "$RUNTIME/.claude" "$FIXTURE/relocated/"
  RUNTIME="$FIXTURE/relocated"
  run apply_accepted
  [ "$status" -eq 0 ]
  run run_apm install --frozen --target claude,codex --https
  [ "$status" -eq 0 ]
  run run_apm prune
  [ "$status" -eq 0 ]

  for target in .agents .claude; do
    [ -f "$RUNTIME/$target/skills/retired/SKILL.md" ]
  done
  run bun "$PROJECT_ROOT/scripts/verify-apm-deployment.mjs" --live \
    "$FIXTURE/source/apm.lock.yaml" "$RUNTIME"
  [ "$status" -eq 0 ]
  [[ "$output" == *'管理外の配備先:'*'skills/retired'* ]]
}

@test "APM old-ledger prune retires both targets and preserves unknown skills" {
  install_retired_skill
  run apply_accepted
  [ "$status" -eq 0 ]
  cp "$FIXTURE/old-lock.yaml" "$RUNTIME/apm.lock.yaml"
  run run_apm prune --dry-run
  [ "$status" -eq 0 ]
  for target in .agents .claude; do
    [ -f "$RUNTIME/$target/skills/retired/SKILL.md" ]
  done
  run run_apm prune
  [ "$status" -eq 0 ]
  run apply_accepted
  [ "$status" -eq 0 ]
  run run_apm install --frozen --target claude,codex --https
  [ "$status" -eq 0 ]

  for target in .agents .claude; do
    [ ! -e "$RUNTIME/$target/skills/retired" ]
    [ ! -L "$RUNTIME/$target/skills/retired" ]
    [ "$(cat "$RUNTIME/$target/skills/unmanaged/keep")" = 'Keep unknown bytes' ]
  done
  cmp "$FIXTURE/source/apm.lock.yaml" "$RUNTIME/apm.lock.yaml"
  run "$CHEZMOI" --source "$FIXTURE/source" --destination "$RUNTIME" \
    --config /dev/null --config-format toml --cache "$FIXTURE/cache" \
    --persistent-state "$FIXTURE/chezmoi-state" verify \
    "$RUNTIME/apm.yml" "$RUNTIME/apm.lock.yaml"
  [ "$status" -eq 0 ]
}
