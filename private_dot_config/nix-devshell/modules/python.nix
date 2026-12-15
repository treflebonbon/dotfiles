{ inputs, system, ... }:

let
  pkgs = import inputs.nixpkgs-language-sources { inherit system; };
in
{
  packages = with pkgs; [
    # Toolchain
    python314
    uv

    # LSP / Linter
    ty # Astral's Python type checker (fast alternative to mypy)
    ruff
  ];
}
