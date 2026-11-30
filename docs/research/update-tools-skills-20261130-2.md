# ツール・管理スキルの更新（2026-11-30 二回目）

依頼は「`/implement ツールとスキルの更新`」。Orca の `test/anemone` で作業する。開始点は `1730fb0`。更新単位の分離は [ADR-0045](../adr/0045-separate-llm-agents-and-apm-update-units.md) に従う。実装範囲は task worktree の commit までで、push・PR・live 配備は含めない。同日の [一回目](update-tools-skills-20261130.md) 以降に動いた候補だけを調べた。

## 採否

| 更新単位 | 判断 | 根拠 |
| --- | --- | --- |
| 公開 plugin | 採用 | [v0.4.4](https://github.com/treflebonbon/skills/releases/tag/v0.4.4)（commit `9ae87df`、2026-11-30T10:52Z 公開。作業中に 0.4.3 から更新）へ pin を更新。変更は Sprites 日次 recipe の置換のみ。tree `eeca4a3`、NAR `sha256-kK7wHJW+…`（`nix flake prefetch`）、533 files（Git tree の blob 数。同じ方法で旧 tree 458 の一致を確認済み）、plugin.json の version 0.4.4 を照合。ADR-0082 の現行 pin と `runtime/skill-harness.md` の移行手順リンクも更新。 |
| 通常 APM | 採用（lock のみ） | 隔離 runtime で native 生成（APM 0.35.0 一致）、frozen 前後の lock SHA-256 不変、`apm audit --ci` 10件成功。変化は `orchestration` と `find-skills` の floating `resolved_commit` のみで、`content_hash` と配備 file は不変。 |
| AI snapshot | 見送り | `llm-agents` の HEAD は `e9bd839` に進んだが、Claude Code 2.1.332・Codex 0.172.0・Copilot CLI 1.0.117・Antigravity CLI 1.5.20・Herdr 0.9.5・code-review-graph 2.4.0 は現行と同一。版が動かない更新は採らない。 |
| Cloudflare CLI | 採用 | 同日、`min-release-age` を 7 → 3 日へ変更（`0bb6088`）したため、`cf@1.0.0-rc.6`（2026-11-25T16:40Z 公開、満3日以上）を採用。rc.2 → rc.6。install script 無効で npm lock を再生成し（mirror の `npm.flatt.tech` へ書き換わった `resolved` は `registry.npmjs.org` へ戻した）、`npmDepsHash` を更新して package の build に成功。新 package を PATH に置いた `cloudflare-cli.bats`・`cloudflare-inspect.bats`・`cloudflare-d1.bats` は全56件成功（既存7操作の schema・固定 endpoint を含む）。helper の版期待値も rc.6 に更新。 |
| Matt Pocock | 見送り | 現 pin `6f7f783` と HEAD `9d775f4` の差は 6 commit、`to-tickets` / `domain-modeling` / `setup-matt-pocock-skills` の案内文のみ。専用ゲート（全 Bats・`chezmoi` dry-run）を実施していないため pin を維持。 |
| Impeccable・Waza・flyline | 維持 | 最新は Impeccable skill 4.12.0 / engine 0.1.32、Waza 0.42.0、flyline 1.11.0 で現行と同じ。 |

## 追記（2026-12-01）

公開 plugin 0.4.4 は `lib/python` を持たず、`devshell-env` と `TREFLEBONBON_SKILLS_LIB` が壊れるため（[#642](https://github.com/treflebonbon/dotfiles/issues/642)、[#643](https://github.com/treflebonbon/dotfiles/issues/643)）、pin を 0.4.2 へ一時的に戻した。TypeScript への移植（[#644](https://github.com/treflebonbon/dotfiles/issues/644)）が済むまで 0.4.3 以降は採用しない。
