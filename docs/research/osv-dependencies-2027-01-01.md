# OSV 依存関係修正の調査記録 (2027-01-01)

## 更新単位と適用する判断

main の OSV Full Scan が報告した `ws`（Cloudflare CLI の lock）と `minimatch` / `@isaacs/nonrecursive-glob-match`（rop-analysis の lock）だけを直す。[ADR-0045](../adr/0045-separate-llm-agents-and-apm-update-units.md) の各更新単位（llm-agents snapshot、APM payload、skill set）には触れない。scanner の除外・ignore は使わない。

## 修正版（OSV API、2027-01-01 確認）

- `ws` 8.23.1: GHSA-rx28-c24h-x234 / GHSA-w7p6-25gg-jppr は 8.23.2、GHSA-8862-65x6-997w / GHSA-25qv-j4h4-x525 は 8.23.4 で修正。
- `minimatch` 11.0.11: 4件の修正版は最大 11.0.25（GHSA-p9q2-3w37-w9wr）。
- `@isaacs/nonrecursive-glob-match` 1.1.0: GHSA-69rp-mmxg-f33g は 1.1.11 で修正。

## 予定する変更

- `ws`: `miniflare` は最新の 5.20261217.1 も `ws` を `8.23.1` に完全固定し、`cf` 1.4.0 の `miniflare` 範囲は現行と同じなので、親の更新では直らない。`cf` 1.1.0 のまま `overrides.miniflare.ws = 8.23.4`（親の指定外の patch 版）とし、`npmDepsHash` を更新する。`miniflare` が `ws` 8.23.4 以上を採用したら override を外す。
- rop-analysis: `minimatch` は `@ts-morph/common` の `^11.0.1` の範囲内なので、manifest を変えず lock を更新する。`minimatch` と `@isaacs/nonrecursive-glob-match` に加え、修正版の `minimatch` がどれも `brace-expansion@^5.1.6` を要求するため `brace-expansion` も上がる。

lock は `--registry=https://registry.npmjs.org --package-lock-only --ignore-scripts` と利用者設定の `min-release-age=3` で生成する。

## 残る制約: bundle 内の古い `ws`

`cf` と `miniflare` は、配布する `dist` の中にも `ws` のコピーを持つ。`overrides` で直るのは `node_modules/ws` だけで、bundle 内には 8.23.4 の修正が入らない。OSV-Scanner は lock を読むため、このコピーを検出しない。この更新で脆弱な `ws` がすべてなくなるわけではない。

build した `cf` 1.1.0 の package で確認した古いコピー（`consume()` が `this._buffers.shift()` のままで、8.23.4 の `flushConsumedBuffers` がない）:

- `node_modules/cf/dist/wrapper-BkByCXEz.mjs`
- `node_modules/cf/dist/deploy-context-BFzcXkmH.mjs`
- `node_modules/miniflare/dist/src/index.js`

公開済みの最新版にも残る。`cf` 1.4.0 の tarball は3コピー中2個（`deploy-context-*.mjs` と `startup-profile-*.mjs`）が古く、`miniflare` 5.20261217.1 の1個も古い。これらのコピーが実際の操作で使われるかは未確認。

bundle の書換えは独自パッチの保守になるため、今回の対象では却下した（2027-01-01 の判断）。上流が bundle を更新したら、`cf` の更新と override の撤去を別の更新単位として扱う。

## 採用した版と検証

| package                           | 前 → 後           | 公開日 (UTC) |
| --------------------------------- | ----------------- | ------------ |
| `ws`                              | 8.23.1 → 8.23.4   | 2026-12-18   |
| `minimatch`                       | 11.0.11 → 11.0.30 | 2026-12-28   |
| `@isaacs/nonrecursive-glob-match` | 1.1.0 → 1.1.14    | 2026-12-28   |
| `brace-expansion`                 | 5.1.4 → 5.1.6     | 2026-12-17   |

いずれも `min-release-age=3` を満たす。

- OSV-Scanner 2.8.1（`-r ./`）: `origin/main` は9件、この branch は0件。bundle 内のコピーは対象外。
- `cloudflare-cli` の Nix build: 成功。`node_modules/ws` は 8.23.4 で、localhost の圧縮付き WebSocket 往復が成功。
- rop-analysis: 小さい fixture の `extract-ts.mjs` 出力は更新前後で一致。unittest は更新前後とも24件中23件成功、1件は削除済み renderer の参照で失敗（この変更の対象外）。
- `tests/registry-locks.bats`: 10件成功。`check-registry-locks.js` も成功。
- `code-review`: Standards / Spec とも依存の変更への指摘なし。この記録の不足と誤りを直した。
- 未検証: CLI の `--help`（権限チェックが直接起動を拒否し、オーナーの許可範囲にも含まれない）。
- `tests/cloudflare-cli.bats`（`cf --version` と `cf schema`）と `lefthook run test` はオーナーの許可を得て公開前に実行する。結果は PR 本文に記載する。
