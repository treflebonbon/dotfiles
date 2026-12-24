#!/usr/bin/env bats

setup() {
  PROJECT_ROOT="$(cd "$BATS_TEST_DIRNAME/.." && pwd)"
  export XDG_CACHE_HOME="$BATS_TEST_TMPDIR/xdg-cache"
}

@test "nix-devshell includes bubblewrap for Codex sandboxing on Linux only" {
  local module="$PROJECT_ROOT/private_dot_config/nix-devshell/modules/ai.nix"

  grep -Pzq 'lib\.optionals pkgs\.stdenv\.isLinux \[\s*pkgs\.bubblewrap\b' "$module"
}

@test "flakes support Linux and Apple Silicon without Intel Darwin" {
  local flakes=(
    "$PROJECT_ROOT/flake.nix"
    "$PROJECT_ROOT/private_dot_config/nix-devshell/flake.nix"
    "$PROJECT_ROOT/templates/go/flake.nix"
    "$PROJECT_ROOT/templates/rust/flake.nix"
    "$PROJECT_ROOT/templates/elixir/flake.nix"
    "$PROJECT_ROOT/templates/perl/flake.nix"
    "$PROJECT_ROOT/templates/gleam/flake.nix"
    "$PROJECT_ROOT/templates/bun/flake.nix"
  )

  for flake in "${flakes[@]}"; do
    grep -q '"x86_64-linux"' "$flake"
    grep -q '"aarch64-linux"' "$flake"
    grep -q '"aarch64-darwin"' "$flake"
    run grep -q '"x86_64-darwin"' "$flake"
    [ "$status" -ne 0 ]
  done

  grep -q 'nixpkgs-26\.05-darwin' "$PROJECT_ROOT/private_dot_config/nix-devshell/flake.nix"
  grep -Fq 'llm = inputs.llm-agents.packages.${system};' "$PROJECT_ROOT/private_dot_config/nix-devshell/modules/ai.nix"
}

@test "user devShell selects the approved AI snapshot and stable package channel" {
  local flake="$PROJECT_ROOT/private_dot_config/nix-devshell/flake.nix"
  local lock="$PROJECT_ROOT/private_dot_config/nix-devshell/flake.lock"

  local revision
  revision=$(jq -er '.nodes[.nodes.root.inputs["llm-agents"]] | select(.locked.rev == .original.rev) | .locked.rev' "$lock")
  [[ "$revision" =~ ^[0-9a-f]{40}$ ]]
  grep -Fq "github:numtide/llm-agents.nix/$revision" "$flake"
  jq -e '.nodes[.nodes.root.inputs["llm-agents-apm"]].locked.rev == "c2d436d42fc1f2011062a1182355b44ffe889463"' "$lock"
  jq -e '.nodes[.nodes.root.inputs.nixpkgs].original.ref == "nixpkgs-26.05-darwin"' "$lock"
}

@test "shell.nix includes zsh-autosuggestions and zsh-syntax-highlighting packages (issue #46)" {
  local module="$PROJECT_ROOT/private_dot_config/nix-devshell/modules/shell.nix"
  grep -q 'zsh-autosuggestions' "$module"
  grep -q 'zsh-syntax-highlighting' "$module"
}

@test "shell.nix includes zsh itself so bats tests/dot_zshrc.bats doesn't depend on host zsh (issue #46 review)" {
  local module="$PROJECT_ROOT/private_dot_config/nix-devshell/modules/shell.nix"
  grep -qE '^\s*zsh\s*$' "$module"
}

@test "shell.nix exposes ZSH_AUTOSUGGESTIONS_SHARE / ZSH_SYNTAX_HIGHLIGHTING_SHARE via env (issue #46)" {
  local module="$PROJECT_ROOT/private_dot_config/nix-devshell/modules/shell.nix"
  grep -q 'ZSH_AUTOSUGGESTIONS_SHARE' "$module"
  grep -q 'ZSH_SYNTAX_HIGHLIGHTING_SHARE' "$module"
  grep -q 'zsh-autosuggestions.zsh' "$module"
  grep -q 'zsh-syntax-highlighting.zsh' "$module"
}

