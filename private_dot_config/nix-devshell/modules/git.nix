{ pkgs, ... }:

{
  packages = with pkgs; [
    # Git tools
    # ~/.config/gh-owners がある環境だけ、宛先の所有者でトークンを選ぶ gh-owner を通す。
    (writeShellScriptBin "gh" ''
      export GH_OWNER_REAL=${gh}/bin/gh
      if [ -f "$HOME/.config/gh-owners" ] && [ -x "$HOME/.local/bin/gh-owner" ]; then
        exec "$HOME/.local/bin/gh-owner" "$@"
      fi
      exec "$GH_OWNER_REAL" "$@"
    '')
    gh
    lazygit
    gitleaks
  ];
}
