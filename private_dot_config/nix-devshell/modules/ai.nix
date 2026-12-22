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
  copilotPin = builtins.fromJSON (builtins.readFile ../packages/copilot-cli.json);
  copilot =
    if copilotPin == null then
      inputs.llm-agents-copilot-rollback.packages.${system}.copilot-cli
    else
      pkgs.callPackage ../packages/copilot-cli.nix { };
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

  # Snapshot versions and quality floors are independent; floor validation is in ADR-0047.
  minClaudeCode = "2.1.354";
  minCodex = "0.177.1";

  requireQualityFloor =
    {
      name,
      package,
      minimum,
      reason,
      decision,
    }:
    let
      version = package.version or null;
      actual = if version == null then "不明" else version;
    in
    assert lib.assertMsg (version != null && lib.versionAtLeast version minimum) ''
      ${name} ${actual} は品質 floor ${minimum} を満たしていません。
      採用理由: ${reason}
      判断経緯: dotfiles の ${decision}
      修復手順:
        validated task worktree で private_dot_config/nix-devshell/flake.nix の llm-agents revision を確認・更新し、
        nix flake lock ./private_dot_config/nix-devshell を実行してください。
        検証・受入後に live source から chezmoi apply してください。
    '';
    package;

  claudeCode = requireQualityFloor {
    name = "claude-code";
    package = llm.claude-code;
    minimum = minClaudeCode;
    reason = "Claude Opus 5.6 (`claude-opus-5-6`) と Claude Sonnet 5.6 (`claude-sonnet-5-6`) が既定の Opus / Sonnet alias になる最小版（BASH_ARGV0 を使う Bash permission bypass と transcript／debug log の秘密値の伏字漏れの修正も含む）。";
    decision = "docs/adr/0045-separate-llm-agents-and-apm-update-units.md";
  };

  codex = requireQualityFloor {
    name = "codex";
    package = llm.codex;
    minimum = minCodex;
    reason = "管理既定の GPT-6.3 Astra を ChatGPT 認証で利用できる最小版。";
    decision = "docs/adr/0045-separate-llm-agents-and-apm-update-units.md";
  };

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
    CODEX_ISOLATION_CA_BUNDLE = "${pkgs.cacert}/etc/ssl/certs/ca-bundle.crt";
    NIX_DEVSHELL_CODEX_BIN = "${codex}/bin/codex";
    NIX_DEVSHELL_COPILOT_BIN = "${copilot}/bin/copilot";
    IMPECCABLE_BIN = "${impeccable}/bin/impeccable";
  };

  packages = [
    # --- AI Coding Agents ---
    claudeCode
    codex
  ]
  ++ lib.optionals pkgs.stdenv.isLinux [
    pkgs.bubblewrap
    pkgs.iproute2
    pkgs.util-linux
  ]
  ++ lib.optionals (forWsl && pkgs.stdenv.isLinux) [ llm.herdr ]
  ++ [
    copilot
    llm.antigravity-cli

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