@test "Linux user devShell installs WSL-aware xdg-open and sets BROWSER only on WSL" {
  local module="$PROJECT_ROOT/private_dot_config/nix-devshell/modules/shell.nix"
  local flake="$PROJECT_ROOT/private_dot_config/nix-devshell/flake.nix"
  local package="$PROJECT_ROOT/private_dot_config/nix-devshell/packages/wsl-xdg-open.nix"
  local wrapper="$PROJECT_ROOT/private_dot_config/nix-devshell/packages/wsl-xdg-open.sh"
  local powershell="$PROJECT_ROOT/private_dot_config/nix-devshell/packages/wsl-open-url.ps1"

  grep -q 'wslXdgOpen = pkgs.callPackage ./packages/wsl-xdg-open.nix' "$flake"
  grep -q 'wslXdgOpen' "$module"
  grep -q 'lib.optionals pkgs.stdenv.isLinux' "$module"
  grep -q 'export BROWSER=xdg-open' "$module"
  grep -q 'WSL_DISTRO_NAME' "$module"
  grep -q 'xdg-utils' "$package"
  grep -q '\[Hh\]\[Tt\]\[Tt\]\[Pp\]' "$wrapper"
  grep -q 'powershell.exe' "$wrapper"
  grep -q 'Start-Process -FilePath' "$powershell"
}

@test "nix-devshell packages pinned Linux glibc flyline release (issue #53)" {
  local pkg="$PROJECT_ROOT/private_dot_config/nix-devshell/packages/flyline.nix"
  local flake="$PROJECT_ROOT/private_dot_config/nix-devshell/flake.nix"
  local module="$PROJECT_ROOT/private_dot_config/nix-devshell/modules/shell.nix"

  grep -q 'libflyline-v${version}-x86_64-unknown-linux-gnu.tar.gz' "$pkg"
  grep -q 'libflyline-v${version}-aarch64-unknown-linux-gnu.tar.gz' "$pkg"
  grep -q 'libflyline.so' "$pkg"
  grep -q 'license = lib.licenses.gpl3Only' "$pkg"
  grep -q 'flyline = pkgs.callPackage ./packages/flyline.nix' "$flake"
  grep -q 'FLYLINE_BASH_LOADABLE' "$module"
  grep -q 'lib.optionals pkgs.stdenv.isLinux' "$module"
  ! grep -q 'unknown-linux-musl' "$pkg"
}

@test "shell docs describe flyline bash ownership and zsh native ownership (issues #54 #55)" {
  local readme="$PROJECT_ROOT/README.md"
  local runtime="$PROJECT_ROOT/runtime/shell-environment.md"

  grep -q 'flyline' "$readme"
  grep -q '履歴検索の所有者' "$runtime"
  grep -q '主要機能セット' "$runtime"
  grep -q 'bash.*flyline' "$runtime"
  grep -q 'zsh.*atuin' "$runtime"
  grep -q 'ADR-0021' "$runtime"
  ! grep -q 'ble.sh.*リッチな Tab 補完' "$readme"
  ! grep -q 'ble.sh.*リッチな Tab 補完' "$runtime"
}

@test "repository flake includes Playwright runner dependencies" {
  local flake="$PROJECT_ROOT/flake.nix"

  grep -q 'nodejs-bin' "$flake"
  grep -q 'playwright-driver' "$flake"
  grep -q 'PLAYWRIGHT_BROWSERS_PATH' "$flake"
  grep -q 'PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD' "$flake"
}

@test "repo and user flakes expose a browser-free WSL output" {
  local repo_flake="$PROJECT_ROOT/flake.nix"
  local user_flake="$PROJECT_ROOT/private_dot_config/nix-devshell/flake.nix"
  local testing="$PROJECT_ROOT/private_dot_config/nix-devshell/modules/testing.nix"
  local ai="$PROJECT_ROOT/private_dot_config/nix-devshell/modules/ai.nix"
  local package="$PROJECT_ROOT/private_dot_config/nix-devshell/packages/playwright-cli.nix"
  local direnvrc="$PROJECT_ROOT/private_dot_config/direnv/direnvrc"
  local global_envrc="$PROJECT_ROOT/private_dot_config/nix-devshell/dot_envrc"

  grep -q 'wsl = pkgs.mkShell' "$repo_flake"
  grep -q 'wsl = makeShell true' "$user_flake"
  grep -q 'browserless ? false' "$ai"
  grep -q 'playwright-driver = if browserless then null' "$ai"
  grep -q 'lib.optionals (!browserless)' "$testing"
  grep -q 'playwright-driver ? null' "$package"
  grep -q '_df_select_wsl_flake_output' "$direnvrc"
  grep -q 'use flake .#wsl' "$global_envrc"
  [ -f "$PROJECT_ROOT/.wsl-browser-free" ]
}

@test "nix-devshell keeps the other agents pinned without Intel Darwin" {
  local module="$PROJECT_ROOT/private_dot_config/nix-devshell/modules/ai.nix"

  run grep -q 'x86_64-darwin' "$module"
  [ "$status" -ne 0 ]
}

