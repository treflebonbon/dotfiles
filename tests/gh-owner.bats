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
  unset GH_CONFIG_DIR GH_REPO GH_HOST GH_TOKEN GITHUB_TOKEN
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

@test "明示した宛先は GH_REPO より優先し、位置・ホストの大文字小文字に依存しない" {
  export GH_REPO=my-org/app
  chosen my-org gh-personal api repos/my-account/app/issues
  chosen my-org gh-personal api graphql -f owner=my-account -f query=q
  chosen my-org gh-personal pr view https://GITHUB.COM/My-Account/app/pull/1
  chosen my-org gh-personal repo view --json nameWithOwner my-account/app
  chosen my-org gh-personal pr list -R=GITHUB.COM/My-Account/app
  chosen my-account gh api 'repos/{owner}/{repo}/issues'
}

@test "複数の所有者の remote があれば暗黙の宛先で認証しない" {
  cd "$BATS_TEST_TMPDIR/my-account"
  git remote add upstream https://github.com/my-org/app.git
  git config remote.upstream.gh-resolved base
  run -1 "$SCRIPT" pr list
  [[ "$output" == *"--repo"* && "$output" != *"args="* ]]
  chosen my-account gh pr list --repo my-org/app
  run -0 "$SCRIPT" --version
  [[ "$output" == *"args=--version"* ]]
}

@test "gh repo の引数から選び、所有者を省いた名前は1行目の所有者にする" {
  chosen none gh-personal repo clone my-account/app
  chosen my-account gh repo clone my-org/app
  chosen none gh-personal repo clone app
  chosen my-org gh-personal repo list
  chosen my-org gh-personal repo list --limit 5
  chosen my-account gh repo list -L 5 my-org
  chosen my-account gh repo list my-org --limit 5
}

@test "gh repo の値付き option の値はリポジトリ名にしない" {
  chosen my-account gh repo create --private --description 'Example project' my-org/app
  chosen my-account gh repo create -d 'Example project' my-org/app
  chosen my-account gh repo new -h https://github.com/my-account/site my-org/app
  chosen my-account gh repo create --homepage https://github.com/my-account/site my-org/app
  chosen my-org gh-personal repo create -p my-org/template my-account/app
  chosen my-account gh repo clone --upstream-remote-name upstream my-org/app
  chosen my-account gh repo clone -u upstream my-org/app
  chosen my-account gh repo fork --fork-name renamed my-org/app
  chosen my-org gh-personal repo edit --default-branch release/v1 my-account/app
  chosen my-org gh-personal repo sync -s my-org/source my-account/app
}

@test "gh repo の値を取らない option は次のリポジトリ名を読み飛ばさない" {
  chosen my-account gh repo create -c my-org/app
  chosen my-account gh repo edit --template my-org/app
  chosen my-account gh repo list --source my-org
}

@test "本文の中の URL やフラグに似た文字列では選ばない" {
  chosen my-org gh issue comment 1 --body https://github.com/my-account/app/pull/1
  chosen my-org gh issue create -t -R -b my-account/app
}

@test "短いフラグをまとめても -R と本文の値を区別する" {
  chosen my-org gh-personal pr create -dR my-account/app
  chosen my-org gh-personal pr create -dRmy-account/app
  chosen my-org gh-personal issue create -wR my-account/app
  chosen my-org gh-personal pr merge 1 -sdR my-account/app
  chosen my-org gh issue close 1 -c https://github.com/my-account/app/issues/2
  chosen my-org gh pr create -a https://github.com/my-account/app -t x
  chosen my-org gh-personal pr review -c -R my-account/app
  chosen my-org gh issue create -tReadme -bRelease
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

@test "対応表の有効・無効・再有効で Git の github.com 向け helper を切り替える" {
  local config="$BATS_TEST_TMPDIR/chezmoi.json" rendered="$BATS_TEST_TMPDIR/gitconfig"
  printf '%s\n' '{"data":{"git_user_name":"","git_user_email":""}}' >"$config"
  render_git() {
    chezmoi --source "$PROJECT_ROOT" --destination "$HOME" --config "$config" execute-template \
      <"$PROJECT_ROOT/dot_gitconfig.tmpl" >"$rendered"
  }
  render_git
  run -0 git config --file "$rendered" --get-urlmatch credential https://github.com/my-account/app
  [[ "$output" == *"gh-owner auth git-credential"* && "$output" == *"usehttppath true"* ]]
  run -1 git config --file "$rendered" --get-urlmatch credential https://example.invalid/my-account/app
  cp "$rendered" "$rendered.on"
  mv "$HOME/.config/gh-owners" "$HOME/disabled"
  render_git
  run -0 git config --file "$rendered" --get-urlmatch credential https://github.com/my-account/app
  [[ "$output" == *"gh auth git-credential"* && "$output" != *"usehttppath"* ]]
  mv "$HOME/disabled" "$HOME/.config/gh-owners"
  render_git
  cmp "$rendered" "$rendered.on"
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
  GH_TOKEN=dummy run -0 "$SCRIPT" pr list --repo my-org/app
  [ "$output" = "dir=unset args=pr list --repo my-org/app" ]
}

@test "環境の認証が表を上書きするときは値を表示せずに停止する" {
  GH_TOKEN=dummy run -1 "$SCRIPT" --which pr list
  [[ "$output" == *"GH_TOKEN"* && "$output" != *dummy* ]]
  GITHUB_TOKEN=dummy run -1 "$SCRIPT" auth git-credential get <<<path=my-account/app
  [[ "$output" == *"GITHUB_TOKEN"* && "$output" != *dummy* && "$output" != *"args="* ]]
}

@test "gh と gh-* のみ設定先に使え、人専用の gh-human は予約する" {
  echo 'team gh-team' >>"$HOME/.config/gh-owners"
  chosen none gh-team pr list -R team/repo
  echo 'other gh-human' >>"$HOME/.config/gh-owners"
  run -1 "$SCRIPT" pr list
  echo 'other unmanaged' >"$HOME/.config/gh-owners"
  run -1 "$SCRIPT" pr list
}

@test "読めない行があれば gh を実行しない" {
  echo 'my-org ../elsewhere' >>"$HOME/.config/gh-owners"
  run -1 "$SCRIPT" pr list
  [[ "$output" != *"args="* ]]
}

@test "gh 本体の起動失敗は引数や内部例外を表示しない" {
  GH_OWNER_REAL="$BATS_TEST_TMPDIR/missing" run -1 "$SCRIPT" --version
  [[ "$output" == "gh-owner: 設定の読込みまたはコマンドの実行に失敗しました。" ]]
}
