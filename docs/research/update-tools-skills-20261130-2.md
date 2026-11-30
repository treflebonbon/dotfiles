# ツール・管理スキルの更新（2026-11-30 二回目）

依頼は「`/implement ツールとスキルの更新`」。Orca の `test/anemone` で作業する。開始点は `1730fb0`。更新単位の分離は [ADR-0045](../adr/0045-separate-llm-agents-and-apm-update-units.md) に従う。実装範囲は task worktree の commit までで、push・PR・live 配備は含めない。同日の [一回目](update-tools-skills-20261130.md) 以降に動いた候補だけを調べた。

## 採否

| 更新単位 | 判断 | 根拠 |
| --- | --- | --- |
| 公開 plugin | 採用 | [v0.4.3](https://github.com/treflebonbon/skills/releases/tag/v0.4.3)（commit `249e067`、2026-11-30T09:45Z 公開）へ pin を更新。tree `f5413a2`、NAR `sha256-o6Cy+nNF…`（`nix flake prefetch` で取得）、532 files（Git tree の blob 数。同じ方法で旧 tree が 458 と一致することを確認）、plugin.json の version 0.4.3 を照合。ADR-0082 の現行 pin と `runtime/skill-harness.md` の移行手順リンクを 0.4.3 に更新。 |
| 通常 APM | 採用（lock のみ） | 隔離 runtime で native 生成（APM 0.35.0 一致）、frozen 前後の lock SHA-256 不変、`apm audit --ci` 10件成功。変化は `orchestration` と `find-skills` の floating `resolved_commit` のみで、`content_hash` と配備 file は不変。 |
| AI snapshot | 見送り | `llm-agents` の HEAD は `e9bd839` に進んだが、Claude Code 2.1.332・Codex 0.172.0・Copilot CLI 1.0.117・Antigravity CLI 1.5.20・Herdr 0.9.5・code-review-graph 2.4.0 は現行と同一。版が動かない更新は採らない。 |
| Cloudflare CLI | 見送り | rc.2 の次の rc.3 は 2026-11-23T12:32Z 公開で、満7日に達するのは 11-30T12:32Z（更新時点で未達）。 |
| Matt Pocock | 見送り | 現 pin `6f7f783` と HEAD `9d775f4` の差は 6 commit、`to-tickets` / `domain-modeling` / `setup-matt-pocock-skills` の案内文のみ。専用ゲート（全 Bats・`chezmoi` dry-run）を実施していないため pin を維持。 |
| Impeccable・Waza・flyline | 維持 | 最新は Impeccable skill 4.12.0 / engine 0.1.32、Waza 0.42.0、flyline 1.11.0 で現行と同じ。 |
