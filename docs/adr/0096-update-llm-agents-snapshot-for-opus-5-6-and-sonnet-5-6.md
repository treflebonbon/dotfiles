---
type: decision
title: llm-agents snapshot を更新し Opus 5.6 と Sonnet 5.6 を利用可能にする
description: Claude Code 2.1.354 が Opus 5.6 と Sonnet 5.6 を既定 alias に追加したことを根拠に、snapshot と Claude Code の品質 floor を更新する。
tags: [adr, nix, llm-agents, claude-code, opus, sonnet]
timestamp: 2026-12-22
status: accepted
---

# llm-agents snapshot を更新し Opus 5.6 と Sonnet 5.6 を利用可能にする

オーナーの指示「dotfiles ツール更新 claude opus 5.6 sonnet 5.6」を受けて実施した。Claude Opus 5.6（`claude-opus-5-6`）と Claude Sonnet 5.6（`claude-sonnet-5-6`）は、Anthropic の [Models overview](https://platform.claude.com/docs/en/about-claude/models/overview) に実在する ID として掲載されている。[ADR-0064](0064-update-llm-agents-snapshot-for-opus-5-5.md) と [ADR-0069](0069-update-llm-agents-snapshot-for-sonnet-5-5.md) と同じく、モデル品質・metadata の正確性を根拠に、[ADR-0045](0045-separate-llm-agents-and-apm-update-units.md) の Decision（四つの更新単位）のうち llm-agents snapshot だけを更新する。

## Decision

- `private_dot_config/nix-devshell/flake.nix` の `llm-agents` を `0514d242fe44cc40c30fc344e2084b05e8ec04fc` から同日の upstream HEAD `7d5bc99b10c70416faeb2003124c8c4defaee5f2` へ更新する。x86_64-linux で直接消費する package を評価した結果、変わるのは claude-code 2.1.353 → 2.1.354 だけで、codex 0.179.0、copilot-cli 1.0.129、antigravity-cli 1.6.1、rtk 1.4.0、herdr 0.9.5、code-review-graph 2.4.0.1 は現 pin と同一だった。
- `minClaudeCode` を `2.1.296` から `2.1.354` へ上げる。Claude Code の公式 CHANGELOG（`anthropics/claude-code`）は 2.1.354 に "Added Claude Opus 5.6 (`claude-opus-5-6`), now the default Opus model on most plans and providers" と "Added Claude Sonnet 5.6 (`claude-sonnet-5-6`), now the default Sonnet model on most plans and providers" を記載し、それ以前の版に 5.6 の記載はない。`minCodex` は変えない。
- `settings.json.tmpl` の `model: "sonnet"`、`advisorModel: "opus"`、`CLAUDE_CODE_SUBAGENT_MODEL: "sonnet"` は generic alias のままにする。この更新だけで実行・advisor・subagent のモデルが 5.6 に解決される。設定ファイルと、ADR・`docs/research` の過去の記述は変更しない。
- APM、個別 CLI、Matt Pocock の更新単位は対象外とする。

## Verification boundary

- `nix flake lock` の更新結果と、`tests/ai-quality-floor.bats`（床値と診断メッセージ）の成功を確認する。
- 5.6 が実セッションで選択されることのランタイム確認、Advisor tool のバイナリ再検証（[ai-runtimes](../../runtime/ai-runtimes.md) の再検証義務）、他 system（aarch64）の実機実行は未確認のまま。
- CHANGELOG によれば Enterprise プランでは 5.6 は初期状態で無効で、管理者の許可が要る。Opus 5.6 の既定は組織のデータ保持の確認が要る。これらは配備側ではなくアカウント側の条件である。

関連: [調査ノート 2026-12-22](../research/update-tools-skills-20261222.md) / [ADR-0069](0069-update-llm-agents-snapshot-for-sonnet-5-5.md) / [ADR-0064](0064-update-llm-agents-snapshot-for-opus-5-5.md) / [ADR-0045](0045-separate-llm-agents-and-apm-update-units.md) / [ai-runtimes](../../runtime/ai-runtimes.md)
