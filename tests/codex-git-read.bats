#!/usr/bin/env bats

load test_helper

setup() {
  setup_test_env
  local source="$BATS_TEST_DIRNAME/.."
  export HOME="$BATS_TEST_TMPDIR/home"
  mkdir -p "$HOME/.config/bash"
  if [ -f "$source/private_dot_config/bash/codex-git-read.ts" ]; then
    cp "$source/private_dot_config/bash/codex-git-read.ts" "$HOME/.config/bash/"
  fi
  REGISTER="$source/private_dot_local/bin/executable_codex-git-read"
  primary="$BATS_TEST_TMPDIR/primary repo"
  worktree="$BATS_TEST_TMPDIR/worktree"
  git init -qb main "$primary"
  git -C "$primary" -c user.name=Fixture -c user.email=fixture@example.invalid \
    -c commit.gpgsign=false commit --allow-empty -qm fixture
  git -C "$primary" worktree add -qb linked "$worktree"
  config="$worktree/.codex/config.toml"
}

@test "registers the two metadata directories in dotfiles and removes only the registration" {
  mkdir "$worktree/.codex" "$worktree/child"
  printf '# Existing settings\nmodel = "fixture"\n' >"$config"
  cp "$config" "$BATS_TEST_TMPDIR/original"
  cd "$worktree/child"

  run "$REGISTER"
  assert_success
  local git_dir common_dir
  git_dir="$(git rev-parse --absolute-git-dir)"
  common_dir="$(git rev-parse --path-format=absolute --git-common-dir)"
  run python3 - "$config" "$git_dir" "$common_dir" <<'PY'
import sys
import tomllib

filename, git_dir, common_dir = sys.argv[1:]
with open(filename, "rb") as stream:
    config = tomllib.load(stream)
assert config == {
    "model": "fixture",
    "permissions": {
        "dotfiles": {"filesystem": {git_dir: {".": "read"}, common_dir: {".": "read"}}}
    },
}
PY
  assert_success

  cp "$config" "$BATS_TEST_TMPDIR/registered"
  run "$REGISTER"
  assert_success
  cmp "$config" "$BATS_TEST_TMPDIR/registered"
  printf '\n[features]\nhooks = false\n' >>"$config"
  printf '\n[features]\nhooks = false\n' >>"$BATS_TEST_TMPDIR/original"
  run "$REGISTER" --remove
  assert_success
  cmp "$config" "$BATS_TEST_TMPDIR/original"
}

@test "refuses a conflicting project policy without changing the configuration" {
  mkdir "$worktree/.codex"
  cd "$worktree"
  local common_dir
  common_dir="$(git rev-parse --path-format=absolute --git-common-dir)"
  printf '[permissions.dotfiles.filesystem]\n"%s" = "deny"\n' "$common_dir" >"$config"
  cp "$config" "$BATS_TEST_TMPDIR/original"

  run "$REGISTER"
  assert_failure
  assert_output --partial "既存の権限設定"
  cmp "$config" "$BATS_TEST_TMPDIR/original"
}

@test "replaces a legacy registration while retaining other project settings" {
  mkdir "$worktree/.codex"
  cd "$worktree"
  local git_dir common_dir profile directory
  git_dir="$(git rev-parse --absolute-git-dir)"
  common_dir="$(git rev-parse --path-format=absolute --git-common-dir)"
  cat >"$BATS_TEST_TMPDIR/original" <<'TOML'
model = "fixture"

[permissions.dotfiles.filesystem.":workspace_roots"]
"fixture-secret.txt" = "deny"
TOML
  cp "$BATS_TEST_TMPDIR/original" "$config"
  {
    printf '\n# BEGIN codex-git-read\n'
    for profile in dotfiles dotfiles-secure; do
      for directory in "$git_dir" "$common_dir"; do
        printf '[permissions."%s".filesystem."%s"]\n"." = "read"\n' "$profile" "$directory"
      done
    done
    printf '# END codex-git-read\n'
  } >>"$config"

  run "$REGISTER"
  assert_success
  run grep -F 'dotfiles-secure' "$config"
  assert_failure
  grep -Fq "[permissions.\"dotfiles\".filesystem.\"$git_dir\"]" "$config"
  grep -Fq "[permissions.\"dotfiles\".filesystem.\"$common_dir\"]" "$config"
  cp "$config" "$BATS_TEST_TMPDIR/migrated"
  run "$REGISTER"
  assert_success
  cmp "$config" "$BATS_TEST_TMPDIR/migrated"
  run "$REGISTER" --remove
  assert_success
  cmp "$config" "$BATS_TEST_TMPDIR/original"
}

