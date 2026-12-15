#!/usr/bin/env bats

load 'test_helper'

setup() {
  local root="$BATS_TEST_DIRNAME/.."
  unset WSL_DISTRO_NAME
  export HOME="$BATS_TEST_TMPDIR/home"
  source_dir="$BATS_TEST_TMPDIR/source"
  mkdir -p "$HOME" "$source_dir"
  cp -R "$root/private_dot_gemini" "$root/.chezmoiignore" "$source_dir/"
  settings="$HOME/.gemini/antigravity-cli/settings.json"
  rule="$HOME/.gemini/config/rules/orca-wsl-direct.md"
  orca="$HOME/.orca/cli/bin/orca"
}

apply_gemini() {
  chezmoi --source "$source_dir" --destination "$HOME" --config /dev/null --config-format toml \
    --persistent-state "$BATS_TEST_TMPDIR/state" \
    --override-data "{\"chezmoi\":{\"os\":\"linux\",\"kernel\":{\"osrelease\":\"${1:-6.6-microsoft-standard-WSL2}\"}}}" apply
}

@test "WSL では Orca のコマンド名と直接実行ルールの絶対パスだけを許可する" {
  apply_gemini 6.6-Microsoft-standard
  jq -e --arg cli "$orca" '. == {permissions:{allow:["command(orca)", "command(\($cli))"]}}' "$settings"
  grep -Fxq 'trigger: always_on' "$rule"
  grep -Fq "$HOME/orca/workspaces/" "$rule"
  grep -Fq "$orca" "$rule"
}

@test "カーネル名に microsoft がなくても WSL2 を識別して Orca の両設定を配備する" {
  apply_gemini 6.6.87.2-wsl2
  [ -s "$settings" ]
  [ -s "$rule" ]
}

@test "カーネル名に識別子がなくても WSL_DISTRO_NAME があれば Orca の両設定を配備する" {
  WSL_DISTRO_NAME=Ubuntu apply_gemini 6.6-generic
  [ -s "$settings" ]
  [ -s "$rule" ]
}

@test "agy の既存設定と許可順を保ち、再配備で許可を重複させない" {
  mkdir -p "$(dirname "$settings")"
  echo '{"model":"test","permissions":{"allow":["command(git diff)","command(orca)"],"ask":["command(*)"],"deny":["command(sudo)"]}}' >"$settings"
  apply_gemini
  apply_gemini
  jq -e --arg cli "$orca" '. == {model:"test",permissions:{
    allow:["command(git diff)","command(orca)","command(\($cli))"],
    ask:["command(*)"],deny:["command(sudo)"]}}' "$settings"
}

@test "不正な許可リストは上書きしない" {
  mkdir -p "$(dirname "$settings")"
  echo '{"permissions":{"allow":false}}' >"$settings"
  run apply_gemini
  assert_failure
  [ "$(cat "$settings")" = '{"permissions":{"allow":false}}' ]
}

@test "WSL 以外の Linux には Orca の許可も直接実行ルールも配備しない" {
  apply_gemini 6.6-generic
  [ -f "$HOME/.gemini/AGENTS.md" ]
  [ ! -e "$settings" ]
  [ ! -e "$rule" ]
}
