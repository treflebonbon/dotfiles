#!/usr/bin/env bats

load codex-skills-fixture

setup() {
  unset CODEX_HOME
  PROJECT_ROOT="$(cd "$BATS_TEST_DIRNAME/.." && pwd)"
  SYNC_COMMAND="$PROJECT_ROOT/private_dot_local/bin/executable_sync-codex-managed-config"
  # This file tests the generic file-merge mechanics with minimal, non-real
  # config fixtures; the ponytail plugin-sync step is unrelated to that and,
  # left enabled, would both dial out to the real network and persist
  # marketplace state back into config.toml, breaking the exact `cmp` checks
  # throughout this file. An explicitly empty source skips it entirely.
  export PONYTAIL_MARKETPLACE_SOURCE=""
  TEST_HOME="$BATS_TEST_TMPDIR/home"
  PLUGIN_SYNC_SOURCE="$BATS_TEST_TMPDIR/plugin-source"
  PLUGIN_SYNC_BIN="$BATS_TEST_TMPDIR/plugin-sync-bin"
  PLUGIN_SYNC_LOG="$BATS_TEST_TMPDIR/plugin-sync.log"
  mkdir -p "$PLUGIN_SYNC_BIN"
  create_codex_skills_verifier_source "$PLUGIN_SYNC_SOURCE"
  export PLUGIN_SYNC_SOURCE
  cat >"$PLUGIN_SYNC_BIN/sync-skills-plugin" <<'SH'
#!/usr/bin/env python3
import json
import os
from pathlib import Path
import sys

args = sys.argv[1:]
with open(os.environ["PLUGIN_SYNC_LOG"], "ab") as log:
    log.write(b"\0".join(item.encode() for item in args) + b"\0\0")
homes = []
index = 0
while index < len(args):
    if args[index] == "--codex-home" and index + 1 < len(args):
        homes.append(Path(args[index + 1]).expanduser().resolve())
        index += 2
    else:
        index += 1
if os.environ.get("FAIL_SKILLS_PLUGIN_SYNC") == "1":
    sys.exit(1)
pin = json.loads(Path(os.environ["PLUGIN_SYNC_PIN"]).read_text())
version = pin["version"]
plugin_id = "plugins/cache/treflebonbon/treflebonbon-skills"
source = Path(os.environ["PLUGIN_SYNC_SOURCE"]).resolve(strict=True)
if not homes and "--verify-only" in args:
    home = Path(os.environ["HOME"]).resolve()
    homes = [home / ".codex"]
    if os.environ.get("CODEX_HOME"):
        explicit = Path(os.environ["CODEX_HOME"]).expanduser().resolve()
        if explicit not in homes:
            homes.append(explicit)
if "--verify-only" in args:
    if os.environ.get("PLUGIN_SYNC_VERIFY_FAIL") == "1":
        sys.exit(1)
    records = []
    for home in homes:
        installed = home / plugin_id / version
        skill = installed / "skills/fixture/SKILL.md"
        if not skill.is_file() or skill.read_text() != "fixture cache\n":
            print(f"unverified fixture cache: {installed}", file=sys.stderr)
            sys.exit(1)
        records.append({
            "runtime": "codex", "codex_home": str(home), "version": version,
            "install_path": str(installed),
        })
    print(json.dumps({
        "status": "verified", "pin": pin, "source": str(source),
        "checkout": str(source.parent),
        "codex_homes": [str(home) for home in homes],
        "results": {"codex": records},
    }))
    sys.exit(0)
for home in homes:
    installed = home / plugin_id / version
    skill = installed / "skills/fixture/SKILL.md"
    reference = installed / "skills/fixture/references/usage.md"
    skill.parent.mkdir(parents=True, exist_ok=True)
    reference.parent.mkdir(parents=True, exist_ok=True)
    skill.write_text("fixture cache\n")
    reference.write_text("fixture reference\n")
if os.environ.get("PLUGIN_SYNC_REPLACE_HOOKS"):
    for home in homes:
        (home / "hooks.json").write_bytes(Path(os.environ["PLUGIN_SYNC_REPLACE_HOOKS"]).read_bytes())
if os.environ.get("PLUGIN_SYNC_APPEND_CONFIG") == "1":
    for home in homes:
        with (home / "config.toml").open("a") as config:
            config.write('\n[plugins."fixture-after-sync@fixture"]\nenabled = true\n')
if not homes:
    print("DISPATCHED")
SH
  chmod +x "$PLUGIN_SYNC_BIN/sync-skills-plugin"
  export PLUGIN_SYNC_LOG
  export PLUGIN_SYNC_PIN="$PROJECT_ROOT/private_dot_config/nix-devshell/skills-plugin.json"
  export PATH="$PLUGIN_SYNC_BIN:$PATH"
  mkdir -p "$TEST_HOME/.config/codex/rules" "$TEST_HOME/.config/codex/environments"
  printf 'model = "managed"\n' >"$TEST_HOME/.config/codex/config.toml"
  printf '{"hooks":{}}\n' >"$TEST_HOME/.config/codex/hooks.json"
  printf '# managed rules\n' >"$TEST_HOME/.config/codex/rules/default.rules"
  printf 'name = "default"\n' >"$TEST_HOME/.config/codex/environments/environment.toml"
  printf '# Managed instructions\n' >"$TEST_HOME/.config/codex/AGENTS.md"
}

assert_managed_home() {
  local codex_home="$1"
  local relative_path
  for relative_path in config.toml hooks.json rules/default.rules environments/environment.toml AGENTS.md; do
    cmp "$TEST_HOME/.config/codex/$relative_path" "$codex_home/$relative_path"
    [ "$(stat -c %a "$codex_home/$relative_path")" = "600" ]
  done
}

