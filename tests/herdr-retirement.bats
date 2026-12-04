#!/usr/bin/env bats

setup() {
  bats_require_minimum_version 1.5.0
  PROJECT_ROOT="$(cd "$BATS_TEST_DIRNAME/.." && pwd)"
  export XDG_CACHE_HOME="$BATS_TEST_TMPDIR/nix-cache"
}

@test "the WSL user devShell supplies Herdr TUI from the current AI snapshot on Linux" {
  cd "$PROJECT_ROOT" || return
  run --separate-stderr nix eval --json --impure --no-write-lock-file --expr '
    let
      flake = builtins.getFlake (toString ./private_dot_config/nix-devshell);
    in builtins.mapAttrs (system: shells:
      builtins.mapAttrs (_name: shell:
        map (package: package.outPath == flake.inputs.llm-agents.packages.${system}.herdr.outPath)
          (builtins.filter (package: (package.pname or null) == "herdr") shell.nativeBuildInputs)
      ) shells
    ) flake.devShells
  '
  [ "$status" -eq 0 ] || { printf '%s\n' "$stderr" >&3; return 1; }
  jq -e '. == {
    "aarch64-darwin": {default: [], wsl: []},
    "aarch64-linux": {default: [], wsl: [true]},
    "x86_64-linux": {default: [], wsl: [true]}
  }' <<<"$output"
}

@test "Herdr TUI registration, skill, command and permission are absent from source" {
  local settings="$PROJECT_ROOT/private_dot_claude/settings.json.tmpl"
  [ ! -e "$PROJECT_ROOT/.herdr/herdr-plugin.toml" ]
  [ ! -e "$PROJECT_ROOT/run_after_setup-herdr.sh" ]
  [ ! -e "$PROJECT_ROOT/private_dot_local/bin/executable_herdr-ask" ]
  ! grep -Fq 'herdrdev/herdr/skills/herdr' "$PROJECT_ROOT/apm.yml"
  ! grep -Fq 'Bash(herdr worktree remove:*)' "$settings"
}

@test "Herdr TUI cutover requires explicit command retirement and preserves unrelated state" {
  local source="$BATS_TEST_TMPDIR/source" home="$BATS_TEST_TMPDIR/home"
  local baseline="34fa46fdd7a7cd8e30b910b2d5c0be5bebf30e63"
  local original="$BATS_TEST_TMPDIR/herdr-ask" backup="$BATS_TEST_TMPDIR/backup"
  local chezmoi
  chezmoi="$(command -v chezmoi)"
  mkdir -p "$source" "$home/.herdr/worktrees/legacy" "$home/.local/bin" "$backup"
  git -C "$PROJECT_ROOT" show "$baseline:private_dot_local/bin/executable_herdr-ask" >"$original"
  cp "$original" "$home/.local/bin/herdr-ask"
  chmod +x "$home/.local/bin/herdr-ask"
  printf 'unrelated command\n' >"$home/.local/bin/keep"
  cp "$PROJECT_ROOT/.chezmoiignore" "$source/.chezmoiignore"
  printf 'managed fixture\n' >"$source/dot_fixture"
  mkdir -p "$source/dot_herdr"
  printf 'ignored marker\n' >"$source/dot_herdr/ignored-marker"
  printf 'preserved TUI history\n' >"$home/.herdr/history"
  printf 'preserved worktree marker\n' >"$home/.herdr/worktrees/legacy/marker"

  run env HOME="$home" PATH="$(dirname "$chezmoi"):/usr/bin:/bin" \
    "$chezmoi" --source "$source" --destination "$home" \
    --config /dev/null --config-format toml --cache "$BATS_TEST_TMPDIR/cache" \
    --persistent-state "$BATS_TEST_TMPDIR/chezmoi-state" apply

  [ "$status" -eq 0 ] || { printf '%s\n' "$output" >&3; return 1; }
  [ "$(cat "$home/.herdr/history")" = 'preserved TUI history' ]
  [ "$(cat "$home/.herdr/worktrees/legacy/marker")" = 'preserved worktree marker' ]
  [ "$(cat "$home/.fixture")" = 'managed fixture' ]
  [ ! -e "$home/.herdr/ignored-marker" ]
  cmp -s "$original" "$home/.local/bin/herdr-ask"

  # The documented, approved one-file move is separate from chezmoi apply.
  mv -- "$home/.local/bin/herdr-ask" "$backup/herdr-ask"
  [ ! -e "$home/.local/bin/herdr-ask" ]
  [ ! -L "$home/.local/bin/herdr-ask" ]
  cmp -s "$original" "$backup/herdr-ask"
  run env PATH="$home/.local/bin:/usr/bin:/bin" bash --noprofile --norc -c 'command -v herdr-ask'
  [ "$status" -eq 1 ]
  [ "$(cat "$home/.local/bin/keep")" = 'unrelated command' ]
  [ "$(cat "$home/.herdr/history")" = 'preserved TUI history' ]
  [ "$(cat "$home/.herdr/worktrees/legacy/marker")" = 'preserved worktree marker' ]
}

