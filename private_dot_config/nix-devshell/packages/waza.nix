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
      hash = "sha256-5jLngYbA3yIdfaSc/+mT6/iSUNk+5lumZhVCwS/Fxzc=";
    };
    aarch64-linux = {
      asset = "waza-linux-arm64";
      hash = "sha256-Vn1v66xJsqzS2Ef9KQD13SrpHYGxADtF2EyRuzt96qs=";
    };
    aarch64-darwin = {
      asset = "waza-darwin-arm64";
      hash = "sha256-mn4jYjBp5kofu4TL1KBhDS0UakCunKIVYeG6xwBILR8=";
    };
  };

  release = releases.${system} or (throw "waza is not packaged for ${system}");
in
stdenvNoCC.mkDerivation (finalAttrs: {
  pname = "waza";
  version = "0.42.9";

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
