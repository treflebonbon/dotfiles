{ pkgs, forWsl, ... }:

{
  packages = with pkgs; [
    # Security scanners
    hadolint

    # GitHub Actions
    actionlint
    ghalint
    pinact
  ] ++ lib.optional (!forWsl) _1password-cli;
}
