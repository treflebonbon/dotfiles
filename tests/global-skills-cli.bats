#!/usr/bin/env bats

load global-cli-helper

setup() {
  PROJECT_ROOT="$(cd "$BATS_TEST_DIRNAME/.." && pwd)"
  CLI_BIN="$BATS_TEST_TMPDIR/global-cli-bin"
  mkdir -p "$CLI_BIN"
  local name
  for name in git-push-topic git-push-reviewed gh-review-thread orca-send codex-reviewer; do
    render_global_cli "$name" "$CLI_BIN/$name"
  done
  TEST_HOME="$BATS_TEST_TMPDIR/home"
  mkdir -p "$TEST_HOME/.local/bin"
  cat >"$TEST_HOME/.local/bin/sync-skills-plugin" <<'PY'
#!/usr/bin/env python3
import os
import sys


def verify_fixed_source():
    return {"source": os.environ["FIXED_SOURCE"]}


if __name__ == "__main__":
    with open(os.environ["DISPATCH_LOG"], "w", encoding="utf-8") as dispatch:
        dispatch.write("\n".join(sys.argv[1:]) + "\n")
PY
  chmod +x "$TEST_HOME/.local/bin/sync-skills-plugin"
  cp "$PROJECT_ROOT/private_dot_local/bin/executable_devshell-env" "$TEST_HOME/.local/bin/devshell-env"
  mkdir -p "$TEST_HOME/.local/share"
  cp -R "$PROJECT_ROOT/private_dot_local/share/devshell-env" "$TEST_HOME/.local/share/devshell-env"
  cp "$PROJECT_ROOT/private_dot_local/bin/executable_codex-worktree" "$TEST_HOME/.local/bin/codex-worktree"
  export DISPATCH_LOG="$BATS_TEST_TMPDIR/dispatch.log"
}

assert_dispatch() {
  local name="$1"
  shift
  local entry="$CLI_BIN/$name"
  local expected="$BATS_TEST_TMPDIR/expected.log"
  run env HOME="$TEST_HOME" DISPATCH_LOG="$DISPATCH_LOG" "$entry" "$@"
  [ "$status" -eq 0 ]
  printf '%s\n' --run-cli "$name" -- "$@" >"$expected"
  cmp "$expected" "$DISPATCH_LOG"
}

@test "git-push-topic dispatches through the verified public CLI" {
  assert_dispatch git-push-topic --probe "topic with spaces"
}

@test "git-push-reviewed keeps its regular entrypoint name for the public basename branch" {
  local entry="$CLI_BIN/git-push-reviewed"
  [ -f "$entry" ]
  [ ! -L "$entry" ]
  assert_dispatch git-push-reviewed --probe
}

@test "gh-review-thread dispatches through the verified public CLI" {
  assert_dispatch gh-review-thread --repo owner/repo --pr 42
}

@test "orca-send dispatches through the verified public CLI" {
  assert_dispatch orca-send --body-file "$BATS_TEST_TMPDIR/body.md" -- send
}

@test "codex-reviewer dispatches through the verified public CLI" {
  assert_dispatch codex-reviewer --no-daemon --model gpt-6
}

@test "generic devshell-env routes only raw Codex startup through the raw verifier" {
  run env HOME="$TEST_HOME" DISPATCH_LOG="$DISPATCH_LOG" \
    "$TEST_HOME/.local/bin/devshell-env" codex --probe "task with spaces"
  [ "$status" -eq 0 ]
  printf '%s\n' --run-raw codex -- --probe "task with spaces" >"$BATS_TEST_TMPDIR/expected.log"
  cmp "$BATS_TEST_TMPDIR/expected.log" "$DISPATCH_LOG"
}

@test "generic devshell-env routes raw admit with every public-input argument intact" {
  run env HOME="$TEST_HOME" DISPATCH_LOG="$DISPATCH_LOG" \
    "$TEST_HOME/.local/bin/devshell-env" admit --git-head abc --mcp context7 -- flake.nix task.sh
  [ "$status" -eq 0 ]
  printf '%s\n' --run-raw admit -- --git-head abc --mcp context7 -- flake.nix task.sh >"$BATS_TEST_TMPDIR/expected.log"
  cmp "$BATS_TEST_TMPDIR/expected.log" "$DISPATCH_LOG"
}

