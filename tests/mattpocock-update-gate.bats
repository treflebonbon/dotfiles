#!/usr/bin/env bats

setup() {
  PROJECT_ROOT="$(cd "$BATS_TEST_DIRNAME/.." && pwd)"
  MANIFEST="$PROJECT_ROOT/apm.yml"
  LOCK="$PROJECT_ROOT/apm.lock.yaml"
  CLEANUP="$PROJECT_ROOT/run_onchange_before_remove-orphan-claude-skills.sh.tmpl"
  RUNTIME="$PROJECT_ROOT/runtime/skill-harness.md"
  ADR="$PROJECT_ROOT/docs/adr/0042-mattpocock-managed-set-update-gate.md"
  GATE="$PROJECT_ROOT/tests/mattpocock-update-gate.sh"
  FAKE_BIN="$BATS_TEST_TMPDIR/fake-bin"
  COMMAND_LOG="$BATS_TEST_TMPDIR/commands.log"
  mkdir -p "$FAKE_BIN"
  ln -s "$PROJECT_ROOT/tests/fixtures/mattpocock-update-gate-apm.sh" "$FAKE_BIN/apm"
  ln -s "$PROJECT_ROOT/tests/fixtures/mattpocock-update-gate-bats.sh" "$FAKE_BIN/bats"
  ln -s "$PROJECT_ROOT/tests/fixtures/mattpocock-update-gate-chezmoi.sh" "$FAKE_BIN/chezmoi"
  cat >"$FAKE_BIN/nix" <<'EOF'
#!/usr/bin/env bash
printf '%s' "${MATT_GATE_SNAPSHOT_VERSION:-1.0.1}"
EOF
  chmod +x "$FAKE_BIN/nix"
}

