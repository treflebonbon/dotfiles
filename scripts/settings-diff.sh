#!/usr/bin/env bash
# 配備と同じテンプレートで Orca の登録を保持し、JSON の内容だけを比較する。
# 使い方: scripts/settings-diff.sh [配備済みの settings.json]
# 終了コード: 0 = 意味の差なし、1 = 差あり（diff を表示）、2 = 描画・正規化の失敗（比較していない）。
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
live="${1:-$HOME/.claude/settings.json}"

# 描画・正規化の失敗を「差なし」と取り違えないよう、diff の前に各段の成功を確かめ、失敗は 2 で返す。
fail() {
  printf 'settings-diff: %s\n' "$1" >&2
  exit 2
}
[[ -f $live && ! -L $live ]] || fail "通常ファイルを指定してください"
template="$(chezmoi --source "$root" execute-template --with-stdin --file \
  "$root/private_dot_claude/settings.json.tmpl" <"$live" | jq -S .)" ||
  fail "テンプレートの描画または正規化に失敗した"
deployed="$(jq -S . <"$live")" || fail "$live の読み込みまたは正規化に失敗した"

diff -u --label template --label live <(printf '%s\n' "$template") <(printf '%s\n' "$deployed")
