#!/usr/bin/env bats

setup() {
  PROJECT_ROOT="$(cd "$BATS_TEST_DIRNAME/.." && pwd)"
}

extract_lock_entry() {
  local lock="$1"
  local target_repo="$2"
  local target_name="$3"

  awk -v target_repo="$target_repo" -v target_name="$target_name" '
    /^- repo_url: / {
      if (selected) exit
      repo = $3
      block = $0 ORS
      next
    }
    { block = block $0 ORS }
    /^  name: / {
      if (repo == target_repo && $2 == target_name) selected = 1
    }
    END {
      if (selected) printf "%s", block
    }
  ' "$lock"
}

assert_lock_entry() {
  local lock="$1"
  local repo="$2"
  local name="$3"
  local commit="$4"
  local content_hash="$5"
  local entry

  entry="$(extract_lock_entry "$lock" "$repo" "$name")"

  [ -n "$entry" ]
  grep -Eq "^  resolved_commit: $commit$" <<<"$entry"
  grep -Fq "content_hash: $content_hash" <<<"$entry"
}

@test "APM selects validated Impeccable and retains specialist UI skills" {
  local manifest="$PROJECT_ROOT/apm.yml"

  grep -Fq 'pbakaus/impeccable/.agents/skills/impeccable#179c3919db60d1b097268e241c96cd198698a929' "$manifest"
  ! grep -Fq 'anthropics/skills/skills/frontend-design' "$manifest"

  local skill
  for skill in web-design-guidelines react-best-practices composition-patterns react-view-transitions shadcn remotion-best-practices modern-web-guidance; do
    grep -Fq "$skill" "$manifest"
  done
}

@test "APM lock materializes the validated Impeccable payload" {
  local lock="$PROJECT_ROOT/apm.lock.yaml"

  grep -Fq 'apm_version: 1.0.1' "$lock"
  grep -Fq 'repo_url: pbakaus/impeccable' "$lock"
  grep -Fq 'resolved_commit: 179c3919db60d1b097268e241c96cd198698a929' "$lock"
  grep -Fq 'content_hash: sha256:8ec5852cecd8259f904fd91a22e61345b0b13bfbf2909d7d49cfc82c51a23b77' "$lock"
  grep -Fq 'virtual_path: .agents/skills/impeccable' "$lock"
  grep -Fq '.agents/skills/impeccable/scripts/impeccable' "$lock"
  grep -Fq '.claude/skills/impeccable/scripts/impeccable' "$lock"
  ! grep -Fq 'virtual_path: skills/frontend-design' "$lock"
}