lock_managed_skills() {
  awk '
    /^- repo_url: mattpocock\/skills$/ { active = 1; next }
    active && /^- repo_url:/ { exit }
    active && /^  - \.agents\/skills\/[^/]+$/ {
      sub(/^  - \.agents\/skills\//, "")
      print
    }
  ' "$LOCK" | sort
}

cleanup_managed_skills() {
  awk '
    /^managed_apm_skills=\(/ { active = 1; next }
    active && /^\)/ { exit }
    active && /^  [a-z0-9-]+$/ { print $1 }
  ' "$CLEANUP" | sort
}

@test "APM lock and orphan cleanup share the exact managed full set" {
  local lock_skills cleanup_skills

  lock_skills="$(lock_managed_skills)"
  cleanup_skills="$(cleanup_managed_skills)"

  [ "$(printf '%s\n' "$lock_skills" | sed '/^$/d' | wc -l)" -eq 27 ]
  [ "$(printf '%s\n' "$cleanup_skills" | sed '/^$/d' | wc -l)" -eq 27 ]
  [ "$lock_skills" = "$cleanup_skills" ]
}

@test "managed-set update gate rejects the wrong APM CLI before lock generation" {
  run env PATH="$FAKE_BIN:$PATH" MATTPOCOCK_GATE_COMMAND_LOG="$COMMAND_LOG" \
    MATT_GATE_CLI_VERSION=0.32.0 \
    "$GATE" --source "$PROJECT_ROOT" --candidate-manifest "$MANIFEST"

  [ "$status" -ne 0 ]
  [[ "$output" == *"APM CLI"* ]]
  ! grep -q '^apm install' "$COMMAND_LOG"
}

@test "managed-set update gate rejects the wrong generated APM version before frozen install" {
  run env PATH="$FAKE_BIN:$PATH" MATTPOCOCK_GATE_COMMAND_LOG="$COMMAND_LOG" \
    MATT_GATE_LOCK_VERSION=0.32.0 \
    "$GATE" --source "$PROJECT_ROOT" --candidate-manifest "$MANIFEST"

  [ "$status" -ne 0 ]
  [[ "$output" == *"生成lockのAPM版"* ]]
  grep -q '^apm install --update' "$COMMAND_LOG"
  ! grep -q '^apm install --frozen\|^apm audit' "$COMMAND_LOG"
  [[ "$output" == *"Runtime retained at"* ]]
}

@test "managed-set update gate uses the generator from the selected source" {
  local source="$BATS_TEST_TMPDIR/selected-source"
  mkdir -p "$source/scripts"
  cp "$MANIFEST" "$LOCK" "$CLEANUP" "$source/"
  cat >"$source/scripts/generate-apm-lock.sh" <<'EOF'
#!/usr/bin/env bash
printf 'REJECT: selected source generator\n' >&2
exit 1
EOF
  chmod +x "$source/scripts/generate-apm-lock.sh"

  run env PATH="$FAKE_BIN:$PATH" MATTPOCOCK_GATE_COMMAND_LOG="$COMMAND_LOG" \
    "$GATE" --source "$source"

  [ "$status" -ne 0 ]
  [[ "$output" == *"REJECT: selected source generator"* ]]
  [ ! -e "$COMMAND_LOG" ]
}

@test "Matt managed set remains an exact commit pin with one APM owner" {
  local pin_line revision

  pin_line="$(grep -E '^[[:space:]]*-[[:space:]]git:[[:space:]]+mattpocock/skills#[0-9a-f]{40}$' "$MANIFEST")"
  revision="${pin_line##*#}"

  [ -n "$pin_line" ]
  ! grep -Eq 'mattpocock/skills#(@latest|main|v[0-9])' "$MANIFEST"
  [ "$(grep -Fc "resolved_commit: $revision" "$LOCK")" -eq 1 ]
  grep -Fq 'content_hash: sha256:3cbee261b46e86642023fcda0530cd26a51b138da1f771c9a7bfb09ee8ea299b' "$LOCK"
  grep -Fq 'active_owner: mattpocock/skills' "$LOCK"
  ! grep -R -Eiq 'npx[[:space:]]+skills|enabledPlugins.*mattpocock|mattpocock.*enabledPlugins' \
    "$PROJECT_ROOT/private_dot_claude" "$PROJECT_ROOT/private_dot_config" 2>/dev/null
}

@test "managed-set update gate executes the ordered verification seam" {
  local candidate="$BATS_TEST_TMPDIR/candidate.yml"
  local candidate_revision=1111111111111111111111111111111111111111
  local phase_log="$BATS_TEST_TMPDIR/phases.log"

  sed "s/mattpocock\/skills#[0-9a-f]\{40\}/mattpocock\/skills#$candidate_revision/" \
    "$MANIFEST" >"$candidate"

  run env \
    PATH="$FAKE_BIN:$PATH" \
    MATTPOCOCK_GATE_LOG="$phase_log" \
    MATTPOCOCK_GATE_COMMAND_LOG="$COMMAND_LOG" \
    "$GATE" --source "$PROJECT_ROOT" --candidate-manifest "$candidate"

  [ "$status" -eq 0 ]
  [[ "$output" == *"PASS: Matt Pocock managed-set update gate completed for $candidate_revision"* ]]
  [ "$(cat "$phase_log")" = "$(printf '%s\n' lock-generation frozen-install audit skill-discovery workflow-contract-tests chezmoi-dry-run)" ]
  grep -Fq 'apm install --update --target claude,codex --https --trust-bin' "$COMMAND_LOG"
  grep -Fq 'apm install --frozen --target claude,codex --https --trust-bin' "$COMMAND_LOG"
  grep -Fq 'apm audit --ci' "$COMMAND_LOG"
  grep -Fq 'bats ' "$COMMAND_LOG"
  grep -Fq 'bats '"$PROJECT_ROOT/tests" "$COMMAND_LOG"
  grep -Fq 'chezmoi --source' "$COMMAND_LOG"
}

@test "managed-set update gate rejects frontmatter metadata in the body" {
  run env \
    PATH="$FAKE_BIN:$PATH" \
    MATT_GATE_INVALID_FRONTMATTER=1 \
    "$GATE" --source "$PROJECT_ROOT" --candidate-manifest "$MANIFEST"

  [ "$status" -ne 0 ]
  [[ "$output" == *"discovery target contains an invalid skill payload"* ]]
}

@test "managed-set update gate compares skill sets under UTF-8 collation" {
  locale -a | grep -Ei '^en_US\.utf-?8$' >/dev/null || skip "en_US UTF-8 locale が未導入"
  run env \
    LC_ALL=en_US.UTF-8 \
    PATH="$FAKE_BIN:$PATH" \
    MATTPOCOCK_GATE_COMMAND_LOG="$COMMAND_LOG" \
    "$GATE" --source "$PROJECT_ROOT" --candidate-manifest "$MANIFEST"

  [ "$status" -eq 0 ]
  [[ "$output" == *"PASS: Matt Pocock managed-set update gate completed"* ]]
}

@test "managed-set update gate rejects chezmoi dry-run content or symlink changes" {
  run env \
    PATH="$FAKE_BIN:$PATH" \
    MATTPOCOCK_GATE_COMMAND_LOG="$COMMAND_LOG" \
    MATT_GATE_MUTATE_CHEZMOI_FILE=1 \
    "$GATE" --source "$PROJECT_ROOT" --candidate-manifest "$MANIFEST"
  [ "$status" -ne 0 ]
  [[ "$output" == *"chezmoi dry-run changed the isolated HOME"* ]]

  run env \
    PATH="$FAKE_BIN:$PATH" \
    MATTPOCOCK_GATE_COMMAND_LOG="$COMMAND_LOG" \
    MATT_GATE_MUTATE_CHEZMOI_SYMLINK=1 \
    "$GATE" --source "$PROJECT_ROOT" --candidate-manifest "$MANIFEST"
  [ "$status" -ne 0 ]
  [[ "$output" == *"chezmoi dry-run changed the isolated HOME"* ]]
}

@test "managed-set update gate rejects an unpinned candidate" {
  local candidate="$BATS_TEST_TMPDIR/latest.yml"
  cp "$MANIFEST" "$candidate"
  sed -E 's/mattpocock\/skills#[0-9a-f]{40}/mattpocock\/skills#@latest/' \
    "$candidate" >"$candidate.rewritten"
  mv "$candidate.rewritten" "$candidate"

  run env PATH="$FAKE_BIN:$PATH" "$GATE" --source "$PROJECT_ROOT" --candidate-manifest "$candidate"

  [ "$status" -ne 0 ]
  [[ "$output" == *"exact 40-hex commit"* ]]
}

@test "managed-set update gate rejects native or universal ownership" {
  local candidate_source="$BATS_TEST_TMPDIR/native-source"
  mkdir -p "$candidate_source/private_dot_claude"
  cp "$MANIFEST" "$candidate_source/apm.yml"
  cp "$LOCK" "$candidate_source/apm.lock.yaml"
  cp "$CLEANUP" "$candidate_source/run_onchange_before_remove-orphan-claude-skills.sh.tmpl"
  printf '{\n  "enabledPlugins": [\n    "mattpocock@official"\n  ]\n}\n' >"$candidate_source/private_dot_claude/settings.json"

  run env PATH="$FAKE_BIN:$PATH" "$GATE" --source "$candidate_source" --candidate-manifest "$candidate_source/apm.yml"
  [ "$status" -ne 0 ]
  [[ "$output" == *"native Claude plugin or universal npx skills route"* ]]

  printf 'npx skills add mattpocock/skills\n' >"$candidate_source/private_dot_claude/settings.json"
  run env PATH="$FAKE_BIN:$PATH" "$GATE" --source "$candidate_source" --candidate-manifest "$candidate_source/apm.yml"
  [ "$status" -ne 0 ]
  [[ "$output" == *"native Claude plugin or universal npx skills route"* ]]
}

@test "managed-set update gate rejects non-Matt lock drift and frozen rewrites" {
  run env \
    PATH="$FAKE_BIN:$PATH" \
    MATT_GATE_MUTATE_NON_MATT=1 \
    "$GATE" --source "$PROJECT_ROOT" --candidate-manifest "$MANIFEST"
  [ "$status" -ne 0 ]
  [[ "$output" == *"non-Matt dependency fields"* ]]

  run env \
    PATH="$FAKE_BIN:$PATH" \
    MATT_GATE_MUTATE_FROZEN=1 \
    "$GATE" --source "$PROJECT_ROOT" --candidate-manifest "$MANIFEST"
  [ "$status" -ne 0 ]
  [[ "$output" == *"frozen install rewrote"* ]]
}

@test "managed-set update gate accepts Matt-owned deployment metadata changes" {
  run env \
    PATH="$FAKE_BIN:$PATH" \
    MATTPOCOCK_GATE_COMMAND_LOG="$COMMAND_LOG" \
    MATT_GATE_MUTATE_MATT_DEPLOYMENT=1 \
    "$GATE" --source "$PROJECT_ROOT" --candidate-manifest "$MANIFEST"

  [ "$status" -eq 0 ]
}

@test "managed-set update gate rejects legacy workflow invocation semantics" {
  run env \
    PATH="$FAKE_BIN:$PATH" \
    MATTPOCOCK_GATE_COMMAND_LOG="$COMMAND_LOG" \
    MATT_GATE_LEGACY_WORKFLOW=1 \
    "$GATE" --source "$PROJECT_ROOT" --candidate-manifest "$MANIFEST"

  [ "$status" -ne 0 ]
  [[ "$output" == *"candidate workflow payload"* ]]
}

@test "managed-set update gate rejects extra discovered skills" {
  run env \
    PATH="$FAKE_BIN:$PATH" \
    MATT_GATE_ADD_EXTRA=1 \
    "$GATE" --source "$PROJECT_ROOT" --candidate-manifest "$MANIFEST"
  [ "$status" -ne 0 ]
  [[ "$output" == *"exactly the generated lock target set"* ]]
}

@test "managed-set update gate rejects an aliased Matt skill" {
  run env \
    PATH="$FAKE_BIN:$PATH" \
    MATT_GATE_ALIAS_SKILL=1 \
    "$GATE" --source "$PROJECT_ROOT" --candidate-manifest "$MANIFEST"
  [ "$status" -ne 0 ]
  [[ "$output" == *"exact official Matt Pocock full set"* ]]
}

@test "managed-set update gate documents the cross-file contract" {
  [ -f "$ADR" ]
  [ -x "$GATE" ]
  grep -Fq '隔離 runtime' "$ADR"
  grep -Fq 'lock generation' "$ADR"
  grep -Fq 'apm install --update' "$ADR"
  grep -Fq 'apm install --frozen' "$ADR"
  grep -Fq 'apm audit --ci' "$ADR"
  grep -Fq 'skill discovery' "$ADR"
  grep -Fq 'workflow contract tests' "$ADR"
  grep -Fq 'chezmoi dry-run' "$ADR"
  grep -Fq 'rollback' "$ADR"
  grep -Fq '非 Matt' "$ADR"
  grep -Fq 'native lock adoption' "$ADR"
  grep -Fq '検証用lock' "$ADR"
  grep -Fq '@latest' "$ADR"
  grep -Fq '0042-mattpocock-managed-set-update-gate' "$RUNTIME"
}

@test "managed-set update gate rejects incomplete implement-spec, pr, and retro contracts" {
  local skill
  for skill in implement-spec pr retro; do
    run env PATH="$FAKE_BIN:$PATH" MATTPOCOCK_GATE_COMMAND_LOG="$COMMAND_LOG" \
      MATT_GATE_MISSING_STANDARD_WORKFLOW="$skill" \
      "$GATE" --source "$PROJECT_ROOT" --candidate-manifest "$MANIFEST"
    [ "$status" -ne 0 ]
    [[ "$output" == *"workflow payload violates the invocation contract"* ]]
  done
}
