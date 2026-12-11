# ツール・管理スキルの更新（2026-12-11 二回目）: Waza と通常 APM・flyline の確認

[2026-12-10 の更新](update-tools-skills-20261210.md)で未着手だった通常 APM・Waza・flyline を確認した。更新単位の分離は [ADR-0045](../adr/0045-separate-llm-agents-and-apm-update-units.md) に従う。実装範囲は task worktree の commit までで、live 配備は含めない。

## 採否

| 更新単位 | 判断 | 根拠 |
| --- | --- | --- |
| 通常 APM（floating） | 維持 | 隔離 runtime で lock を再生成し、17 依存すべてで commit と content hash が現行 lock と一致した。frozen 前後の lock SHA-256 不変、`apm audit --ci` 10 件成功。 |
| flyline | 維持 | 現行 1.11.0（2026-11-16）が最新。 |
| Waza | 採用（0.42.0 → 0.42.3） | 上流は 0.42.5 まで進んでいるが、3 日ルールを満たす最新は v0.42.3（2026-12-08T00:21Z）。v0.42.4（12-08 21:35Z）以降は未満。v0.42.1 に依存の脆弱性修正（`go-jose` 4.1.4 → 4.1.6）がある。3 system の asset（linux-amd64・linux-arm64・darwin-arm64）は、実 binary・`checksums.txt`・GitHub の asset digest の 3 者が一致することを確認してから SRI に換算した。`nix build` に成功し、`waza --version` は 0.42.3。 |
| Waza の telemetry | 対策を追加 | Waza は v0.42.0 から opt-out 式の製品利用 telemetry を持つ。devShell の `DISABLE_TELEMETRY=1` は Waza の制御ではなく、現行の環境で `waza telemetry status` は `Product usage telemetry: active` だった（Installation ID は未生成）。`WAZA_TELEMETRY_OPTOUT=1` を devShell の `env` に追加した。新しい binary で、変数なしは `active`、`WAZA_TELEMETRY_OPTOUT=1` ありは `inactive` を実測した。v0.42.3 はモデル使用量の telemetry を追加している。 |

## 未完了

## Advisor 再検証（Claude Code 2.1.341）

[`runtime/ai-runtimes.md`](../../runtime/ai-runtimes.md) の Advisor tool 節の手順で、pin 2.1.341 の公開 `.claude-wrapped` を調べた。結果は同節に記録した。要点:

- 出現件数が大きく減り（kill switch 4→1、experimental env var 4→2、`tengu_sage_compass2` 2→1、`advisorModel` 38 前後→3）、判定ロジックは文字列として取り出せなかった。kill switch → env var → フラグ → rank 比較の順序は**未検証**。
- ユーザー向け文言から、catalog に rank が無い model には env var が必要なことと、advisor は主 model 以上の能力が必要なことが読める［推論］。
- 実 advisor 呼出しは未確認。
- 検証中に、live の `~/.claude/settings.json` の `advisorModel` が `fable` で、管理値（`settings.json.tmpl` の `opus`）とずれていることを見つけた。`chezmoi status` の `.claude/settings.json` の差分に含まれるとみられる。今回は変更していない。

## 未完了

`cf` 1.0.0 の採用（2026-12-11 19:07Z 以降に再指示）は未実施。更新全体は未完了。
