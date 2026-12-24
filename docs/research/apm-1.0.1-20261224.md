# APM 1.0.1 の採否と skill の `bin/` 配備

基点は `71eea09`（[APM 1.0.0 の採用](apm-1.0.0-20261224.md)）。非対話の install は `--trust-bin` がないと skill の `bin/` を除外するため、`archify` と `archify-pr` の CLI が配備されていなかった。1.0.0 では `--trust-bin` を付けると `apm audit --ci` が drift で失敗したが、[microsoft/apm#7286](https://github.com/microsoft/apm/issues/7286) の修正を含む [1.0.1](https://github.com/microsoft/apm/releases/tag/v1.0.1)（2026-12-23 公開）で解消した。

## 配布元と固定

- Nix は独立した `llm-agents-apm` を [`c2d436d`](https://github.com/numtide/llm-agents.nix/commit/c2d436d42fc1f2011062a1182355b44ffe889463) に固定する。flake の source は `microsoft/apm` の tag `v1.0.1`（commit `9e2e36c`）の archive で、hash は `sha256-uYe1ieATy1EOlVV3tlL97isEr0RCm5p0SXmoZWXs52E=`。tag の署名は GitHub 上で未検証である。
- 3 system の実行時依存はすべて Numtide cache にあり（x86_64-linux と aarch64-linux は各73パス、aarch64-darwin は97パス）、Brotli は 1.2.1 だけである。
- Orca の Sprites は PyPI の `apm-cli==1.0.1` を版だけで固定する（hash は固定しない）。
- 公開の翌日の版なので、利用実績による確認はできていない。

## lock の差分

現行の lock を置いた隔離 runtime で `scripts/generate-apm-lock.sh` を `--update` なしで実行した。差分は `apm_version` と、`bin/` の 148 件（74 件 × 2 配備先）の配備記録だけである。19 依存の `resolved_commit` と `content_hash` は変わらない。

148 件はすべて `tt-a1i/archify` の固定 commit `fdca69ddb12499a0f1c9264f1857a8410bf3df49` に属する。内訳は配備先ごとに `archify/bin` 64 件、`archify/modules/code-analysis/bin` 9 件、`archify-pr/bin` 1 件である。上流から新しく取得した同 commit の blob と照合し、ファイル集合は過不足なく、148 件の SHA-256 がすべて一致した。

## 配備の検証

隔離した HOME・XDG・cwd で、非対話の `apm install --frozen --target claude,codex --https --trust-bin`、`apm prune`、`apm audit --ci`、live モードの配備検証を実行した。次の4ケースはすべて成功し、lock は不変、`bin/` は各配備先に74件、監査は17件通った。`--force` は使っていない。

- 新規の配備先
- APM 1.0.0 と `71eea09` の lock で配備した状態（`bin/` なし）から移行
- APM 0.35.0 と `71eea09~1` の lock で配備した状態（`bin/` なし）から移行
- 上記の状態に `bin/` を手で置いた状態（台帳外の `bin/`）から移行

配備した `node bin/archify.mjs doctor` は両配備先で成功した。`bin/archify.mjs` を改変すると監査は失敗した。flag を省くと、新規の配備先の frozen install は exit 1 になり、何も配備しなかった。

未確認: 実機の `chezmoi apply`、aarch64 の両環境での実行、Sprites の実機、`archify-pr` の実行、browser を使う検証。

## 今後の確認

`--trust-bin` は全依存に効く。lock の更新で新しい `bin/` の項目が増えた場合は、[運用手順](../../runtime/skill-harness.md#bin-を持つ外部-skill-と---trust-bin)に従ってレビューする。戻すときは CLI・lock・flag をまとめて revert する。`--trust-bin` なしへ戻すと、配備済みの `bin/` は新しい台帳の管理外になる。
