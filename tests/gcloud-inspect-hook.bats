#!/usr/bin/env bats

bats_require_minimum_version 1.5.0
load codex-rules

setup() {
  PROJECT_ROOT="$(cd "$BATS_TEST_DIRNAME/.." && pwd)"
  SCRIPT="$PROJECT_ROOT/private_dot_local/bin/executable_gcloud-inspect-hook"
}

# 指定した command を PreToolUse の入力として hook へ渡す。
hook() {
  HOOK_CMD="$1" python3 -I -c '
import json, os
print(json.dumps({"tool_name": "Bash", "tool_input": {"command": os.environ["HOOK_CMD"], "description": "d"}}))
' | "$SCRIPT"
}

# 引数文字列を bash が単語分割した結果を NUL 区切りで出す（展開後の引数列の独立した基準）。
bash_args() {
  bash -c "printf '%s\\0' $1" | python3 -I -c 'import sys; print(sys.stdin.buffer.read().split(b"\0"))'
}

# hook の JSON 出力から値を取り出す。引数は path（例: decision, command, reason）。
field() {
  python3 -I -c '
import json, sys
out = json.load(sys.stdin)["hookSpecificOutput"]
assert out["hookEventName"] == "PreToolUse"
path = sys.argv[1]
print({
    "decision": out["permissionDecision"],
    "reason": out.get("permissionDecisionReason", ""),
    "command": out.get("updatedInput", {}).get("command", ""),
    "description": out.get("updatedInput", {}).get("description", ""),
}[path])
' "$1"
}

@test "op と op.exe の単独の版とヘルプだけを検査入口へ書換える" {
  local command
  for command in 'op --version' 'op --help' 'op.exe --version' 'op.exe --help'; do
    run -0 hook "$command"
    [ "$(field decision <<<"$output")" = allow ]
    [ "$(field command <<<"$output")" = "gcloud-inspect-hook $command" ]
    [ "$(field description <<<"$output")" = d ]
  done
}

@test "op の操作、追加引数、間接呼出しと複合 shell は拒否する" {
  local command
  for command in op 'op read' 'op item get' 'op run' 'op inject' 'op signin' 'op whoami' \
    'op.exe read' 'op item --help' 'op.exe --help whoami' 'op --version --help' \
    'op --help >out' 'op --version # comment' $'op\n--help' 'op --help && echo ok' \
    '/bin/op --help' '/usr/bin/op.exe read' '/opt/bin/op whoami' 'command op --version' \
    'env op.exe read' 'env A=x op --help' "A='x' op.exe --help" 'true; command op read' \
    'echo x | op run' 'op.exe --version | cat' 'echo "$(op read)"' 'echo `op.exe whoami`' \
    'if op --help; then true; fi' '"op" read' 'o"p".exe read' 'op "--help"' 'op "--help extra"' \
    'op --account="a b" --help' 'op "--account=a b" --help' 'echo "$(env op read)"' \
    'echo "$(A=x /bin/op.exe --help)"' '~/.local/bin/op read' '"$HOME/.local/bin/op" --version' \
    '/home/test/.local/bin/op inject' '"/mnt/c/Program Files/1Password/op.exe" read' \
    'sh ~/.local/bin/op read' 'bash "$HOME/.local/bin/op" --help' '/bin/bash /home/test/.local/bin/op read' \
    "sh -c 'op read'" "bash -lc '~/.local/bin/op --help'"; do
    run -0 hook "$command"
    [ "$(field decision <<<"$output")" = deny ] || { echo "$command"; false; }
    [[ "$(field reason <<<"$output")" == *op* ]]
  done
}

@test "op で始まる別コマンドと引数や本文中の op は対象外" {
  local command
  for command in 'openssl version' 'opam list' 'echo op' 'echo command op read' 'echo "op.exe read"' \
    "printf '%s' 'abc; op read'" "echo \"\$(echo 'abc; op read')\"" \
    'grep op file' 'echo ok # op read' "bash -c 'echo op'" "sh -c 'echo ~/.local/bin/op'" \
    $'cat <<EOF\nop read\nEOF'; do
    run -0 hook "$command"
    [ -z "$output" ] || { echo "$command"; false; }
  done
}

