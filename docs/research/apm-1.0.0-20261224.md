# APM 1.0.0 の採否

基点は `ca8161c`。[ADR-0045 の 10 月 31 日追記](../adr/0045-separate-llm-agents-and-apm-update-units.md#L242) に従い、APM の独立 pin だけを `7d5bc99` に進める。未加工の出力が [Brotli の修正条件](cve-2026-111497-brotli-20261027.md) を満たせば専用上書きを外す。対象は flake、APM lock、同じ版を使う Sprites、既存テスト、判断を記した ADR と運用案内。スキル本体、他の CLI、サンドボックス、導入手順は変更しない。

## 採用判断

[上流の変更履歴](https://github.com/microsoft/apm/blob/v1.0.0/CHANGELOG.md)の 0.35.0 から [1.0.0](https://github.com/microsoft/apm/releases/tag/v1.0.0) までを確認した。[0.36.0](https://github.com/microsoft/apm/releases/tag/v0.36.0) 以降は pip 版に Python 3.11 以上が必要で、更新時に install で lock を再生成する。Sprites も [apm-cli 1.0.0](https://pypi.org/project/apm-cli/1.0.0/) に揃える。0.37〜0.42 系で導入された hook 承認、参照と配備内容の検査強化は既存の固定 revision と frozen 配備で確認した。1.0.0 で廃止された `--target agents` と MCP の `<VAR>` は使っていない。引き続き `--target claude,codex` を指定する。

3 system で Nix の derivation と出力を [上流の APM](https://github.com/numtide/llm-agents.nix/tree/7d5bc99b10c70416faeb2003124c8c4defaee5f2) と照合し、`nix path-info --store https://cache.numtide.com -r --json` で本体を含む実行時依存の登録を確認した。x86_64-linux と aarch64-linux は各73パス、aarch64-darwin は97パス。各環境の Git → curl が使う Brotli は [CVE-2026-111497 修正版の 1.2.1](https://github.com/google/brotli/releases/tag/v1.2.1) だけで、旧 Python 用 Brotli は含まれない。x86_64-linux では `--max-jobs 0` で取得し、以下を実行した。両 aarch64 環境での実行、Sprites 実機、初期セットアップの短縮時間は未確認。

## 配備の比較と復旧

- 旧 manifest のままでは Matt の27スキルが Claude の直接配備から外れ、plugin 登録が `.claude/settings.json` に入る。上流 CLI の案内に従い、同じ commit を `git:` と `skills: ["*"]` で指定した。これで plugin 登録を伴わず、従来のパスを保てた。
- 隔離した HOME と作業ディレクトリで旧 lock と新 manifest から `scripts/generate-apm-lock.sh` で生成した。19依存の取得元・対象パス・commit は同一。Matt 更新用に他の依存を一時固定した `--update` でもゲートの比較で対象外の差分はなかった。
- 新規 HOME と 0.35.0 を配備した同じ HOME の両方で `apm install --frozen --target claude,codex --https`、`apm prune`、`apm audit --ci` が成功し、監査は各17件通った。lock v4 の SHA-256 は `75f62bc231fda04ae038cb9bfb1caa800bf9c1e36c73af7c164aeb0472d333a9` のまま。両版で不可視文字1ファイルの警告があり、重大な指摘はなかった。
- `.agents/skills` と `.claude/skills` は各45スキル。旧版の各1,504ファイルの SHA-256 とモードはすべて一致した。各34件の `LICENSE` / `LICENSE.md` が増え、削除はない。既存の配備検証でも追加68・削除0だった。
- 別パスへ旧 HOME を複製した試験では、元の絶対パスに対応する配備記録を流用できず、8依存の上書きを拒否した。移転時は新規配備で検証し、強制上書きしない。
- 戻すときは変更を一括で revert し、旧 CLI・manifest・lock を揃える。隔離環境で旧版の frozen 配備・prune・監査10件が成功した。旧版の管理外になる追加ライセンスは両配備先に残る。

旧台帳による撤去テストでは、架空の commit と手書きの lock だけでは配備を証明できず、1.0.0 が未変更ファイルも保持した。fixture を実 CLI で配備するローカル依存に替え、旧台帳での撤去、変更済みファイルと管理外ファイルの保持を確認した。新 lock を先に渡した場合は配備記録があれば frozen が拒否し、なければ成功しても旧ファイルが残る。いずれも既存の[削除時の手順](../../runtime/skill-harness.md#apm-dependency-削除時の-live-配備)に従う。今回の更新で削除する依存はない。

## レビュー

`origin/main` を基準に本人が規約と依頼の両面を確認した。独立した pin、3 system の出力と修正済み Brotli の検査を維持し、manifest の表記を読む既存ゲートと fixture を合わせた。APM・Matt・workflow の関連 Bats 56件と撤去の5件は成功した。ほかのツールやスキルの更新、サンドボックスの変更は含めない。PR の分割はない。
