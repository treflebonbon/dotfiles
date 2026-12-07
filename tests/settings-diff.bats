#!/usr/bin/env bats

setup() {
  PROJECT_ROOT="$(cd "$BATS_TEST_DIRNAME/.." && pwd)"
  export HOME="$BATS_TEST_TMPDIR/home"
  mkdir -p "$HOME"
  LIVE="$BATS_TEST_TMPDIR/live.json"
  chezmoi --source "$PROJECT_ROOT" execute-template \
    <"$PROJECT_ROOT/private_dot_claude/settings.json.tmpl" >"$LIVE"
}

@test "settings-diff ignores key order and formatting" {
  jq -c 'to_entries | reverse | from_entries' "$LIVE" >"$LIVE.min"
  run "$PROJECT_ROOT/scripts/settings-diff.sh" "$LIVE.min"
  [ "$status" -eq 0 ]
}

@test "settings-diff ignores hooks that Orca registers" {
  jq '.hooks.UserPromptSubmit += [{"hooks":[{"type":"command","command":"/home/u/.orca/agent-hooks/claude-hook.sh"}]}]
      | .hooks.Stop[0].hooks += [{"type":"command","command":"orca-notify"}]' "$LIVE" >"$LIVE.orca"
  run "$PROJECT_ROOT/scripts/settings-diff.sh" "$LIVE.orca"
  [ "$status" -eq 0 ]
}

@test "settings-diff reports a permission only the live file has" {
  jq '.permissions.allow += ["Bash(live-only-rule *)"]' "$LIVE" >"$LIVE.extra"
  run "$PROJECT_ROOT/scripts/settings-diff.sh" "$LIVE.extra"
  [ "$status" -eq 1 ]
  [[ "$output" == *'+      "Bash(live-only-rule *)"'* ]]
}

@test "settings-diff reports a non-Orca hook that differs" {
  jq '.hooks.Stop[0].hooks += [{"type":"command","command":"echo extra"}]' "$LIVE" >"$LIVE.hook"
  run "$PROJECT_ROOT/scripts/settings-diff.sh" "$LIVE.hook"
  [ "$status" -eq 1 ]
  [[ "$output" == *'echo extra'* ]]
}

@test "settings-diff exits 2 when the live file cannot be normalized" {
  printf '{}\nnot json\n' >"$LIVE.bad"
  run "$PROJECT_ROOT/scripts/settings-diff.sh" "$LIVE.bad"
  [ "$status" -eq 2 ]
}

@test "settings-diff exits 2 when the live file is missing" {
  run "$PROJECT_ROOT/scripts/settings-diff.sh" "$BATS_TEST_TMPDIR/absent.json"
  [ "$status" -eq 2 ]
}