@test "nix-devshell installs code-review-graph CLI without globally enabling it (issue #136)" {
  local module="$PROJECT_ROOT/private_dot_config/nix-devshell/modules/ai.nix"
  local codex_config="$PROJECT_ROOT/private_dot_config/codex/config.toml.tmpl"
  local claude_mcp="$PROJECT_ROOT/private_dot_mcp.json"
  local runtime="$PROJECT_ROOT/runtime/ai-runtimes.md"

  grep -q 'codeReviewGraph = pkgs\.callPackage \.\./packages/code-review-graph\.nix' "$module"
  grep -q '^    codeReviewGraph$' "$module"
  ! grep -q '\[mcp_servers\.code-review-graph\]' "$codex_config"
  ! grep -q 'code-review-graph' "$claude_mcp"
  grep -q 'リポジトリ単位の code-review-graph opt-in' "$runtime"
  grep -q 'code-review-graph install.*実行しない' "$runtime"
}

@test "code-review-graph test environment excludes Codex without building packages" {
  run nix eval --raw --file "$PROJECT_ROOT/tests/helpers/code-review-graph-shell.nix" --apply 'shell: shell.drvPath'
  [ "$status" -eq 0 ]
  local drv="${output##*$'\n'}"

  run nix-store --query --requisites "$drv"
  [ "$status" -eq 0 ]
  [[ "$output" == *-code-review-graph-* ]]
  [[ "$output" == *-fastmcp-* ]]
  [[ "$output" != *-codex-* ]]
}

@test "code-review-graph package meets its FastMCP floor on all supported systems (issue #136)" {
  local package="$PROJECT_ROOT/private_dot_config/nix-devshell/packages/code-review-graph.nix"
  local flake="$PROJECT_ROOT/private_dot_config/nix-devshell"

  grep -q 'minFastMcp = "3\.2\.4";' "$package"
  grep -Fq 'inputs.llm-agents.packages.${system}.code-review-graph' "$package"
  grep -q 'lib\.versionAtLeast fastmcp\.version minFastMcp' "$package"

  run nix flake check --no-build --all-systems "path:$flake"
  [ "$status" -eq 0 ]

  if [ "$(uname -s)" = "Linux" ]; then
    local probe="$BATS_TEST_TMPDIR/code-review-graph-probe"
    local shell="$PROJECT_ROOT/tests/helpers/code-review-graph-shell.nix"
    export HOME="$BATS_TEST_TMPDIR/home"
    export XDG_CONFIG_HOME="$HOME/.config"
    export XDG_DATA_HOME="$HOME/.local/share"
    export CODEX_HOME="$HOME/.codex"
    mkdir -p "$probe" "$HOME"
    git -C "$probe" init -q
    printf 'def answer():\n    return 42\n' >"$probe/sample.py"
    git -C "$probe" add sample.py

    run nix develop --file "$shell" --command code-review-graph --help
    [ "$status" -eq 0 ]

    run nix develop --file "$shell" --command bash -c 'cd "$1" && code-review-graph build' _ "$probe"
    [ "$status" -eq 0 ]
    [ -f "$probe/.code-review-graph/graph.db" ]

    run nix develop --file "$shell" --command bash -c 'cd "$1" && CRG_TOOLS=list_graph_stats_tool fastmcp call --command "code-review-graph mcp" --target list_graph_stats_tool --json --timeout 30' _ "$probe"
    [ "$status" -eq 0 ]
    [[ "$output" == *'"is_error": false'* ]]
    [[ "$output" == *'"total_nodes": 2'* ]]
  fi
}

