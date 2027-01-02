{
  description = "Blood project devShell";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixpkgs-26.05-darwin";
    dotfiles = {
      url = "github:treflebonbon/dotfiles/afc93ff7b3f8d92e7d8d2d5ffb6fe93d5cc46ad9";
      inputs.nixpkgs.follows = "nixpkgs";
    };
  };

  outputs =
    {
      nixpkgs,
      dotfiles,
      ...
    }:
    let
      systems = [
        "x86_64-linux"
        "aarch64-linux"
        "aarch64-darwin"
      ];
      forAllSystems = f: nixpkgs.lib.genAttrs systems f;
      pkgsFor = forAllSystems (system: import nixpkgs { inherit system; });

      # 版を上げるときは version と 3 つの hash を公式の SHA256SUMS.txt に合わせる。
      version = "0.0.30";
      releases = {
        x86_64-linux = {
          platform = "linux-x86_64";
          sha256 = "634709a5df3dcea0b6922ad6d48c426cfe92987f1457c4a13e678ab4915cf1ab";
        };
        aarch64-linux = {
          platform = "linux-arm64";
          sha256 = "db755c912a1de54152ba1cb7bebcc0cf7266356416df4f29e650df3bae96a387";
        };
        aarch64-darwin = {
          platform = "macos-arm64";
          sha256 = "302e8fa1c7cdf15822870f8c4577eb7fd1f4796f06beedba6f545f2ac55007ed";
        };
      };

      bloodFor =
        system:
        let
          pkgs = pkgsFor.${system};
          inherit (pkgs) lib stdenv;
          release = releases.${system};
        in
        stdenv.mkDerivation {
          pname = "blood";
          inherit version;
          src = pkgs.fetchurl {
            url = "https://github.com/anomalyco/blood/releases/download/v${version}/blood-${version}-${release.platform}.tar.gz";
            inherit (release) sha256;
          };
          sourceRoot = ".";
          nativeBuildInputs = [ pkgs.makeWrapper ] ++ lib.optional stdenv.isLinux pkgs.autoPatchelfHook;
          dontStrip = true;
          # blood は隣の std-store / blood-dev を使うので、配布物の配置を崩さない。
          # BLOOD_TOOLCHAIN_AUTO=0: 版指定が違っても ~/.blood へ取得せず失敗させる。
          # BLOOD_LIBLLVM: 指定しないとホストの libLLVM を読もうとして build が失敗する。
          installPhase = ''
            runHook preInstall
            mkdir -p $out/libexec/blood
            cp -r blood blood-dev std-store share $out/libexec/blood/
            makeWrapper $out/libexec/blood/blood $out/bin/blood \
              --set BLOOD_TOOLCHAIN_AUTO 0 ${lib.optionalString stdenv.isLinux "--set-default BLOOD_LIBLLVM ${lib.getLib pkgs.llvmPackages.libllvm}/lib/libLLVM.so"}
            runHook postInstall
          '';
        };
    in
    {
      apps = forAllSystems (system: {
        with-env = dotfiles.apps.${system}.with-env;
      });

      devShells = forAllSystems (
        system:
        let
          pkgs = pkgsFor.${system};
        in
        {
          default = pkgs.mkShell {
            packages = [
              dotfiles.packages.${system}.with-env
              (bloodFor system)
              # blood は native code の生成と link に Clang を使う。
              pkgs.llvmPackages.clang
            ];
          };
        }
      );

      formatter = forAllSystems (system: pkgsFor.${system}.nixfmt);
    };
}