@test "refuses a trailing-slash deny even when the same directory already has read" {
  mkdir "$worktree/.codex"
  cd "$worktree"
  local common_dir
  common_dir="$(git rev-parse --path-format=absolute --git-common-dir)"
  printf '[permissions.dotfiles.filesystem]\n"%s/" = "deny"\n' "$common_dir" >"$config"
  cp "$config" "$BATS_TEST_TMPDIR/original"

  run "$REGISTER"
  assert_failure
  assert_output --partial "既存の権限設定"
  cmp "$config" "$BATS_TEST_TMPDIR/original"

  printf '"%s" = "read"\n' "$common_dir" >>"$config"
  cp "$config" "$BATS_TEST_TMPDIR/original"
  run "$REGISTER"
  assert_failure
  assert_output --partial "既存の権限設定"
  cmp "$config" "$BATS_TEST_TMPDIR/original"
}

@test "retains existing trailing-slash reads without adding duplicate grants" {
  mkdir "$worktree/.codex"
  cd "$worktree"
  local git_dir common_dir
  git_dir="$(git rev-parse --absolute-git-dir)"
  common_dir="$(git rev-parse --path-format=absolute --git-common-dir)"
  printf '[permissions.dotfiles.filesystem]\n"%s/" = "read"\n"%s//" = "read"\n' \
    "$git_dir" "$common_dir" >"$config"
  cp "$config" "$BATS_TEST_TMPDIR/original"

  run "$REGISTER"
  assert_success
  run python3 - "$config" "$git_dir" "$common_dir" <<'PY'
import sys
import tomllib

filename, git_dir, common_dir = sys.argv[1:]
with open(filename, "rb") as stream:
    profiles = tomllib.load(stream)["permissions"]
assert profiles["dotfiles"]["filesystem"] == {git_dir + "/": "read", common_dir + "//": "read"}
assert set(profiles) == {"dotfiles"}
PY
  assert_success
  run "$REGISTER" --remove
  assert_success
  cmp "$config" "$BATS_TEST_TMPDIR/original"
}

@test "refuses a tracked configuration and a symlinked project directory" {
  mkdir "$worktree/.codex" "$BATS_TEST_TMPDIR/outside"
  printf 'model = "fixture"\n' >"$config"
  git -C "$worktree" add -f .codex/config.toml
  cd "$worktree"

  run "$REGISTER"
  assert_failure
  assert_output --partial "Git で追跡"
  [[ "$(cat "$config")" == 'model = "fixture"' ]]

  git rm --cached --force -- .codex/config.toml
  mv "$worktree/.codex" "$BATS_TEST_TMPDIR/original-config-dir"
  ln -s "$BATS_TEST_TMPDIR/outside" "$worktree/.codex"
  run "$REGISTER"
  assert_failure
  assert_output --partial ".codex"
  [ ! -e "$BATS_TEST_TMPDIR/outside/config.toml" ]
}

@test "refuses the primary checkout and a mismatched worktree pointer" {
  cd "$primary"
  run "$REGISTER"
  assert_failure
  assert_output --partial "linked worktree"
  [ ! -e "$primary/.codex" ]

  cd "$worktree"
  local pointer
  pointer="$(git rev-parse --absolute-git-dir)/gitdir"
  printf '%s/.git\n' "$primary" >"$pointer"
  run "$REGISTER"
  assert_failure
  assert_output --partial "linked worktree"
  [ ! -e "$worktree/.codex" ]
}

@test "preserves foreign grants even when they have registration markers" {
  mkdir "$worktree/.codex"
  local foreign="$BATS_TEST_TMPDIR/foreign"
  git init -qb foreign "$foreign"
  printf '\n# BEGIN codex-git-read\n[permissions."dotfiles".filesystem."%s"]\n"." = "read"\n# END codex-git-read\n' \
    "$foreign/.git" >"$config"
  cp "$config" "$BATS_TEST_TMPDIR/original"
  cd "$worktree"

  run "$REGISTER" --remove
  assert_failure
  assert_output --partial "管理ブロック"
  cmp "$config" "$BATS_TEST_TMPDIR/original"

  run "$REGISTER"
  assert_failure
  cmp "$config" "$BATS_TEST_TMPDIR/original"
}
