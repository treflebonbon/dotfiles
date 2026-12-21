# ツール・スキル・言語の更新（2026-12-21）

依頼は「ツール、スキル、言語の更新」。開始点は `e243b8a`。更新単位は [ADR-0045](../adr/0045-separate-llm-agents-and-apm-update-units.md) の Decision（四つの更新単位）と Verification boundary に従い、llm-agents snapshot・個別 CLI・通常 APM・Matt Pocock に分ける。直前の [2026-12-15 の記録](update-tools-skills-20261215.md) からの差分だけを見る。

## 更新計画

- 公開 plugin（`treflebonbon/skills`）: 着手時は 0.4.6 が最新だった。作業中にオーナーが 0.5.0 を公開（Release Please 成功、タグ `v0.5.0` = `9628690`）したため、採用する。
- llm-agents snapshot: `74eb504` から `0514d24` へ。
- 個別 CLI: Copilot CLI（[ADR-0094](../adr/0094-pin-official-ai-cli-binaries-individually.md)）、Playwright CLI、Waza。
- 通常 APM: 選択 subtree の実体差分があるものだけ。
- Matt Pocock: [ADR-0042](../adr/0042-mattpocock-managed-set-update-gate.md) の gate を通った場合だけ採用。
- 言語: [言語の更新規約](../conventions.md#言語バージョンの更新) に従い確認。

## 採用した変更

| 対象 | 更新前 | 更新後 | 主な変更・確認 |
| --- | --- | --- | --- |
| Claude Code（snapshot） | 2.1.346 | 2.1.353 | 品質 floor 2.1.296 以上を満たす |
| Codex（snapshot） | 0.177.3 | 0.179.0 | 品質 floor 0.177.1 以上を満たす |
| Antigravity CLI（snapshot） | 1.5.30 | 1.6.1 | 3 system の Nix 評価 |
| RTK / code-review-graph（snapshot） | 1.3.0 / 2.4.0 | 1.4.0 / 2.4.0.1 | 同上 |
| Copilot CLI | 1.0.126 | 1.0.129 | `verify-copilot-candidate.py` で3配布物の npm SHA-512、3環境の Nix 評価、Linux 起動を確認 |
| Playwright CLI | 0.1.26 | 0.1.27 | npm lock と `npmDepsHash` を更新。playwright-core は 1.67.0-alpha-2026-12-17（CLI 0.1.27 が指定する依存で、前回の 1.66.0-alpha と同じく alpha 系列） |
| Waza | 0.42.5 | 0.42.9 | 3配布物の SHA-256 を公式 `checksums.txt` と照合。Linux 版の `--version` を確認 |
| security-audit（APM） | `15939b9` | `ff8913c` | 20 commit、scan-deps・delegate・safe-open などの修正。隔離 lock 生成、frozen 前後の lock 一致、audit 10件を確認 |
| 公開 plugin `treflebonbon/skills` | 0.4.6（`be872ec`） | 0.5.0（`9628690`） | tree・NAR hash・file count を再計算（0.4.6 の旧値は同じ手順で一致を確認）。破壊的変更: `domain-modeling-studio` を削除し `product-guide` へ統合。`tests/domain-modeling-studio.bats` を `product-guide/studio` の資産を見る `tests/product-guide-studio.bats` に改名・修正し、成功を確認 |

## 上流とローカル上書きの照合

- 公開 plugin 0.5.0（[リリース](https://github.com/treflebonbon/skills/releases/tag/v0.5.0)）: 破壊的変更は `domain-modeling-studio` の削除と `product-guide` への統合。`runtime/`・CLAUDE.md・AGENTS.md・ADR にこの skill 名への現行の参照は無く、残るのは移行前コピー撤去用の `.chezmoitemplates/local-skills-legacy.*` と履歴記録だけ。これはオーナーの指示による採用で、矛盾は無い。
- security-audit: ローカル上書きは無い。
- Matt Pocock `6634aff`: `implement` の「全 commit を review」と本 repo の「Builder-Evaluator は既知の base（通常 `origin/main`）を使う」の指定方法の違い（採用時に確認）。他の矛盾は無い。

## 据え置きと候補

- Matt Pocock の候補 `6634aff`（`de544d8` から18 commit）は、後続の更新 PR で採用した。ADR-0042 の gate が成功で終わらなかった原因は、gate を検証用の実行境界の外で直接実行し、全 Bats の入れ子 bubblewrap（read-only FS）と Nix 専用ストアの制約に当たったことだった。`scripts/verify-ai-tools.py --shell default --no-codex-build -- tests/mattpocock-update-gate.sh …` の境界内で実行すると、同じ 6634aff で gate は PASS した（native lock 生成・frozen の SHA-256 不変・audit も確認）。native lock の再生成では non-Matt の浮動依存3件（empirical-prompt-tuning・shadcn・find-skills）の `resolved_commit` が動き、find-skills は配備された `SKILL.md` の hash も変わった（上流の変更）。これは別の更新単位なので採用せず、これら3件は受入済みの lock の記録を保持した。
  - 上流の主な変更: `setup-pre-commit`（misc）の削除、`wayfinder` の決定見出し・研究 ticket と grilling ticket の順序・fog 解消の指示、`implement` が code-review に「このセッションの全 commit」を渡す指示、`code-review` の 400 語上限の削除、`tdd` の mock drift、`teach` の URL 引用制限、`wizard` の `.env` 値消去の修正、`improve-codebase-architecture` が `codebase-design` を名前で参照、`setup-matt-pocock-skills` の symlink 指示の変更、`chief-of-staff` の `ea` への改名（in-progress）。
  - ローカル上書きとの照合: 追加・削除・改名された配備対象 skill は無い（`setup-pre-commit` と `ea` は管理する27 skill の外）。`disable-model-invocation` の変更も無い。`implement` の「全 commit を review」は、本 repo の「Builder-Evaluator は既知の base（通常 `origin/main`）を使う」と範囲の指定方法が異なる。`code-review` の base は本 repo の指定（既知の base）が決めるため矛盾は無い。

- 言語: Node.js 24.24.0、Python 3.14.10、Go 1.27.5、Rust 1.100.1、Elixir 1.20.5 / OTP 29.2、Perl 5.42.3 は言語用入力 `5845f98`・最新の nixos-unstable `23bf328` の双方で同一のため更新なし。Bun 1.5.0 は minor 更新で言語用入力に未収録のため候補として報告する。
- llm-agents の APM 用 input（`959a6e3`）は APM 0.35.0 を選ぶ。最新の snapshot は APM 4.3.3 でメジャー更新のため見送る。
- design.md CLI 0.4.0 → 0.5.0 は 0.x の minor 更新で依存関係の確認が要るため、候補として報告する。
- Impeccable は最新の安定版が無く、4.13.19 は pre-release のため 4.13.2 / engine 0.1.36 を維持する。
- `tt-a1i/archify` の `35b2230` は `.github/CODEOWNERS` だけの差分で、選択 subtree は同一のため更新しない。
- flyline 1.11.0、gwq 0.1.2、cf 1.1.0 は最新版と同じ。

## 検証結果と残る作業

- 隔離セッションでは AI 検証・canonical・Codex 設定の Bats が更新前から失敗する。更新前後で同一の失敗群であることを `verify-ai-tools.bats`・`run-canonical.bats`・`codex-config.bats` で比較した。
- live 配備（`chezmoi apply`）は行わない。
