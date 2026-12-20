# archify の APM 導入

## 要件と変更範囲

ユーザーの依頼は、[Archify](https://archify.si/)（[tt-a1i/archify](https://github.com/tt-a1i/archify)、Apache-2.0）を skill として追加すること。公式のインストール案内は `npx skills add` だが、外部 skill は APM 経由でのみ導入する方針に従い、`apm.yml` に追記した。

`archify-pr` は `archify` を必要とするため、2つを同時に追加した。どちらも検証時点の default-branch commit `fdca69ddb12499a0f1c9264f1857a8410bf3df49` に pin した。

予定する変更は manifest、native lock、本記録のみ。既存 dependency、ツール snapshot、Impeccable、Matt Pocock の pin は更新しない。

exact SHA で pin したのは、`archify-pr` が `archify` を必要とするため、両者を同じ revision に揃えるためである。APM は skill directory 単位で配備し、`archify` 配下の一部だけを選ぶ手段がないため、examples などを含む全体を受け入れた。

## 導入 PR での検証結果

- 隔離 cwd／HOME／XDG で `scripts/generate-apm-lock.sh` を実行し、APM `0.35.0` と一致した。
- `apm install --frozen --target claude,codex --https` の前後で lock の SHA-256 は不変。`apm audit --ci` は10項目成功、drift なし。
- 既存 dependency の全 field は更新前と一致し、追加は2 dependency と、その deployment ledger のみ。
- `archify` は examples や renderers も配備する。両環境の `deployed_files` はディレクトリ込みで計1,434件（`archify-pr` は8件）。
- `lefthook run test` は task worktree で exit 0（全 Bats 成功）。
- `scripts/verify-apm-deployment.mjs` による全 dependency の配備比較は未実施。

導入時の隔離 runtime は `/tmp/codex/apm-archify.J48QRh/` に保持した。実セッションでの呼び出しは未検証。

## 配備後の警告調査（2026-12-20）

[PR #745](https://github.com/treflebonbon/dotfiles/pull/745) のマージ後、`scripts/verify-apm-deployment.mjs --live` で19依存、`~/.agents/skills` と `~/.claude/skills` の各45スキルを照合した。管理対象の3,000ファイルはすべて lock のハッシュと一致した。

### Archify の不可視文字

APM 0.35.0 は配備前の検査でパッケージごとに警告をまとめ（`apm_cli/security/gate.py`）、その警告数をファイル数として表示する（`apm_cli/utils/diagnostics.py`）。今回の「1ファイル」は `tt-a1i/archify/archify` 1パッケージを指す。

両環境の同一内容を一度だけ数えると、APM の `ContentScanner` が警告したのは次の2ファイル、計39文字だった。重大な検出は0件。パスは `archify/modules/code-analysis/` からの相対パス。

| ファイル | 文字数 | 確認した用途 |
| --- | --: | --- |
| [test/task.test.mjs](https://github.com/tt-a1i/archify/blob/fdca69ddb12499a0f1c9264f1857a8410bf3df49/archify/modules/code-analysis/test/task.test.mjs#L180-L186) | 2 | UTF-8 BOM を付けた入力を検証するテスト。183・184行の `U+FEFF` が入力の先頭に入る。 |
| [vendor/deps.cjs](https://github.com/tt-a1i/archify/blob/fdca69ddb12499a0f1c9264f1857a8410bf3df49/archify/modules/code-analysis/vendor/deps.cjs#L3314) | 37 | HTML の名前付き文字参照の変換表。全37件で名前と値の組が Python の `html.entities.html5` と一致した。 |

この版では両方とも用途を確認できた。文字を除去するとテスト入力や変換結果が変わるため、`apm audit --strip` は実行せず、配布物を維持する。

### 未固定の12依存

`apm.yml` で参照を省略した12依存（8リポジトリ）は導入前から同じで、Archify の2依存は SHA 固定済み。全19依存の `resolved_commit` が `apm.lock.yaml` に記録されている。通常配備では [配備スクリプト](../../run_onchange_after_apm-install.sh.tmpl) の `--frozen` を維持し、[ADR-0045](../adr/0045-separate-llm-agents-and-apm-update-units.md) に従って更新時に再解決した依存の差分をレビューする。

### 次回の更新で確認すること

1. [APM の配備比較](../../runtime/skill-harness.md#apm-の配備比較)に使う隔離環境で `apm install --frozen --target claude,codex --https --verbose` を実行し、警告元と lock の不変を確認する。
2. 候補の lock の `deployed_file_hashes` にあるファイルを、同じ版の APM の `apm_cli.security.content_scanner.ContentScanner.scan_file` で検査する。重大度が `warning` または `critical` の箇所について、パス、行、文字コード、用途を確認する。件数が同じでも新しい箇所や用途が変わった箇所は個別に調べる。
3. 更新前後の `resolved_commit` と配備内容を比較し、`apm audit --ci` と配備比較の結果を記録する。今回は隔離環境で10項目が成功し、再配備との差分はなかった。Git remote がないため組織ポリシーの適用は未確認。
