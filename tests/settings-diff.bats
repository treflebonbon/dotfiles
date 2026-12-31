#!/usr/bin/env bats

setup() {
  PROJECT_ROOT="$(cd "$BATS_TEST_DIRNAME/.." && pwd)"
  export HOME="$BATS_TEST_TMPDIR/home"
  mkdir -p "$HOME"
  LIVE="$BATS_TEST_TMPDIR/live.json"
  ORCA='if [ -n "$ORCA_HOOK" ]; then bash "$HOME/.orca/agent-hooks/claude-hook.sh"; fi'
  chezmoi --source "$PROJECT_ROOT" execute-template \
    <"$PROJECT_ROOT/private_dot_claude/settings.json.tmpl" >"$LIVE"
}

@test "settings-diff ignores key order and formatting" {
  jq -c 'to_entries | reverse | from_entries' "$LIVE" >"$LIVE.min"
  run "$PROJECT_ROOT/scripts/settings-diff.sh" "$LIVE.min"
  [ "$status" -eq 0 ]
}

@test "settings-diff ignores hooks that Orca registers" {
  deploy_fixture
  jq --arg cmd "$ORCA" '.hooks.UserPromptSubmit += [{"hooks":[{"type":"command","command":$cmd,"timeout":5}]}]' "$LIVE" >"$LIVE.orca"
  run "$src/scripts/settings-diff.sh" "$LIVE.orca"
  [ "$status" -eq 0 ]
}

@test "Orca に似た名前の別コマンドや混在するグループを隠さない" {
  deploy_fixture
  jq --arg cmd "$ORCA" '.hooks.Stop += [
    {"hooks":[{"type":"command","command":"orca-notify"}]},
    {"hooks":[{"type":"command","command":$cmd,"timeout":5},{"type":"command","command":"echo extra"}]}
  ] | .hooks.UserPromptSubmit = [{"hooks":[{"type":"command","command":($cmd + "; echo custom"),"timeout":5}]}]' "$LIVE" >"$LIVE.other"
  run "$src/scripts/settings-diff.sh" "$LIVE.other"
  [ "$status" -eq 1 ]
  [[ "$output" == *"echo custom"* ]]
  [[ "$output" == *"orca-notify"* && "$output" == *"echo extra"* ]]
}

deploy_fixture() {
  src="$BATS_TEST_TMPDIR/source"
  mkdir -p "$src/private_dot_claude" "$src/private_dot_config/nix-devshell"
  cp "$PROJECT_ROOT/private_dot_claude/settings.json.tmpl" "$src/private_dot_claude/"
  cp "$PROJECT_ROOT/private_dot_config/nix-devshell/skills-plugin.json" "$src/private_dot_config/nix-devshell/"
  mkdir -p "$src/scripts" "$src/.chezmoitemplates"
  cp "$PROJECT_ROOT/scripts/settings-diff.sh" "$src/scripts/"
  # 実機のコマンドを保存せず、テスト用の登録だけを許可する。
  jq -n --arg cmd "$ORCA" '
    {hooks:[{type:"command",command:$cmd,timeout:5}]} as $group
    | {UserPromptSubmit:$group, Stop:($group | .hooks[0].async = true), PermissionRequest:($group + {matcher:"*"})}' |
    chezmoi execute-template --with-stdin \
      '{{ $known := dict }}{{ range $event, $group := mustFromJson .chezmoi.stdin }}{{ $_ := set $known $event (mustToJson $group | sha256sum) }}{{ end }}{{ mustToJson $known }}' \
      >"$src/.chezmoitemplates/claude-orca-hooks.json"
  CM=(chezmoi --no-tty --source "$src" --destination "$HOME" --persistent-state "$BATS_TEST_TMPDIR/state")
  settings="$HOME/.claude/settings.json"
  "${CM[@]}" apply --parent-dirs "$settings"
  cmp "$LIVE" "$settings"
}