snapshot_tree() {
  python3 - "$@" <<'PY'
import hashlib
import json
import os
import sys
from pathlib import Path

snapshots = []
for root_text in sys.argv[1:]:
    root = Path(root_text)
    entries = []
    for path in sorted((root, *root.rglob("*")), key=str):
        info = path.lstat()
        entry = {
            "path": str(path.relative_to(root)) if path != root else ".",
            "mode": info.st_mode,
            "mtime_ns": info.st_mtime_ns,
            "ctime_ns": info.st_ctime_ns,
            "size": info.st_size,
        }
        if path.is_symlink():
            entry["target"] = os.readlink(path)
        elif path.is_file():
            entry["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        elif path.is_dir():
            entry["children"] = sorted(child.name for child in path.iterdir())
        entries.append(entry)
    snapshots.append({"root": str(root), "entries": entries})
print(json.dumps(snapshots, sort_keys=True))
PY
}

create_readonly_plugin_verifier() {
  local bin="$1"
  mkdir -p "$bin"
  cat >"$bin/sync-skills-plugin" <<'PY'
#!/usr/bin/env python3
import json
import os
from pathlib import Path
import sys

args = sys.argv[1:]
if not args or args[0] != "--verify-only":
    raise SystemExit("readonly verifier only accepts --verify-only")
pin = json.loads(Path(os.environ["PLUGIN_SYNC_PIN"]).read_text())
version = pin["version"]
homes = []
index = 0
while index < len(args):
    if args[index] == "--verify-only":
        index += 1
    elif args[index] == "--codex-home" and index + 1 < len(args):
        homes.append(Path(args[index + 1]).expanduser().resolve())
        index += 2
    else:
        raise SystemExit("unexpected verifier argument")

records = []
for home in homes:
    install = home / "plugins/cache/treflebonbon/treflebonbon-skills" / version
    skill = install / "skills/fixture/SKILL.md"
    if not skill.is_file() or skill.read_text() != "fixture cache\n":
        print(f"unverified fixture cache: {install}", file=sys.stderr)
        raise SystemExit(1)
    records.append({
        "runtime": "codex",
        "codex_home": str(home),
        "version": version,
        "install_path": str(install),
    })
print(json.dumps({
    "status": "verified",
    "pin": pin,
    "source": str(Path(os.environ["PLUGIN_SYNC_SOURCE"]).resolve(strict=True)),
    "checkout": str(Path(os.environ["PLUGIN_SYNC_SOURCE"]).resolve(strict=True).parent),
    "codex_homes": [str(home) for home in homes],
    "results": {"codex": records},
}))
PY
  chmod +x "$bin/sync-skills-plugin"
}

@test "Codex 管理設定 syncs all files to native home without creating Desktop home" {
  env -u CODEX_HOME HOME="$TEST_HOME" bash "$SYNC_COMMAND"
  assert_managed_home "$TEST_HOME/.codex"
  [ ! -d "$TEST_HOME/.codex-app" ]
}

@test "Codex 管理設定の同期は skills.config のテーブル配列を保持する" {
  mkdir -p "$TEST_HOME/.codex"
  cat >"$TEST_HOME/.codex/config.toml" <<'TOML'
model = "local"
[[skills.config]]
path = "/public/skill one/SKILL.md"
enabled = false
[[skills.config]]
path = "/public/日本語/SKILL.md"
enabled = true
TOML

  run env HOME="$TEST_HOME" bash "$SYNC_COMMAND"

  [ "$status" -eq 0 ] || printf '%s\n' "$output" >&3
  [ "$status" -eq 0 ]
  python3 - "$TEST_HOME/.codex/config.toml" <<'PY'
import sys, tomllib
from pathlib import Path
config = tomllib.loads(Path(sys.argv[1]).read_text())
assert config['model'] == 'managed'
assert config['skills']['config'] == [
    {'path': '/public/skill one/SKILL.md', 'enabled': False},
    {'path': '/public/日本語/SKILL.md', 'enabled': True},
]
PY
  cmp "$TEST_HOME/.config/codex/AGENTS.md" "$TEST_HOME/.codex/AGENTS.md"
}

@test "Codex managed sync selects the old home only through explicit CODEX_HOME" {
  local old_home="$TEST_HOME/.codex-app" before
  HOME="$TEST_HOME" CODEX_HOME="$old_home" bash "$SYNC_COMMAND"
  assert_managed_home "$TEST_HOME/.codex"
  assert_managed_home "$old_home"

  printf 'legacy-only hooks\n' >"$old_home/hooks.json"
  printf 'dummy legacy authentication\n' >"$old_home/auth.json"
  before="$(snapshot_tree "$old_home")"
  env -u CODEX_HOME HOME="$TEST_HOME" bash "$SYNC_COMMAND"
  assert_managed_home "$TEST_HOME/.codex"
  [ "$(snapshot_tree "$old_home")" = "$before" ]

  HOME="$TEST_HOME" CODEX_HOME="$old_home" bash "$SYNC_COMMAND"
  assert_managed_home "$old_home"
  [ "$(cat "$old_home/auth.json")" = 'dummy legacy authentication' ]
  [ ! -e "$old_home/.managed-config-seeded" ]
}

@test "Codex 初回同期はキャッシュ内だけにある AI CLI を読み込む" {
  local runtime_bin="$BATS_TEST_TMPDIR/ai-runtime" tool
  mkdir -p "$runtime_bin" "$TEST_HOME/.cache" "$TEST_HOME/.config/nix-devshell/lib"
  cp "$PROJECT_ROOT/private_dot_config/nix-devshell/lib/ensure-env.sh" \
    "$TEST_HOME/.config/nix-devshell/lib/ensure-env.sh"
  for tool in claude codex agy; do
    printf '#!/bin/sh\nexit 0\n' >"$runtime_bin/$tool"
    chmod +x "$runtime_bin/$tool"
  done
  printf 'export PATH=%q\n' "$runtime_bin:$PATH" >"$TEST_HOME/.cache/nix-devshell-global-env.bash"
  python3 - "$PLUGIN_SYNC_BIN/sync-skills-plugin" <<'PY'
import sys
from pathlib import Path

path = Path(sys.argv[1])
source = path.read_text().replace('args = sys.argv[1:]', '''import subprocess
for tool in ("claude", "codex", "agy"):
    subprocess.run([tool, "--version"], check=True)
args = sys.argv[1:]''')
path.write_text(source)
PY
  # 呼出元に既存 CLI があっても、cache の読込み前はこの検査を失敗させる。
  mkdir -p "$BATS_TEST_TMPDIR/bootstrap-bin"
  local executable
  for tool in python3 mkdir dirname mktemp cp chmod mv rm; do
    executable="$(command -v "$tool")"
    ln -s "$executable" "$BATS_TEST_TMPDIR/bootstrap-bin/$tool"
  done

  run env HOME="$TEST_HOME" PATH="$PLUGIN_SYNC_BIN:$BATS_TEST_TMPDIR/bootstrap-bin" /bin/bash "$SYNC_COMMAND"

  [ "$status" -eq 0 ] || printf '%s\n' "$output" >&3
  [ "$status" -eq 0 ]
  [ -f "$TEST_HOME/.codex/AGENTS.md" ]
}

@test "Codex 管理設定 syncs native and explicit CODEX_HOME including WSL" {
  local codex_home="$BATS_TEST_TMPDIR/custom codex home"
  mkdir -p "$TEST_HOME/.codex-app"
  HOME="$TEST_HOME" CODEX_HOME="$codex_home" WSL_DISTRO_NAME=Ubuntu-24.04 bash "$SYNC_COMMAND"
  assert_managed_home "$TEST_HOME/.codex"
  assert_managed_home "$codex_home"
  python3 - "$PLUGIN_SYNC_LOG" "$TEST_HOME" "$codex_home" <<'PY'
import sys
from pathlib import Path
blocks = [block for block in Path(sys.argv[1]).read_bytes().split(b"\0\0") if block]
calls = [[item.decode() for item in block.split(b"\0") if item] for block in blocks]
homes = ["--codex-home", f"{sys.argv[2]}/.codex", "--codex-home", sys.argv[3]]
assert calls == [homes, ["--verify-only", *homes]]
PY
}

@test "Codex managed sync deduplicates trailing slashes and aliases of the same home" {
  mkdir -p "$TEST_HOME/.codex"
  ln -s "$TEST_HOME" "$BATS_TEST_TMPDIR/home-alias"
  TEST_HOME="$BATS_TEST_TMPDIR/home-alias"
  local alias="$BATS_TEST_TMPDIR/codex-alias" selected
  ln -s "$TEST_HOME/.codex" "$alias"
  for selected in "$TEST_HOME/.codex/" "$alias"; do
    : >"$PLUGIN_SYNC_LOG"
    run env HOME="$TEST_HOME" CODEX_HOME="$selected" bash "$SYNC_COMMAND"
    [ "$status" -eq 0 ] || printf '%s\n' "$output" >&3
    [ "$status" -eq 0 ]
    python3 - "$PLUGIN_SYNC_LOG" "$TEST_HOME/.codex" <<'PY'
import sys
from pathlib import Path
for call in Path(sys.argv[1]).read_bytes().split(b"\0\0"):
    if call:
        arguments = call.decode().split("\0")
        assert arguments.count("--codex-home") == 1, arguments
        assert arguments[arguments.index("--codex-home") + 1] == str(Path(sys.argv[2]).resolve())
PY
  done
}

@test "Codex managed sync preserves a trailing newline in an explicit home path" {
  local codex_home="$BATS_TEST_TMPDIR/"$'custom-home\n'
  mkdir -p "$codex_home"

  run env HOME="$TEST_HOME" CODEX_HOME="$codex_home" bash "$SYNC_COMMAND"

  [ "$status" -eq 0 ] || printf '%s\n' "$output" >&3
  [ "$status" -eq 0 ]
  [ -f "$codex_home/config.toml" ]
  [ ! -e "${codex_home%$'\n'}/config.toml" ]
}

@test "Codex managed sync preserves settings saved after the final merge process" {
  local real_python
  real_python="$(command -v python3)"
  mkdir -p "$TEST_HOME/.codex"
  printf 'model = "local"\n' >"$TEST_HOME/.codex/config.toml"
  cat >"$PLUGIN_SYNC_BIN/python3" <<'SH'
#!/usr/bin/env bash
"$REAL_PYTHON" "$@" || exit "$?"
if [[ "${2:-}" == "$HOME/.config/codex/config.toml" ]]; then
  count=0
  [[ ! -f "$HOME/merge-count" ]] || count=$(cat "$HOME/merge-count")
  printf '%s\n' "$((count + 1))" >"$HOME/merge-count"
  if ((count == 1)); then
    printf '\n[projects."/fixture/new-project"]\ntrust_level = "trusted"\n' >>"$HOME/.codex/config.toml"
    touch "$HOME/settings-saved"
  fi
fi
SH
  chmod +x "$PLUGIN_SYNC_BIN/python3"

  run env HOME="$TEST_HOME" REAL_PYTHON="$real_python" bash "$SYNC_COMMAND"

  [ "$status" -eq 0 ] || printf '%s\n' "$output" >&3
  [ "$status" -eq 0 ]
  [ -f "$TEST_HOME/settings-saved" ]
  grep -Fq '[projects."/fixture/new-project"]' "$TEST_HOME/.codex/config.toml"
  grep -Fq 'trust_level = "trusted"' "$TEST_HOME/.codex/config.toml"
}

@test "Codex managed sync rejects an update during merge without overwriting it" {
  local real_python
  real_python="$(command -v python3)"
  mkdir -p "$TEST_HOME/.codex"
  printf 'model = "local"\n' >"$TEST_HOME/.codex/config.toml"
  cat >"$PLUGIN_SYNC_BIN/python3" <<'SH'
#!/usr/bin/env bash
if [[ "${2:-}" == "$HOME/.config/codex/config.toml" ]]; then
  exec "$REAL_PYTHON" -c '
import os, sys
from pathlib import Path
sys.argv = sys.argv[1:]
original_write = Path.write_text
home = Path(os.environ["HOME"])
def write(path, *args, **kwargs):
    result = original_write(path, *args, **kwargs)
    if path.name.startswith("config.toml.tmp."):
        counter = home / "merge-count"
        count = int(counter.read_text()) + 1 if counter.exists() else 1
        original_write(counter, str(count))
        with (home / ".codex/config.toml").open("a") as output:
            output.write(f"\n[projects.\"/fixture/concurrent-{count}\"]\ntrust_level = \"trusted\"\n")
    return result
Path.write_text = write
exec(compile(sys.stdin.read(), "<stdin>", "exec"))
' "$@"
fi
exec "$REAL_PYTHON" "$@"
SH
  chmod +x "$PLUGIN_SYNC_BIN/python3"

  run env HOME="$TEST_HOME" REAL_PYTHON="$real_python" bash "$SYNC_COMMAND"

  [ "$status" -ne 0 ]
  [[ "$output" == *"changed during merge"* ]]
  grep -Fq '[projects."/fixture/concurrent-3"]' "$TEST_HOME/.codex/config.toml"
  [ -z "$(find "$TEST_HOME" -name '*.tmp.*' -print)" ]
}

@test "Codex 管理設定 reports required skills plugin sync failure" {
  mkdir -p "$TEST_HOME/.codex"
  printf 'model = "local before plugin sync"\n' >"$TEST_HOME/.codex/config.toml"

  run env -u CODEX_HOME HOME="$TEST_HOME" FAIL_SKILLS_PLUGIN_SYNC=1 bash "$SYNC_COMMAND"

  [ "$status" -ne 0 ]
  [[ "$output" == *"skills-plugin"* ]]
  [ "$(cat "$TEST_HOME/.codex/config.toml")" = 'model = "local before plugin sync"' ]
  [ ! -e "$TEST_HOME/.codex/hooks.json" ]
}

@test "Codex 管理設定 rejects obsolete selectors without writing settings" {
  local selector
  for selector in all config hooks rules environment agents unknown --unknown; do
    run env -u CODEX_HOME HOME="$TEST_HOME" bash "$SYNC_COMMAND" "$selector"
    [ "$status" -eq 2 ]
    [[ "$output" == *'Usage: sync-codex-managed-config'* ]]
    [ ! -e "$TEST_HOME/.codex" ]
  done
}

@test "Codex 管理設定 validates every home before replacing any existing file" {
  mkdir -p "$TEST_HOME/.codex" "$TEST_HOME/explicit-codex-home"
  printf 'model = "local"\n' >"$TEST_HOME/.codex/config.toml"
  printf 'local hooks\n' >"$TEST_HOME/.codex/hooks.json"
  printf 'model = \n' >"$TEST_HOME/explicit-codex-home/config.toml"

  run env CODEX_HOME="$TEST_HOME/explicit-codex-home" HOME="$TEST_HOME" bash "$SYNC_COMMAND"

  [ "$status" -ne 0 ]
  [ "$(cat "$TEST_HOME/.codex/config.toml")" = 'model = "local"' ]
  [ "$(cat "$TEST_HOME/.codex/hooks.json")" = 'local hooks' ]
  [ "$(cat "$TEST_HOME/explicit-codex-home/config.toml")" = 'model = ' ]
  [ ! -e "$TEST_HOME/.codex/AGENTS.md" ]
  [[ "$output" == *prepare* ]]
  [[ "$output" == *"$TEST_HOME/explicit-codex-home/config.toml"* ]]
  [ -z "$(find "$TEST_HOME" -name '*.tmp.*' -print)" ]
}

@test "Codex 管理設定 leaves existing files untouched when a managed source is missing" {
  mkdir -p "$TEST_HOME/.codex"
  printf 'model = "local"\n' >"$TEST_HOME/.codex/config.toml"
  mv "$TEST_HOME/.config/codex/AGENTS.md" "$BATS_TEST_TMPDIR/retained-AGENTS.md"

  run env -u CODEX_HOME HOME="$TEST_HOME" bash "$SYNC_COMMAND"

  [ "$status" -ne 0 ]
  [ "$(cat "$TEST_HOME/.codex/config.toml")" = 'model = "local"' ]
  [ ! -e "$TEST_HOME/.codex/hooks.json" ]
  [[ "$output" == *prepare* ]]
  [[ "$output" == *"$TEST_HOME/.config/codex/AGENTS.md"* ]]
}

@test "Codex 管理設定 does not replace files when reading a source fails during preparation" {
  local bin="$BATS_TEST_TMPDIR/bin"
  mkdir -p "$bin" "$TEST_HOME/.codex"
  printf 'model = "local"\n' >"$TEST_HOME/.codex/config.toml"
  cat >"$bin/cp" <<'SH'
#!/usr/bin/env bash
echo 'simulated source read failure' >&2
exit 74
SH
  chmod +x "$bin/cp"

  run env -u CODEX_HOME PATH="$bin:$PATH" HOME="$TEST_HOME" bash "$SYNC_COMMAND"

  [ "$status" -ne 0 ]
  [ "$(cat "$TEST_HOME/.codex/config.toml")" = 'model = "local"' ]
  [ ! -e "$TEST_HOME/.codex/hooks.json" ]
  [[ "$output" == *prepare* ]]
  [[ "$output" == *"$TEST_HOME/.codex/hooks.json"* ]]
  [ -z "$(find "$TEST_HOME" -name '*.tmp.*' -print)" ]
}

@test "Codex 管理設定 retains completed replacements and converges after a write failure" {
  local bin="$BATS_TEST_TMPDIR/bin"
  local real_mv
  real_mv="$(command -v mv)"
  mkdir -p "$bin" "$TEST_HOME/explicit-codex-home"
  printf 'local hooks\n' >"$TEST_HOME/explicit-codex-home/hooks.json"
  cat >"$bin/mv" <<'SH'
#!/usr/bin/env bash
if [ "${@: -1}" = "$FAIL_TARGET" ]; then
  echo 'simulated rename failure' >&2
  exit 74
fi
exec "$REAL_MV" "$@"
SH
  chmod +x "$bin/mv"

  run env CODEX_HOME="$TEST_HOME/explicit-codex-home" PATH="$bin:$PATH" REAL_MV="$real_mv" \
    FAIL_TARGET="$TEST_HOME/explicit-codex-home/hooks.json" HOME="$TEST_HOME" bash "$SYNC_COMMAND"

  [ "$status" -ne 0 ]
  assert_managed_home "$TEST_HOME/.codex"
  [ "$(cat "$TEST_HOME/explicit-codex-home/hooks.json")" = 'local hooks' ]
  [[ "$output" == *apply* ]]
  [[ "$output" == *"$TEST_HOME/explicit-codex-home/hooks.json"* ]]
  [ -z "$(find "$TEST_HOME" -name '*.tmp.*' -print)" ]

  env CODEX_HOME="$TEST_HOME/explicit-codex-home" HOME="$TEST_HOME" bash "$SYNC_COMMAND"
  assert_managed_home "$TEST_HOME/.codex"
  assert_managed_home "$TEST_HOME/explicit-codex-home"
}

prepare_chezmoi_fixture() {
  CHEZMOI_SOURCE="$BATS_TEST_TMPDIR/source"
  local config="$BATS_TEST_TMPDIR/chezmoi.yaml"
  SYNC_LOG_PATH="$BATS_TEST_TMPDIR/sync.log"
  local spy="$BATS_TEST_TMPDIR/count-sync"
  mkdir -p "$CHEZMOI_SOURCE/private_dot_config" "$CHEZMOI_SOURCE/private_dot_local/bin" \
    "$CHEZMOI_SOURCE/private_dot_config/nix-devshell"
  copy_codex_skills_retirement_inputs "$CHEZMOI_SOURCE"
  cp -R "$PROJECT_ROOT/private_dot_config/codex" "$CHEZMOI_SOURCE/private_dot_config/codex"
  cp "$PROJECT_ROOT/private_dot_config/nix-devshell/skills-plugin.json" \
    "$CHEZMOI_SOURCE/private_dot_config/nix-devshell/skills-plugin.json"
  cp "$SYNC_COMMAND" "$CHEZMOI_SOURCE/private_dot_local/bin/executable_sync-codex-managed-config"
  cp "$PROJECT_ROOT/private_dot_local/bin/executable_sync-skills-plugin" \
    "$CHEZMOI_SOURCE/private_dot_local/bin/executable_sync-skills-plugin"
  cp "$PROJECT_ROOT"/run_onchange_after_codex-*.sh.tmpl "$CHEZMOI_SOURCE/"
  printf '{}\n' >"$config"
  cat >"$spy" <<'SH'
#!/usr/bin/env bash
printf '%s\n' "${*:-sync}" >>"$SYNC_LOG"
exec "$HOME/.local/bin/sync-codex-managed-config" "$@"
SH
  chmod +x "$spy"
  CHEZMOI_APPLY=(env HOME="$TEST_HOME" CHEZMOI_SOURCE_DIR="$CHEZMOI_SOURCE"
    PLUGIN_SYNC_SOURCE="$PLUGIN_SYNC_SOURCE" SKILLS_PLUGIN_SYNC="$PLUGIN_SYNC_BIN/sync-skills-plugin"
    PATH="$PLUGIN_SYNC_BIN:$TEST_HOME/.local/bin:$PATH" SYNC_LOG="$SYNC_LOG_PATH" CODEX_MANAGED_CONFIG_SYNC="$spy"
    chezmoi --source "$CHEZMOI_SOURCE" --destination "$TEST_HOME" --config "$config"
    --persistent-state "$BATS_TEST_TMPDIR/state.boltdb" apply)

}

@test "chezmoi syncs Codex 管理設定 once for each managed source or synchronizer change" {
  prepare_chezmoi_fixture

  run "${CHEZMOI_APPLY[@]}"
  [ "$status" -eq 0 ]
  printf 'sync\n--verify-only\n' >"$BATS_TEST_TMPDIR/expected-sync.log"
  cmp "$BATS_TEST_TMPDIR/expected-sync.log" "$SYNC_LOG_PATH"
  [ ! -d "$TEST_HOME/.codex-app" ]

  local changed count=2
  for changed in private_dot_config/codex/AGENTS.md private_dot_config/codex/config.toml.tmpl \
    private_dot_config/codex/environments/environment.toml private_dot_config/codex/hooks.json \
    private_dot_config/codex/rules/default.rules.tmpl private_dot_config/nix-devshell/skills-plugin.json \
    private_dot_local/bin/executable_sync-codex-managed-config \
    private_dot_local/bin/executable_sync-skills-plugin; do
    printf '\n' >>"$CHEZMOI_SOURCE/$changed"
    printf 'local drift\n' >"$TEST_HOME/.codex/AGENTS.md"
    run "${CHEZMOI_APPLY[@]}"
    [ "$status" -eq 0 ]
    count=$((count + 2))
    [ "$(wc -l <"$SYNC_LOG_PATH")" -eq "$count" ]
    cmp "$TEST_HOME/.config/codex/AGENTS.md" "$TEST_HOME/.codex/AGENTS.md"
    cmp "$TEST_HOME/.config/codex/hooks.json" "$TEST_HOME/.codex/hooks.json"
    cmp "$TEST_HOME/.config/codex/rules/default.rules" "$TEST_HOME/.codex/rules/default.rules"
    cmp "$TEST_HOME/.config/codex/environments/environment.toml" "$TEST_HOME/.codex/environments/environment.toml"
  done

  run "${CHEZMOI_APPLY[@]}"
  [ "$status" -eq 0 ]
  [ "$(wc -l <"$SYNC_LOG_PATH")" -eq "$count" ]
}

@test "Codex managed sync upgrades dotfiles while preserving local denies" {
  prepare_chezmoi_fixture
  local explicit_home="$BATS_TEST_TMPDIR/explicit-codex-home"
  mkdir -p "$TEST_HOME/.codex" "$explicit_home"
  cat >"$TEST_HOME/.codex/config.toml" <<'EOF'
[permissions.dotfiles.filesystem]
":slash_tmp" = "deny"
"~/.orca-remote/orcad-previous/out/cli/index.js" = "read"
"~/.cache/nix-devshell-global-env.bash.codex" = "read"
"~/runtime/human-validation.md" = "read"

[permissions.dotfiles.filesystem."/tmp/codex"]
"." = "write"
"**/local-secret.txt" = "deny"

[permissions.dotfiles.filesystem."~/ghq/github.com"]
"." = "read"
"**/.env" = "deny"
"**/credentials.json" = "deny"
"**/local-secret.txt" = "deny"

[permissions.dotfiles.filesystem."/nix"]
"private-fixture" = "deny"

[permissions.dotfiles.filesystem."/var/custom-workspace"]
"." = "write"
"**/local-secret.txt" = "deny"

[permissions.dotfiles.filesystem."~/orca/workspaces"]
"**/.env" = "deny"

[permissions.dotfiles.network.domains]
"registry.npmjs.org" = "deny"
"private.example" = "deny"
"obsolete.example" = "allow"

[permissions.dotfiles-secure.network.domains]
"old-private.example" = "deny"
EOF
  cat >"$explicit_home/config.toml" <<'EOF'
[permissions.dotfiles.filesystem]
":slash_tmp" = "read"
"~/orca/workspaces/allowed-checkout" = "read"

[permissions.dotfiles.filesystem."/tmp/codex"]
"." = "deny"

[permissions.dotfiles.filesystem."~/orca/workspaces"]
"**/.env" = "deny"
EOF

  run env CODEX_HOME="$explicit_home" "${CHEZMOI_APPLY[@]}"
  [ "$status" -eq 0 ] || printf '%s\n' "$output" >&3
  [ "$status" -eq 0 ]
  python3 - "$TEST_HOME/.config/codex/config.toml" "$TEST_HOME/.codex/config.toml" \
    "$explicit_home/config.toml" <<'PY'
import sys
import tomllib
from pathlib import Path

managed, migrated, custom = (
    tomllib.loads(Path(path).read_text())["permissions"] for path in sys.argv[1:]
)

daily = managed["dotfiles"]["filesystem"]
assert daily[":root"] == daily[":slash_tmp"] == "deny"
assert daily["/tmp/codex"]["."] == "write"
assert daily["/tmp/codex"]["**/.env"] == "deny"
migrated_daily = migrated["dotfiles"]["filesystem"]
assert migrated_daily[":root"] == migrated_daily[":slash_tmp"] == "deny"
assert migrated_daily["/tmp/codex"]["."] == "write"
assert migrated_daily["/tmp/codex"]["**/local-secret.txt"] == "deny"
assert migrated_daily["~/ghq/github.com"] == {
    ".": "read", "**/.env": "deny", "**/credentials.json": "deny", "**/local-secret.txt": "deny",
}
assert migrated_daily["/nix"] == {".": "read", "private-fixture": "deny"}
assert migrated_daily["/var/custom-workspace"] == {"**/local-secret.txt": "deny"}
fixture_home = Path(sys.argv[2]).parent.parent
if fixture_home.is_relative_to("/tmp/codex"):
    assert migrated_daily["~/orca/workspaces"] == {"**/.env": "deny"}
else:
    assert "~/orca/workspaces" not in migrated_daily
assert "~/.orca-remote/orcad-previous/out/cli/index.js" not in migrated_daily
assert "~/.cache/nix-devshell-global-env.bash.codex" not in migrated_daily
assert "~/runtime/human-validation.md" not in migrated_daily
assert migrated_daily[str(Path(sys.argv[3]).parent / "auth.json")] == "deny"
domains = migrated["dotfiles"]["network"]["domains"]
assert domains["registry.npmjs.org"] == domains["private.example"] == "deny"
assert "obsolete.example" not in domains
assert domains["old-private.example"] == "deny"
assert set(managed) == set(migrated) == set(custom) == {"dotfiles"}
assert custom["dotfiles"]["filesystem"][":slash_tmp"] == "deny"
assert custom["dotfiles"]["filesystem"]["/tmp/codex"]["."] == "deny"
assert custom["dotfiles"]["filesystem"]["~/orca/workspaces"] == {"**/.env": "deny"}
PY

  cp "$TEST_HOME/.codex/config.toml" "$BATS_TEST_TMPDIR/migrated-config.toml"
  cp "$explicit_home/config.toml" "$BATS_TEST_TMPDIR/explicit-config.toml"
  run env HOME="$TEST_HOME" CODEX_HOME="$explicit_home" \
    "$TEST_HOME/.local/bin/sync-codex-managed-config"
  [ "$status" -eq 0 ]
  cmp "$BATS_TEST_TMPDIR/migrated-config.toml" "$TEST_HOME/.codex/config.toml"
  cmp "$BATS_TEST_TMPDIR/explicit-config.toml" "$explicit_home/config.toml"
}

@test "Codex permissions read only the verified plugin cache for each managed home" {
  prepare_chezmoi_fixture
  local explicit_home="$BATS_TEST_TMPDIR/explicit-codex-home"
  local codex_home version
  version="$(jq -r '.version' "$PROJECT_ROOT/private_dot_config/nix-devshell/skills-plugin.json")"
  mkdir -p "$explicit_home"
  for codex_home in "$TEST_HOME/.codex" "$explicit_home"; do
    mkdir -p "$codex_home"
    local cache_root="$codex_home/plugins/cache/treflebonbon/treflebonbon-skills"
    printf '[permissions."%s".filesystem."%s"]\n"." = "read"\n' \
      dotfiles "$cache_root" dotfiles-secure "$cache_root" >"$codex_home/config.toml"
    printf '[permissions."%s".filesystem."%s"]\n"**/local-cache-note.txt" = "deny"\n' \
      dotfiles "$cache_root/$version" dotfiles-secure "$cache_root/$version" \
      >>"$codex_home/config.toml"
  done

  run env CODEX_HOME="$explicit_home" "${CHEZMOI_APPLY[@]}"
  [ "$status" -eq 0 ] || printf '%s\n' "$output" >&3
  [ "$status" -eq 0 ]
  python3 - "$TEST_HOME/.codex/config.toml" "$explicit_home/config.toml" \
    "$TEST_HOME/.config/nix-devshell/skills-plugin.json" <<'PY'
import json
import sys, tomllib
from pathlib import Path
version = json.loads(Path(sys.argv[3]).read_text())['version']
for config_path in sys.argv[1:3]:
    config = tomllib.loads(Path(config_path).read_text())
    cache_root = Path(
        Path(config_path).parent
        / "plugins/cache/treflebonbon/treflebonbon-skills"
    )
    cache_path = str(cache_root / version)
    assert config["default_permissions"] == ":workspace"
    assert set(config["permissions"]) == {"dotfiles"}
    filesystem = config["permissions"]["dotfiles"]["filesystem"]
    assert filesystem[":root"] == "deny"
    assert filesystem[cache_path]["."] == "read"
    assert filesystem[cache_path]["**/local-cache-note.txt"] == "deny"
    for pattern in (
        "**/.env", "*/**/.env", "**/.env[!.r]*", "**/.envrc?*",
        "**/.env.example?*",
        "**/*.pem", "**/*.key", "**/*.pfx", "**/*.p12",
        "**/credentials.json", "**/credentials.*.json",
        "**/secret.json", "**/secrets.json", "**/service-account*.json",
    ):
        assert filesystem[cache_path][pattern] == "deny", pattern
    assert str(cache_root) not in filesystem
    assert str(cache_root.parent) not in filesystem
    assert not any(
        path.startswith(str(cache_root) + "/") and path != cache_path
        for path in filesystem
    )
PY

  run env HOME="$TEST_HOME" CODEX_HOME="$explicit_home" "$SYNC_COMMAND" --verify-only
  [ "$status" -eq 0 ] || printf '%s\n' "$output" >&3
  [ "$status" -eq 0 ]
}

@test "Codex managed sync does not publish cache grants when payload verification fails" {
  prepare_chezmoi_fixture
  mkdir -p "$TEST_HOME/.codex"
  printf 'model = "previous config"\n' >"$TEST_HOME/.codex/config.toml"

  run env PLUGIN_SYNC_VERIFY_FAIL=1 "${CHEZMOI_APPLY[@]}"

  [ "$status" -ne 0 ]
  [ "$(cat "$TEST_HOME/.codex/config.toml")" = 'model = "previous config"' ]
  [ ! -e "$TEST_HOME/.codex/hooks.json" ]
}

@test "Codex managed --verify-only checks exact cache grants without mutating installed state" {
  prepare_chezmoi_fixture
  local explicit_home="$BATS_TEST_TMPDIR/explicit-codex-home"
  local home install index=0 version
  mkdir -p "$TEST_HOME/.codex-app" "$explicit_home"
  run env CODEX_HOME="$explicit_home" "${CHEZMOI_APPLY[@]}"
  [ "$status" -eq 0 ] || printf '%s\n' "$output" >&3
  [ "$status" -eq 0 ]

  version="$(jq -r '.version' "$PROJECT_ROOT/private_dot_config/nix-devshell/skills-plugin.json")"
  for home in "$TEST_HOME/.codex" "$explicit_home"; do
    cp "$home/config.toml" "$BATS_TEST_TMPDIR/config-$index.toml"
    install="$home/plugins/cache/treflebonbon/treflebonbon-skills/$version"
    cp -R "$install" "$BATS_TEST_TMPDIR/install-$index"
    index=$((index + 1))
  done
  cp "$PLUGIN_SYNC_LOG" "$BATS_TEST_TMPDIR/sync-before-verify.log"

  run env HOME="$TEST_HOME" CODEX_HOME="$explicit_home" \
    "$TEST_HOME/.local/bin/sync-codex-managed-config" --verify-only
  [ "$status" -eq 0 ] || printf '%s\n' "$output" >&3
  [ "$status" -eq 0 ]
  printf '%s\n' "$output" >"$BATS_TEST_TMPDIR/verify-output.json"
  python3 - "$BATS_TEST_TMPDIR/verify-output.json" "$TEST_HOME" "$explicit_home" "$version" <<'PY'
import json
import sys
from pathlib import Path

result = json.loads(Path(sys.argv[1]).read_text())
root, explicit, version = sys.argv[2:]
homes = [str(Path(root, ".codex").resolve()), str(Path(explicit).resolve())]
assert result["status"] == "verified"
assert result["codex_homes"] == homes
records = result["results"]["codex"]
assert [record["codex_home"] for record in records] == homes
for record in records:
    assert record["install_path"].endswith(f"/plugins/cache/treflebonbon/treflebonbon-skills/{version}")
    assert [profile["profile"] for profile in record["profiles"]] == ["dotfiles"]
    assert all("**/credentials.json" in profile["denied_globs"] for profile in record["profiles"])
PY

  index=0
  for home in "$TEST_HOME/.codex" "$explicit_home"; do
    cmp "$BATS_TEST_TMPDIR/config-$index.toml" "$home/config.toml"
    diff -r "$BATS_TEST_TMPDIR/install-$index" "$home/plugins/cache/treflebonbon/treflebonbon-skills/$version"
    index=$((index + 1))
  done
  python3 - "$PLUGIN_SYNC_LOG" "$BATS_TEST_TMPDIR/sync-before-verify.log" <<'PY'
import sys
from pathlib import Path

def calls(path):
    return [
        [item.decode() for item in block.split(b"\0") if item]
        for block in Path(path).read_bytes().split(b"\0\0") if block
    ]

before = calls(sys.argv[2])
after = calls(sys.argv[1])
assert after[:-1] == before
assert after[-1][0] == "--verify-only"
assert sum("--verify-only" not in call for call in after) == 1
PY

  home="$TEST_HOME/.codex"
  install="$home/plugins/cache/treflebonbon/treflebonbon-skills/$version"
  python3 - "$home/config.toml" "$install" "$(dirname "$install")" <<'PY'
import sys
from pathlib import Path

path = Path(sys.argv[1])
contents = path.read_text()
assert f'filesystem."{sys.argv[3]}"' not in contents
contents += f'\n[permissions."dotfiles".filesystem."{sys.argv[3]}"]\n"." = "read"\n'
path.write_text(contents)
PY
  cp "$home/config.toml" "$BATS_TEST_TMPDIR/broad-grant.toml"
  run env HOME="$TEST_HOME" CODEX_HOME="$explicit_home" \
    "$TEST_HOME/.local/bin/sync-codex-managed-config" --verify-only
  [ "$status" -ne 0 ]
  [[ "$output" == *"broad skills plugin cache grant"* ]]
  cmp "$BATS_TEST_TMPDIR/broad-grant.toml" "$home/config.toml"

  cp "$BATS_TEST_TMPDIR/config-0.toml" "$home/config.toml"
  local cache_root="$home/plugins/cache/treflebonbon/treflebonbon-skills"
  printf '\n[permissions."dotfiles".filesystem."%s"]\n"." = "write"\n' \
    "$cache_root" >>"$home/config.toml"
  cp "$home/config.toml" "$BATS_TEST_TMPDIR/broad-write-grant.toml"
  run env HOME="$TEST_HOME" CODEX_HOME="$explicit_home" \
    "$TEST_HOME/.local/bin/sync-codex-managed-config" --verify-only
  [ "$status" -ne 0 ]
  [[ "$output" == *"broad skills plugin cache grant"* ]]
  cmp "$BATS_TEST_TMPDIR/broad-write-grant.toml" "$home/config.toml"

  cp "$BATS_TEST_TMPDIR/config-0.toml" "$home/config.toml"
  printf '\n[permissions.dotfiles-secure]\nextends = ":workspace"\n' >>"$home/config.toml"
  cp "$home/config.toml" "$BATS_TEST_TMPDIR/retired-profile.toml"
  run env HOME="$TEST_HOME" CODEX_HOME="$explicit_home" "$SYNC_COMMAND" --verify-only
  [ "$status" -ne 0 ]
  [[ "$output" == *"retired dotfiles-secure profile remains"* ]]
  cmp "$BATS_TEST_TMPDIR/retired-profile.toml" "$home/config.toml"
}

@test "Codex 権限検査は文字列・tilde・再帰 glob の広い cache 許可を拒否する" {
  prepare_chezmoi_fixture
  run "${CHEZMOI_APPLY[@]}"
  [ "$status" -eq 0 ] || printf '%s\n' "$output" >&3
  [ "$status" -eq 0 ]
  local config="$TEST_HOME/.codex/config.toml" mode root
  cp "$config" "$BATS_TEST_TMPDIR/clean-config.toml"
  for mode in read write; do
    for root in "$TEST_HOME/.codex/plugins/cache" \
      "$TEST_HOME/.codex/plugins/cache/treflebonbon/treflebonbon-skills/old" \
      '~/.codex/plugins/cache' '~/.codex/plugins/cache/treflebonbon/treflebonbon-skills' \
      '~/.codex/plugins/**' '~/.codex/**' '/**'; do
      python3 - "$BATS_TEST_TMPDIR/clean-config.toml" "$config" "$root" "$mode" <<'PY'
import json
import re
import sys
import tomllib
from pathlib import Path

source, target, root, mode = sys.argv[1:]
contents, count = re.subn(
  r'(?m)^\[permissions\.dotfiles\.filesystem\]$',
  lambda match: match[0] + f'\n{json.dumps(root)} = {json.dumps(mode)}',
  Path(source).read_text(),
)
assert count == 1
assert tomllib.loads(contents)['permissions']['dotfiles']['filesystem'][root] == mode
Path(target).write_text(contents)
PY
      cp "$config" "$BATS_TEST_TMPDIR/permission-before.toml"
      run env HOME="$TEST_HOME" "$SYNC_COMMAND" --verify-only
      [ "$status" -ne 0 ]
      [[ "$output" == *"broad skills plugin cache grant"* ]]
      cmp "$config" "$BATS_TEST_TMPDIR/permission-before.toml"
    done
  done
}

@test "Codex cache の広いルールは既知の deny だけを安全と判定する" {
  prepare_chezmoi_fixture
  run "${CHEZMOI_APPLY[@]}"
  [ "$status" -eq 0 ] || printf '%s\n' "$output" >&3
  [ "$status" -eq 0 ]
  local config="$TEST_HOME/.codex/config.toml" root value
  cp "$config" "$BATS_TEST_TMPDIR/clean-config.toml"
  for root in "$TEST_HOME/.codex/plugins/cache" '~/.codex/plugins/**' '~/.codex/**' '/**'; do
    for value in '"deny"' '{".": "deny", "**/credentials.json": "deny"}' \
      '{".": "deny", "old/**": "read"}' '"future-mode"' '["read"]'; do
      python3 - "$BATS_TEST_TMPDIR/clean-config.toml" "$config" "$root" "$value" <<'PY'
import json
import re
import sys
from pathlib import Path

source, target, root, encoded = sys.argv[1:]
value = json.loads(encoded)
if isinstance(value, dict):
    rendered = '{' + ', '.join(f'{json.dumps(k)} = {json.dumps(v)}' for k, v in value.items()) + '}'
else:
    rendered = json.dumps(value)
contents, count = re.subn(
    r'(?m)^\[permissions\.dotfiles\.filesystem\]$',
    lambda match: match[0] + f'\n{json.dumps(root)} = {rendered}',
    Path(source).read_text(),
)
assert count == 1
Path(target).write_text(contents)
PY
      cp "$config" "$BATS_TEST_TMPDIR/permission-before.toml"
      run env HOME="$TEST_HOME" "$SYNC_COMMAND" --verify-only
      case "$value" in
      '"deny"' | '{".": "deny", "**/credentials.json": "deny"}') [ "$status" -eq 0 ] ;;
      *)
        [ "$status" -ne 0 ]
        [[ "$output" == *"broad skills plugin cache grant"* ]]
        ;;
      esac
      cmp "$config" "$BATS_TEST_TMPDIR/permission-before.toml"
    done
  done
}

