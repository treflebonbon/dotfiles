{
  description = "treflebonbon/dotfiles user devShell";

  inputs = {
    # Keep the shared package set fixed while AI tools advance through pinned sources.
    nixpkgs.url = "github:NixOS/nixpkgs/nixpkgs-26.05-darwin";

    # 共有チャンネルに未収録の安定版言語パッケージの取得元。
    nixpkgs-language-sources = {
      url = "github:NixOS/nixpkgs/5845f98838c97f955775009bea141c8e442b692c";
      flake = false;
    };

    # Source only: backport selected package definitions onto 26.05 without
    # moving the shared package set (document converters).
    nixpkgs-ai-sources = {
      url = "github:NixOS/nixpkgs/d6524aaca2ff07876657ae2b323f24be4874944b";
      flake = false;
    };

    llm-agents = {
      # Immutable installed AI toolset snapshot; modules/ai.nix enforces safety floors.
      url = "github:numtide/llm-agents.nix/7d5bc99b10c70416faeb2003124c8c4defaee5f2";
    };

    # APM は配備用 lock と一緒に独立して更新する（ADR-0045）。
    llm-agents-apm.url = "github:numtide/llm-agents.nix/7d5bc99b10c70416faeb2003124c8c4defaee5f2";
  };

  outputs =
    {
      self,
      nixpkgs,
      ...
    }@inputs:
    let
      systems = [
        "x86_64-linux"
        "aarch64-linux"
        "aarch64-darwin"
      ];
      forAllSystems = f: nixpkgs.lib.genAttrs systems f;
      skillsPluginPin = builtins.fromJSON (builtins.readFile ./skills-plugin.json);
    in
    {
      devShells = forAllSystems (
        system:
        let
          pkgs = import nixpkgs {
            inherit system;
            config.allowUnfree = true;
            overlays = [
              (import ./overlays/runtime-security.nix)
            ];
          };
          lib = pkgs.lib;
          skillsPluginSource = pkgs.fetchFromGitHub {
            inherit (skillsPluginPin) owner repo rev;
            hash = skillsPluginPin.nar_hash;
          };

          gwq = pkgs.callPackage ./packages/gwq.nix { };
          flyline = pkgs.callPackage ./packages/flyline.nix { };
          sprite = pkgs.callPackage ./packages/sprite.nix { };
          wslXdgOpen = pkgs.callPackage ./packages/wsl-xdg-open.nix { };

          makeShell =
            forWsl:
            let
              moduleArgs = {
                inherit
                  pkgs
                  inputs
                  lib
                  system
                  flyline
                  wslXdgOpen
                  forWsl
                  ;
                browserless = forWsl;
              };

              fragments = [
                (import ./modules/node.nix moduleArgs)
                (import ./modules/python.nix moduleArgs)
                (import ./modules/runtimes.nix moduleArgs)
                (import ./modules/formatters.nix moduleArgs)
                (import ./modules/shell.nix moduleArgs)
                (import ./modules/editor.nix moduleArgs)
                (import ./modules/git.nix moduleArgs)
                (import ./modules/k8s.nix moduleArgs)
                (import ./modules/security.nix moduleArgs)
                (import ./modules/testing.nix moduleArgs)
                (import ./modules/docs.nix moduleArgs)
                (import ./modules/ai.nix moduleArgs)
              ];

              cicdPackages =
                (with pkgs; [
                  act
                  cocogitto
                  lefthook
                  go-task
                  dive
                  atlas
                  tbls
                  ghq
                  overmind
                  graphviz
                ])
                ++ [
                  gwq
                  sprite
                ];

              mergedPackages = builtins.concatLists (map (f: f.packages or [ ]) fragments);
              mergedEnv = lib.foldl' (a: b: a // b) { } (map (f: f.env or { }) fragments);
              mergedShellHook = lib.concatStringsSep "\n" (map (f: f.shellHook or "") fragments);
            in
            pkgs.mkShell (
              {
                packages = mergedPackages ++ cicdPackages;
                shellHook = mergedShellHook;
                TREFLEBONBON_SKILLS_LIB = "${skillsPluginSource}/lib/bun";
              }
              // mergedEnv
            );
        in
        {
          default = makeShell false;
          wsl = makeShell true;
        }
      );

      formatter = forAllSystems (system: (import nixpkgs { inherit system; }).nixfmt);
    };
}