@test "APM pins the official Matt Pocock full set" {
  local manifest="$PROJECT_ROOT/apm.yml"
  local lock="$PROJECT_ROOT/apm.lock.yaml"
  local revision="6634aff3416b6cd9cc6ac825ab68349096ff35eb"
  local skill

  grep -Fq "mattpocock/skills#$revision" "$manifest"
  [ "$(grep -Fc "mattpocock/skills/skills/" "$manifest")" -eq 0 ]
  [ "$(grep -Fc "#$revision" "$manifest")" -eq 1 ]
  [ "$(grep -Fc "resolved_commit: $revision" "$lock")" -eq 1 ]
  grep -Fq 'name: mattpocock-skills' "$lock"
  assert_lock_entry "$lock" 'mattpocock/skills' 'mattpocock-skills' \
    "$revision" \
    'sha256:3cbee261b46e86642023fcda0530cd26a51b138da1f771c9a7bfb09ee8ea299b'
  for skill in \
    ask-matt diagnosing-bugs grill-with-docs triage improve-codebase-architecture \
    setup-matt-pocock-skills tdd to-spec to-tickets wayfinder implement implement-spec pr retro prototype \
    research domain-modeling codebase-design code-review \
    wizard grill-me grilling handoff teach to-questionnaire wait-what writing-for-agents; do
    grep -Fq "  - .agents/skills/$skill" "$lock"
    grep -Fq "  - .claude/skills/$skill" "$lock"
  done
  ! grep -Fq 'skills/resolving-merge-conflicts' "$lock"
  ! grep -Fq 'writing-great-skills' "$manifest"
  ! grep -Fq 'writing-great-skills' "$lock"
}

@test "APM advances validated selected payloads and floating revision-only updates" {
  local manifest="$PROJECT_ROOT/apm.yml"
  local lock="$PROJECT_ROOT/apm.lock.yaml"
  local manifest_pins
  local lock_refs
  local remotion_revision="2d814248b8204fd4ee081ec67a8d334f020a3b88"

  # floating の revision は形式を検査し、受け入れた payload は content hash で固定する。

  grep -Fq 'GoogleChrome/modern-web-guidance/skills/modern-web-guidance#f86bda736bdb4cf7391e097b74adb0c2c8b700d0' "$manifest"
  grep -Fq "remotion-dev/skills/skills/remotion-best-practices#$remotion_revision" "$manifest"
  ! grep -Fq 'stablyai/orca/skills/orca-cli' "$manifest"
  ! grep -Fq 'stablyai/orca/skills/orchestration' "$manifest"
  ! grep -Fq 'stablyai/orca/skills/orca-per-workspace-env' "$manifest"
  ! grep -Fq 'herdrdev/herdr/skills/herdr' "$manifest"
  ! grep -Fq 'repo_url: herdrdev/herdr' "$lock"
  ! grep -Fq 'virtual_path: skills/herdr' "$lock"
  ! grep -Eq '(^|[[:space:]])\.agents/skills/herdr($|[[:space:]])' "$lock"
  ! grep -Eq '(^|[[:space:]])\.claude/skills/herdr($|[[:space:]])' "$lock"
  ! grep -Fq 'anthropics/skills/skills/pdf#0a64e398ec6bb34a494f0c347e8ccae53a862f8e' "$manifest"
  ! grep -Fq 'shadcn-ui/ui/skills/shadcn#683a5a9b370acdb7785a0529434e6a3b8c7e0441' "$manifest"
  ! grep -Fq 'vercel-labs/skills/skills/find-skills#435076e78988e1e6ec40d00b0b1d76bdbbc5419a' "$manifest"
  ! grep -Fq 'stablyai/orca/skills/computer-use#9c01e09ecc9d3c1203968ace9945d16edfb35dd2' "$manifest"
  ! grep -Fq 'stablyai/orca/skills/orchestration#9c01e09ecc9d3c1203968ace9945d16edfb35dd2' "$manifest"

  assert_lock_entry "$lock" 'googlechrome/modern-web-guidance' 'modern-web-guidance' \
    'f86bda736bdb4cf7391e097b74adb0c2c8b700d0' \
    'sha256:8f54a7a3f89672ceb1ffa1a6646cb8b84ee893ed4a3dc37ae2a9e08b98da6c9f'
  assert_lock_entry "$lock" 'anthropics/skills' 'pdf' \
    '[0-9a-f]{40}' \
    'sha256:f8eb9632978f0cbb080ae2f4cc99d8e46b8b7b6cb4410d5ea72f81c7b2e34982'
  assert_lock_entry "$lock" 'anthropics/skills' 'skill-creator' \
    '[0-9a-f]{40}' \
    'sha256:412558e2d4103a965f8bd319273797a4787f1d4635c2b16f1df0d77d7e0680f4'
  assert_lock_entry "$lock" 'remotion-dev/skills' 'remotion-best-practices' \
    "$remotion_revision" \
    'sha256:78f79336fbd2dfca9ea8044d61fc31c0dd03e1761d8ba5684b5063004972c1f0'
  assert_lock_entry "$lock" 'shadcn-ui/ui' 'shadcn' \
    '[0-9a-f]{40}' \
    'sha256:3eb454d58a381f67e11901ad2aa73b73db74bf7ba7e8f4e8f5af7183202a5ddd'
  ! grep -Fq 'virtual_path: skills/computer-use' "$lock"
  ! grep -Fq 'virtual_path: skills/orca-cli' "$lock"
  ! grep -Fq 'virtual_path: skills/orchestration' "$lock"
  ! grep -Fq 'virtual_path: skills/orca-per-workspace-env' "$lock"
  ! grep -Fq 'repo_url: stablyai/orca' "$lock"
  manifest_pins="$(
    sed -nE 's/^[[:space:]]*-[[:space:]]+(git:[[:space:]]+)?([^#[:space:]]+)#([0-9a-f]{40})[[:space:]]*$/\2 \3/p' "$manifest" |
      awk '{
        count = split($1, parts, "/")
        repo = tolower(parts[1] "/" parts[2])
        path = ""
        for (i = 3; i <= count; i++) {
          path = path (path == "" ? "" : "/") parts[i]
        }
        print repo "|" path "|" $2
      }' |
      LC_ALL=C sort
  )"
  lock_refs="$(
    awk '
      function emit() {
        if (ref != "") print tolower(repo) "|" path "|" ref
      }
      /^- repo_url: / {
        emit()
        repo = $3
        path = ""
        ref = ""
        next
      }
      /^  virtual_path: / { path = $2; next }
      /^  resolved_ref: / { ref = $2; next }
      END { emit() }
    ' "$lock" | LC_ALL=C sort
  )"
  [ "$lock_refs" = "$manifest_pins" ]
  ! grep -Fq 'resolved_commit: 0a64e398ec6bb34a494f0c347e8ccae53a862f8e' "$lock"
  ! grep -Fq 'resolved_commit: 25be24cca34d06eed29a4779c3f48c4816aa812c' "$lock"
  # find-skills is unpinned; vercel-labs/skills main has since genuinely reached
  # 435076e7 (verified via `git ls-remote`), so it no longer denotes a rejected
  # candidate and is not asserted against here.
}

