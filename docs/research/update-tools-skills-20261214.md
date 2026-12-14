# ツール・管理スキルの更新（2026-12-14）

依頼は「ツールとスキルの更新 GPT Astra 6.3」。作業開始点は `e3c14ef`。[ADR-0045](../adr/0045-separate-llm-agents-and-apm-update-units.md) の Decision・Verification boundary・2026-10-31 amendment に沿い、AI snapshot、通常 APM、Impeccable、Matt Pocock を独立して判定する。公開 plugin は [ADR-0082](../adr/0082-extract-local-skills-to-public-repository.md) の単一 pin と同期契約に従う。残っていた更新を `main` の `7e0dbf4` に載せ直し、検証して別 PR にする。

## 予定した変更

- AI snapshot を安定版の公開 CLI を含む Numtide の固定 revision に進め、GPT‑6.3 Astra を選択できる版を採用する。公式案内の CLI 最低版は 0.177.1。APM 本体は ADR-0045 の独立 pin を維持する。[OpenAI の利用条件](https://help.openai.com/en/articles/20001275-chatgpt-work-and-codex)
- APM payload は selected subtree と適用される互換性 gate、公開 plugin は release tree と固定 pin を照合する。独立した CLI は上流の安定版・待機期間・配布物のチェックサムに基づいて採用を判断する。

## 採否

| 更新単位 | 判断 | 根拠と確認範囲 |
| --- | --- | --- |
| AI snapshot | 採用 | Numtide の `74eb504725e496cc94f6b8d9092ec09bda4a009e`（2026-12-13）に固定。対応3 system の Nix 版評価で Codex 0.177.3、Claude Code 2.1.346、Antigravity CLI 1.5.30、code-review-graph 2.4.0。flake lock は `llm-agents` だけを更新し、Copilot CLI 1.0.125 と APM 0.35.0 は独立した pin を維持する。Codex の公式 Linux x86_64 npm 配布物は公開 integrity と照合し、CLI の版表示と bundled catalog の Astra / `xhigh` を隔離環境で確認した。[Numtide snapshot](https://github.com/numtide/llm-agents.nix/tree/74eb504725e496cc94f6b8d9092ec09bda4a009e) · [Codex 0.177.3](https://github.com/openai/codex/releases/tag/rust-v0.177.3) |
| Codex の既定モデル | 採用 | ユーザーの回答に従い親を `gpt-6.3-astra` / `xhigh` とし、子は `gpt-6-luna` / `xhigh`。Codex の floor は 0.177.1。テンプレート、同期、floor のテストを通過し、公式 0.177.3 app-server の `config/read` が生成後のモデルと推論強度を返した。認証したモデル呼び出しは未確認。 |
| 公開 plugin | 採用 | 0.4.6。Dogfood の探索、domain-modeling-studio のシナリオと検証図、UI grilling の質問カードを取り込む。タグから rev・tree・NAR・554 files を取得し、既存 verifier で checkout と配布 snapshot を照合した。Nix の `fetchTree` でも同じ NAR を受理した。[公開変更履歴](https://github.com/treflebonbon/skills/blob/v0.4.6/CHANGELOG.md) |
| 通常 APM | 採用 | `empirical-prompt-tuning`、`shadcn`、Vercel の `composition-patterns`・`react-best-practices`・`react-view-transitions` の実体差分を採用。Vercel 3件は参照文書が `AGENTS.md` から `REFERENCE.md` へ移り、shadcn は UI SDK ガイドを追加した。APM 0.35.0 が生成した lock で frozen 前後の SHA-256 は一致し、audit 10件が成功した。17依存、Claude/Codex 各43スキル、ファイル追加8・削除6を配備比較で照合した。隔離先に Git remote がないため組織ポリシーは未評価。 |
| Impeccable | 4.13.2 を維持 | 候補 4.13.8 / engine 0.1.42 は3 system の公式 asset hash と frozen・audit が一致。Design Hook は 12/13 件で、初回の自己判断ポリシーが短縮され、理由に判断者と根拠を含める案内などが消えた。現行版は13/13件が成功したため、今回の候補は見送る。 |
| Matt Pocock | `de544d8` を維持 | 候補 `dc4eb4d` に setup・wayfinder・TDD の文書差分がある。[ADR-0042](../adr/0042-mattpocock-managed-set-update-gate.md) の全工程を通すための devShell 起動がこの環境で止まるため、候補の採用は保留。通常 APM の native lock では package type が `marketplace_plugin` から `apm_package` へ変わった。同じ revision と配備内容を照合した。 |
| Cloudflare CLI | 1.1.0 を採用 | 2026-12-10T16:50Z 公開で満3日経過。install script 無効で npm lock を生成し、公開 registry の tarball、`npmDepsHash`、実 CLI の版、既存7操作の schema と D1 request body を確認。Miniflare 5.20261207.0 と ws 8.23.1 は継続。[npm 配布情報](https://registry.npmjs.org/cf/1.1.0) |
| Waza | 0.42.5 を採用 | `waza check` の `compatibility` 検査の修正を含む。サポート対象3 system の実配布物を公式 checksums と照合し、Linux x86_64 の版表示と telemetry opt-out を確認した。[Waza 0.42.5](https://microsoft.github.io/waza/releases/v0-42-5/) |
| flyline | 1.11.0 を維持 | 上流安定版タグの最新と現行 pin が一致。[公開タグ](https://github.com/HalFrgrd/flyline/tags) |

## 分割済みの変更と検証

- Copilot CLI 1.0.125 の個別固定を先行採用した。WSL2 で個別更新・切戻しを確認し、マージと配備を済ませた。[PR #705](https://github.com/treflebonbon/dotfiles/pull/705)
- Orca の Agent Picker で旧版が起動した原因と、管理版を起動する設定を ADR-0094 に追記した。WSL2 の Agent Picker から 1.0.125 の起動を確認し、文書変更をマージした。[PR #706](https://github.com/treflebonbon/dotfiles/pull/706)

初回は隔離環境から Nix daemon とバイナリキャッシュに接続できず、canonical 検証は Codex の取得段階で停止した。Git の index も書き込めなかった。

- WSL2 の隔離環境で Nix の候補出力と実際に起動した5本の AI CLI が一致した。対応3 system の Nix 評価で Copilot CLI、APM、code-review-graph の derivation は `main` と一致した。Cloudflare CLI 1.1.0 と Waza 0.42.5 の版表示も確認した。
- 関連 Bats は167件が成功した。Claude Code 2.1.346 では plugin 0.4.6 の導入と2回の再同期で、554ファイルの一致と管理設定の保持を確認した。APM は frozen install、lock のバイト一致、audit 10件、Claude/Codex 各43スキルの配備照合を再確認した。
- 規約と要件の両レビューで修正が必要な指摘はなかった。全体検証の結果は canonical の記録と PR 本文に残す。

APM の再検証は新規の隔離先で行った。既存の配備先では package type の変更や上流ファイルの削除があるため、反映後に管理ファイルを照合する。残存や hash 不一致がある場合の手順は [APM の配備手順](../../runtime/skill-harness.md#配備済みファイルを-apm-が-skip-したとき) を参照する。