@test "Codex managed --verify-only verifies existing homes without preparing files" {
  prepare_chezmoi_fixture
  local explicit_home="$TEST_HOME/explicit codex home"
  local missing_home="$TEST_HOME/missing codex home"
  local verifier_bin="$BATS_TEST_TMPDIR/readonly-plugin-bin"
  local before after missing_before missing_after result_status result_output real_chmod
  mkdir -p "$TEST_HOME/.codex-app" "$explicit_home"
  create_readonly_plugin_verifier "$verifier_bin"

  run env CODEX_HOME="$explicit_home" "${CHEZMOI_APPLY[@]}"
  [ "$status" -eq 0 ] || printf '%s\n' "$output" >&3
  [ "$status" -eq 0 ]

  missing_before="$(snapshot_tree "$TEST_HOME")"
  run env HOME="$TEST_HOME" CODEX_HOME="$missing_home" PLUGIN_SYNC_PIN="$PLUGIN_SYNC_PIN" \
    PATH="$verifier_bin:$PATH" bash "$SYNC_COMMAND" --verify-only
  result_status="$status"
  result_output="$output"
  missing_after="$(snapshot_tree "$TEST_HOME")"
  [ "$result_status" -ne 0 ]
  [[ "$result_output" == *"unverified fixture cache"* ]]
  [ "$missing_before" = "$missing_after" ]
  [ ! -e "$missing_home" ]

  real_chmod="$(command -v chmod)"
  "$real_chmod" -R a-w "$TEST_HOME"
  before="$(snapshot_tree "$TEST_HOME")"
  run env HOME="$TEST_HOME" CODEX_HOME="$explicit_home" PLUGIN_SYNC_PIN="$PLUGIN_SYNC_PIN" \
    PATH="$verifier_bin:$PATH" bash "$SYNC_COMMAND" --verify-only
  result_status="$status"
  result_output="$output"
  after="$(snapshot_tree "$TEST_HOME")"
  "$real_chmod" -R u+w "$TEST_HOME"
  [ "$result_status" -eq 0 ] || printf '%s\n' "$result_output" >&3
  [ "$result_status" -eq 0 ]
  [ "$before" = "$after" ]
  [ -z "$(find "$TEST_HOME" -name '*.tmp.*' -print)" ]
}

