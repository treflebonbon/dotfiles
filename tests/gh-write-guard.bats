#!/usr/bin/env bats

bats_require_minimum_version 1.5.0

setup() {
  PROJECT_ROOT="$(cd "$BATS_TEST_DIRNAME/.." && pwd)"
  HOOK="$PROJECT_ROOT/private_dot_local/bin/executable_gh-write-guard"
  export HOME="$BATS_TEST_TMPDIR/home"
  unset GH_REPO GH_HOST GH_CONFIG_DIR
  mkdir -p "$HOME/.config"
  printf '%s\n' '# owner dir' 'my-account gh-personal' 'my-org gh' >"$HOME/.config/gh-owners"
  git init -q "$BATS_TEST_TMPDIR/own"
  git -C "$BATS_TEST_TMPDIR/own" remote add origin https://github.com/my-org/app.git
  git init -q "$BATS_TEST_TMPDIR/fork"
  git -C "$BATS_TEST_TMPDIR/fork" remote add origin https://github.com/my-account/app
  git -C "$BATS_TEST_TMPDIR/fork" remote add upstream https://github.com/upstream/app
  git init -q "$BATS_TEST_TMPDIR/none"
  git init -q "$BATS_TEST_TMPDIR/outside"
  git -C "$BATS_TEST_TMPDIR/outside" remote add origin https://github.com/stranger/app
}

@test "表にある所有者への書込みと参照は通し、それ以外と宛先不明は拒否する" {
  run -0 python3 -I "$PROJECT_ROOT/tests/helpers/gh-write-guard-cases.py" "$HOOK" "$BATS_TEST_TMPDIR"
}

@test "対応表がなければ何もしない" {
  rm "$HOME/.config/gh-owners"
  run -0 "$HOOK" <<<'{"tool_input":{"command":"gh issue create --repo someone/app -t t"}}'
  [ -z "$output" ]
}

@test "読めない入力は拒否する" {
  run -0 "$HOOK" <<<'not json'
  [[ "$output" == *'"permissionDecision": "deny"'* ]]
}