@test "nix-devshell installs pinned Playwright CLI with managed WSL2 Chrome and local skill symlinks" {
  local module="$PROJECT_ROOT/private_dot_config/nix-devshell/modules/ai.nix"
  local pkg="$PROJECT_ROOT/private_dot_config/nix-devshell/packages/playwright-cli.nix"
  local package_json="$PROJECT_ROOT/private_dot_config/nix-devshell/packages/playwright-cli-agent/package.json"

  grep -q 'playwright-cli = pkgs.callPackage ../packages/playwright-cli.nix' "$module"
  grep -q 'skills-plugin.json' "$module"
  grep -q 'pkgs.fetchFromGitHub' "$module"
  grep -q 'hash = skillsPluginPin.nar_hash;' "$module"
  grep -q 'inherit buildNpmPackage nodejs skillsPluginSource;' "$module"
  grep -q '^    playwright-cli$' "$module"
  grep -q 'share/playwright-cli/skills/playwright-cli' "$module"
  grep -q 'DOGFOOD_WINDOWS_SCRIPT' "$module"
  grep -q 'skillsPluginSource' "$pkg"
  grep -q 'packages/wsl2-browser' "$pkg"
  grep -q 'playwright-cli-sockets.patch' "$pkg"
  grep -q 'playwright-cli-program.patch' "$pkg"
  grep -q 'playwright-cli-entrypoint' "$pkg"
  grep -q 'PWCLI_CDP_CLOSE' "$pkg"
  grep -q 'PWCLI_WINDOWS_SCRIPT' "$pkg"
  grep -q 'PWCLI_RUNTIME_COMMAND' "$pkg"
  run grep -q 'browser-attachments' "$pkg"
  [ "$status" -eq 1 ]
  grep -q 'references/playwright-cli-wsl.md' "$pkg"
  grep -q 'THIRD_PARTY_NOTICES.md' "$pkg"
  grep -q 'lib.licenses.mit' "$pkg"
  grep -q '\.agents/skills/playwright-cli' "$module"
  grep -q '\.claude/skills/playwright-cli' "$module"
  grep -q 'pname = "playwright-cli";' "$pkg"
  grep -q '^  playwright-driver ? null,$' "$pkg"
  grep -q '^  util-linux,$' "$pkg"
  grep -Fq 'find -L ${playwright-driver.browsers}' "$pkg"
  grep -Fq 'Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing' "$pkg"
  grep -q '"executablePath"' "$pkg"
  grep -q 'PWTEST_CLI_GLOBAL_CONFIG' "$pkg"
  grep -q -- '--unset PLAYWRIGHT_BROWSERS_PATH' "$pkg"
  grep -q -- '--unset PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD' "$pkg"
  grep -Fq 'cp -R "$public/libexec/." "$out/libexec/"' "$pkg"
  grep -q 'libexec/playwright-cli-windows.ps1' "$pkg"
  grep -q 'playwright-cli-cdp-close.js' "$pkg"
  grep -q 'playwright-cli-program.patch' "$pkg"
  ! grep -Eq 'chromium-[0-9]+' "$pkg"
  local version
  version=$(jq -er '.dependencies["@playwright/cli"]' "$package_json")
  grep -Fq "version = \"$version\";" "$pkg"
  jq -e '.version == .dependencies["@playwright/cli"]' "$package_json"
}

@test "browser-free Playwright wrapper keeps makeWrapper flags in one shell command" {
  local expr
  local drv
  local post_install

  expr='
      let
        flake = builtins.getFlake (toString ./private_dot_config/nix-devshell);
        pkgs = import flake.inputs.nixpkgs.outPath {
          system = "x86_64-linux";
          config.allowUnfree = true;
        };
      pin = builtins.fromJSON (builtins.readFile (flake.outPath + "/skills-plugin.json"));
      skillsPluginSource = pkgs.fetchFromGitHub {
        inherit (pin) owner repo rev;
        hash = pin.nar_hash;
      };
      in (pkgs.callPackage (flake.outPath + "/packages/playwright-cli.nix") {
      inherit skillsPluginSource;
        playwright-driver = null;
      }).drvPath
    '

  export XDG_CACHE_HOME="$BATS_TEST_TMPDIR/nix-cache"
  mkdir -p "$XDG_CACHE_HOME"
  run bash -c 'cd "$1" && nix eval --raw --impure --option use-xdg-base-directories true --expr "$2"' \
    _ "$PROJECT_ROOT" "$expr"
  [ "$status" -eq 0 ]
  drv="$output"

  run nix derivation show "$drv"
  [ "$status" -eq 0 ]
  post_install="$(jq -r 'if has("derivations") then .derivations else . end | to_entries[0].value.env.postInstall' <<<"$output")"

  awk '
    /playwright-cli-upstream"/ { found = 1; next }
    found && /--unset PLAYWRIGHT_BROWSERS_PATH/ { seen = 1; exit }
    found && /^[[:space:]]*$/ { blank = 1 }
    END { exit !(found && seen && !blank) }
  ' <<<"$post_install"
}

@test "WSL2 Playwright skill documents managed headless and headed workflows" {
  local package="$PROJECT_ROOT/private_dot_config/nix-devshell/packages/playwright-cli.nix"

  grep -Fq 'references/playwright-cli-wsl.md' "$package"
  grep -Fq 'cat "$public/references/playwright-cli-wsl.md"' "$package"
}

