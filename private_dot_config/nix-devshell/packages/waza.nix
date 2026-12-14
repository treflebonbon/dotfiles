{
  fetchurl,
  lib,
  stdenvNoCC,
}:

let
  inherit (stdenvNoCC.hostPlatform) system;

  releases = {
    x86_64-linux = {
      asset = "waza-linux-amd64";
      hash = "sha256-RnnO+B6DKEjUpxUMt4nSk6knD40IE1gFsmW6BjKj1xY=";
    };
    aarch64-linux = {
      asset = "waza-linux-arm64";
      hash = "sha256-ZYx8r40xgf0b0WCpD8bzL0OK/IUe0HFEWxrEWFB56Nw=";
    };
    aarch64-darwin = {
      asset = "waza-darwin-arm64";
      hash = "sha256-BeME68tdNFxHNPgGqwtqrCMQPfM01BDKOBQKvWcD1AE=";
    };
  };

  release = releases.${system} or (throw "waza is not packaged for ${system}");
in
stdenvNoCC.mkDerivation (finalAttrs: {
  pname = "waza";
  version = "0.42.5";

  src = fetchurl {
    url = "https://github.com/microsoft/waza/releases/download/v${finalAttrs.version}/${release.asset}";
    inherit (release) hash;
  };

  dontUnpack = true;

  installPhase = ''
    runHook preInstall
    install -Dm755 "$src" "$out/bin/waza"
    runHook postInstall
  '';

  meta = {
    description = "AI agent skills evaluation framework";
    homepage = "https://github.com/microsoft/waza";
    license = lib.licenses.mit;
    mainProgram = "waza";
    platforms = builtins.attrNames releases;
  };
})
