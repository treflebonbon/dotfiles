{
  buildNpmPackage,
  bun,
  fetchFromGitHub,
  lib,
  makeWrapper,
  nodejs,
}:

let
  upstream = fetchFromGitHub {
    owner = "google-labs-code";
    repo = "design.md";
    rev = "326ec860e51fce0241ce4d750df0fe880a374759";
    hash = "sha256-Cb5PXW5G3Bby+TTs2cO2DeEQwIXZKRLWbrzvpFNVIMU=";
  };
in
buildNpmPackage {
  pname = "design-md";
  version = "0.5.0";

  src = ./design-md-cli;
  npmDepsHash = "sha256-T8g1UphcOv2Deg+Ynt/lE22lnsfLzpxbqGi6+DtAAmE=";
  npmFlags = [ "--ignore-scripts" ];

  nativeBuildInputs = [
    bun
    makeWrapper
  ];

  buildPhase = ''
    runHook preBuild

    cp -r ${upstream}/packages/cli/src src
    bun build src/index.ts src/linter/index.ts --outdir dist --target node
    for directory in dist dist/linter; do
      cp src/linter/spec-config.yaml ${upstream}/docs/spec.md "$directory/"
    done

    runHook postBuild
  '';

  installPhase = ''
    runHook preInstall

    mkdir -p "$out/bin" "$out/share/design-md"
    cp -r dist package.json "$out/share/design-md/"
    cli="$out/share/design-md/dist/index.js"
    makeWrapper ${nodejs}/bin/node "$out/bin/design.md" --add-flags "$cli"
    makeWrapper ${nodejs}/bin/node "$out/bin/designmd" --add-flags "$cli"

    runHook postInstall
  '';

  meta = {
    description = "DESIGN.md CLI - lint/diff/export design-system tokens for AI agents";
    homepage = "https://github.com/google-labs-code/design.md";
    license = lib.licenses.asl20;
    mainProgram = "design.md";
    platforms = lib.platforms.unix;
  };
}
