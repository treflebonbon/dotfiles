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

  grep -Fq 'apm_version: 0.35.0' "$lock"
  grep -Fq 'repo_url: pbakaus/impeccable' "$lock"
  grep -Fq 'resolved_commit: 179c3919db60d1b097268e241c96cd198698a929' "$lock"
  grep -Fq 'content_hash: sha256:36c8dfaf6b061661b51f6cd4bc692156ba83e2261e672342aa6e19960c407b2a' "$lock"
  grep -Fq 'virtual_path: .agents/skills/impeccable' "$lock"
  grep -Fq '.agents/skills/impeccable/scripts/impeccable' "$lock"
  grep -Fq '.claude/skills/impeccable/scripts/impeccable' "$lock"
  ! grep -Fq 'virtual_path: skills/frontend-design' "$lock"
}

@test "APM pins the official Matt Pocock full set" {
  local manifest="$PROJECT_ROOT/apm.yml"
  local lock="$PROJECT_ROOT/apm.lock.yaml"
  local revision="de544d8daf3a6da0c6e55fee8b0c136bef0b1b8e"
  local skill

  grep -Fq "mattpocock/skills#$revision" "$manifest"
  [ "$(grep -Fc "mattpocock/skills/skills/" "$manifest")" -eq 0 ]
  [ "$(grep -Fc "#$revision" "$manifest")" -eq 1 ]
  [ "$(grep -Fc "resolved_commit: $revision" "$lock")" -eq 1 ]
  grep -Fq 'name: mattpocock-skills' "$lock"
  assert_lock_entry "$lock" 'mattpocock/skills' 'mattpocock-skills' \
    "$revision" \
    'sha256:5fae64e58e0bbd215fc2de3c4f21927286fe655558e805ff9a66efebfc4c1169'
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

  # floating の revision は形式を検査し、受け入れた payload は content hash で固定する。

  grep -Fq 'GoogleChrome/modern-web-guidance/skills/modern-web-guidance#2b4aa13a72dd47cd135b06ce5abfccd92e19b24f' "$manifest"
  grep -Fq 'remotion-dev/skills/skills/remotion-best-practices#a3f4098a2afd0e13f6a6f8c8760e275f75457ea9' "$manifest"
  grep -Fq 'stablyai/orca/skills/orca-cli#ed149abb125c1c3a5c8d1a9bb94e325054eeb9d0' "$manifest"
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
    '2b4aa13a72dd47cd135b06ce5abfccd92e19b24f' \
    'sha256:f7cddafe7598139720c16559377396aa2ab2f2784fb7cf53a642df86302072d9'
  assert_lock_entry "$lock" 'anthropics/skills' 'pdf' \
    '[0-9a-f]{40}' \
    'sha256:497a959da9488ad7e05ca032c4c36db183cde6548c9c0014d87137827d30f2e5'
  assert_lock_entry "$lock" 'anthropics/skills' 'skill-creator' \
    '[0-9a-f]{40}' \
    'sha256:b2bfe91d69ca99994c0566baede889e7d2b9bb8791c6b6106c5d387392f717f6'
  assert_lock_entry "$lock" 'remotion-dev/skills' 'remotion-best-practices' \
    'a3f4098a2afd0e13f6a6f8c8760e275f75457ea9' \
    'sha256:341beeb604f151237625f5ab8089aa339ffc68e25ef5aa52786181d4c0de7490'
  assert_lock_entry "$lock" 'shadcn-ui/ui' 'shadcn' \
    '[0-9a-f]{40}' \
    'sha256:e976181d1ffe560455eb3c7bd83cec5f111a23b32128c20718fd0db6e071fb2d'
  ! grep -Fq 'virtual_path: skills/computer-use' "$lock"
  assert_lock_entry "$lock" 'stablyai/orca' 'orca-cli' \
    'ed149abb125c1c3a5c8d1a9bb94e325054eeb9d0' \
    'sha256:7937f8f508206f9e962e1fdf1dd32efc368026a784674098ca3b7bd3d19f396a'
  assert_lock_entry "$lock" 'stablyai/orca' 'orchestration' \
    '[0-9a-f]{40}' \
    'sha256:bc20668ce7a7898bba95927840711d408836b30825da959c1155d5d547bbc9ca'
  assert_lock_entry "$lock" 'stablyai/orca' 'orca-per-workspace-env' \
    '[0-9a-f]{40}' \
    'sha256:594b8efb0d31fd2b76f97fffb41dc83271f5327ea88a176de96ccf960121bab3'
  manifest_pins="$(
    sed -nE 's/^[[:space:]]*-[[:space:]]+([^#[:space:]]+)#([0-9a-f]{40})[[:space:]]*$/\1 \2/p' "$manifest" |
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
  grep -Fq 'content_hash: sha256:cb225ba5dda169883dfee680fba6c570c89245ba19242a9bc5c3f2ac8218a55f' <<<"$effect_entry"

  grep -Eq '^  resolved_commit: [0-9a-f]{40}$' <<<"$view_transition_entry"
  grep -Fq '.agents/skills/react-view-transitions/references/nextjs.md' <<<"$view_transition_entry"
  grep -Fq '.agents/skills/react-view-transitions/references/troubleshooting.md' <<<"$view_transition_entry"
  grep -Fq '.agents/skills/react-view-transitions/SKILL.md: sha256:693acbddd1d2dcf774286867efbc9a5c09dce2da6f21f8e12618187a92f2106a' <<<"$view_transition_entry"
  grep -Fq '.claude/skills/react-view-transitions/SKILL.md: sha256:693acbddd1d2dcf774286867efbc9a5c09dce2da6f21f8e12618187a92f2106a' <<<"$view_transition_entry"
  grep -Fq 'content_hash: sha256:ead0425aadb0b73f1d11ef77204d0d12491a5d6c03debb52366e4c289f46a8e2' <<<"$view_transition_entry"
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
  grep -q '^apm install --frozen --target claude,codex --https$' "$script"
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
printf '%s' "${APM_TEST_SNAPSHOT_VERSION-0.35.0}"
exit "${APM_TEST_NIX_STATUS:-0}"
EOF
  fi
  cat >"$GENERATION_BIN/apm" <<'EOF'
#!/usr/bin/env bash
if [[ "$*" == --version ]]; then
  [[ -z ${PYTHONPATH:-} ]] || { printf 'Agent Package Manager (APM) CLI version 0.33.0\n'; exit 0; }
  printf '%s\n' "${APM_TEST_CLI_OUTPUT-Agent Package Manager (APM) CLI version 0.35.0}"
  exit "${APM_TEST_CLI_STATUS:-0}"
fi
printf '%s\n' "$*" >>"$APM_TEST_LOG"
printf '%s\n' "${APM_TEST_LOCK-apm_version: 0.35.0}" >apm.lock.yaml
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
  [ "$(cat apm.lock.yaml)" = 'apm_version: 0.35.0' ]
  [ "$(cat "$GENERATION_LOG")" = 'install --target claude,codex --https' ]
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
  for banner in '' '0.35.0' 'Agent Package Manager (APM) CLI version 0.32.0'; do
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
    $'apm_version: 0.35.0\napm_version: 0.35.0'; do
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
  [ "$(cat "$GENERATION_LOG")" = 'install --target claude,codex --https' ]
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