@test "Codex managed sync preserves config changes made by plugin installation" {
  prepare_chezmoi_fixture
  mkdir -p "$TEST_HOME/.codex"
  printf 'model = "local before plugin sync"\n' >"$TEST_HOME/.codex/config.toml"

  run env PLUGIN_SYNC_APPEND_CONFIG=1 "${CHEZMOI_APPLY[@]}"

  [ "$status" -eq 0 ] || printf '%s\n' "$output" >&3
  [ "$status" -eq 0 ]
  grep -Fq '[plugins."fixture-after-sync@fixture"]' "$TEST_HOME/.codex/config.toml"
  grep -Fq 'model = "gpt-6.3-astra"' "$TEST_HOME/.codex/config.toml"
}

@test "Codex 管理設定 repairs target drift and new CODEX_HOME only on explicit sync" {
  prepare_chezmoi_fixture
  "${CHEZMOI_APPLY[@]}"
  printf 'local drift\n' >"$TEST_HOME/.codex/hooks.json"
  local codex_home="$BATS_TEST_TMPDIR/new codex home"

  run env CODEX_HOME="$codex_home" "${CHEZMOI_APPLY[@]}"

  [ "$status" -eq 0 ]
  [ "$(wc -l <"$SYNC_LOG_PATH")" -eq 2 ]
  [ "$(cat "$TEST_HOME/.codex/hooks.json")" = 'local drift' ]
  [ ! -d "$codex_home" ]

  HOME="$TEST_HOME" CODEX_HOME="$codex_home" "$TEST_HOME/.local/bin/sync-codex-managed-config"

  cmp "$TEST_HOME/.config/codex/hooks.json" "$TEST_HOME/.codex/hooks.json"
  cmp "$TEST_HOME/.config/codex/AGENTS.md" "$codex_home/AGENTS.md"
  [ -f "$codex_home/config.toml" ]
}

