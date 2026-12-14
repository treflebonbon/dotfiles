{
  cacert,
  fetchurl,
  lib,
  makeWrapper,
  patchelf,
  stdenv,
}:

let
  pin = builtins.fromJSON (builtins.readFile ./copilot-cli.json);
  platforms = {
    x86_64-linux = "linux-x64";
    aarch64-linux = "linux-arm64";
    aarch64-darwin = "darwin-arm64";
  };
  platform = platforms.${stdenv.hostPlatform.system};
  package = "copilot-${platform}";
  libPath = lib.makeLibraryPath [ stdenv.cc.cc.lib ];
in
stdenv.mkDerivation {
  pname = "copilot-cli";
  inherit (pin) version;

  src = fetchurl {
    url = "https://registry.npmjs.org/@github/${package}/-/${package}-${pin.version}.tgz";
    hash = pin.hashes.${platform};
  };

  nativeBuildInputs = [ makeWrapper ] ++ lib.optionals stdenv.hostPlatform.isLinux [ patchelf ];
  dontConfigure = true;
  dontBuild = true;
  # Copilot is a Node single-executable application with an embedded payload.
  dontStrip = true;
  dontPatchELF = true;

  installPhase = ''
    runHook preInstall
    mkdir -p "$out/lib/copilot-cli" "$out/bin"
    cp -R . "$out/lib/copilot-cli/"
    binary="$out/lib/copilot-cli/copilot"
  ''
  + lib.optionalString stdenv.hostPlatform.isLinux ''
    patchelf \
      --set-interpreter "$(cat ${stdenv.cc}/nix-support/dynamic-linker)" \
      --set-rpath "${libPath}" "$binary"
  ''
  + ''
    makeWrapper "$binary" "$out/bin/copilot" \
      --set COPILOT_AUTO_UPDATE false \
      --set-default SSL_CERT_DIR "${cacert}/etc/ssl/certs" \
      ${lib.optionalString stdenv.hostPlatform.isLinux ''--prefix LD_LIBRARY_PATH : "${libPath}"''}
    runHook postInstall
  '';

  meta = {
    homepage = "https://github.com/github/copilot-cli";
    license = lib.licenses.unfree;
    mainProgram = "copilot";
    platforms = builtins.attrNames platforms;
    sourceProvenance = [ lib.sourceTypes.binaryNativeCode ];
  };
}
