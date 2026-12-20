# archify の APM 導入

## 要件と変更範囲

ユーザーの依頼は、[Archify](https://archify.si/)（[tt-a1i/archify](https://github.com/tt-a1i/archify)、Apache-2.0）を skill として追加すること。公式のインストール案内は `npx skills add` だが、外部 skill は APM 経由でのみ導入する方針に従い、`apm.yml` に追記した。

`archify-pr` は `archify` を必要とするため、2つを同時に追加した。どちらも検証時点の default-branch commit `fdca69ddb12499a0f1c9264f1857a8410bf3df49` に pin した。

予定する変更は manifest、native lock、本記録のみ。既存 dependency、ツール snapshot、Impeccable、Matt Pocock の pin は更新しない。

exact SHA で pin したのは、`archify-pr` が `archify` を必要とするため、両者を同じ revision に揃えるためである。APM は skill directory 単位で配備し、`archify` 配下の一部だけを選ぶ手段がないため、examples などを含む全体を受け入れた。

## 検証結果

- 隔離 cwd／HOME／XDG で `scripts/generate-apm-lock.sh` を実行し、APM `0.35.0` と一致した。
- `apm install --frozen --target claude,codex --https` の前後で lock の SHA-256 は不変。`apm audit --ci` は10項目成功、drift なし。
- 既存 dependency の全 field は更新前と一致し、追加は2 dependency と、その deployment ledger のみ。
- `archify` は examples や renderers を含み、1434件のファイルを配備する（`archify-pr` は8件）。payload が大きいため lock の差分も大きい。

- `lefthook run test` は task worktree で exit 0（全 Bats 成功）。
- `scripts/verify-apm-deployment.mjs` による全 dependency の配備比較は未実施。

隔離 runtime は `/tmp/codex/apm-archify.J48QRh/` に保持した。実セッションでの呼出しと live HOME への配備は未検証で、受入・merge 後に行う。