@test "chezmoi retries failed Codex 管理設定 sync until the same source succeeds" {
  prepare_chezmoi_fixture
  export CODEX_HOME="$TEST_HOME/explicit-codex-home"
  "${CHEZMOI_APPLY[@]}"
  mkdir -p "$CODEX_HOME"
  printf 'model = \n' >"$CODEX_HOME/config.toml"
  printf '\n# Updated instructions\n' >>"$CHEZMOI_SOURCE/private_dot_config/codex/AGENTS.md"
  cp "$TEST_HOME/.codex/AGENTS.md" "$BATS_TEST_TMPDIR/previous-AGENTS.md"

  local attempt
  for attempt in 2 3; do
    run "${CHEZMOI_APPLY[@]}"
    [ "$status" -ne 0 ]
    [ "$(wc -l <"$SYNC_LOG_PATH")" -eq "$((attempt + 1))" ]
    cmp "$BATS_TEST_TMPDIR/previous-AGENTS.md" "$TEST_HOME/.codex/AGENTS.md"
  done

  printf 'model = "local"\n' >"$CODEX_HOME/config.toml"
  "${CHEZMOI_APPLY[@]}"
  [ "$(wc -l <"$SYNC_LOG_PATH")" -eq 6 ]
  cmp "$TEST_HOME/.config/codex/AGENTS.md" "$CODEX_HOME/AGENTS.md"

  "${CHEZMOI_APPLY[@]}"
  [ "$(wc -l <"$SYNC_LOG_PATH")" -eq 6 ]
}