# 固定版 plugin の lib/bun を最小限に模した source。runner は実物を借り、環境モジュールだけ差し替える。
make_fixed_source() {
  local runtime="$BATS_TEST_TMPDIR/fixed/lib/bun"
  mkdir -p "$runtime"
  cp "${TREFLEBONBON_SKILLS_LIB:?run tests in the pinned skills-plugin devShell}"/{run,bunfig.toml,tsconfig.json} "$runtime/"
  cat >"$runtime/devshell-environment.ts" <<'TS'
export class PreparationError extends Error {}
export const executable = () => null;
export const prepareEnvironment = () => ({});
export const reuseEnvironment = () => ({});
export const selectedOutput = () => "";
export const trusted = () => false;
export const trustCommand = (command: string) => `stub ${command}`;
TS
  cat >"$runtime/git-context.ts" <<'TS'
export class InvalidContext extends Error {}
export const Repository = { discover: () => ({}) };
TS
}

@test "generic devshell-env imports its shared module from the injected fixed source path" {
  make_fixed_source
  run env HOME="$TEST_HOME" TREFLEBONBON_SKILLS_LIB="$BATS_TEST_TMPDIR/fixed/lib/bun" \
    "$TEST_HOME/.local/bin/devshell-env" status
  [ "$status" -eq 0 ]
  [ "$output" = "stub status" ]
}

@test "generic devshell-env resolves the fixed source through the verifier when TREFLEBONBON_SKILLS_LIB is unset" {
  make_fixed_source
  run env -u TREFLEBONBON_SKILLS_LIB HOME="$TEST_HOME" FIXED_SOURCE="$BATS_TEST_TMPDIR/fixed" \
    "$TEST_HOME/.local/bin/devshell-env" status
  [ "$status" -eq 0 ]
  [ "$output" = "stub status" ]
}

@test "generic devshell-env stops with a diagnostic when no fixed TypeScript source is available" {
  run env -u TREFLEBONBON_SKILLS_LIB -u FIXED_SOURCE HOME="$TEST_HOME" \
    "$TEST_HOME/.local/bin/devshell-env" status
  [ "$status" -eq 1 ]
  [[ "$output" == *"devshell-env: fixed plugin environment unavailable"* ]]
  run env HOME="$TEST_HOME" TREFLEBONBON_SKILLS_LIB="$BATS_TEST_TMPDIR/missing" \
    "$TEST_HOME/.local/bin/devshell-env" status
  [ "$status" -eq 1 ]
  [[ "$output" == *"fixed plugin TypeScript module path is missing"* ]]
}

@test "generic devshell-env never writes into the fixed source tree" {
  make_fixed_source
  find "$BATS_TEST_TMPDIR/fixed" | sort >"$BATS_TEST_TMPDIR/before"
  run env HOME="$TEST_HOME" TREFLEBONBON_SKILLS_LIB="$BATS_TEST_TMPDIR/fixed/lib/bun" \
    "$TEST_HOME/.local/bin/devshell-env" status
  [ "$status" -eq 0 ]
  find "$BATS_TEST_TMPDIR/fixed" | sort >"$BATS_TEST_TMPDIR/after"
  cmp "$BATS_TEST_TMPDIR/before" "$BATS_TEST_TMPDIR/after"
}

@test "codex-worktree starts only through the verified public raw entry" {
  run env HOME="$TEST_HOME" DISPATCH_LOG="$DISPATCH_LOG" \
    "$TEST_HOME/.local/bin/codex-worktree" --no-alt-screen "task with spaces"
  [ "$status" -eq 0 ]
  printf '%s\n' --run-raw codex-worktree -- --no-alt-screen "task with spaces" >"$BATS_TEST_TMPDIR/expected.log"
  cmp "$BATS_TEST_TMPDIR/expected.log" "$DISPATCH_LOG"
}
