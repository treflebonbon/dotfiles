#!/usr/bin/env bats

setup() {
  PROJECT_ROOT="$(cd "$BATS_TEST_DIRNAME/.." && pwd)"
}

@test "global gitignore excludes per-directory .sprite files" {
  local repo="$BATS_TEST_TMPDIR/repo"
  git init -q "$repo"
  git -C "$repo" config core.excludesFile "$PROJECT_ROOT/dot_gitignore_global"
  mkdir "$repo/subdir"
  touch "$repo/.sprite" "$repo/subdir/.sprite" "$repo/subdir/sprite"

  run git -C "$repo" check-ignore .sprite subdir/.sprite subdir/sprite
  [ "$status" -eq 0 ]
  [ "$output" = $'.sprite\nsubdir/.sprite' ]
}

@test "both user devShell outputs select the pinned Sprites CLI for each supported system" {
  export XDG_CACHE_HOME="$BATS_TEST_TMPDIR/nix-cache"
  local flake="path:$PROJECT_ROOT/private_dot_config/nix-devshell"
  local select_sprite='shells: builtins.mapAttrs (_: outputs:
    builtins.mapAttrs (_: shell:
      map (sprite: { inherit (sprite) version; inherit (sprite.src) urls outputHash; })
        (builtins.filter (p: (p.pname or "") == "sprite") shell.nativeBuildInputs)
    ) { inherit (outputs) default wsl; }
  ) shells'

  run nix eval --json --no-write-lock-file --quiet --option use-xdg-base-directories true \
    "$flake#devShells" --apply "$select_sprite"
  [ "$status" -eq 0 ]
  jq -e '
    def pinned($asset; $hash):
      {version: "0.0.1-rc48", outputHash: $hash,
       urls: ["https://sprites-binaries.t3.storage.dev/client/v0.0.1-rc48/sprite-\($asset).tar.gz"]} as $sprite
      | . == {default: [$sprite], wsl: [$sprite]};
    (."x86_64-linux" | pinned("linux-amd64"; "sha256-UlgRQoNfiFTSIgaj67qcNriXEcorM0XPJC1Doy3HnP4="))
    and (."aarch64-linux" | pinned("linux-arm64"; "sha256-taj5QskS1bRgv0QFh9nu/IXUvzJCXGxiDP6lYPaL5tU="))
    and (."aarch64-darwin" | pinned("darwin-arm64"; "sha256-HoYKvupDS4Lak5ce07yZ8VkgafzxlSI0YNb6pg+xRTg="))
  ' <<<"$output"
}

init_sprite_repo() {
  # recipe は WSL 専用で、flock と /proc を使い Linux の uname -m を前提にする。
  [[ $(uname -s) == Linux ]] || skip 'Sprites recipe のスクリプトは Linux 専用'
  base="$BATS_TEST_TMPDIR/base"
  git init -q "$base"
  git -C "$base" -c user.name=test -c user.email=test@example.org commit -qm init --allow-empty
}

@test "Sprite は共通の組織設定を使い、worktree の個別設定を優先する" {
  init_sprite_repo
  git -C "$base" worktree add -q --detach "$BATS_TEST_TMPDIR/work"
  cd "$BATS_TEST_TMPDIR/work"
  printf '{"org":"shared"}\n' >"$base/.git/orca-sprites.json"
  export ORCA_VM_MODE=create ORCA_RECIPE_ID=sprites-wsl ORCA_VM_INSTANCE_ID=test
  # list で止め、実際の Sprite は作らない。
  export ORCA_SPRITES_CLI="$BATS_TEST_TMPDIR/sprite"
  printf '%s\n' '#!/bin/bash' 'echo "$1 $2 $3" >&2' 'exit 1' >"$ORCA_SPRITES_CLI"
  chmod +x "$ORCA_SPRITES_CLI"

  run "$PROJECT_ROOT/scripts/orca-vm/sprites-wsl.sh" create
  [ "$status" -ne 0 ]
  [[ "$output" == *"-o shared list"* ]]
  printf '{"org":"local"}\n' >"$(git rev-parse --absolute-git-dir)/orca-sprites.json"
  run "$PROJECT_ROOT/scripts/orca-vm/sprites-wsl.sh" create
  [ "$status" -ne 0 ]
  [[ "$output" == *"-o local list"* ]]
}

@test "Sprite の Git 認証キャッシュは HTTPS の origin だけに適用する" {
  init_sprite_repo
  export HOME="$BATS_TEST_TMPDIR/home" SPRITES_URL=https://example.invalid
  export ORCA_BUNDLE="$BATS_TEST_TMPDIR/base.bundle" ORCA_ORIGIN_URL=https://github.com/test/repo.git
  ORCA_BASE_SHA=$(git -C "$base" rev-parse HEAD)
  export ORCA_BASE_SHA
  git -C "$base" bundle create "$ORCA_BUNDLE" HEAD --branches
  mkdir "$HOME"
  printf '%s\n' '#!/bin/bash' 'exit 42' >"$HOME/curl"
  chmod +x "$HOME/curl"
  run env PATH="$HOME:$PATH" "$PROJECT_ROOT/scripts/orca-vm/sprites-remote.sh" create
  [ "$status" -eq 42 ]
  cd "$HOME/dotfiles"
  [ "$(git config --local --get-urlmatch credential.helper "$ORCA_ORIGIN_URL")" = 'cache --timeout=3600' ]
  [ "$(git config --local --get-urlmatch credential.useHttpPath "$ORCA_ORIGIN_URL")" = true ]
  run git config --local --get-urlmatch credential.helper https://github.com/test/other.git
  [ "$status" -eq 1 ]
}