# 実機の Orca のコマンドは保存しない。同じ形の合成の hook と、その hash を使う。
orca_fixture() {
  HOOKS="$TEST_HOME/.codex/hooks.json"
  ORCA_CMD="if [ -f '$TEST_HOME/.codex/.orca/agent-hooks/codex-hook.sh' ]; then /bin/sh '$TEST_HOME/.codex/.orca/agent-hooks/codex-hook.sh'; fi"
  MANAGED='{"hooks":{"SessionStart":[{"hooks":[{"type":"command","command":"managed-v1"}]}],"Stop":[{"hooks":[{"type":"command","command":"managed-v1"}]}]}}'
  printf '%s\n' "$MANAGED" >"$TEST_HOME/.config/codex/hooks.json"
  python3 - "$TEST_HOME" "$ORCA_CMD" >"$TEST_HOME/.config/codex/orca-hooks.json" <<'PY'
import hashlib, json, sys
group = {"hooks": [{"type": "command", "command": sys.argv[2].replace(sys.argv[1], "<HOME>"), "timeout": 10}]}
digest = hashlib.sha256(json.dumps(group, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
print(json.dumps({"SessionStart": digest, "Stop": digest}))
PY
  env -u CODEX_HOME HOME="$TEST_HOME" bash "$SYNC_COMMAND"
  # Orca は管理側のグループより前に登録する。信頼の記録はこの位置が鍵になる。
  jq --arg cmd "$ORCA_CMD" '.hooks |= map_values([{hooks:[{type:"command",command:$cmd,timeout:10}]}] + .)' \
    "$HOOKS" >"$HOOKS.next"
  mv "$HOOKS.next" "$HOOKS"
}

sync_managed() {
  env -u CODEX_HOME HOME="$TEST_HOME" bash "$SYNC_COMMAND"
}

@test "Codex の同期は Orca の hook を同じ位置に残して管理 hook を更新し、再実行で変えない" {
  orca_fixture
  cp "$HOOKS" "$BATS_TEST_TMPDIR/before.json"
  sync_managed
  cmp "$BATS_TEST_TMPDIR/before.json" "$HOOKS"

  sed -i 's/managed-v1/managed-v2/g' "$TEST_HOME/.config/codex/hooks.json"
  sync_managed
  diff -u <(jq -S '(.. | .command? | select(. == "managed-v1")) = "managed-v2"' "$BATS_TEST_TMPDIR/before.json") <(jq -S . "$HOOKS")
  cp "$HOOKS" "$BATS_TEST_TMPDIR/after.json"
  sync_managed
  cmp "$BATS_TEST_TMPDIR/after.json" "$HOOKS"
  [ "$(stat -c %a "$HOOKS")" = 600 ]
}

@test "Codex の同期は照合に合わない Orca の hook があれば何も置き換えずに止まる" {
  orca_fixture
  cp "$HOOKS" "$BATS_TEST_TMPDIR/known.json"
  sed -i 's/managed-v1/managed-v2/g' "$TEST_HOME/.config/codex/hooks.json"
  local change
  for change in \
    '.hooks.Stop[0].hooks[0].command += "; echo updated"' \
    '.hooks.Stop[0].hooks += [{"type":"command","command":"echo extra"}]' \
    '.hooks.Stop[0].matcher = "*"' \
    '.hooks.NewEvent = [.hooks.Stop[0]]' \
    '.hooks.Stop[0].hooks = [{"type":"http","url":"http://127.0.0.1/orca"}]' \
    '.hooks.Stop = [{hooks:[{type:"command",command:"local-1"}]},{hooks:[{type:"command",command:"local-2"}]},.hooks.Stop[0]]'; do
    jq "$change" "$BATS_TEST_TMPDIR/known.json" >"$HOOKS"
    cp "$HOOKS" "$BATS_TEST_TMPDIR/changed.json"
    cp "$TEST_HOME/.codex/rules/default.rules" "$BATS_TEST_TMPDIR/rules"
    printf '# managed rules v2\n' >"$TEST_HOME/.config/codex/rules/default.rules"
    run sync_managed
    [ "$status" -ne 0 ]
    [[ "$output" == *"Orca"* ]]
    cmp "$BATS_TEST_TMPDIR/changed.json" "$HOOKS"
    cmp "$BATS_TEST_TMPDIR/rules" "$TEST_HOME/.codex/rules/default.rules"
  done
}

@test "Codex の同期は Orca と無関係な未知の hook を管理版で置き換える" {
  orca_fixture
  jq '.hooks = {Stop:[{hooks:[{type:"command",command:"local-only"}]}]}' "$HOOKS" >"$HOOKS.next"
  mv "$HOOKS.next" "$HOOKS"
  sync_managed
  cmp "$TEST_HOME/.config/codex/hooks.json" "$HOOKS"
}

@test "Codex の同期は Orca の登録を含む不正な hooks.json を上書きしない" {
  orca_fixture
  printf '{bad orca' >"$HOOKS"
  run sync_managed
  [ "$status" -ne 0 ]
  [ "$(cat "$HOOKS")" = '{bad orca' ]
}

@test "Codex の同期の途中で Orca が登録した hook も残す" {
  orca_fixture
  cp "$HOOKS" "$BATS_TEST_TMPDIR/registered.json"
  cp "$TEST_HOME/.config/codex/hooks.json" "$HOOKS"
  export PLUGIN_SYNC_REPLACE_HOOKS="$BATS_TEST_TMPDIR/registered.json"
  sync_managed
  diff -u <(jq -S . "$BATS_TEST_TMPDIR/registered.json") <(jq -S . "$HOOKS")
}

@test "全体の chezmoi apply は Claude と Codex の Orca の hook を残して管理 hook を更新する" {
  prepare_chezmoi_fixture
  mkdir -p "$CHEZMOI_SOURCE/private_dot_claude" "$CHEZMOI_SOURCE/.chezmoitemplates"
  cp "$PROJECT_ROOT/private_dot_claude/settings.json.tmpl" "$CHEZMOI_SOURCE/private_dot_claude/"
  local claude="$TEST_HOME/.claude/settings.json" codex="$TEST_HOME/.codex/hooks.json"
  local cmd="/bin/sh '$TEST_HOME/.codex/.orca/agent-hooks/codex-hook.sh'"
  local group
  group="$(jq -cn --arg cmd "$cmd" '{hooks:[{type:"command",command:$cmd,timeout:10}]}')"
  # Claude と Codex の許可リストは、合成の hook の hash に差し替える。
  printf '%s' "$group" | chezmoi execute-template --with-stdin \
    '{{ dict "Stop" (mustFromJson .chezmoi.stdin | mustToJson | sha256sum) | mustToJson }}' \
    >"$CHEZMOI_SOURCE/.chezmoitemplates/claude-orca-hooks.json"
  python3 - "$TEST_HOME" "$group" >"$CHEZMOI_SOURCE/private_dot_config/codex/orca-hooks.json" <<'PY'
import hashlib, json, sys
group = json.loads(sys.argv[2].replace(sys.argv[1], "<HOME>"))
digest = hashlib.sha256(json.dumps(group, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
print(json.dumps({"Stop": digest}))
PY
  "${CHEZMOI_APPLY[@]}"

  jq --argjson group "$group" '.hooks.Stop += [$group]' "$claude" >"$claude.next"
  mv "$claude.next" "$claude"
  jq --argjson group "$group" '.hooks.Stop = [$group] + .hooks.Stop' "$codex" >"$codex.next"
  mv "$codex.next" "$codex"
  sed -i 's/"editorMode": "normal"/"editorMode": "vim"/' "$CHEZMOI_SOURCE/private_dot_claude/settings.json.tmpl"
  jq '.hooks.Stop[0].hooks[0].timeout = 31' "$CHEZMOI_SOURCE/private_dot_config/codex/hooks.json" >"$BATS_TEST_TMPDIR/managed.json"
  cp "$BATS_TEST_TMPDIR/managed.json" "$CHEZMOI_SOURCE/private_dot_config/codex/hooks.json"

  # --force は、差分の確認で利用者が上書きを選んだ場合にあたる。
  "${CHEZMOI_APPLY[@]}" --force
  jq -e --argjson group "$group" '.editorMode == "vim" and .hooks.Stop[-1] == $group' "$claude"
  jq -e --argjson group "$group" '.hooks.Stop[0] == $group and .hooks.Stop[1].hooks[0].timeout == 31' "$codex"

  cp "$claude" "$BATS_TEST_TMPDIR/claude.json"
  cp "$codex" "$BATS_TEST_TMPDIR/codex.json"
  "${CHEZMOI_APPLY[@]}"
  cmp "$BATS_TEST_TMPDIR/claude.json" "$claude"
  cmp "$BATS_TEST_TMPDIR/codex.json" "$codex"
}
