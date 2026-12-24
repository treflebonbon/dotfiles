#!/usr/bin/env bats

bats_require_minimum_version 1.5.0

setup() {
  PROJECT_ROOT="$(cd "$BATS_TEST_DIRNAME/.." && pwd)"
  SCRIPT="$PROJECT_ROOT/private_dot_local/bin/executable_gh-owner"
  export HOME="$BATS_TEST_TMPDIR/home"
  mkdir -p "$HOME/.config" "$BATS_TEST_TMPDIR/bin" "$BATS_TEST_TMPDIR/none"
  printf '%s\n' '# owner dir' 'my-account gh-personal' '' 'my-org gh' >"$HOME/.config/gh-owners"
  printf '%s\n' '#!/usr/bin/env bash' 'echo "dir=${GH_CONFIG_DIR-unset} args=$*"' \
    'if [ "$2" = git-credential ]; then cat; fi' >"$BATS_TEST_TMPDIR/bin/gh"
  chmod +x "$BATS_TEST_TMPDIR/bin/gh"
  export GH_OWNER_REAL="$BATS_TEST_TMPDIR/bin/gh"
  unset GH_CONFIG_DIR GH_REPO
  local name
  for name in my-account my-org other; do
    git init -q "$BATS_TEST_TMPDIR/$name"
    git -C "$BATS_TEST_TMPDIR/$name" remote add origin "https://github.com/$name/app.git"
  done
}

# 使い方: chosen <作業場所> <期待する設定先> <gh の引数...>
chosen() {
  cd "$BATS_TEST_TMPDIR/$1"
  run -0 "$SCRIPT" --which "${@:3}"
  [ "$output" = "$HOME/.config/$2" ] || {
    echo "$1: ${*:3} -> $output"
    return 1
  }
}

@test "宛先の指定がなければ origin の所有者で選ぶ" {
  chosen my-account gh-personal pr list
  chosen my-org gh pr list
  chosen other gh pr list
  chosen none gh pr list
}

@test "明示した宛先が origin に優先する" {
  chosen my-org gh-personal pr view 1 --repo my-account/app
  chosen my-org gh-personal issue create --repo=My-Account/app -t x -b y
  chosen my-org gh-personal pr list -Rmy-account/app
  chosen my-account gh issue list -R https://github.com/my-org/app
  chosen my-account gh issue view 1 --repo someone/app
  chosen my-org gh-personal search prs --owner my-account
  chosen my-org gh-personal pr view https://github.com/my-account/app/pull/1
  GH_REPO=my-account/app chosen my-org gh-personal pr list
}

@test "gh api のパス・変数・検索条件から選ぶ" {
  chosen my-org gh-personal api repos/my-account/app/issues
  chosen my-account gh api orgs/my-org/members
  chosen my-account gh-personal api 'repos/{owner}/{repo}/pulls'
  chosen my-org gh-personal api graphql -f owner=my-account -f query=q
  chosen my-org gh-personal api -X GET search/issues -f 'q=is:open repo:my-account/app'
}

@test "gh repo の引数から選び、所有者を省いた名前は1行目の所有者にする" {
  chosen none gh-personal repo clone my-account/app
  chosen my-account gh repo clone my-org/app
  chosen none gh-personal repo clone app
  chosen my-org gh-personal repo list
  chosen my-account gh repo list my-org --limit 5
}

@test "本文の中の URL やフラグに似た文字列では選ばない" {
  chosen my-org gh issue comment 1 --body https://github.com/my-account/app/pull/1
  chosen my-org gh issue create -t -R -b my-account/app
}

@test "git の認証は URL の所有者で選ぶ" {
  cd "$BATS_TEST_TMPDIR/my-org"
  run -0 "$SCRIPT" auth git-credential get <<<$'protocol=https\nhost=github.com\npath=my-account/app.git'
  [ "${lines[0]}" = "dir=$HOME/.config/gh-personal args=auth git-credential get" ]
  [ "${lines[3]}" = "path=my-account/app.git" ]
  GH_CONFIG_DIR="$HOME/.config/gh" run -0 "$SCRIPT" auth git-credential get \
    <<<$'protocol=https\nhost=github.com\npath=my-account/app.git'
  [ "${lines[0]}" = "dir=$HOME/.config/gh-personal args=auth git-credential get" ]
}

@test "明示した GH_CONFIG_DIR は変えない" {
  cd "$BATS_TEST_TMPDIR/my-org"
  GH_CONFIG_DIR="$HOME/.config/gh-human" run -0 "$SCRIPT" pr list
  [ "$output" = "dir=$HOME/.config/gh-human args=pr list" ]
  GH_CONFIG_DIR="$HOME/.config/gh-human" run -0 "$SCRIPT" auth git-credential get <<<path=my-account/app
  [ "${lines[0]}" = "dir=$HOME/.config/gh-human args=auth git-credential get" ]
}

@test "対応表がなければ gh をそのまま実行する" {
  rm "$HOME/.config/gh-owners"
  cd "$BATS_TEST_TMPDIR/my-account"
  run -0 "$SCRIPT" pr list --repo my-org/app
  [ "$output" = "dir=unset args=pr list --repo my-org/app" ]
}

@test "読めない行があれば gh を実行しない" {
  echo 'my-org ../elsewhere' >>"$HOME/.config/gh-owners"
  run -1 "$SCRIPT" pr list
  [[ "$output" != *"args="* ]]
}