@test "op 実行入口は引数を再検査し、指定された CLI だけを一度実行する" {
  local bin="$BATS_TEST_TMPDIR/bin" command
  local -a args
  mkdir "$bin"
  ln -s "$(command -v python3)" "$bin/python3"
  ln -s "$SCRIPT" "$bin/gcloud-inspect-hook"
  cat >"$bin/op" <<'EOF'
#!/bin/sh
printf '%s %s %s\n' "${0##*/}" "$#" "$1" >>"$LOG"
exit "${RESULT:-0}"
EOF
  chmod +x "$bin/op"
  export LOG="$BATS_TEST_TMPDIR/log"
  run -127 env PATH="$bin" gcloud-inspect-hook op.exe --help
  [[ "$output" == *'op.exe が見つかりません'* ]]
  [ ! -e "$LOG" ]
  mkdir "$bin/broken"
  printf '#!/missing-interpreter\n' >"$bin/broken/op.exe"
  chmod +x "$bin/broken/op.exe"
  ln -s op "$bin/op.exe"
  run -126 env PATH="$bin/broken:$bin" gcloud-inspect-hook op.exe --help
  [[ "$output" == *'op.exe を実行できません'* ]]
  [ ! -e "$LOG" ]
  for command in '' 'op' 'op.exe' 'op read' 'op --help extra' 'op.exe --version extra' 'other --help' 'op --help read'; do
    read -ra args <<<"$command"
    run ! env PATH="$bin" gcloud-inspect-hook "${args[@]}" </dev/null
    [ ! -e "$LOG" ]
  done
  for command in 'op --version' 'op --help' 'op.exe --version' 'op.exe --help'; do
    run -0 hook "$command"
    read -ra args <<<"$(field command <<<"$output")"
    run -0 env PATH="$bin" "${args[@]}"
  done
  run -42 env PATH="$bin" RESULT=42 gcloud-inspect-hook op --help
  [ "$(cat "$LOG")" = $'op 1 --version\nop 1 --help\nop.exe 1 --version\nop.exe 1 --help\nop 1 --help' ]
}

@test "Codex は直接の op を禁止し、版とヘルプの書換え先を許可する" {
  local rules="$BATS_TEST_TMPDIR/default.rules" name command
  render_codex_rules >"$rules"
  local -a args
  for name in op op.exe; do
    for command in "$name" "$name read" "$name --help" "$name --version" "command $name read" \
      "env $name whoami" "/bin/$name run" "/usr/bin/$name inject"; do
      read -ra args <<<"$command"
      run -0 --separate-stderr codex execpolicy check --rules "$rules" -- "${args[@]}"
      [ "$(jq -r .decision <<<"$output")" = forbidden ]
    done
    for command in "$name --version" "$name --help"; do
      run -0 hook "$command"
      read -ra args <<<"$(field command <<<"$output")"
      run -0 --separate-stderr codex execpolicy check --rules "$rules" -- "${args[@]}"
      [ "$(jq -r .decision <<<"$output")" = allow ]
    done
    run -0 --separate-stderr codex execpolicy check --rules "$rules" -- gcloud-inspect-hook "$name" read
    [ "$(jq -r .decision <<<"$output")" != allow ]
  done
}

@test "Codex は配備先の op と PATH 上の op.exe を直接でもシェル経由でも禁止する" {
  local home="$BATS_TEST_TMPDIR/home" rules="$BATS_TEST_TMPDIR/default.rules" path shell
  local bin="$home/mnt/c/Program Files/1Password"
  mkdir -p "$bin"
  ln -s /bin/false "$bin/op.exe"
  PATH="$bin:$PATH" render_codex_rules "$home" >"$rules"
  for path in '~/.local/bin/op' '$HOME/.local/bin/op' "$home/.local/bin/op" "$bin/op.exe"; do
    run -0 --separate-stderr codex execpolicy check --rules "$rules" -- "$path" read
    [ "$(jq -r .decision <<<"$output")" = forbidden ]
    for shell in sh bash /bin/bash; do
      run -0 --separate-stderr codex execpolicy check --rules "$rules" -- "$shell" "$path" read
      [ "$(jq -r .decision <<<"$output")" = forbidden ]
    done
  done
}

