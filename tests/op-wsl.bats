#!/usr/bin/env bats

bats_require_minimum_version 1.5.0

setup() {
  root="$BATS_TEST_DIRNAME/.."
  bin="$BATS_TEST_TMPDIR/Windows CLI"
  mkdir "$bin"
  ln -s "$(command -v bash)" "$bin/bash"
  ln -s "$(command -v readlink)" "$bin/readlink"
  cd "$BATS_TEST_TMPDIR"
  cat >"$bin/op.exe" <<'EOF'
#!/bin/bash
printf '%s\n' "$@" >args
if [[ " $* " == *" inject "* ]]; then
  /bin/cat
  exit 0
fi
printf 'first\nsecond'
exit 42
EOF
  chmod +x "$bin/op.exe"
}

invoke() {
  env -i PATH="$bin" file=unrelated "$root/private_dot_local/bin/executable_op" "$@"
}

managed() {
  env WSL_DISTRO_NAME="$3" chezmoi managed --source "$PWD/source" \
    --persistent-state "$PWD/state.boltdb" --cache "$PWD/cache" \
    --override-data "{\"chezmoi\":{\"os\":\"$1\",\"kernel\":{\"osrelease\":\"$2\"}}}"
}

@test "chezmoi は WSL の場合だけ .local/bin/op を配備する" {
  mkdir -p source/private_dot_local/bin
  cp "$root/.chezmoiignore" source/
  cp "$root/private_dot_local/bin/executable_op" source/private_dot_local/bin/
  run -0 managed linux 6.1 ''
  run -1 grep -Fxq .local/bin/op <<<"$output"
  run -0 managed darwin 25.0 WSL
  run -1 grep -Fxq .local/bin/op <<<"$output"
  run -0 managed linux 6.1-microsoft-WSL2 ''
  grep -Fxq .local/bin/op <<<"$output"
  run -0 managed linux 6.1 Ubuntu
  grep -Fxq .local/bin/op <<<"$output"
}

@test "inject のファイルを開けないときは op.exe を起動しない" {
  run ! invoke --cache=false inject -i missing.tpl
  [ ! -e args ]
  run ! invoke inject --in-file="$BATS_TEST_TMPDIR"
  [ ! -e args ]
}

@test "inject 以外と -- の後は入力指定もそのまま渡す" {
  run -0 invoke inject --force </dev/null
  [ "$(cat args)" = $'inject\n--force' ]
  run -42 invoke --cache=false -- read -i nowhere
  [ "$(cat args)" = $'--cache=false\n--\nread\n-i\nnowhere' ]
  run -0 invoke inject -- --in-file=nowhere </dev/null
  [ "$(cat args)" = $'inject\n--\n--in-file=nowhere' ]
}

@test "Orca の inject は Linux 側のテンプレートを標準入力に渡し、入力指定だけを外す" {
  local file="$BATS_TEST_TMPDIR/input file.tpl" flag
  printf 'one\ntwo\n' >"$file"
  run -0 --keep-empty-lines invoke --cache=false inject -i "$file" </dev/null
  [ "$output" = $'one\ntwo\n' ]
  [ "$(cat args)" = $'--cache=false\ninject' ]
  run -0 --keep-empty-lines invoke --cache=false inject -i "$file" '--account=Test Account' </dev/null
  [ "$output" = $'one\ntwo\n' ]
  [ "$(cat args)" = $'--cache=false\ninject\n--account=Test Account' ]
  for flag in -i --in-file; do
    run -0 --keep-empty-lines invoke --cache=false '--account=Test Account' inject "$flag" "$file" --force </dev/null
    [ "$output" = $'one\ntwo\n' ]
    [ "$(cat args)" = $'--cache=false\n--account=Test Account\ninject\n--force' ]
    run -0 --keep-empty-lines invoke --cache=false inject "$flag=$file" '--account=Test Account' </dev/null
    [ "$output" = $'one\ntwo\n' ]
    [ "$(cat args)" = $'--cache=false\ninject\n--account=Test Account' ]
  done
}

@test "値を別の引数にしたグローバルオプションの後でも inject を認識する" {
  printf 'one\ntwo' >input.tpl
  run -0 --keep-empty-lines invoke --account 'Test Account' --format json inject -i input.tpl </dev/null
  [ "$output" = $'one\ntwo' ]
  [ "$(cat args)" = $'--account\nTest Account\n--format\njson\ninject' ]
}

@test "op.exe が別の op や自分自身を指すと実行せずに拒否する" {
  mv "$bin/op.exe" "$bin/op"
  ln -s op "$bin/op.exe"
  run -126 invoke read
  [ ! -e args ]
  mv "$bin/op" "$bin/other"
  ln -s "$root/private_dot_local/bin/executable_op" "$bin/op"
  run -126 timeout 5 env -i PATH="$bin" "$root/private_dot_local/bin/executable_op" read
}

@test "op.exe 未導入時は導入案内だけを標準エラーに出して127を返す" {
  mv "$bin/op.exe" "$bin/op"
  run -127 --separate-stderr invoke --cache=false read --no-newline op://test/item/value
  [ -z "$output" ]
  [[ "$stderr" == *Windows*op.exe* && "$stderr" != *$'\n'* ]]
  [ ! -e args ]
}

@test "Orca の read は空白を含む引数と改行なしの出力、終了値を保つ" {
  run -42 --keep-empty-lines invoke --cache=false read --no-newline op://test/item/value
  [ "$output" = $'first\nsecond' ]
  [ "$(cat args)" = $'--cache=false\nread\n--no-newline\nop://test/item/value' ]
  run -42 --keep-empty-lines invoke --cache=false read --no-newline 'op://test/a b/value' '--account=Test Account'
  [ "$output" = $'first\nsecond' ]
  [ "$(cat args)" = $'--cache=false\nread\n--no-newline\nop://test/a b/value\n--account=Test Account' ]
}