@test "APM locks stable Effect and React View Transition compatibility payloads" {
  local lock="$PROJECT_ROOT/apm.lock.yaml"
  local effect_entry
  local view_transition_entry

  effect_entry="$(extract_lock_entry "$lock" 'effect-ts/skills' 'effect-ts')"
  view_transition_entry="$(extract_lock_entry "$lock" 'vercel-labs/agent-skills' 'vercel-react-view-transitions')"

  grep -Eq '^  resolved_commit: [0-9a-f]{40}$' <<<"$effect_entry"
  grep -Fq '.agents/skills/effect-ts/SKILL.md: sha256:30acc24da779cb4e530732bc74cca172adb372f24f42f2d1af18370c27938bff' <<<"$effect_entry"
  grep -Fq '.claude/skills/effect-ts/SKILL.md: sha256:30acc24da779cb4e530732bc74cca172adb372f24f42f2d1af18370c27938bff' <<<"$effect_entry"
  grep -Fq 'content_hash: sha256:4bb52c734564e4871f1676bff36d625be08b7ce9bd4a80ca9a63e31ba94fac0f' <<<"$effect_entry"

  grep -Eq '^  resolved_commit: [0-9a-f]{40}$' <<<"$view_transition_entry"
  grep -Fq '.agents/skills/react-view-transitions/references/nextjs.md' <<<"$view_transition_entry"
  grep -Fq '.agents/skills/react-view-transitions/references/troubleshooting.md' <<<"$view_transition_entry"
  grep -Fq '.agents/skills/react-view-transitions/SKILL.md: sha256:1a7db5ba5ee3dfd31f213568f95e5c5d6d7bb37b3db2b56ca8ece53a4f1e472a' <<<"$view_transition_entry"
  grep -Fq '.claude/skills/react-view-transitions/SKILL.md: sha256:1a7db5ba5ee3dfd31f213568f95e5c5d6d7bb37b3db2b56ca8ece53a4f1e472a' <<<"$view_transition_entry"
  grep -Fq 'content_hash: sha256:ed1292fb024b2ecb534e5f7e842e7299f43770c9189f116bdfe2c48bed489136' <<<"$view_transition_entry"
}

@test "APM lock trusts bin/ files only from the reviewed archify skills" {
  # --trust-bin は全依存に効くので、新しい bin/ の持ち主はレビューしてから追加する。
  run grep -E '^  - \.(agents|claude)/skills/[^/]+/(.*/)?bin/' "$PROJECT_ROOT/apm.lock.yaml"
  [ "$status" -eq 0 ]
  ! grep -vE '/skills/(archify|archify-pr)/' <<<"$output"
}

