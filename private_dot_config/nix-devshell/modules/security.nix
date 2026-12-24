{ pkgs, ... }:

{
  packages = with pkgs; [
    _1password-cli

    # Security scanners
    hadolint

    # GitHub Actions
    actionlint
    ghalint
    pinact
  ];
}