@test "historical TUI integration recovery and current deployment preserve copy-env state" {
  local source="$BATS_TEST_TMPDIR/recovery-source"
  local deploy_source="$BATS_TEST_TMPDIR/recovery-deploy-source"
  local coexistence_source="$BATS_TEST_TMPDIR/coexistence-deploy-source"
  local reactivated_source="$BATS_TEST_TMPDIR/reactivated-deploy-source"
  local ai_source="private_dot_config/nix-devshell/modules/ai.nix"
  local baseline="34fa46fdd7a7cd8e30b910b2d5c0be5bebf30e63"
  local retired_baseline="a94bc68014fa79457a9a903f99de5b0a7c1ea587"
  local restore_patch="$PROJECT_ROOT/tests/fixtures/herdr/restore-tui.patch"
  local before="$BATS_TEST_TMPDIR/recovery-before"
  local future="$BATS_TEST_TMPDIR/future-llm"
  local home="$BATS_TEST_TMPDIR/recovery-home"
  local bin="$BATS_TEST_TMPDIR/recovery-bin"
  local state="$BATS_TEST_TMPDIR/herdr-state.json"
  local link_log="$BATS_TEST_TMPDIR/herdr-link.log"
  local chezmoi

  mkdir -p "$source"
  # The full recovery patch applies to the pre-coexistence configuration.
  (cd "$PROJECT_ROOT" && git archive "$retired_baseline") | tar -x -C "$source"
  (cd "$source" && git init -q -b main)

  mkdir -p "$coexistence_source"
  (cd "$PROJECT_ROOT" && git archive HEAD .chezmoiignore "$ai_source") | tar -x -C "$coexistence_source"
  (cd "$coexistence_source" && git init -q -b main)

  # A later unrelated skill update must survive the fixed TUI-only restoration.
  mkdir -p "$future"
  cat >"$future/flake.nix" <<'NIX'
{
  inputs.baseline.url = "github:numtide/llm-agents.nix/2b6455a7711d6dc90e42e555c1ddb504481268f4";
  outputs = { baseline, ... }: {
    packages = builtins.mapAttrs (_: packages: builtins.removeAttrs packages [ "herdr" ]) baseline.packages;
  };
}
NIX
  run bun --eval '
    import assert from "node:assert/strict";
    import { readFileSync, writeFileSync } from "node:fs";
    const [root, future] = process.argv.slice(-2);
    const manifest = readFileSync(`${root}/apm.yml`, "utf8");
    const revision = manifest.match(/mattpocock\/skills#([a-f0-9]{40})/)[1];
    for (const name of ["apm.yml", "apm.lock.yaml"]) {
      const file = `${root}/${name}`;
      writeFileSync(file, readFileSync(file, "utf8").replaceAll(revision, "1".repeat(40)));
    }
    const directory = `${root}/private_dot_config/nix-devshell`;
    const lock = JSON.parse(readFileSync(`${directory}/flake.lock`, "utf8"));
    const original = lock.nodes[lock.nodes[lock.root].inputs["llm-agents"]].original;
    const uri = `github:${original.owner}/${original.repo}/${original.rev}`;
    const flake = readFileSync(`${directory}/flake.nix`, "utf8");
    assert.equal(flake.split(uri).length, 2);
    writeFileSync(`${directory}/flake.nix`, flake.replace(uri, `path:${future}`));
  ' "$source" "$future"
  [ "$status" -eq 0 ]
  run --separate-stderr nix flake lock "path:$source/private_dot_config/nix-devshell"
  [ "$status" -eq 0 ] || { printf '%s\n' "$stderr" >&3; return 1; }

  evaluate_recovery_packages() {
    nix eval --json --impure --no-write-lock-file --expr "
      let
        flake = builtins.getFlake \"path:$source/private_dot_config/nix-devshell\";
        select = names: shell: map (p: { inherit (p) pname version drvPath; })
          (builtins.filter (p: builtins.elem (p.pname or \"\") names) shell.nativeBuildInputs);
        shells = names: builtins.mapAttrs (_: variants: builtins.mapAttrs (_: select names) variants) flake.devShells;
      in {
        tui = shells [ \"herdr\" ];
        ai = shells [ \"claude-code\" \"codex\" \"copilot-cli\" \"antigravity-cli\" ];
        normalInputHasHerdr = builtins.mapAttrs (_: packages: packages ? herdr) flake.inputs.llm-agents.packages;
      }
    "
  }
  run --separate-stderr evaluate_recovery_packages
  [ "$status" -eq 0 ] || { printf '%s\n' "$stderr" >&3; return 1; }
  printf '%s\n' "$output" >"$BATS_TEST_TMPDIR/packages-before.json"
  jq -e 'all(.normalInputHasHerdr[]; . == false) and all(.tui[]; .default == [] and .wsl == []) and all(.ai[]; (.default | length) == 4 and (.wsl | length) == 4)' <<<"$output"
  run --separate-stderr nix flake archive --json --dry-run --no-write-lock-file "path:$source/private_dot_config/nix-devshell"
  [ "$status" -eq 0 ]
  printf '%s\n' "$output" >"$BATS_TEST_TMPDIR/inputs-before.json"
  mkdir -p "$before"
  (cd "$source" && tar -cf - apm.yml apm.lock.yaml "$ai_source" \
    private_dot_claude/settings.json.tmpl private_dot_config/nix-devshell/flake.nix \
    private_dot_config/nix-devshell/flake.lock) | (cd "$before" && tar -xf -)

  # This fixture contains only the original TUI delta, never HEAD-to-baseline drift.
  (cd "$source" && git apply "$restore_patch")
  run --separate-stderr nix flake lock "path:$source/private_dot_config/nix-devshell"
  [ "$status" -eq 0 ] || { printf '%s\n' "$stderr" >&3; return 1; }
  run --separate-stderr nix flake archive --json --dry-run --no-write-lock-file "path:$source/private_dot_config/nix-devshell"
  [ "$status" -eq 0 ]
  printf '%s\n' "$output" >"$BATS_TEST_TMPDIR/inputs-after.json"
  mkdir -p "$source/.herdr"
  (cd "$PROJECT_ROOT" && git show "$baseline:.herdr/herdr-plugin.toml") >"$source/.herdr/herdr-plugin.toml"
  (cd "$PROJECT_ROOT" && git show "$baseline:run_after_setup-herdr.sh") >"$source/run_after_setup-herdr.sh"
  chmod +x "$source/run_after_setup-herdr.sh"

  [ -f "$source/run_after_setup-herdr.sh" ]
  [ -f "$source/.herdr/herdr-plugin.toml" ]
  # orca.yaml is repo-only and absent from this historical source tree.
  cmp -s <(grep -vx 'orca.yaml' "$PROJECT_ROOT/.chezmoiignore") "$source/.chezmoiignore"
  grep -Fq 'inputs.llm-agents-herdr-recovery.packages.${system}.herdr' "$source/$ai_source"
  grep -Fq 'herdrdev/herdr/skills/herdr#2ecf19a92fc3a7fff75b6ce3655ef04f4625ec01' "$source/apm.yml"
  grep -Fq 'content_hash: sha256:72177e911f55467de8737174072ec6bb08e30bbf62bceabcb69678e944398b18' \
    "$source/apm.lock.yaml"
  grep -Fq 'resolved_commit: 2ecf19a92fc3a7fff75b6ce3655ef04f4625ec01' "$source/apm.lock.yaml"
  grep -Fq 'Bash(herdr worktree remove:*)' "$source/private_dot_claude/settings.json.tmpl"
  grep -Fq 'Bash(git worktree remove:*)' "$source/private_dot_claude/settings.json.tmpl"

  run bun --eval '
    import assert from "node:assert/strict";
    import { readFileSync } from "node:fs";
    const [before, restored, records] = process.argv.slice(-3);
    const text = (root, name) => readFileSync(`${root}/${name}`, "utf8");
    const yaml = (root, name) => Bun.YAML.parse(text(root, name));
    const manifest = yaml(restored, "apm.yml");
    manifest.dependencies.apm = manifest.dependencies.apm.filter(entry => !entry.startsWith("herdrdev/herdr/skills/herdr#"));
    assert.deepStrictEqual(manifest, yaml(before, "apm.yml"));
    const lock = yaml(restored, "apm.lock.yaml");
    lock.dependencies = lock.dependencies.filter(entry => entry.repo_url !== "herdrdev/herdr");
    lock.deployments = lock.deployments.filter(entry => entry.active_owner !== "herdrdev/herdr/skills/herdr");
    assert.deepStrictEqual(lock, yaml(before, "apm.lock.yaml"));
    const nix = "private_dot_config/nix-devshell/modules/ai.nix";
    assert.equal(text(restored, nix).replace("    # --- Terminal Workspaces ---\n    inputs.llm-agents-herdr-recovery.packages.${system}.herdr\n\n", ""), text(before, nix));
    const settings = "private_dot_claude/settings.json.tmpl";
    assert.equal(text(restored, settings).replace("      \"Bash(herdr worktree remove:*)\",\n", ""), text(before, settings));
    const file = "private_dot_config/nix-devshell/flake.lock";
    const oldGraph = JSON.parse(text(before, file));
    const newGraph = JSON.parse(text(restored, file));
    assert.equal(newGraph.root, oldGraph.root);
    const inputs = newGraph.nodes[newGraph.root].inputs;
    const recovery = inputs["llm-agents-herdr-recovery"];
    assert.equal(newGraph.nodes[recovery].locked.rev, "2b6455a7711d6dc90e42e555c1ddb504481268f4");
    delete inputs["llm-agents-herdr-recovery"];
    const oldInputs = oldGraph.nodes[oldGraph.root].inputs;
    assert.deepStrictEqual(Object.keys(inputs).sort(), Object.keys(oldInputs).sort());
    const metadata = ({ inputs, ...node }) => node;
    for (const name of Object.keys(oldInputs)) {
      assert.deepStrictEqual(metadata(newGraph.nodes[inputs[name]]), metadata(oldGraph.nodes[oldInputs[name]]), name);
    }
    const beforeArchive = JSON.parse(readFileSync(`${records}/inputs-before.json`, "utf8"));
    const afterArchive = JSON.parse(readFileSync(`${records}/inputs-after.json`, "utf8"));
    delete afterArchive.inputs["llm-agents-herdr-recovery"];
    assert.deepStrictEqual(afterArchive.inputs, beforeArchive.inputs);
  ' "$before" "$source" "$BATS_TEST_TMPDIR"
  [ "$status" -eq 0 ] || { printf '%s\n' "$output" >&3; return 1; }

  run --separate-stderr evaluate_recovery_packages
  [ "$status" -eq 0 ] || { printf '%s\n' "$stderr" >&3; return 1; }
  jq -e 'all(.normalInputHasHerdr[]; . == false) and all(.tui[];
    [.default[].version] == ["0.9.5"] and [.wsl[].version] == ["0.9.5"])' <<<"$output"
  jq -S .ai <<<"$output" >"$BATS_TEST_TMPDIR/ai-after.json"
  jq -S .ai "$BATS_TEST_TMPDIR/packages-before.json" >"$BATS_TEST_TMPDIR/ai-before.json"
  cmp -s "$BATS_TEST_TMPDIR/ai-before.json" "$BATS_TEST_TMPDIR/ai-after.json"

  mkdir -p "$home/.config/nix-devshell/lib" "$home/.herdr/worktrees/legacy" "$bin"
  mkdir -p "$deploy_source/.herdr" "$deploy_source/private_dot_config/nix-devshell/modules"
  cp "$source/.chezmoiignore" "$deploy_source/.chezmoiignore"
  cp "$source/$ai_source" "$deploy_source/$ai_source"
  cp "$source/.herdr/herdr-plugin.toml" "$deploy_source/.herdr/herdr-plugin.toml"
  cp "$source/run_after_setup-herdr.sh" "$deploy_source/run_after_setup-herdr.sh"
  chmod +x "$deploy_source/run_after_setup-herdr.sh"
  grep -Fq 'inputs.llm-agents-herdr-recovery.packages.${system}.herdr' "$deploy_source/$ai_source"
  (cd "$deploy_source" && git init -q -b main)
  mkdir -p "$reactivated_source/.herdr" "$reactivated_source/private_dot_config/nix-devshell/modules"
  cp "$source/.chezmoiignore" "$reactivated_source/.chezmoiignore"
  cp "$source/$ai_source" "$reactivated_source/$ai_source"
  cp "$source/.herdr/herdr-plugin.toml" "$reactivated_source/.herdr/herdr-plugin.toml"
  cp "$source/run_after_setup-herdr.sh" "$reactivated_source/run_after_setup-herdr.sh"
  chmod +x "$reactivated_source/run_after_setup-herdr.sh"
  (cd "$reactivated_source" && git init -q -b main)
  printf 'ensure_nix_devshell_env() { :; }\n' >"$home/.config/nix-devshell/lib/ensure-env.sh"
  printf 'retained history\n' >"$home/.herdr/history"
  cat >"$bin/herdr" <<'SH'
#!/usr/bin/env bash
set -eu
if [ "$2" = list ]; then
  cat "$HERDR_STATE"
else
  printf '%s\n' "$@" >>"$HERDR_LINK_LOG"
  enabled=true
  [ "${4:-}" != --disabled ] || enabled=false
  jq -n --arg root "$3" --argjson enabled "$enabled" \
    '{result:{plugins:[{plugin_id:"dotfiles.copy-env",plugin_root:$root,enabled:$enabled}]}}' >"$HERDR_STATE"
fi
SH
  chmod +x "$bin/herdr"
  printf '{"result":{"plugins":[]}}\n' >"$state"
  chezmoi="$(command -v chezmoi)"
  apply_source() {
    local fixture_source="$1"
    env -u CHEZMOI_SOURCE_DIR HOME="$home" PATH="$bin:$PATH" \
      HERDR_STATE="$state" HERDR_LINK_LOG="$link_log" \
      "$chezmoi" --source "$fixture_source" --destination "$home" \
      --config /dev/null --config-format toml --cache "$BATS_TEST_TMPDIR/recovery-cache" \
      --persistent-state "$BATS_TEST_TMPDIR/recovery-state" apply
  }

  run apply_source "$deploy_source"
  [ "$status" -eq 0 ] || { printf '%s\n' "$output" >&3; return 1; }
  cmp -s "$deploy_source/$ai_source" "$home/.config/nix-devshell/modules/ai.nix"
  [ "$(jq -r '.result.plugins[0].plugin_root' "$state")" = "$deploy_source/.herdr" ]
  [ "$(jq -r '.result.plugins[0].enabled' "$state")" = true ]
  [ "$(wc -l <"$link_log")" -eq 3 ]

  # Applying the current source preserves the existing registration and history.
  run apply_source "$coexistence_source"
  [ "$status" -eq 0 ] || { printf '%s\n' "$output" >&3; return 1; }
  cmp -s "$coexistence_source/$ai_source" "$home/.config/nix-devshell/modules/ai.nix"
  [ "$(jq -r '.result.plugins[0].plugin_root' "$state")" = "$deploy_source/.herdr" ]
  [ "$(jq -r '.result.plugins[0].enabled' "$state")" = true ]
  [ "$(wc -l <"$link_log")" -eq 3 ]
  [ "$(cat "$home/.herdr/history")" = 'retained history' ]

  # A user disabled copy-env during retirement; restoring at a new source path
  # must move the registration without overriding that preference.
  jq '.result.plugins[0].enabled = false' "$state" >"$BATS_TEST_TMPDIR/disabled-state.json"
  mv "$BATS_TEST_TMPDIR/disabled-state.json" "$state"
  run apply_source "$reactivated_source"
  [ "$status" -eq 0 ] || { printf '%s\n' "$output" >&3; return 1; }
  cmp -s "$source/$ai_source" "$home/.config/nix-devshell/modules/ai.nix"
  [ "$(jq -r '.result.plugins[0].plugin_root' "$state")" = "$reactivated_source/.herdr" ]
  [ "$(sed -n '7p' "$link_log")" = --disabled ]
  [ "$(wc -l <"$link_log")" -eq 7 ]
  [ "$(jq -r '.result.plugins[0].enabled' "$state")" = false ]

  run apply_source "$reactivated_source"
  [ "$status" -eq 0 ] || { printf '%s\n' "$output" >&3; return 1; }
  cmp -s "$source/$ai_source" "$home/.config/nix-devshell/modules/ai.nix"
  [ "$(wc -l <"$link_log")" -eq 7 ]
  [ "$(jq -r '.result.plugins[0].enabled' "$state")" = false ]
}
