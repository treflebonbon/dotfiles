# ツール・管理スキルの更新（2026-12-10）

依頼は「`/implement ツールとスキルの更新`」。Orca の task worktree（開始点 `80cc5c2`）で作業する。更新単位の分離は [ADR-0045](../adr/0045-separate-llm-agents-and-apm-update-units.md) に従う。実装範囲は task worktree の commit までで、push・PR・live 配備は含めない。

## 採否

| 更新単位 | 判断 | 根拠 |
| --- | --- | --- |
| AI snapshot | 採用 | `llm-agents` を `541bbe7` から HEAD `e641f80`（2026-12-10）へ更新。Claude Code 2.1.332 → 2.1.341、Codex 0.172.0 → 0.175.0、Copilot CLI 1.0.117 → 1.0.124、Antigravity CLI 1.5.20 → 1.5.27（`nix eval` で両 rev を比較）。Herdr 0.9.5・code-review-graph 2.4.0 は不変。品質 floor（Claude 2.1.296・Codex 0.162.0）は満たす。`nix flake lock` 後に devShell の drvPath 評価に成功。`llm-agents-apm` は ADR-0045 のとおり据え置き。 |
| 公開 plugin | 維持 | 最新 release は v0.4.5（2026-12-05）で現行 pin と同一。 |
| Cloudflare CLI | 見送り | npm の `latest` は 1.1.0（2026-12-10）、1.0.0 は 2026-12-08 19:07Z 公開。`min-release-age` 3 日を満たす版は rc.8 までで、rc.6 からの中間 rc を採る理由がない。1.0.0 は 2026-12-11 19:07Z 以降に再評価する。 |
| Matt Pocock | 見送り | 現 pin `6f7f783` と HEAD `de544d8` の差は 36 changeset（`perfect-docs` 系 skill の追加を含む）。ADR-0042 の専用ゲートを実施していないため pin を維持。 |
| Impeccable | 見送り | 上流最新は skill-v4.13.7、現行は 4.12.0 / engine 0.1.32。pin と engine を同じゲートで検証する必要があり未実施。 |
| 通常 APM（floating） | 未確認 | 隔離 runtime での lock 再生成・frozen・audit を実施していない。 |
| Waza・flyline | 未確認 | 上流の版を確認していない。 |

## 検証

- `tests/verify-ai-tools.bats` の 59〜63 は、変更前の HEAD でも同じ失敗（59 を確認）で、今回の差分とは無関係。他の対象 Bats（`ai-quality-floor`・`nix-devshell`）は失敗なし。全 Bats は未実施。
- `runtime/ai-runtimes.md` の「Codex 0.172」の記述とフック実装リンク（`rust-v0.172.0`）は、0.175.0 での挙動を確認していないため更新しない。