@test "Claude の共通設定と repo 設定は直接の op を禁止し、書換え先4形だけを許可する" {
  local settings="$BATS_TEST_TMPDIR/settings.json" file
  mkdir "$BATS_TEST_TMPDIR/home"
  printf '{}\n' >"$BATS_TEST_TMPDIR/chezmoi.yaml"
  env HOME="$BATS_TEST_TMPDIR/home" chezmoi --source "$PROJECT_ROOT" --destination "$BATS_TEST_TMPDIR/home" \
    --config "$BATS_TEST_TMPDIR/chezmoi.yaml" execute-template \
    <"$PROJECT_ROOT/private_dot_claude/settings.json.tmpl" >"$settings"
  for file in "$settings" "$PROJECT_ROOT/.claude/settings.json"; do
    run -0 jq -e '
      .permissions as $p |
      ([$p.allow[] | select(startswith("Bash(gcloud-inspect-hook"))] | sort) ==
        (["Bash(gcloud-inspect-hook op --version)", "Bash(gcloud-inspect-hook op --help)",
          "Bash(gcloud-inspect-hook op.exe --version)", "Bash(gcloud-inspect-hook op.exe --help)"] | sort)
      and (["Bash(" + ("", "command ", "env ", "/bin/", "/usr/bin/") + ("op", "op.exe") + ":*)"] - $p.deny == [])
      and (["Bash(" + ("~", "$HOME", "${HOME}") + "/.local/bin/op:*)"] - $p.deny == [])
      and (["Bash(" + ("/home/*/.local/bin/op", "/mnt/*/op.exe", "\"/mnt/*/op.exe\"") + " *)"] - $p.deny == [])
      and (["Bash(" + ("sh", "bash") + " " + ("*/.local/bin/op", "*/op.exe") + " *)"] - $p.deny == [])
    ' "$file"
  done
}

@test "単独の gcloud 呼出しは gcloud-inspect へ書換える" {
  run -0 hook "gcloud logging read 'severity>=ERROR' --project p"
  [ "$(field decision <<<"$output")" = "allow" ]
  [ "$(field command <<<"$output")" = "gcloud-inspect logging read 'severity>=ERROR' --project p" ]
}

@test "cf と公式別名 cloudflare を Cloudflare の検査入口へ接続する" {
  local cli
  for cli in cf cloudflare; do
    run -0 hook "$cli workers scripts search --name 'a b'"
    [ "$(field command <<<"$output")" = "cloudflare-inspect workers scripts search --name 'a b'" ]
    [ "$(field description <<<"$output")" = d ]
  done
}

@test "cf の R2 object 一覧も helper に渡し reviewed の自動付加をしない" {
  run -0 hook "cf r2 objects list --definition /fixture.json --sha256 fixture"
  [ "$(field decision <<<"$output")" = "allow" ]
  [ "$(field command <<<"$output")" = "cloudflare-inspect r2 objects list --definition /fixture.json --sha256 fixture" ]
}

@test "cf の未対応構文と reviewed は案内つきで拒否し、文字列への言及は変更しない" {
  local command
  for command in 'cf d1 list | jq .' 'TOKEN=x cf d1 list' 'cf d1 list >out' 'cf d1 list --name $NAME' 'cf --reviewed d1 get id' 'echo "$(cf d1 list)"' 'cloudflare d1 list; echo x'; do
    run -0 hook "$command"
    [ "$(field decision <<<"$output")" = deny ]
    [[ "$(field reason <<<"$output")" == *cf* || "$(field reason <<<"$output")" == *cloudflare* ]]
  done
  run -0 hook 'echo cf cloudflare'
  [ -z "$output" ]
}

@test "書換え時に command 以外の tool_input を保つ" {
  run -0 hook "gcloud projects list"
  [ "$(field description <<<"$output")" = "d" ]
}

