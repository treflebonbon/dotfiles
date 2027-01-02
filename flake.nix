{
  description = "treflebonbon/dotfiles repository devShell";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
    nixpkgs-language-sources = {
      url = "github:NixOS/nixpkgs/5845f98838c97f955775009bea141c8e442b692c";
      flake = false;
    };
  };

  outputs =
    {
      self,
      nixpkgs,
      nixpkgs-language-sources,
      ...
    }:
    let
      systems = [
        "x86_64-linux"
        "aarch64-linux"
        "aarch64-darwin"
      ];
      forAllSystems = f: nixpkgs.lib.genAttrs systems f;
      pkgsFor = forAllSystems (
        system:
        import nixpkgs {
          inherit system;
          overlays = [
            (import ./private_dot_config/nix-devshell/overlays/runtime-security.nix)
          ];
        }
      );
      pythonFor = forAllSystems (system: (import nixpkgs-language-sources { inherit system; }).python314);
      skillsPluginPin = builtins.fromJSON (
        builtins.readFile ./private_dot_config/nix-devshell/skills-plugin.json
      );
    in
    {
      packages = forAllSystems (
        system:
        let
          pkgs = pkgsFor.${system};
          bun = pkgs.callPackage (nixpkgs-language-sources + "/pkgs/by-name/bu/bun/package.nix") { };
          skillsPluginSource = pkgs.fetchFromGitHub {
            inherit (skillsPluginPin) owner repo rev;
            hash = skillsPluginPin.nar_hash;
          };
          withEnvSource = pkgs.runCommand "with-env-source" { } ''
            install -D ${./private_dot_local/bin/executable_devshell-env} $out/bin/devshell-env
            mkdir -p $out/share
            cp -r ${./private_dot_local/share/devshell-env} $out/share/devshell-env
          '';
        in
        {
          with-env = pkgs.writeShellApplication {
            name = "with-env";
            text = ''
              export PATH="$PATH:${
                pkgs.lib.makeBinPath [
                  pkgs.git
                  pkgs.nix
                  pkgs.bash
                  bun
                ]
              }"
              DEVSHELL_ENV_BUN_BIN=${bun}/bin \
              TREFLEBONBON_SKILLS_LIB=${skillsPluginSource}/lib/bun \
                exec ${pkgs.bash}/bin/bash ${withEnvSource}/bin/devshell-env with-env "$@"
            '';
          };
        }
      );

      apps = forAllSystems (system: {
        with-env = {
          type = "app";
          program = "${self.packages.${system}.with-env}/bin/with-env";
        };
      });

      devShells = forAllSystems (
        system:
        let
          pkgs = pkgsFor.${system};
          basePackages = with pkgs; [
            chezmoi
            lefthook
            cocogitto
            shellcheck
            shfmt
            actionlint
            ghalint
            pinact
            oxfmt
            nixfmt
            gitleaks
            (bats.withLibraries (p: [
              p.bats-support
              p.bats-assert
            ]))
            parallel
            nodejs-bin
            (callPackage (nixpkgs-language-sources + "/pkgs/by-name/bu/bun/package.nix") { })
            pythonFor.${system}
            self.packages.${system}.with-env
            git
          ];
        in
        {
          default = pkgs.mkShell {
            packages = basePackages ++ [ pkgs.playwright-driver ];
            PLAYWRIGHT_BROWSERS_PATH = "${pkgs.playwright-driver.browsers}";
            PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD = "1";
          };
          wsl = pkgs.mkShell {
            packages = basePackages;
            PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD = "1";
          };
        }
      );

      formatter = forAllSystems (system: pkgsFor.${system}.nixfmt);

      templates = {
        go = {
          path = ./templates/go;
          description = "Go project devShell";
        };
        rust = {
          path = ./templates/rust;
          description = "Rust project devShell";
        };
        elixir = {
          path = ./templates/elixir;
          description = "Elixir/Erlang project devShell";
        };
        perl = {
          path = ./templates/perl;
          description = "Perl project devShell";
        };
        gleam = {
          path = ./templates/gleam;
          description = "Gleam project devShell";
        };
        blood = {
          path = ./templates/blood;
          description = "Blood project devShell";
        };
        bun = {
          path = ./templates/bun;
          description = "Bun project devShell";
        };
      };
    };
}
