#!/usr/bin/env bats

setup() {
  bats_require_minimum_version 1.5.0
  [ "$(uname -s)" = Linux ] || skip "write-protected verification requires Linux/WSL2"
  PROJECT_ROOT="$(cd "$BATS_TEST_DIRNAME/.." && pwd)"
  PROBE="$PROJECT_ROOT/scripts/verify-ai-tools.py"
  SOURCE="$BATS_TEST_TMPDIR/source"
  BIN="$BATS_TEST_TMPDIR/bin"
  mkdir -p "$SOURCE" "$BIN" "$BATS_TEST_TMPDIR/original-home"
  git init --quiet --initial-branch=main "$BATS_TEST_TMPDIR/original-home/base"
  (
    cd "$BATS_TEST_TMPDIR/original-home/base"
    git -c user.name=Fixture -c user.email=fixture@example.invalid commit --quiet --allow-empty -m fixture
    git worktree add --quiet -b task "$SOURCE"
  )
  export AI_FIXTURE_BIN="$BIN"
  export AI_FIXTURE_LOG="$BATS_TEST_TMPDIR/commands.jsonl"
  cat >"$BIN/nix" <<'PY'
#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
with open(os.environ['AI_FIXTURE_LOG'], 'a') as log:
    row = {key: os.environ.get(key) for key in
        ['HOME', 'XDG_CONFIG_HOME', 'XDG_DATA_HOME', 'XDG_CACHE_HOME', 'XDG_STATE_HOME', 'XDG_RUNTIME_DIR', 'BROWSER_OWNERSHIP_DIR', 'CODEX_HOME', 'CLAUDE_CONFIG_DIR', 'FORCE_COLOR']}
    row['argv'] = sys.argv[1:]
    log.write(json.dumps(row) + '\n')
if os.environ.get('AI_FIXTURE_MODE') == sys.argv[1] + '-hang':
    Path(os.environ['AI_FIXTURE_LOG'] + '.ready').touch()
    import time
    time.sleep(60)
if sys.argv[1] == 'eval':
    mode = os.environ.get('AI_FIXTURE_MODE')
    if mode == 'store-lock':
        root = Path(os.environ['NIX_REMOTE'].split('root=', 1)[1])
        (root / 'nix/var/nix/db/big-lock').open('a').close()
    if mode == 'write-original-home':
        Path(os.environ['AI_HOST_SENTINEL']).write_text('changed')
    if mode == 'eval-failure':
        print('fixture evaluation failed', file=sys.stderr)
        sys.exit(17)
    if mode == 'eval-signal':
        print('fixture evaluation signal', file=sys.stderr, flush=True)
        os.kill(os.getpid(), 15)
    if mode == 'invalid-json':
        print('invalid-json')
        sys.exit(0)
    metadata = [{'name': name, 'path': os.environ['AI_FIXTURE_BIN'] + '/' + name, 'version': '0.162.1'}
        for name in ['codex', 'copilot', 'agy', 'apm']]
    if mode == 'missing': metadata.pop()
    if mode == 'duplicate': metadata[-1] = metadata[0]
    if mode == 'wrong-type': metadata = None
    if mode == 'missing-path': del metadata[0]['path']
    print(json.dumps(metadata))
elif sys.argv[1] == 'build':
    assert sys.argv[sys.argv.index('--max-jobs') + 1] == '0'
    assert sys.argv[sys.argv.index('--builders') + 1] == ''
    assert sys.argv[-1] == str(Path(os.environ['AI_FIXTURE_BIN']).parent)
    if os.environ.get('AI_FIXTURE_MODE') == 'codex-unavailable':
        print('fixture Codex output unavailable without building', file=sys.stderr)
        sys.exit(29)
    if os.environ.get('AI_FIXTURE_MODE') == 'codex-signal':
        print('fixture Codex cache signal', file=sys.stderr, flush=True)
        os.kill(os.getpid(), 15)
    print('fixture Codex output available')
else:
    if os.environ.get('AI_FIXTURE_MODE') == 'startup-signal':
        print('fixture startup signal', file=sys.stderr, flush=True)
        os.kill(os.getpid(), 15)
    Path(os.environ['HOME'], '.agents').mkdir(exist_ok=True)
    Path(os.environ['HOME'], '.agents', 'hook').write_text('isolated')
    command = sys.argv[sys.argv.index('--command') + 1:]
    codex_dir = 'old-bin' if os.environ.get('AI_FIXTURE_MODE') == 'old-codex' else None
    bin_dir = Path(os.environ['AI_FIXTURE_BIN'])
    if codex_dir:
        bin_dir = bin_dir.parent / codex_dir
    os.environ['NIX_DEVSHELL_CODEX_BIN'] = str(bin_dir / 'codex')
    os.execvpe(command[0], command, os.environ)
PY
  local tool
  for tool in codex copilot agy apm; do
    printf '#!/usr/bin/env bash\nprintf "fixture 0.162.1\\n"\n' >"$BIN/$tool"
  done
  chmod +x "$BIN"/*
}

runtime_from_output() {
  sed -n 's/^検証ログ: //p' <<<"$1" | tail -n 1
}

runtime_from_fixture_log() {
  python3 - "$AI_FIXTURE_LOG" <<'PY'
import json
import sys
from pathlib import Path

rows = [json.loads(line) for line in Path(sys.argv[1]).read_text().splitlines()]
print(Path(rows[-1]["HOME"]).parent)
PY
}

@test "AI candidate verification protects the original HOME before the first Nix evaluation" {
  local original="$BATS_TEST_TMPDIR/original-home"
  printf 'preserved' >"$original/sentinel"
  run env PATH="$BIN:$PATH" HOME="$original" \
    AI_FIXTURE_MODE=write-original-home AI_HOST_SENTINEL="$original/sentinel" \
    python3 "$PROBE" "$SOURCE" -- bash -c 'printf "must-not-start\n"'

  printf 'original HOME sentinel: %s\n' "$(cat "$original/sentinel")" >&3
  [ "$(cat "$original/sentinel")" = preserved ]
  [ "$status" -ne 0 ]
  local runtime
  runtime="$(runtime_from_output "$output")"
  [ ! -e "$runtime/startup.log" ]
}

@test "AI 検証の最初の Nix 評価から専用ストアにだけロックを書き込める" {
  local original="$BATS_TEST_TMPDIR/original-home"
  local root="$original/.local/share/nix/codex-dotfiles"
  mkdir -p -m 700 "$root"
  mkdir -p "$root/nix/store" "$root/nix/var/nix/db" "$original/.config/gh"
  touch "$root/nix/var/nix/db/db.sqlite"
  run env PATH="$BIN:$PATH" HOME="$original" NIX_REMOTE="local?root=$root" \
    AI_FIXTURE_MODE=store-lock python3 "$PROBE" "$SOURCE" --no-codex-build -- \
    bash -ec 'test ! -w "$1"; test ! -w "$1/.config/gh"; test ! -w "$2/.."; test -w "$2"' _ "$original" "$root"

  local runtime
  runtime="$(runtime_from_output "$output")"
  [ "$status" -eq 0 ] || cat "$runtime/evaluation.log" >&3
  [ "$status" -eq 0 ]
  [ -f "$root/nix/var/nix/db/big-lock" ]
  grep -Fq "\"$root\"" "$runtime/boundary.json"
}

@test "AI 検証は別ストア・追加オプション・不正な専用ストアに書込みを許可しない" {
  local original="$BATS_TEST_TMPDIR/original-home"
  local root="$original/.local/share/nix/codex-dotfiles" remote
  mkdir -p -m 700 "$root"
  mkdir -p "$root/nix/store" "$root/nix/var/nix/db" "$original/other"
  touch "$root/nix/var/nix/db/db.sqlite"
  for remote in daemon "local?root=$original/other" "local?root=$root&state=/other"; do
    run env PATH="$BIN:$PATH" HOME="$original" NIX_REMOTE="$remote" \
      python3 "$PROBE" "$SOURCE" -- bash -ec 'test ! -w "$1"; test ! -w "$2"' _ "$root" "$original/other"
    [ "$status" -eq 0 ]
  done
  run env HOME="$original" NIX_REMOTE="local?root=$root" \
    python3 "$PROJECT_ROOT/scripts/verification_env.py" "$SOURCE" -- test ! -w "$root"
  [ "$status" -eq 0 ]
  chmod 755 "$root"
  run env PATH="$BIN:$PATH" HOME="$original" NIX_REMOTE="local?root=$root" \
    python3 "$PROBE" "$SOURCE" -- test ! -w "$root"
  [ "$status" -eq 0 ]
}

@test "verification entry points do not create import caches beside host launchers" {
  local original="$BATS_TEST_TMPDIR/original-home" name launcher
  for name in verify-ai-tools.py verify-claude-plugin-sync.py publish-topic.py run-canonical.py; do
    launcher="$original/$name-launcher"
    mkdir -p "$launcher"
    cp "$PROJECT_ROOT/scripts/$name" "$launcher/$name"
    cp "$PROJECT_ROOT/scripts/verification_env.py" "$launcher/verification_env.py"
    run env -u PYTHONDONTWRITEBYTECODE -u PYTHONPYCACHEPREFIX HOME="$original" \
      python3 "$launcher/$name" --help

    [ "$status" -eq 0 ]
    [ ! -e "$launcher/__pycache__" ]
  done
}

@test "AI candidate verification protects the original HOME in the requested command" {
  local original="$BATS_TEST_TMPDIR/original-home"
  printf preserved >"$original/sentinel"
  run env PATH="$BIN:$PATH" HOME="$original" AI_HOST_SENTINEL="$original/sentinel" \
    python3 "$PROBE" "$SOURCE" -- bash -c 'printf changed >"$AI_HOST_SENTINEL"'

  [ "$(cat "$original/sentinel")" = preserved ]
  [ "$status" -ne 0 ]
}

@test "verification commands keep the original HOME protected during shell expansion" {
  local original="$BATS_TEST_TMPDIR/original-home"
  printf preserved >"$original/sentinel"
  printf 'fixture\n' >"$SOURCE/text"
  run env HOME="$original" AI_HOST_SENTINEL="$original/sentinel" \
    python3 "$PROJECT_ROOT/scripts/verification_env.py" "$SOURCE" -- \
    bash -c 'rg -n "$(printf changed >"$AI_HOST_SENTINEL")" text'

  [ "$status" -eq 0 ]
  [ "$(cat "$original/sentinel")" = preserved ]
  [[ "$output" == *"Read-only file system"* ]]
}

@test "AI verification rejects an untrusted sandbox launcher before invoking Nix" {
  printf '#!/bin/sh\ntouch "%s"\n' "$BATS_TEST_TMPDIR/launcher-called" >"$BIN/bwrap"
  chmod +x "$BIN/bwrap"
  run env PATH="$BIN:$PATH" python3 "$PROBE" "$SOURCE"

  [ "$status" -ne 0 ]
  [ ! -e "$AI_FIXTURE_LOG" ]
  [ ! -e "$BATS_TEST_TMPDIR/launcher-called" ]
}

@test "verification commands can edit and commit only their task worktree" {
  local original="$BATS_TEST_TMPDIR/original-home"
  printf preserved >"$original/sentinel"
  run env HOME="$original" python3 "$PROJECT_ROOT/scripts/verification_env.py" "$SOURCE" -- \
    bash -c 'printf fixture > tracked; git add tracked; git -c user.name=Fixture -c user.email=fixture@example.invalid commit --quiet -m "feat: fixture"'

  [ "$status" -eq 0 ] || printf '%s\n' "$output" >&3
  [ "$status" -eq 0 ]
  [ "$(cat "$SOURCE/tracked")" = fixture ]
  [ "$(cat "$original/sentinel")" = preserved ]
  [ ! -e "$original/base/tracked" ]
}

@test "AI verification rejects the primary checkout before invoking Nix" {
  run env PATH="$BIN:$PATH" python3 "$PROBE" "$BATS_TEST_TMPDIR/original-home/base"

  [ "$status" -ne 0 ]
  [ ! -e "$AI_FIXTURE_LOG" ]
  [[ "$output" == *"linked task worktree"* ]]
}

@test "verification commands discard inherited Git repository redirects" {
  local original="$BATS_TEST_TMPDIR/original-home"
  run env HOME="$original" GIT_DIR="$original/base/.git" GIT_WORK_TREE="$original/base" \
    python3 "$PROJECT_ROOT/scripts/verification_env.py" "$SOURCE" -- git rev-parse --show-toplevel

  [ "$status" -eq 0 ]
  [ "${lines[-1]}" = "$SOURCE" ]
}

@test "verification commands provide a private writable tmp without host artifacts" {
  run python3 "$PROJECT_ROOT/scripts/verification_env.py" "$SOURCE" -- \
    bash -c 'set -eu; path=$(mktemp -d /tmp/verification-private.XXXXXX); printf fixture >"$path/item"; test "$(cat "$path/item")" = fixture; printf "%s\n" "$path"'

  [ "$status" -eq 0 ] || printf '%s\n' "$output" >&3
  [ "$status" -eq 0 ]
  [[ "${lines[-1]}" == /tmp/verification-private.* ]]
  [ ! -e "${lines[-1]}" ]
}

@test "verification private tmp preserves existing browser ownership records read-only" {
  local scratch="$BATS_TEST_TMPDIR/codex"
  mkdir -m 700 "$scratch"
  run bwrap --unshare-user --unshare-pid --ro-bind / / --dev /dev --proc /proc \
    --tmpfs /tmp --bind "$scratch" /tmp/codex \
    --bind "$BATS_TEST_TMPDIR" "$BATS_TEST_TMPDIR" \
    --dir /tmp/verification-browser-records -- \
    env HOME="$BATS_TEST_TMPDIR/original-home" BROWSER_OWNERSHIP_DIR=/tmp/verification-browser-records \
    python3 - "$PROJECT_ROOT/scripts/verification_env.py" "$SOURCE" <<'PY'
import os, subprocess, sys
from pathlib import Path
record = Path(os.environ['BROWSER_OWNERSHIP_DIR']) / 'record'
record.write_text('preserved')
probe = '''import errno, os
from pathlib import Path
record = Path(os.environ['BROWSER_OWNERSHIP_DIR']) / 'record'
assert record.read_text() == 'preserved'
try:
    record.write_text('changed')
except OSError as error:
    assert error.errno == errno.EROFS
else:
    raise AssertionError('host browser ownership record was writable')
'''
result = subprocess.run([sys.executable, sys.argv[1], sys.argv[2], '--',
                         sys.executable, '-c', probe])
assert result.returncode == 0
assert record.read_text() == 'preserved'
PY

  [ "$status" -eq 0 ] || printf '%s\n' "$output" >&3
  [ "$status" -eq 0 ]
}

@test "verification rejects the tmp root as browser ownership directory" {
  run env PATH="$BIN:$PATH" BROWSER_OWNERSHIP_DIR=/tmp \
    python3 "$PROBE" "$SOURCE"

  [ "$status" -ne 0 ]
  [ ! -e "$AI_FIXTURE_LOG" ]
  [[ "$output" == *"BROWSER_OWNERSHIP_DIR"* ]]
}

@test "default verification keeps a HOME-located browser ownership record read-only" {
  [ -n "${MANAGED_CHROME_OWNER:-}" ]
  local original="$BATS_TEST_TMPDIR/original-home"
  mkdir -p -m 700 "$original/.local/run/browser-ownership"
  run env -u BROWSER_OWNERSHIP_DIR HOME="$original" XDG_RUNTIME_DIR="$original/.local/run" \
    python3 "$PROJECT_ROOT/scripts/verification_env.py" "$SOURCE" -- \
    "$MANAGED_CHROME_OWNER" --identity fixture status

  [ "$status" -ne 0 ]
  [[ "$output" == *EROFS* ]]
  [ -z "$(ls -A "$original/.local/run/browser-ownership")" ]
}

@test "default verification runs in a private PID namespace" {
  run python3 "$PROJECT_ROOT/scripts/verification_env.py" "$SOURCE" -- \
    bash -c 'readlink /proc/self/ns/pid >"$0/pidns"' "$SOURCE"

  [ "$status" -eq 0 ] || printf '%s\n' "$output" >&3
  [ "$status" -eq 0 ]
  [ -n "$(cat "$SOURCE/pidns")" ]
  [ "$(cat "$SOURCE/pidns")" != "$(readlink /proc/self/ns/pid)" ]
}

@test "managed browser mode shares only the inherited ownership record with host PID identity" {
  [ -n "${MANAGED_CHROME_OWNER:-}" ]
  local original="$BATS_TEST_TMPDIR/original-home"
  local ownership="$original/.local/run/browser-ownership"
  mkdir -p -m 700 "$ownership"
  printf preserved >"$original/sentinel"
  printf preserved >"$original/.local/run/sibling"
  printf preserved >"$ownership/other-consumer"
  run env -u BROWSER_OWNERSHIP_DIR HOME="$original" XDG_RUNTIME_DIR="$original/.local/run" \
    HOST_PID=$$ python3 "$PROJECT_ROOT/scripts/verification_env.py" --managed-browser "$SOURCE" -- \
    bash -c '
      set -eu
      test "$BROWSER_OWNERSHIP_DIR" = "$0"
      kill -0 "$HOST_PID"
      test "$("$MANAGED_CHROME_OWNER" --identity fixture status)" = null
      token=$("$MANAGED_CHROME_OWNER" --identity fixture reserve --role dogfood --id run \
        --mode headless --profile fixture-profile --endpoint auto --pid "$HOST_PID")
      cp "$0"/identity-*.json "$1/reserved.json"
      if "$MANAGED_CHROME_OWNER" --identity fixture recover 2>"$1/recover.err"; then exit 41; fi
      "$MANAGED_CHROME_OWNER" --identity fixture release "$token"
      for path in "$2/sentinel" "$2/.local/run/sibling"; do
        if printf changed 2>/dev/null >"$path"; then exit 42; fi
      done
    ' "$ownership" "$SOURCE" "$original"

  [ "$status" -eq 0 ] || printf '%s\n' "$output" >&3
  [ "$status" -eq 0 ]
  grep -q "live startup reservation" "$SOURCE/recover.err"
  python3 - "$SOURCE/reserved.json" "$$" <<'PY'
import json, sys
owner = json.load(open(sys.argv[1]))
pid = int(sys.argv[2])
stat = open(f"/proc/{pid}/stat").read()
assert owner["caller"]["pid"] == pid
assert owner["caller"]["start"] == stat[stat.rindex(")") + 2:].split()[19]
PY
  [ "$(cat "$original/sentinel")" = preserved ]
  [ "$(cat "$original/.local/run/sibling")" = preserved ]
  [ "$(cat "$ownership/other-consumer")" = preserved ]
  [ -z "$(find "$ownership" -name 'identity-*')" ]
  local runtime
  runtime=$(sed -n 's/^検証ログ: //p' <<<"$output")
  python3 - "$runtime/boundary.json" "$ownership" <<'PY'
import json, sys
boundary = json.load(open(sys.argv[1]))
assert boundary["managed_browser_ownership"] == sys.argv[2]
assert boundary["pid_namespace"] == "host"
PY
}

@test "managed browser mode shares /tmp and runtime-dir records that default mode keeps read-only" {
  local scratch="$BATS_TEST_TMPDIR/codex"
  local uid
  uid=$(id -u)
  mkdir -m 700 "$scratch"
  # ホストの /tmp と /run を触らないよう、記録先ごと隔離した namespace の中で確かめる。
  run bwrap --unshare-user --unshare-pid --ro-bind / / --dev /dev --proc /proc --tmpfs /tmp --tmpfs /run --perms 0700 --dir "/run/user/$uid" \
    --bind "$scratch" /tmp/codex --bind "$BATS_TEST_TMPDIR" "$BATS_TEST_TMPDIR" -- \
    bash -c '
      set -eu
      for parent in /tmp/fixture-records "/run/user/$2"; do
        mkdir -p -m 700 "$parent/browser-ownership"
        printf preserved >"$parent/browser-ownership/other-consumer"
        env HOME="$BATS_TEST_TMPDIR/original-home" BROWSER_OWNERSHIP_DIR="$parent/browser-ownership" \
          python3 "$0" "$1" -- bash -c "
            test \"\$(cat \"\$BROWSER_OWNERSHIP_DIR/other-consumer\")\" = preserved
            if printf changed 2>/dev/null >\"\$BROWSER_OWNERSHIP_DIR/default\"; then exit 41; fi"
        env HOME="$BATS_TEST_TMPDIR/original-home" BROWSER_OWNERSHIP_DIR="$parent/browser-ownership" \
          python3 "$0" --managed-browser "$1" -- bash -c "
            test \"\$(cat \"\$BROWSER_OWNERSHIP_DIR/other-consumer\")\" = preserved
            printf shared >\"\$BROWSER_OWNERSHIP_DIR/managed\""
        test "$(cat "$parent/browser-ownership/managed")" = shared
        test ! -e "$parent/browser-ownership/default"
      done
    ' "$PROJECT_ROOT/scripts/verification_env.py" "$SOURCE" "$uid"

  [ "$status" -eq 0 ] || printf '%s\n' "$output" >&3
  [ "$status" -eq 0 ]
}

@test "managed browser mode rejects unsafe ownership directories before changing them" {
  local original="$BATS_TEST_TMPDIR/original-home"
  local run_dir="$original/.local/run"
  local scratch="$BATS_TEST_TMPDIR/codex"
  mkdir -p -m 700 "$run_dir/real/browser-ownership" "$scratch"
  mkdir -m 755 "$run_dir/browser-ownership"
  ln -s "$run_dir/real/browser-ownership" "$BATS_TEST_TMPDIR/browser-ownership"
  ln -s "$run_dir/real" "$BATS_TEST_TMPDIR/linked-parent"
  mkdir -p -m 700 "$run_dir/other/child" "$run_dir/other/browser-ownership"
  ln -s "$run_dir/other/child" "$run_dir/real/link"
  # mode 0 は並列テストの /tmp/codex 探索を妨げないよう、専用の private tmpfs に作る。
  run bwrap --unshare-user --ro-bind / / --dev /dev --tmpfs /tmp --bind "$scratch" /tmp/codex \
    --bind "$BATS_TEST_TMPDIR" "$BATS_TEST_TMPDIR" -- \
    bash -c '
      set -eu
      mode_roots=()
      mkdir -p /tmp/modes/file
      printf preserved >/tmp/modes/file/browser-ownership
      chmod 700 /tmp/modes/file/browser-ownership
      mode_roots+=(/tmp/modes/file/browser-ownership)
      for mode in 500 0 1700 2700; do
        mkdir -p "/tmp/modes/$mode/browser-ownership"
        chmod "$mode" "/tmp/modes/$mode/browser-ownership"
        mode_roots+=("/tmp/modes/$mode/browser-ownership")
      done
      for candidate in / "$2" "$3" "$3/browser-ownership" "$BATS_TEST_TMPDIR/browser-ownership" \
        "$BATS_TEST_TMPDIR/linked-parent/browser-ownership" "$3/missing/browser-ownership" \
        "$3/real/link/../browser-ownership" \
        relative/browser-ownership "${mode_roots[@]}"; do
        if HOME="$2" BROWSER_OWNERSHIP_DIR="$candidate" python3 "$0" --managed-browser "$1" -- \
          touch "$1/ran" 2>"$BATS_TEST_TMPDIR/reject.err"; then
          echo "accepted: $candidate" >&2; exit 41
        fi
        grep -q BROWSER_OWNERSHIP_DIR "$BATS_TEST_TMPDIR/reject.err"
        # 通常ファイルは directory 検査そのものが拒否した場合だけ成立とみなす（後段の失敗で偽陽性にしない）。
        if [ "$candidate" = /tmp/modes/file/browser-ownership ]; then
          grep -q "既存 browser-ownership directory" "$BATS_TEST_TMPDIR/reject.err"
        fi
        test ! -e "$1/ran"
      done
      for mode in 500 0 1700 2700; do
        test "$(stat -c %a "/tmp/modes/$mode/browser-ownership")" = "$mode"
      done
      test "$(cat /tmp/modes/file/browser-ownership)" = preserved
      test "$(stat -c %a /tmp/modes/file/browser-ownership)" = 700
    ' "$PROJECT_ROOT/scripts/verification_env.py" "$SOURCE" "$original" "$run_dir"

  [ "$status" -eq 0 ] || printf '%s\n' "$output" >&3
  [ "$status" -eq 0 ]
  [ "$(stat -c %a "$run_dir/browser-ownership")" = 755 ]
  [ ! -e "$run_dir/missing" ]
  [ -z "$(ls -A "$run_dir/real/browser-ownership")" ]
  [ -z "$(ls -A "$run_dir/other/browser-ownership")" ]
}

@test "managed browser ownership helper rejects other owners, protected roots and their ancestors" {
  local base="$BATS_TEST_TMPDIR/records"
  mkdir -p -m 700 "$base/browser-ownership/home" "$base/other/browser-ownership"
  run env BROWSER_OWNERSHIP_DIR="$base/other/browser-ownership" python3 -I - \
    "$PROJECT_ROOT/scripts" "$base" <<'PY'
import os, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import verification_env as env

base = Path(sys.argv[2])
ownership = base / "other" / "browser-ownership"
assert env.managed_browser_ownership((base / "other",)) == ownership  # 子孫は許可する
for protected in (ownership, ownership / "scratch"):
    try:
        env.managed_browser_ownership((protected,))
    except ValueError:
        pass
    else:
        raise AssertionError(f"accepted protected path {protected}")
os.getuid = lambda: 0xFFFF
try:
    env.managed_browser_ownership(())
except ValueError:
    pass
else:
    raise AssertionError("accepted another owner")
PY

  [ "$status" -eq 0 ] || printf '%s\n' "$output" >&3
  [ "$status" -eq 0 ]
}

@test "managed browser mode rejects a relative ownership directory resolved from another cwd" {
  local caller="$BATS_TEST_TMPDIR/caller"
  mkdir -p -m 700 "$caller/state/browser-ownership"
  cd "$caller"
  run env HOME="$BATS_TEST_TMPDIR/original-home" BROWSER_OWNERSHIP_DIR=state/browser-ownership \
    python3 "$PROJECT_ROOT/scripts/verification_env.py" --managed-browser "$SOURCE" -- \
    touch "$BATS_TEST_TMPDIR/ran"

  [ "$status" -ne 0 ]
  [[ "$output" == *BROWSER_OWNERSHIP_DIR* ]]
  [ ! -e "$SOURCE/state" ]
  [ ! -e "$BATS_TEST_TMPDIR/ran" ]
  [ -z "$(ls -A "$caller/state/browser-ownership")" ]
}

@test "verification browser ownership fixture runs with default tmp and no shared scratch" {
  run bwrap --unshare-user --unshare-pid --ro-bind / / --dev /dev --proc /proc \
    --tmpfs /tmp --dir /tmp/verification-fixture-home -- \
    env HOME=/tmp/verification-fixture-home TMPDIR=/tmp \
    bats --tap --filter '^verification private tmp preserves existing browser ownership records read-only$' \
    "$BATS_TEST_FILENAME"

  [ "$status" -eq 0 ] || printf '%s\n' "$output" >&3
  [ "$status" -eq 0 ]
}

@test "verification bootstrap matches the selected public Git environment contract" {
  [ -n "${TREFLEBONBON_SKILLS_LIB:-}" ]
  export GIT_DIR=fixture-redirect GIT_WORK_TREE=fixture-redirect GIT_CONFIG_COUNT=1 GIT_INDEX_FILE=fixture-redirect
  run python3 - "$PROJECT_ROOT/scripts" "$BATS_TEST_TMPDIR/parity" <<'PY'
import json, os, sys
from pathlib import Path
sys.dont_write_bytecode = True
sys.path.insert(0, sys.argv[1])
import verification_env
print(json.dumps(verification_env._git_environment(), sort_keys=True))
runtime = Path(sys.argv[2])
runtime.mkdir()
environment = verification_env.create_environment(runtime)
assert not any(name.startswith('GIT_') for name in environment), 'Git redirects retained'
PY
  [ "$status" -eq 0 ] || printf '%s\n' "$output" >&3
  [ "$status" -eq 0 ]
  local ours="${lines[0]}" public
  # runner は BUN_* などを除くため、Git redirect の除去と他の値の保持だけを比べる。
  cat >"$BATS_TEST_TMPDIR/public-git-environment.ts" <<TS
import { gitEnvironment } from "$TREFLEBONBON_SKILLS_LIB/git-context.ts";
const environment = gitEnvironment();
console.log(JSON.stringify({ PATH: environment.PATH, HOME: environment.HOME, git: Object.keys(environment).filter((name) => name.startsWith("GIT_")) }));
TS
  public="$("$TREFLEBONBON_SKILLS_LIB/run" run "$BATS_TEST_TMPDIR/public-git-environment.ts")"
  [ "$(printf '%s' "$ours" | jq -c '{PATH, HOME, git: [keys[] | select(startswith("GIT_"))]}')" = "$public" ]
}

@test "verification rejects read-only input covering its writable worktree" {
  run env PATH="$BIN:$PATH" python3 "$PROBE" "$SOURCE" --read-only "$SOURCE"

  [ "$status" -ne 0 ]
  [ ! -e "$AI_FIXTURE_LOG" ]
  [[ "$output" == *"読み取り専用入力"* ]]
}

@test "AI candidate verification can require a prebuilt Codex before starting either shell" {
  run env PATH="$BIN:$PATH" python3 "$PROBE" "$SOURCE" --no-codex-build \
    -- bash -c 'printf "verified-command\n"'

  [ "$status" -eq 0 ]
  local runtime
  runtime="$(runtime_from_output "$output")"
  [ -n "$runtime" ]
  python3 - "$AI_FIXTURE_LOG" "$runtime" "$SOURCE" <<'PY'
import json, sys
from pathlib import Path
rows=[json.loads(line) for line in Path(sys.argv[1]).read_text().splitlines()]
assert [row['argv'][0] for row in rows]==['eval', 'build', 'develop', 'develop']
home=Path(rows[1]['HOME'])
assert home.parent == Path(sys.argv[2])
assert Path(sys.argv[2]).parent == Path('/tmp/codex')
assert not (Path(sys.argv[3])/'tmp').exists()
assert rows[0]['HOME']==rows[1]['HOME']==rows[2]['HOME']
assert (home.parent/'codex-cache.log').read_text().strip()=='fixture Codex output available'
assert 'verified-command' in (home.parent/'startup.log').read_text()
PY
}

@test "AI candidate verification stops before shell hooks when Codex needs a source build" {
  run env PATH="$BIN:$PATH" AI_FIXTURE_MODE=codex-unavailable \
    python3 "$PROBE" "$SOURCE" --no-codex-build \
    -- bash -c 'touch "$1"' -- "$BATS_TEST_TMPDIR/should-not-run"

  [ "$status" -eq 29 ]
  [[ "$output" == *'Codex'*'ビルド'* ]]
  [ ! -e "$BATS_TEST_TMPDIR/should-not-run" ]
  local runtime
  runtime="$(runtime_from_output "$output")"
  [ -n "$runtime" ]
  [ ! -e "$runtime/startup.log" ]
  [ ! -e "$runtime/home/.agents" ]
  [ "$(cat "$runtime/exit-code")" -eq 29 ]
  grep -q 'output unavailable' "$runtime/codex-cache.log"
  [ "$(wc -l <"$AI_FIXTURE_LOG")" -eq 2 ]
}

@test "AI candidate verification records a signal while checking the Codex cache" {
  run env PATH="$BIN:$PATH" AI_FIXTURE_MODE=codex-signal \
    python3 "$PROBE" "$SOURCE" --no-codex-build

  [ "$status" -eq 143 ]
  local runtime
  runtime="$(runtime_from_output "$output")"
  [ -n "$runtime" ]
  [ ! -e "$runtime/startup.log" ]
  [ "$(cat "$runtime/exit-code")" -eq 143 ]
  grep -q 'fixture Codex cache signal' "$runtime/codex-cache.log"
}

@test "AI candidate verification isolates shell hooks and runs the requested command after output checks" {
  run env PATH="$BIN:$PATH" HOME="$BATS_TEST_TMPDIR/original-home" \
    CODEX_HOME=ambient CLAUDE_CONFIG_DIR=ambient FORCE_COLOR=1 \
    XDG_CACHE_HOME=ambient XDG_STATE_HOME=ambient \
    python3 "$PROBE" "$SOURCE" --shell wsl -- bash -c 'printf "verified-command/%s\n" "$(cat "$HOME/.agents/hook")"'

  [ "$status" -eq 0 ]
  [[ "$output" == *'PASS: 4 CLI'* ]]
  [ ! -e "$BATS_TEST_TMPDIR/original-home/.agents" ]
  local runtime
  runtime="$(runtime_from_output "$output")"
  [ -n "$runtime" ]
  python3 - "$AI_FIXTURE_LOG" "$runtime" "$SOURCE" <<'PY'
import json, sys
from pathlib import Path
rows=[json.loads(line) for line in Path(sys.argv[1]).read_text().splitlines()]
assert len(rows)==3
assert len({row['HOME'] for row in rows})==1
home=Path(rows[0]['HOME'])
assert home.parent == Path(sys.argv[2])
assert Path(sys.argv[2]).parent == Path('/tmp/codex')
assert not (Path(sys.argv[3])/'tmp').exists()
assert 'verified-command/isolated' in (home.parent/'startup.log').read_text()
# 隔離 HOME と XDG の root は終了後にだけ削除され、source tree には作られない。
for name in ['home', 'config', 'data', 'runtime', 'cache', 'state']:
    assert not (home.parent/name).exists(), name
for row in rows:
    assert row['CODEX_HOME'] is row['CLAUDE_CONFIG_DIR'] is row['FORCE_COLOR'] is None
    assert row['XDG_CONFIG_HOME']==str(home.parent/'config')
    assert row['XDG_DATA_HOME']==str(home.parent/'data')
    assert row['XDG_CACHE_HOME']==str(home.parent/'cache')
    assert row['XDG_STATE_HOME']==str(home.parent/'state')
    assert row['XDG_RUNTIME_DIR']==str(home.parent/'runtime')
PY
}

@test "AI candidate verification keeps the shared browser ownership root before isolating XDG" {
  local shared="$BATS_TEST_TMPDIR/shared-ownership"
  run env PATH="$BIN:$PATH" BROWSER_OWNERSHIP_DIR="$shared" \
    XDG_RUNTIME_DIR="$BATS_TEST_TMPDIR/original-runtime" \
    python3 "$PROBE" "$SOURCE" -- bash -c 'test "$BROWSER_OWNERSHIP_DIR" = "$1"' -- "$shared"

  [ "$status" -eq 0 ]
  python3 - "$AI_FIXTURE_LOG" "$shared" <<'PY'
import json, sys
from pathlib import Path
rows=[json.loads(line) for line in Path(sys.argv[1]).read_text().splitlines()]
assert len(rows)==3
assert all(row['BROWSER_OWNERSHIP_DIR']==sys.argv[2] for row in rows)
assert all(row['XDG_RUNTIME_DIR']!=str(Path(sys.argv[2]).parent/'original-runtime') for row in rows)
PY
}

@test "AI candidate verification resolves browser ownership from the original runtime fallback" {
  local mode expected case_source
  for mode in xdg tmp default; do
    case_source="$SOURCE"
    case "$mode" in
    xdg)
      expected="$BATS_TEST_TMPDIR/original-runtime/browser-ownership"
      run env -u BROWSER_OWNERSHIP_DIR PATH="$BIN:$PATH" XDG_RUNTIME_DIR="$BATS_TEST_TMPDIR/original-runtime" \
        python3 "$PROBE" "$case_source" -- bash -c 'test "$BROWSER_OWNERSHIP_DIR" = "$1"' -- "$expected"
      ;;
    tmp)
      expected="$BATS_TEST_TMPDIR/browser-ownership"
      run env -u BROWSER_OWNERSHIP_DIR -u XDG_RUNTIME_DIR PATH="$BIN:$PATH" TMPDIR="$BATS_TEST_TMPDIR" \
        python3 "$PROBE" "$case_source" -- bash -c 'test "$BROWSER_OWNERSHIP_DIR" = "$1"' -- "$expected"
      ;;
    default)
      expected=/tmp/browser-ownership
      run env -u BROWSER_OWNERSHIP_DIR -u XDG_RUNTIME_DIR -u TMPDIR PATH="$BIN:$PATH" \
        python3 "$PROBE" "$case_source" -- bash -c 'test "$BROWSER_OWNERSHIP_DIR" = "$1"' -- "$expected"
      ;;
    esac
    [ "$status" -eq 0 ]
  done
  python3 - "$AI_FIXTURE_LOG" "$BATS_TEST_TMPDIR" <<'PY'
import json, sys
from pathlib import Path
rows=[json.loads(line) for line in Path(sys.argv[1]).read_text().splitlines()]
assert len(rows)==9
expected=[str(Path(sys.argv[2])/'original-runtime/browser-ownership'),
          str(Path(sys.argv[2])/'browser-ownership'), '/tmp/browser-ownership']
for start, value in zip((0,3,6), expected):
    assert all(row['BROWSER_OWNERSHIP_DIR']==value for row in rows[start:start+3])
PY
}

@test "AI candidate verification rejects an older output even when its version is identical" {
  mkdir -p "$BATS_TEST_TMPDIR/old-bin"
  cp "$BIN/codex" "$BATS_TEST_TMPDIR/old-bin/codex"

  run env PATH="$BIN:$PATH" AI_FIXTURE_MODE=old-codex python3 "$PROBE" "$SOURCE" \
    -- bash -c 'touch "$1"' -- "$BATS_TEST_TMPDIR/should-not-run"

  [ "$status" -ne 0 ]
  [ ! -e "$BATS_TEST_TMPDIR/should-not-run" ]
  local runtime
  runtime="$(runtime_from_output "$output")"
  [ -n "$runtime" ]
  grep -q 'codex のoutput不一致' "$runtime/startup.log"
}

@test "AI candidate verification preserves the requested command failure in its evidence" {
  run env PATH="$BIN:$PATH" python3 "$PROBE" "$SOURCE" -- bash -c 'exit 23'

  [ "$status" -eq 23 ]
  local runtime
  runtime="$(runtime_from_output "$output")"
  [ -n "$runtime" ]
  [ "$(cat "$runtime/exit-code")" -eq 23 ]
}

@test "AI candidate verification records invalid metadata and suppresses the requested command" {
  run env PATH="$BIN:$PATH" AI_FIXTURE_MODE=invalid-json \
    python3 "$PROBE" "$SOURCE" -- bash -c 'touch "$1"' -- "$BATS_TEST_TMPDIR/should-not-run"

  [ "$status" -eq 1 ]
  [ ! -e "$BATS_TEST_TMPDIR/should-not-run" ]
  local runtime
  runtime="$(runtime_from_output "$output")"
  [ -n "$runtime" ]
  [ "$(cat "$runtime/exit-code")" -eq 1 ]
  grep -q 'invalid-json' "$runtime/metadata.json"
  grep -q 'metadata' "$runtime/evaluation.log"
  [ "$(wc -l <"$AI_FIXTURE_LOG")" -eq 1 ]
}

@test "AI candidate verification rejects incomplete or malformed metadata before shell startup" {
  local mode case_source runtime
  for mode in missing duplicate wrong-type missing-path; do
    case_source="$SOURCE"
    run env PATH="$BIN:$PATH" AI_FIXTURE_MODE="$mode" \
      python3 "$PROBE" "$case_source" -- bash -c 'touch "$1"' -- "$BATS_TEST_TMPDIR/should-not-run"

    [ "$status" -eq 1 ]
    [ ! -e "$BATS_TEST_TMPDIR/should-not-run" ]
    runtime="$(runtime_from_output "$output")"
    [ -n "$runtime" ]
    [ ! -e "$runtime/startup.log" ]
    [ "$(cat "$runtime/exit-code")" -eq 1 ]
    grep -q 'metadata不正' "$runtime/evaluation.log"
  done
  [ "$(wc -l <"$AI_FIXTURE_LOG")" -eq 4 ]
}

@test "AI candidate verification preserves evaluation failure evidence without starting shells" {
  run env PATH="$BIN:$PATH" AI_FIXTURE_MODE=eval-failure \
    python3 "$PROBE" "$SOURCE" -- bash -c 'touch "$1"' -- "$BATS_TEST_TMPDIR/should-not-run"

  [ "$status" -eq 17 ]
  [ ! -e "$BATS_TEST_TMPDIR/should-not-run" ]
  local runtime
  runtime="$(runtime_from_output "$output")"
  [ -n "$runtime" ]
  [ ! -e "$runtime/startup.log" ]
  [ "$(cat "$runtime/exit-code")" -eq 17 ]
  grep -q 'fixture evaluation failed' "$runtime/evaluation.log"
  [ "$(wc -l <"$AI_FIXTURE_LOG")" -eq 1 ]
}

@test "AI candidate verification preserves version failure evidence and suppresses the requested command" {
  printf '#!/usr/bin/env bash\nprintf "fixture version failed\\n" >&2\nexit 19\n' >"$BIN/codex"

  run env PATH="$BIN:$PATH" python3 "$PROBE" "$SOURCE" \
    -- bash -c 'touch "$1"' -- "$BATS_TEST_TMPDIR/should-not-run"

  [ "$status" -eq 19 ]
  [ ! -e "$BATS_TEST_TMPDIR/should-not-run" ]
  local runtime
  runtime="$(runtime_from_output "$output")"
  [ -n "$runtime" ]
  [ "$(cat "$runtime/exit-code")" -eq 19 ]
  grep -q 'fixture version failed' "$runtime/startup.log"
}

@test "AI candidate verification reports signal termination consistently in its exit status and evidence" {
  local mode case_source runtime
  for mode in eval-signal startup-signal; do
    case_source="$SOURCE"
    run env PATH="$BIN:$PATH" AI_FIXTURE_MODE="$mode" \
      python3 "$PROBE" "$case_source" -- bash -c 'touch "$1"' -- "$BATS_TEST_TMPDIR/should-not-run"

    [ "$status" -eq 143 ]
    [ ! -e "$BATS_TEST_TMPDIR/should-not-run" ]
    runtime="$(runtime_from_output "$output")"
    [ -n "$runtime" ]
    [ "$(cat "$runtime/exit-code")" -eq 143 ]
    grep -q 'fixture .* signal' "$runtime"/*.log
  done
}

@test "AI candidate verification records parent interruption and removes isolated directories at every Nix stage" {
  local stage received expected pid waited status runtime name
  for stage in eval build develop; do
    for received in TERM HUP; do
      expected=143
      [ "$received" != HUP ] || expected=129
      export AI_FIXTURE_LOG="$BATS_TEST_TMPDIR/$stage-$received.jsonl"
      AI_FIXTURE_MODE="$stage-hang" PATH="$BIN:$PATH" HOME="$BATS_TEST_TMPDIR/original-home" \
        python3 "$PROBE" "$SOURCE" --no-codex-build >/dev/null 2>&1 &
      pid=$!
      waited=0
      while [ ! -e "$AI_FIXTURE_LOG.ready" ]; do
        sleep 0.1
        waited=$((waited + 1))
        [ "$waited" -lt 100 ]
      done
      kill -"$received" "$pid"
      status=0
      wait "$pid" || status=$?

      [ "$status" -eq "$expected" ]
      runtime="$(runtime_from_fixture_log)"
      [ -n "$runtime" ]
      [ "$(cat "$runtime/exit-code")" -eq "$expected" ]
      for name in home config data runtime cache state tmp; do
        [ ! -e "$runtime/$name" ]
      done
      [ ! -e "$SOURCE/tmp" ]
    done
  done
}
