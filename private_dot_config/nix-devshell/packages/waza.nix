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
      hash = "sha256-O5tLvZVGVBYqBJ8CBhNQYm7wOCS5tuuhNPCrVDMIGTg=";
    };
    aarch64-linux = {
      asset = "waza-linux-arm64";
      hash = "sha256-2Py5mYb4JnDj+LnIoRixo/053cRcIrk0KyicoobzvYE=";
    };
    aarch64-darwin = {
      asset = "waza-darwin-arm64";
      hash = "sha256-WcWvWbLhAoXflrhFKTv4jpOdt3Vc2zsBUy3pWXO+Tts=";
    };
  };

  release = releases.${system} or (throw "waza is not packaged for ${system}");
in
stdenvNoCC.mkDerivation (finalAttrs: {
  pname = "waza";
  version = "0.42.3";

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