@test "APM runtime deploy targets remain git-ignored" {
  grep -q '^/\.agents/$' "$PROJECT_ROOT/.gitignore"
  grep -q '^/\.claude/agents/$' "$PROJECT_ROOT/.gitignore"
  grep -q '^/\.claude/commands/$' "$PROJECT_ROOT/.gitignore"
  grep -q '^/\.claude/hooks/$' "$PROJECT_ROOT/.gitignore"
  grep -q '^/\.claude/skills/$' "$PROJECT_ROOT/.gitignore"
  grep -q '^/\.claude/apm-hooks\.json$' "$PROJECT_ROOT/.gitignore"
}

@test "APM install reproduces the lock generation layout from HOME" {
  local script="$PROJECT_ROOT/run_onchange_after_apm-install.sh.tmpl"

  grep -q '^cd "\$HOME"$' "$script"
  grep -q '^apm install --frozen --target claude,codex --https --trust-bin$' "$script"
  ! grep -q 'APM_LEGACY_SKILL_PATHS=1' "$script"
}

@test "APM targets do not add a duplicate explicit agent-skills target" {
  ! grep -q '^  - agent-skills$' "$PROJECT_ROOT/apm.yml"
}

@test "repo-local Claude skill deploy target is absent" {
  [ ! -e "$PROJECT_ROOT/.claude/skills" ]
}

@test "repo-local Agent skill deploy target is absent" {
  local target="$PROJECT_ROOT/.agents"

  if [ -e "$target" ] && findmnt -T "$target" -n >/dev/null 2>&1; then
    skip "$target is mounted by the current agent runtime"
  fi

  [ ! -e "$target" ]
}

