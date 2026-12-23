{
  tool,
  metadata ? null,
}:

let
  flake = builtins.getFlake (toString ../../private_dot_config/nix-devshell);
  system = builtins.currentSystem;
  pkgs = import flake.inputs.nixpkgs {
    inherit system;
    config.allowUnfree = true;
  };
  original = flake.inputs.llm-agents.packages.${system}.${tool};
  # Keep a valid derivation with a distinct identity while replacing only metadata.
  candidate =
    if metadata == null then
      original
    else
      builtins.removeAttrs (original.overrideAttrs (_: {
        name = "quality-floor-${tool}-fixture";
      })) [ "version" ]
      // metadata;
  module = import ../../private_dot_config/nix-devshell/modules/ai.nix {
    inherit system;
    lib = pkgs.lib;
    inherit pkgs;
    inputs = flake.inputs // {
      llm-agents = flake.inputs.llm-agents // {
        packages = flake.inputs.llm-agents.packages // {
          ${system} = flake.inputs.llm-agents.packages.${system} // {
            ${tool} = candidate;
          };
        };
      };
    };
  };
  # Codex は隔離とテストの専用で PATH に載せないため、公開する env 値から確かめる。
  selected = module.env.NIX_DEVSHELL_CODEX_BIN;
in
# env 値を先に評価して floor の assert を発火させる。
builtins.seq selected {
  version = candidate.version;
  matchesSource = selected == "${candidate}/bin/codex";
}
