{
  pkgs,
  inputs,
  lib,
  system,
  browserless ? false,
  forWsl ? false,
  ...
}:

let
  # upstream の derivation を保ち、Numtide の binary cache を再利用する。
  llm = inputs.llm-agents.packages.${system};
  patched = import inputs.nixpkgs-brotli-sources { inherit system; };
  nodejs = pkgs.nodejs-bin;
  buildNpmPackage = pkgs.buildNpmPackage.override { inherit nodejs; };
  skillsPluginPin = builtins.fromJSON (builtins.readFile ../skills-plugin.json);
  skillsPluginSource = pkgs.fetchFromGitHub {
    inherit (skillsPluginPin) owner repo rev;
    hash = skillsPluginPin.nar_hash;
  };

  apmPkgs = import inputs.llm-agents-apm.inputs.nixpkgs { inherit system; };
  apmGit = apmPkgs.gitMinimal.override {
    curl = apmPkgs.curl.override { brotli = patched.brotli; };
  };
  # 更新前と同じ修正済み APM を選び、既存 output を再利用する。
  apmPackage = inputs.llm-agents-apm.packages.${system}.apm.override {
    python3 = apmPkgs.python3.override {
      packageOverrides = _: prev: {
        brotli = prev.brotli.override {
          brotli = patched.brotli;
        };
        gitpython = prev.gitpython.override {
          pkgs = apmPkgs // {
            gitMinimal = apmGit;
          };
        };
      };
    };
  };

  # Evaluate only these newer package definitions against the shared package set.
  defuddle = pkgs.callPackage (inputs.nixpkgs-ai-sources + "/pkgs/by-name/de/defuddle/package.nix") {
    inherit buildNpmPackage;
  };
  markitdown = pkgs.python3Packages.callPackage (
    inputs.nixpkgs-ai-sources + "/pkgs/development/python-modules/markitdown/default.nix"
  ) { };

  markitdown-cli = pkgs.python3Packages.toPythonApplication markitdown;
  codeReviewGraph = pkgs.callPackage ../packages/code-review-graph.nix { inherit inputs system; };
  design-md-cli = pkgs.callPackage ../packages/design-md-cli.nix { inherit buildNpmPackage nodejs; };
  impeccable = pkgs.callPackage ../packages/impeccable.nix { };
  playwright-cli = pkgs.callPackage ../packages/playwright-cli.nix {
    inherit buildNpmPackage nodejs skillsPluginSource;
    playwright-driver = if browserless then null else pkgs.playwright-driver;
  };
  waza = pkgs.callPackage ../packages/waza.nix { };
in
{
  env = {
    DISABLE_TELEMETRY = "1";
    WAZA_TELEMETRY_OPTOUT = "1";
    IMPECCABLE_BIN = "${impeccable}/bin/impeccable";
  };

  packages = [
    # --- AI Coding Agents ---
    # Claude Code と Codex は公式 installer が所有する（ADR-0097）。
  ]
  ++ lib.optionals pkgs.stdenv.isLinux [
    pkgs.bubblewrap
    pkgs.util-linux
  ]
  ++ lib.optionals (forWsl && pkgs.stdenv.isLinux) [ llm.herdr ]
  ++ [

    # --- Code Review Context ---
    # CLI only. Each repository decides whether to build a graph and add a
    # project-scoped MCP entry; never run the upstream global installer here.
    codeReviewGraph
    pkgs.ast-grep

    # --- Specification & Design ---
    design-md-cli
    impeccable

    # --- Browser Automation ---
    playwright-cli

    # --- Document Conversion ---
    defuddle
    markitdown-cli

    # --- Skill Quality Evaluation ---
    waza

    # --- Agent Package Manager ---
    apmPackage
  ];

  shellHook = ''
    export MANAGED_CHROME_OWNER="${playwright-cli}/bin/managed-chrome-owner"
    export DOGFOOD_WINDOWS_SCRIPT="${playwright-cli}/libexec/dogfood-chrome-windows.ps1"
    mkdir -p "$HOME/.agents/skills" "$HOME/.claude/skills"
    ln -sfn "${playwright-cli}/share/playwright-cli/skills/playwright-cli" "$HOME/.agents/skills/playwright-cli"
    ln -sfn "../../.agents/skills/playwright-cli" "$HOME/.claude/skills/playwright-cli"
  '';
}