prepare_lock_generation() {
  GENERATOR="$PROJECT_ROOT/scripts/generate-apm-lock.sh"
  GENERATION_LOG="$BATS_TEST_TMPDIR/generation.log"
  GENERATION_BIN="$BATS_TEST_TMPDIR/bin"
  mkdir -p "$GENERATION_BIN" "$BATS_TEST_TMPDIR/runtime"
  if [[ ${1:-} != real-nix ]]; then
    cat >"$GENERATION_BIN/nix" <<'EOF'
#!/usr/bin/env bash
printf '%s' "${APM_TEST_SNAPSHOT_VERSION-1.0.1}"
exit "${APM_TEST_NIX_STATUS:-0}"
EOF
  fi
  cat >"$GENERATION_BIN/apm" <<'EOF'
#!/usr/bin/env bash
if [[ "$*" == --version ]]; then
  [[ -z ${PYTHONPATH:-} ]] || { printf 'Agent Package Manager (APM) CLI version 0.33.0\n'; exit 0; }
  printf '%s\n' "${APM_TEST_CLI_OUTPUT-Agent Package Manager (APM) CLI version 1.0.1}"
  exit "${APM_TEST_CLI_STATUS:-0}"
fi
printf '%s\n' "$*" >>"$APM_TEST_LOG"
printf '%s\n' "${APM_TEST_LOCK-apm_version: 1.0.1}" >apm.lock.yaml
EOF
  chmod +x "$GENERATION_BIN"/*
  cd "$BATS_TEST_TMPDIR/runtime"
  printf 'name: candidate\n' >apm.yml
  export APM_TEST_LOG="$GENERATION_LOG"
  export PATH="$GENERATION_BIN:$PATH"
}

@test "APM candidate generation validates a new lock independently of the old lock version" {
  prepare_lock_generation
  printf 'apm_version: 0.32.0\n' >apm.lock.yaml

  run "$GENERATOR" "$PROJECT_ROOT"

  [ "$status" -eq 0 ]
  [ "$(cat apm.lock.yaml)" = 'apm_version: 1.0.1' ]
  [ "$(cat "$GENERATION_LOG")" = 'install --target claude,codex --https --trust-bin' ]
}

@test "APM candidate generation ignores an inherited PYTHONPATH that would load a stale apm_cli" {
  prepare_lock_generation

  run env PYTHONPATH=/stale "$GENERATOR" "$PROJECT_ROOT"

  [ "$status" -eq 0 ]
}

@test "APM candidate generation rejects existing deployment paths without changing the lock" {
  prepare_lock_generation
  local runtime="$PWD" path kind
  for path in .agents/skills .claude/skills; do
    for kind in populated empty file symlink; do
      mkdir -p "$runtime/$path-$kind"
      cd "$runtime/$path-$kind"
      printf 'name: candidate\n' >apm.yml
      printf 'apm_version: 0.32.0\n' >apm.lock.yaml
      mkdir -p "$(dirname "$path")"
      case "$kind" in
      populated)
        mkdir -p "$path"
        printf 'retained skill\n' >"$path/SKILL.md"
        ;;
      empty) mkdir -p "$path" ;;
      file) printf 'retained path\n' >"$path" ;;
      symlink) ln -s missing-deployment "$path" ;;
      esac

      run "$GENERATOR" "$PROJECT_ROOT"

      [ "$status" -ne 0 ]
      [[ "$output" == *"$path"* ]]
      [ ! -e "$GENERATION_LOG" ]
      [ "$(cat apm.lock.yaml)" = 'apm_version: 0.32.0' ]
    done
  done
  for path in .agents .claude; do
    mkdir -p "$runtime/parent-$path/external"
    cd "$runtime/parent-$path"
    printf 'name: candidate\n' >apm.yml
    printf 'apm_version: 0.32.0\n' >apm.lock.yaml
    ln -s external "$path"

    run "$GENERATOR" "$PROJECT_ROOT"

    [ "$status" -ne 0 ]
    [[ "$output" == *"$path"* ]]
    [ ! -e "$GENERATION_LOG" ]
    [ ! -e external/skills ]
    [ "$(cat apm.lock.yaml)" = 'apm_version: 0.32.0' ]
  done
}

@test "APM candidate generation rejects missing, malformed, and incorrect CLI versions before install" {
  prepare_lock_generation
  local banner
  for banner in '' '1.0.1' 'Agent Package Manager (APM) CLI version 0.32.0'; do
    run env APM_TEST_CLI_OUTPUT="$banner" "$GENERATOR" "$PROJECT_ROOT"
    [ "$status" -ne 0 ]
    [[ "$output" == *'APM CLI'* ]]
    [ ! -e "$GENERATION_LOG" ]
  done

  run env APM_TEST_CLI_STATUS=1 "$GENERATOR" "$PROJECT_ROOT"
  [ "$status" -ne 0 ]
  [ ! -e "$GENERATION_LOG" ]
}

@test "APM candidate generation rejects unknown snapshot metadata before install" {
  prepare_lock_generation
  local version
  for version in '' unknown; do
    run env APM_TEST_SNAPSHOT_VERSION="$version" "$GENERATOR" "$PROJECT_ROOT"
    [ "$status" -ne 0 ]
    [[ "$output" == *'Nix snapshot'* ]]
    [ ! -e "$GENERATION_LOG" ]
  done

  run env APM_TEST_NIX_STATUS=1 "$GENERATOR" "$PROJECT_ROOT"
  [ "$status" -ne 0 ]
  [ ! -e "$GENERATION_LOG" ]
}

@test "APM candidate generation rejects missing, malformed, duplicate, and incorrect lock versions" {
  prepare_lock_generation
  local lock
  for lock in 'lockfile_version: 1' 'apm_version: unknown' 'apm_version: 0.32.0' \
    $'apm_version: 1.0.1\napm_version: 1.0.1'; do
    run env APM_TEST_LOCK="$lock" "$GENERATOR" "$PROJECT_ROOT"
    [ "$status" -ne 0 ]
    [[ "$output" == *'生成lockのAPM版'* ]]
    [ "$(cat apm.lock.yaml)" = "$lock" ]
  done
}

@test "APM candidate generation obtains the expected version from the selected Nix package" {
  prepare_lock_generation real-nix

  run "$GENERATOR" "$PROJECT_ROOT"

  [ "$status" -eq 0 ]
  [ "$(cat "$GENERATION_LOG")" = 'install --target claude,codex --https --trust-bin' ]
}

@test "APM candidate generation rejects a runtime inside the source before install" {
  prepare_lock_generation
  local source="$BATS_TEST_TMPDIR/source"
  mkdir -p "$source/runtime"
  cd "$source/runtime"
  printf 'name: candidate\n' >apm.yml

  run "$GENERATOR" "$source"

  [ "$status" -ne 0 ]
  [ ! -e "$GENERATION_LOG" ]
}