@test "nix-devshell exposes design.md aliases and document converters" {
  local flake="$PROJECT_ROOT/private_dot_config/nix-devshell/flake.nix"
  local module="$PROJECT_ROOT/private_dot_config/nix-devshell/modules/ai.nix"
  local pkg="$PROJECT_ROOT/private_dot_config/nix-devshell/packages/design-md-cli.nix"

  local lock="$PROJECT_ROOT/private_dot_config/nix-devshell/flake.lock"
  local revision
  revision=$(jq -er '.nodes[.nodes.root.inputs["nixpkgs-ai-sources"]] | select(.locked.rev == .original.rev) | .locked.rev' "$lock")
  [[ "$revision" =~ ^[0-9a-f]{40}$ ]]
  grep -Fq "github:NixOS/nixpkgs/$revision" "$flake"
  grep -q 'nixpkgs-ai-sources.*defuddle/package\.nix' "$module"
  grep -q 'markitdown/default\.nix' "$module"
  grep -Fq '"$out/bin/design.md"' "$pkg"
  grep -Fq '"$out/bin/designmd"' "$pkg"
}

@test "both user devShells provide the pinned 1Password CLI" {
  local package version
  export PROJECT_ROOT
  package="$(nix build --impure --no-link --print-out-paths --no-write-lock-file --expr '
    let
      user = builtins.getFlake (builtins.getEnv "PROJECT_ROOT" + "/private_dot_config/nix-devshell");
      shells = user.devShells.${builtins.currentSystem};
      cli = shell: builtins.filter (p: (p.pname or "") == "1password-cli") shell.nativeBuildInputs;
    in assert builtins.length (cli shells.wsl) == 1;
       assert cli shells.default == cli shells.wsl;
       builtins.head (cli shells.wsl)
  ')"
  version="$(nix eval --impure --raw --expr '
    let user = builtins.getFlake (builtins.getEnv "PROJECT_ROOT" + "/private_dot_config/nix-devshell");
    in user.inputs.nixpkgs.legacyPackages.${builtins.currentSystem}._1password-cli.version
  ')"

  run env -i HOME="$BATS_TEST_TMPDIR" "$package/bin/op" --version
  [ "$status" -eq 0 ]
  [ "$output" = "$version" ]
}

@test "MarkItDown in the user devShell converts a PDF to text" {
  local package
  export PROJECT_ROOT
  package="$(nix build --impure --no-link --print-out-paths --no-write-lock-file --expr '
    let user = builtins.getFlake (builtins.getEnv "PROJECT_ROOT" + "/private_dot_config/nix-devshell");
    in builtins.head (builtins.filter (package: (package.pname or "") == "markitdown")
      user.devShells.${builtins.currentSystem}.wsl.nativeBuildInputs)
  ')"

  run "$package/bin/markitdown" "$BATS_TEST_DIRNAME/fixtures/markitdown.pdf"
  [ "$status" -eq 0 ]
  grep -Fxq 'DOTFILES PDF PROBE' <<<"$output"
}

@test "community gws is no longer packaged (official gwscli is installed manually)" {
  [ ! -e "$PROJECT_ROOT/private_dot_config/nix-devshell/packages/gws.nix" ]
  ! grep -Eq '(^|[^a-z-])gws([^a-z-]|$)' "$PROJECT_ROOT/private_dot_config/nix-devshell/flake.nix"
}

@test "waza package uses fixed standalone release binaries" {
  local pkg="$PROJECT_ROOT/private_dot_config/nix-devshell/packages/waza.nix"
  local flake="$PROJECT_ROOT/private_dot_config/nix-devshell/flake.nix"
  local module="$PROJECT_ROOT/private_dot_config/nix-devshell/modules/ai.nix"
  local lock="$PROJECT_ROOT/private_dot_config/nix-devshell/flake.lock"

  grep -q 'waza-linux-amd64' "$pkg"
  grep -q 'waza-linux-arm64' "$pkg"
  grep -q 'waza-darwin-arm64' "$pkg"
  run grep -q 'waza-darwin-amd64' "$pkg"
  [ "$status" -ne 0 ]
  grep -q 'releases/download/v\${finalAttrs.version}' "$pkg"
  grep -q 'dontUnpack = true' "$pkg"
  ! grep -q 'unstable-2026-04-28' "$pkg"
  # Waza の製品利用 telemetry は opt-out 式で、DISABLE_TELEMETRY では止まらない（WAZA_TELEMETRY_OPTOUT で止める）
  grep -Eq 'WAZA_TELEMETRY_OPTOUT[[:space:]]*=[[:space:]]*"1"' "$module"
  ! grep -q 'buildGoModule' "$pkg"
  ! grep -q 'waza-src' "$flake"
  ! grep -q 'waza-src' "$module"
  ! grep -q 'waza-src' "$lock"
}