@test "Orca の登録、解除、再登録は整形を含めて差分なしで、管理設定の更新後もフックを保持する" {
  deploy_fixture
  jq -c --arg cmd "$ORCA" '
    .hooks.Stop += [{"hooks":[{"type":"command","command":$cmd,"timeout":5,"async":true}]}]
    | .hooks.PermissionRequest = [{"matcher":"*","hooks":[{"type":"command","command":$cmd,"timeout":5}]}]
    | to_entries | reverse | from_entries' "$LIVE" >"$LIVE.orca"
  for file in "$LIVE.orca" "$LIVE" "$LIVE.orca"; do
    cp "$file" "$settings"
    run "${CM[@]}" status "$settings"
    [ "$status" -eq 0 ]
    [ -z "$output" ]
    run "${CM[@]}" diff "$settings"
    [ "$status" -eq 0 ]
    [ -z "$output" ]
    "${CM[@]}" verify "$settings"
    "${CM[@]}" apply "$settings"
    cmp "$file" "$settings"
  done

  local source="$src/private_dot_claude/settings.json.tmpl"
  sed 's/"editorMode": "normal"/"editorMode": "vim"/' "$source" >"$source.next"
  mv "$source.next" "$source"
  run "${CM[@]}" verify "$settings"
  [ "$status" -eq 1 ]
  printf 'overwrite\n' | "${CM[@]}" apply "$settings"
  diff -u <(jq -S '.editorMode = "vim"' "$LIVE.orca") <(jq -S . "$settings")
  "${CM[@]}" verify "$settings"
}

@test "権限の変更を検出し、ローカル設定の無断上書きと不正 JSON の反映を防ぐ" {
  deploy_fixture
  chmod 600 "$settings"
  run "${CM[@]}" verify "$settings"
  [ "$status" -eq 1 ]
  chmod 644 "$settings"
  jq '.permissions.allow += ["Bash(local-only)"]' "$LIVE" >"$settings"
  run "${CM[@]}" apply "$settings" </dev/null
  [ "$status" -ne 0 ]
  jq -e '.permissions.allow | index("Bash(local-only)") != null' "$settings"
  printf '{bad' >"$settings"
  run "${CM[@]}" cat "$settings"
  [ "$status" -ne 0 ]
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

@test "比較と配備の両方で設定のシンボリックリンクを拒否する" {
  deploy_fixture
  mv "$settings" "$settings.original"
  ln -s "$settings.original" "$settings"
  run "$PROJECT_ROOT/scripts/settings-diff.sh" "$settings"
  [ "$status" -eq 2 ]
  run "${CM[@]}" cat "$settings"
  [ "$status" -ne 0 ]
  [[ "$output" == *"通常ファイル"* ]]
}

@test "照合に合わない Orca の hook がある間は配備を止め、実機の設定を変えない" {
  deploy_fixture
  local known="$BATS_TEST_TMPDIR/known.json" change
  jq --arg cmd "$ORCA" '.hooks.Stop += [{"hooks":[{"type":"command","command":$cmd,"timeout":5,"async":true}]}]' "$LIVE" >"$known"
  for change in \
    '.hooks.Stop[-1].hooks[0].command += "; echo updated"' \
    '.hooks.Stop[-1].hooks += [{"type":"command","command":"echo extra"}]' \
    '.hooks.Stop += [{"hooks":[{"type":"command","command":"echo other"}]}]' \
    '.hooks.NewEvent = [.hooks.Stop[-1]]' \
    '.hooks.Stop[-1].hooks = [{"type":"command","command":"/bin/sh","args":["/x/.orca/hook.sh"]}]' \
    '.hooks.Stop[-1].hooks = [{"type":"http","url":"http://127.0.0.1/orca"}]'; do
    jq "$change" "$known" >"$settings"
    cp "$settings" "$BATS_TEST_TMPDIR/changed.json"
    run "${CM[@]}" apply --force "$settings"
    [ "$status" -ne 0 ]
    [[ "$output" == *"Orca の hook"* ]]
    cmp "$BATS_TEST_TMPDIR/changed.json" "$settings"
    # 何が違うかは、比較の script で引き続き見られる。
    run "$src/scripts/settings-diff.sh" "$settings"
    [ "$status" -eq 1 ]
  done
}