@test "引数列は空引数・空白・メタ文字を含めて保存する" {
  local -a cases=(
    "gcloud projects list '--filter=\$(printf PROBE)'"
    "gcloud projects list ''"
    "gcloud projects list 'a b'"
    "gcloud projects list \"a b\""
    "gcloud projects list a\\ b"
    "gcloud projects list 'it'\"'\"'s'"
    "gcloud projects list \"a\\\"b\""
    "gcloud projects list '--filter=a;b|c&d>e'"
    "gcloud projects list \"\\\$HOME\""
  )
  local c rewritten
  for c in "${cases[@]}"; do
    run -0 hook "$c"
    rewritten="$(field command <<<"$output")"
    [[ "$rewritten" == "gcloud-inspect "* ]]
    # 期待値は bash 自身の単語分割で作る（元の引数と書換え後の引数が一致すること）。
    [ "$(bash_args "${c#gcloud }")" = "$(bash_args "${rewritten#gcloud-inspect }")" ] || { echo "args differ: $c => $rewritten"; false; }
  done
}

# 小さな差分テストは seed 固定で毎回実行する。件数を増やした版は GCLOUD_INSPECT_HOOK_FUZZ=1 の opt-in。
@test "乱数で作った引数列も bash の単語分割と一致して書換える" {
  local count=100
  [ "${GCLOUD_INSPECT_HOOK_FUZZ:-0}" = 1 ] && count=5000
  run -0 python3 -I "$PROJECT_ROOT/tests/helpers/gcloud-inspect-hook-fuzz.py" "$SCRIPT" 20261020 "$count"
}

@test "gcloud-inspect の入力に書換え後も展開が残らない" {
  run -0 hook "gcloud projects list '--filter=\$(printf PROBE)'"
  [ "$(field command <<<"$output")" = "gcloud-inspect projects list '--filter=\$(printf PROBE)'" ]
}

@test "複合 shell は分割の案内つきで deny する" {
  local -a cases=(
    "cd repo && gcloud projects list"
    "gcloud logging read x | jq ."
    "gcloud projects list; echo done"
    "gcloud projects list &"
    "echo \$(gcloud projects list)"
    "echo \`gcloud projects list\`"
    "(gcloud projects list)"
    "gcloud projects list || true"
    "x=\$(gcloud projects list)"
    "echo \"\$(gcloud projects list)\""
    $'echo a\ngcloud projects list'
    "echo \"\$(true && gcloud projects list)\""
    "echo \"\$(cd d; gcloud projects list)\""
    "echo \"\`true; gcloud projects list\`\""
    "time gcloud projects list"
    "if true; then gcloud projects list; fi"
    "{ gcloud projects list; }"
    "! gcloud projects list"
    $'echo ok # comment\ngcloud projects list'
    $'cat <<EOF\ntext\nEOF\ngcloud projects list'
    $'cat <<-EOF\n\ttext\n\tEOF\ngcloud projects list'
    $'cat <<\'EOF\'\ngcloud in body\nEOF\ngcloud projects list'
    $'cat <<EOF | tee x\ntext\nEOF\ngcloud projects list'
    "echo \"\$(time gcloud projects list)\""
    "echo \"\$(if true; then gcloud projects list; fi)\""
    "echo \"\$(! gcloud projects list)\""
    "echo \"\$(while true; do gcloud projects list; done)\""
    $'echo "$(cat <<\'EOF\'\nbody\nEOF\n)"; gcloud projects list'
    $'echo "$(cat <<\'EOF\'\nbody\nEOF\n)"\ngcloud projects list'
    $'echo "$(cat <<EOF\nsay \"hi\" and gcloud x\nEOF\n)" && gcloud projects list'
    $'echo "$(cat <<-EOF\n\tbody\n\tEOF\n)" | gcloud projects list'
  )
  local c
  for c in "${cases[@]}"; do
    run -0 hook "$c"
    [ "$(field decision <<<"$output")" = "deny" ] || { echo "not denied: $c"; false; }
    [[ "$(field reason <<<"$output")" == *"単独で1回"* ]] || { echo "wrong reason: $c"; false; }
  done
}

@test "展開・代入・リダイレクト・glob・コメントは案内つきで deny する" {
  local -a cases=(
    "gcloud projects list --filter=\"\$(something)\""
    "gcloud \$ARGS"
    "gcloud \"\$ARGS\""
    "gcloud projects list \$HOME"
    "gcloud projects list \"\${HOME}\""
    "gcloud projects list *"
    "gcloud projects list ~"
    "gcloud projects list name=~"
    "gcloud projects list a:~"
    "gcloud projects list {a,b}"
    "gcloud projects list ?"
    "gcloud projects list [a]"
    "NAME=value gcloud projects list"
    "NAME='value' gcloud projects list"
    "NAME=\"value\" gcloud projects list"
    "NAME=a\\ b gcloud projects list"
    "A=1 B='2' gcloud projects list"
    "gcloud projects list > out.json"
    "gcloud projects list 2>&1"
    "gcloud projects list < in"
    "gcloud projects list <<EOF"
    "gcloud projects list # comment"
    "gcloud projects list 'unterminated"
    "gcloud projects list \"unterminated"
    "gcloud projects list \\"
    $'gcloud projects list \'a\nb\''
  )
  local c
  for c in "${cases[@]}"; do
    run -0 hook "$c"
    [ "$(field decision <<<"$output")" = "deny" ] || { echo "not denied: $c"; false; }
    [[ "$(field reason <<<"$output")" == *"リテラルの引数だけ"* ]] || { echo "wrong reason: $c"; false; }
  done
}

@test "先頭の --reviewed は引用符を外した後でも deny する" {
  local -a cases=(
    "gcloud --reviewed compute disks describe d"
    "gcloud '--reviewed' compute disks describe d"
    "gcloud \"--reviewed\" compute disks describe d"
    "gcloud --revie\"wed\" compute disks describe d"
  )
  local c
  for c in "${cases[@]}"; do
    run -0 hook "$c"
    [ "$(field decision <<<"$output")" = "deny" ] || { echo "not denied: $c"; false; }
    [[ "$(field reason <<<"$output")" == *"gcloud-inspect --reviewed"* ]] || { echo "wrong reason: $c"; false; }
  done
}

@test "末尾の改行や空白は無視して書換える" {
  run -0 hook $'gcloud projects list \n'
  [ "$(field decision <<<"$output")" = "allow" ]
  [ "$(field command <<<"$output")" = "gcloud-inspect projects list" ]
}

@test "書換え後の command を実行すると helper には展開前の引数がそのまま届く" {
  mkdir -p "$BATS_TEST_TMPDIR/bin"
  export STUB_LOG="$BATS_TEST_TMPDIR/stub.log"
  for name in gcloud gcloud-inspect; do
    cat >"$BATS_TEST_TMPDIR/bin/$name" <<'SH'
#!/usr/bin/env bash
{ printf '%s' "${0##*/}"; printf ' [%s]' "$@"; printf '\n'; } >>"$STUB_LOG"
SH
    chmod +x "$BATS_TEST_TMPDIR/bin/$name"
  done
  run -0 hook "gcloud logging read 'severity>=ERROR AND textPayload:\"a b\"' --project p '' '--filter=\$(touch $BATS_TEST_TMPDIR/pwned)' 'it'\"'\"'s'"
  PATH="$BATS_TEST_TMPDIR/bin:$PATH" bash -c "$(field command <<<"$output")"
  # 元の gcloud は実行されず、helper には引数が1語ずつそのまま届く。展開は起きない。
  [ "$(cat "$STUB_LOG")" = "gcloud-inspect [logging] [read] [severity>=ERROR AND textPayload:\"a b\"] [--project] [p] [] [--filter=\$(touch $BATS_TEST_TMPDIR/pwned)] [it's]" ]
  [ ! -e "$BATS_TEST_TMPDIR/pwned" ]
}

@test "--reviewed が先頭以外にある場合は helper へ渡す" {
  run -0 hook "gcloud projects list --reviewed"
  [ "$(field decision <<<"$output")" = "allow" ]
  [ "$(field command <<<"$output")" = "gcloud-inspect projects list --reviewed" ]
}

@test "対象外の入力は何も出力しない" {
  local -a cases=(
    "gh pr view 42"
    "gh api repos/o/r"
    "gh pr create --title t --body 'gcloud を使う'"
    "cd repo && gh pr view 42"
    "echo gcloud"
    "echo \"use gcloud\""
    "grep gcloud file"
    "cd r && echo gcloud"
    "grep gcloud file | wc -l"
    "gcloud-inspect logging read x"
    "gcloud-inspect --reviewed compute disks describe d"
    "command gcloud projects list"
    "env gcloud projects list"
    "/usr/bin/gcloud projects list"
    "'gcloud' projects list"
    "gcl\"oud\" projects list"
    "sudo gcloud projects list"
    "echo \"\$Xgcloud\""
    "echo \"\$(echo hi; gcloud-inspect projects list)\""
    "echo \"\$(date)\"; echo gcloud"
    "echo ok # gcloud projects list"
    $'echo ok # note\necho done'
    $'cat <<EOF\ngcloud projects list\nEOF'
    $'cat <<EOF\ntext\nEOF\necho done'
    "\"NAME=v\" gcloud projects list"
    $'git commit -m "$(cat <<\'EOF\'\nfix: \"quoted\" gcloud x\nEOF\n)"'
    $'echo "$(cat <<\'EOF\'\nbody; gcloud projects list\nEOF\n)"; echo done'
    "gh pr create --body \"\$(cat body.md)\" --title \"fix (gcloud)\""
    "echo \"\$(date)\" \"; gcloud\""
    "echo \"\$(date)\" \"| gcloud\""
    "echo \"\$(date)\" \"then gcloud\""
    "echo \"\$(date)\" \"!gcloud\""
    "echo \"\\\`date\\\`\" \"(gcloud)\""
    "ls"
    ""
  )
  local c
  for c in "${cases[@]}"; do
    run -0 hook "$c"
    [ -z "$output" ] || { echo "unexpected output for: $c"; echo "$output"; false; }
  done
}

@test "heredoc を含む commit や PR 本文では gcloud の言及で deny しない" {
  run -0 hook $'git commit -m "$(cat <<\'EOF\'\nfeat: route gcloud\n\ngcloud projects list を gcloud-inspect へ\nEOF\n)"'
  [ -z "$output" ]
  run -0 hook $'python3 - <<\'PY\'\nprint("x")\ngcloud projects list\nPY'
  [ -z "$output" ]
}

@test "Bash 以外の tool と壊れた入力では何もしない" {
  run -0 bash -c 'printf %s "{\"tool_name\":\"Read\",\"tool_input\":{\"command\":\"gcloud projects list\"}}" | "$1"' _ "$SCRIPT"
  [ -z "$output" ]
  run -0 bash -c 'printf %s "not json" | "$1"' _ "$SCRIPT"
  [ -z "$output" ]
  run -0 bash -c 'printf %s "{\"tool_name\":\"Bash\",\"tool_input\":{}}" | "$1"' _ "$SCRIPT"
  [ -z "$output" ]
  run -0 bash -c 'printf %s "{\"tool_name\":\"Bash\",\"tool_input\":{\"command\":5}}" | "$1"' _ "$SCRIPT"
  [ -z "$output" ]
}

@test "固定版でない modern-web-guidance の npx 実行は、複合 shell でも拒否する" {
  local command
  for command in 'npx -y modern-web-guidance@latest search "light dismiss dialog" --skill-version v' \
    'npx --yes modern-web-guidance retrieve dialog' 'npx -y modern-web-guidance@1.0.6 list' \
    '/usr/bin/npx modern-web-guidance@latest list' 'cd web && npx -y "modern-web-guidance@latest" list | head' \
    'env npx -y modern-web-guidance@latest list' 'echo $(npx -y modern-web-guidance@latest list)' \
    'echo `npx -y modern-web-guidance@latest list`' 'echo "$(npx modern-web-guidance@latest list)"' \
    'npx --version; npx -y modern-web-guidance@latest list' \
    'npx --yes --package=modern-web-guidance@latest -c "modern-web-guidance list"' \
    'npx --package=other --package=modern-web-guidance@latest -c x' 'npx -p other -p modern-web-guidance x'; do
    run -0 hook "$command"
    [ "$(field decision <<<"$output")" = deny ]
    [[ "$(field reason <<<"$output")" == *modern-web-guidance@1.0.5* ]]
  done
}

@test "固定版の実行と、実行でない modern-web-guidance の言及には介入しない" {
  local command
  for command in 'npx -y modern-web-guidance@1.0.5 search "dialog" --skill-version v' \
    "grep -r 'modern-web-guidance@latest' ." 'git commit -m "pin npx modern-web-guidance@latest"' \
    'npx -y other-package modern-web-guidance' 'npx -y modern-web-guidance-src@latest' \
    "printf '%s\n' npx modern-web-guidance@latest" 'grep -e npx -e modern-web-guidance@latest README.md' \
    'npx --version; echo modern-web-guidance' 'npx --version; npx -y modern-web-guidance@1.0.5 list' \
    'npx --package=modern-web-guidance@1.0.5 modern-web-guidance list' \
    'npx -p modern-web-guidance@1.0.5 modern-web-guidance list' 'echo `npx -y modern-web-guidance@1.0.5 list`'; do
    run -0 hook "$command"
    [ -z "$output" ]
  done
}
