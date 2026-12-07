#!/usr/bin/env bash
# private_dot_claude/settings.json.tmpl の描画結果と配備済みの ~/.claude/settings.json を、キーの並び・整形・
# Orca 管理の hook を除いて比べる。chezmoi diff は整形差で数百行になるため、apply 前の判断にこちらを使う。
# 使い方: scripts/settings-diff.sh [配備済みの settings.json]
# 終了コード: 0 = 意味の差なし、1 = 差あり（diff を表示）、2 = 描画・正規化の失敗（比較していない）。
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
live="${1:-$HOME/.claude/settings.json}"

# command に orca を含む hook は Orca が起動時に登録する。空になった event / group も落とす。
strip_orca='
  if .hooks then
    .hooks |= (
      with_entries(.value |= (
        map(.hooks |= map(select((.command // "") | test("orca"; "i") | not)))
        | map(select(.hooks | length > 0))
      ))
      | with_entries(select(.value | length > 0))
    )
  else . end
  | if (.hooks // {}) == {} then del(.hooks) else . end
'

normalize() { jq -S "$strip_orca"; }

# 描画・正規化の失敗を「差なし」と取り違えないよう、diff の前に各段の成功を確かめ、失敗は 2 で返す。
fail() {
  printf 'settings-diff: %s\n' "$1" >&2
  exit 2
}
template="$(chezmoi --source "$root" execute-template <"$root/private_dot_claude/settings.json.tmpl" | normalize)" ||
  fail "テンプレートの描画または正規化に失敗した"
deployed="$(normalize <"$live")" || fail "$live の読み込みまたは正規化に失敗した"

diff -u --label template --label live <(printf '%s\n' "$template") <(printf '%s\n' "$deployed")
