#!/usr/bin/env bats
# shellcheck disable=SC2016

setup() {
  bats_require_minimum_version 1.5.0
  PROJECT_ROOT="$(cd "$BATS_TEST_DIRNAME/.." && pwd)"
  export PROJECT_ROOT
  export XDG_CACHE_HOME="$BATS_TEST_TMPDIR/nix-cache"
}

@test "standalone Bun template selects the patched Bun runtime" {
  run --separate-stderr nix eval --impure --json --no-write-lock-file --option warn-dirty false --expr '
    let
      template = builtins.getFlake ((builtins.getEnv "PROJECT_ROOT") + "/templates/bun");
      lib = template.inputs.nixpkgs.lib;
    in builtins.mapAttrs (_: shells:
      let
        bun = builtins.head (builtins.filter
          (package: (package.pname or "") == "bun") shells.default.nativeBuildInputs);
      in assert lib.assertMsg (lib.versionAtLeast bun.version "1.4.4")
        "Bun template selects ${bun.version}";
      bun.version
    ) template.devShells
  '
  [ "$status" -eq 0 ]
  jq -e 'length == 3' <<<"$output"
}

@test "repo and user devShells select runtimes with the Brotli security fixes" {
  run --separate-stderr nix eval --impure --json --no-write-lock-file --option warn-dirty false --expr '
    let
      root = builtins.getEnv "PROJECT_ROOT";
      repo = builtins.getFlake root;
      user = builtins.getFlake (root + "/private_dot_config/nix-devshell");
      lib = repo.inputs.nixpkgs.lib;
      describe = package:
        let
          minimum = if package.pname == "nodejs" then "24.22.1" else "1.4.4";
        in
        assert package.pname != "nodejs" || lib.versions.major package.version == "24";
        assert lib.assertMsg (lib.versionAtLeast package.version minimum)
          "${package.pname} ${package.version} is below ${minimum}";
        { inherit (package) pname version; };
      runtimes = flake: builtins.mapAttrs (_: shells:
        map describe (builtins.filter
          (package: builtins.elem (package.pname or "") [ "nodejs" "bun" ])
          shells.wsl.nativeBuildInputs)
      ) flake.devShells;
    in { repo = runtimes repo; user = runtimes user; }
  '
  [ "$status" -eq 0 ]
  jq -e '[.[] | .[] | .[]] | length == 12' <<<"$output"
}

@test "llm-agents tools use unmodified upstream outputs on all supported systems" {
  run --separate-stderr nix eval --impure --json --no-write-lock-file --option warn-dirty false --expr '
    let
      flake = builtins.getFlake ((builtins.getEnv "PROJECT_ROOT") + "/private_dot_config/nix-devshell");
      names = [ "antigravity-cli" "code-review-graph" ];
    in builtins.mapAttrs (system: shells:
      map (name:
        let
          selected = builtins.filter (p: (p.pname or "") == name) shells.wsl.nativeBuildInputs;
          package = builtins.head selected;
          upstream = flake.inputs.llm-agents.packages.${system}.${name};
        in assert builtins.length selected == 1;
           assert package.drvPath == upstream.drvPath;
           assert toString package == toString upstream;
           { inherit name; version = package.version; }
      ) names
    ) flake.devShells
  '
  [ "$status" -eq 0 ]
  jq -e 'length == 3 and all(.[]; length == 2)' <<<"$output"
}

@test "isolation Codex is the upstream output and stays off PATH (ADR-0097)" {
  run --separate-stderr nix eval --impure --json --no-write-lock-file --option warn-dirty false --expr '
    let flake = builtins.getFlake ((builtins.getEnv "PROJECT_ROOT") + "/private_dot_config/nix-devshell");
    in builtins.mapAttrs (system: builtins.mapAttrs (_: shell:
      shell.NIX_DEVSHELL_CODEX_BIN == "${flake.inputs.llm-agents.packages.${system}.codex}/bin/codex"
      && !(builtins.any (p: (p.pname or "") == "codex") shell.nativeBuildInputs))) flake.devShells
  '
  [ "$status" -eq 0 ]
  jq -e '[.[] | .[]] | length == 6 and all(.[]; . == true)' <<<"$output"
}

