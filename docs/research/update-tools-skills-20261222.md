# Claude 5.6 対応の llm-agents snapshot 更新（2026-12-22）

依頼は「dotfiles ツール更新 claude opus 5.6 sonnet 5.6」。更新単位は [ADR-0045](../adr/0045-separate-llm-agents-and-apm-update-units.md) の Decision（四つの更新単位）と Verification boundary に従い、llm-agents snapshot だけを扱う。判断は [ADR-0096](../adr/0096-update-llm-agents-snapshot-for-opus-5-6-and-sonnet-5-6.md) に記録した。

## 一次情報

- モデル ID: [Models overview](https://platform.claude.com/docs/en/about-claude/models/overview) が Claude Opus 5.6 = `claude-opus-5-6`、Claude Sonnet 5.6 = `claude-sonnet-5-6` を掲載している（Claude API・Bedrock・Google Cloud・Foundry で同じ ID。Bedrock は `global.anthropic.` 接頭辞）。
- Claude Code: 公式 CHANGELOG の 2.1.354 が両モデルを既定の Opus / Sonnet として追加している。2.1.354 より前の節に 5.6 の記載はない。Enterprise は初期無効、Opus 5.6 の既定は組織のデータ保持の確認が要る、Bedrock Mantle は未対応、と記載されている。
- repo 内の固定 ID: Claude 設定は generic alias（`sonnet` / `opus`）だけで、5.5 の固定 ID は無い。残る旧 ID は statusline・preflight テストの表示用フィクスチャで、表示確認に 5.6 は不要なため更新しない。

## 更新単位

| 対象                    | 更新前    | 更新後                       |
| ----------------------- | --------- | ---------------------------- |
| llm-agents snapshot     | `0514d24` | `7d5bc99`（2026-12-22 HEAD） |
| Claude Code（snapshot） | 2.1.353   | 2.1.354                      |
| `minClaudeCode`         | 2.1.296   | 2.1.354                      |

codex 0.179.0、copilot-cli 1.0.129、antigravity-cli 1.6.1、rtk 1.4.0、apm 1.0.0、herdr 0.9.5、code-review-graph 2.4.0.1 は更新前後で同一（x86_64-linux の `nix eval`）。

## 未確認

- Advisor tool のバイナリ再検証、5.6 が実セッションで選択されること、aarch64 の評価。
- live 配備（`chezmoi apply`）は行わない。