@test "Claude Code is not supplied by any user devShell (ADR-0097)" {
  run --separate-stderr nix eval --impure --json --no-write-lock-file --option warn-dirty false --expr '
    let flake = builtins.getFlake ((builtins.getEnv "PROJECT_ROOT") + "/private_dot_config/nix-devshell");
    in builtins.mapAttrs (_: builtins.mapAttrs (_: shell:
      builtins.any (p: (p.pname or "") == "claude-code") shell.nativeBuildInputs)) flake.devShells
  '
  [ "$status" -eq 0 ]
  jq -e '[.[] | .[]] | length == 6 and all(.[]; . == false)' <<<"$output"
}

@test "Copilot selects a verified official pin or its independent Numtide rollback on all systems" {
  run --separate-stderr nix eval --impure --json --no-write-lock-file --option warn-dirty false --expr '
    let
      root = (builtins.getEnv "PROJECT_ROOT") + "/private_dot_config/nix-devshell";
      flake = builtins.getFlake root;
      pin = builtins.fromJSON (builtins.readFile (root + "/packages/copilot-cli.json"));
      rollback = flake.inputs.llm-agents-copilot-rollback;
      platforms = {
        x86_64-linux = "linux-x64";
        aarch64-linux = "linux-arm64";
        aarch64-darwin = "darwin-arm64";
      };
    in assert rollback.rev == "e641f80b4ed274d2eafaadef87d9fa8590edd6a0";
    builtins.mapAttrs (system: builtins.mapAttrs (_: shell:
      let
        platform = platforms.${system};
        selected = builtins.filter (p: (p.pname or "") == "copilot-cli") shell.nativeBuildInputs;
        package = builtins.head selected;
        url = "https://registry.npmjs.org/@github/copilot-${platform}/-/copilot-${platform}-${pin.version}.tgz";
      in assert builtins.length selected == 1;
         assert shell.NIX_DEVSHELL_COPILOT_BIN == "${package}/bin/copilot";
         if pin == null then
           assert package.drvPath == rollback.packages.${system}.copilot-cli.drvPath;
           package.version
         else
           assert package.src.urls == [ url ];
           assert package.src.outputHash == pin.hashes.${platform};
           assert package.dontBuild;
           assert builtins.elem flake.inputs.nixpkgs.lib.sourceTypes.binaryNativeCode package.meta.sourceProvenance;
           assert package.version == pin.version;
           package.version
    )) flake.devShells
  '
  [ "$status" -eq 0 ]
  jq -e 'keys == ["aarch64-darwin", "aarch64-linux", "x86_64-linux"] and all(.[]; length == 2)' <<<"$output"
}

@test "APM retains the pre-update outputs and patched Brotli closure" {
  run --separate-stderr nix eval --impure --json --no-write-lock-file --option warn-dirty false --expr '
    let
      flake = builtins.getFlake ((builtins.getEnv "PROJECT_ROOT") + "/private_dot_config/nix-devshell");
    in {
      host = builtins.currentSystem;
      systems = builtins.mapAttrs (_: shells:
        let
          matches = builtins.filter (p: (p.pname or "") == "apm") shells.wsl.nativeBuildInputs;
          package = builtins.head matches;
        in assert builtins.length matches == 1; {
          output = toString package;
          derivation = package.drvPath;
        }
      ) flake.devShells;
    }
  '
  [ "$status" -eq 0 ]
  # 更新開始点 9782063 の3環境の出力。APMの依存再計算も検出する。
  jq -e '.systems == {
    "x86_64-linux": {
      "output": "/nix/store/b57d3rsdby4w5pf67hs20y5ddp3kkach-apm-0.35.0",
      "derivation": "/nix/store/fb0sjxmrbi9ava7f6knglrwsqppq0z9j-apm-0.35.0.drv"
    },
    "aarch64-linux": {
      "output": "/nix/store/mqcnr5qzkkfv405yzf8zwx1h5lfzzl9b-apm-0.35.0",
      "derivation": "/nix/store/qby915a132smkb5cr2qbccfhhvsvhl1m-apm-0.35.0.drv"
    },
    "aarch64-darwin": {
      "output": "/nix/store/54n5hgrpwg7x44k3qja84mkw5n4273hz-apm-0.35.0",
      "derivation": "/nix/store/0c1d98q808vffbw581rb9i0x368nvpji-apm-0.35.0.drv"
    }
  }' <<<"$output"
  local package
  package="$(jq -r '.systems[.host].output' <<<"$output")"
  run nix-store --query --requisites "$package"
  [ "$status" -eq 0 ]
  local path version found=0
  while IFS= read -r path; do
    if [[ "$path" =~ -brotli-([0-9]+\.[0-9]+\.[0-9]+)(-|$) ]]; then
      version="${BASH_REMATCH[1]}"
      [ "$(printf '%s\n' 1.2.1 "$version" | sort -V | head -n 1)" = 1.2.1 ]
      found=1
    fi
  done <<<"$output"
  [ "$found" -eq 1 ]
}

@test "managed Node.js uses hash-pinned official release binaries on all systems" {
  run --separate-stderr nix eval --impure --json --no-write-lock-file --option warn-dirty false --expr '
    let
      root = builtins.getEnv "PROJECT_ROOT";
      repo = builtins.getFlake root;
      user = builtins.getFlake (root + "/private_dot_config/nix-devshell");
      releases = {
        x86_64-linux = { platform = "linux-x64"; hash = "sha256-4Y9iXFkJZ3OgjqvIieQam0SiZUeMo602RBtm+CFt3hc="; };
        aarch64-linux = { platform = "linux-arm64"; hash = "sha256-HXK2wPlL7TAPRVr3pXw3OxuJnPZ2jFEXazNqIA213jE="; };
        aarch64-darwin = { platform = "darwin-arm64"; hash = "sha256-tE3afqi0g/Y0/GiQV1fOP3XyClJGfXSKEt/DZOtgWWA="; };
      };
      describe = flake: builtins.mapAttrs (system: shells:
        let
          node = builtins.head (builtins.filter
            (package: (package.pname or "") == "nodejs") shells.wsl.nativeBuildInputs);
          release = releases.${system};
          url = "https://nodejs.org/dist/v24.24.0/node-v24.24.0-${release.platform}.tar.xz";
        in assert node.src.urls == [ url ];
        assert node.src.outputHash == release.hash;
        node.version
      ) flake.devShells;
    in { repo = describe repo; user = describe user; }
  '
  [ "$status" -eq 0 ]
  jq -e '[.[] | .[]] | length == 6' <<<"$output"
}

@test "locally packaged CLI runtime closures use patched Node.js and Brotli" {
  run --separate-stderr nix build --no-link --print-out-paths --impure --no-write-lock-file --option warn-dirty false --expr '
    let
      root = builtins.getEnv "PROJECT_ROOT";
      repo = builtins.getFlake root;
      user = builtins.getFlake (root + "/private_dot_config/nix-devshell");
      # APM と Herdr は専用テストで output を照会する。
      separatelyChecked = [ "codex" "copilot-cli" "antigravity-cli" "apm" "code-review-graph" "herdr" ];
      packages = flake: builtins.filter
        (package: !(builtins.elem (package.pname or "") separatelyChecked))
        flake.devShells.${builtins.currentSystem}.wsl.nativeBuildInputs;
      noTui = flake: builtins.all
        (systemShells: builtins.all
          (shell: builtins.all
            (package: (package.pname or "") != "herdr")
            shell.nativeBuildInputs)
          (builtins.attrValues systemShells))
        (builtins.attrValues flake.devShells);
    in assert noTui repo; packages repo ++ packages user
  '
  [ "$status" -eq 0 ]
  local -a packages
  mapfile -t packages <<<"$output"
  run nix-store --query --requisites "${packages[@]}"
  [ "$status" -eq 0 ]
  local path version found=0
  local -a nodes=()
  while IFS= read -r path; do
    if [[ "$path" =~ -nodejs(-slim)?-([0-9]+\.[0-9]+\.[0-9]+)(-|$) ]]; then
      version="${BASH_REMATCH[2]}"
      [[ "$version" == 24.* ]]
      [ "$(printf '%s\n' 24.22.1 "$version" | sort -V | head -n 1)" = 24.22.1 ]
      nodes+=("$path")
      found=1
    fi
  done <<<"$output"
  [ "$found" -eq 1 ]

  run nix-store --query --requisites "${nodes[@]}"
  [ "$status" -eq 0 ]
  # 公式 binary の同梱 Brotli は修正を backport 済み。共有 library がある場合は別に検査する。
  while IFS= read -r path; do
    if [[ "$path" =~ -brotli-([0-9]+\.[0-9]+\.[0-9]+)(-|$) ]]; then
      version="${BASH_REMATCH[1]}"
      [ "$(printf '%s\n' 1.2.1 "$version" | sort -V | head -n 1)" = 1.2.1 ]
    fi
  done <<<"$output"
}
