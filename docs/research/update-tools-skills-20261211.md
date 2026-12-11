# ツール・管理スキルの更新（2026-12-11）: Matt Pocock の再採用

[2026-12-10 の更新](update-tools-skills-20261210.md)で見送った Matt Pocock skills を再評価した。更新単位の分離は [ADR-0045](../adr/0045-separate-llm-agents-and-apm-update-units.md)、gate は [ADR-0042](../adr/0042-mattpocock-managed-set-update-gate.md) に従う。実装範囲は task worktree の commit までで、live 配備は含めない。

## 採否

| 更新単位 | 判断 | 根拠 |
| --- | --- | --- |
| Matt Pocock | 採用（`6f7f783` → `de544d8`） | 上流 HEAD は 2026-12-10 の `de544d8` のまま。前回は gate の全 Bats 段階で Codex execpolicy の 196 番が失敗し（検証用 HOME が `/tmp/codex` 配下だと Codex が stderr に警告を出す）、テストを `run --separate-stderr` に直した後の再実行は `stablyai/orca` の pack fetch が応答せず完了しなかった。PR #695・#696 で `stablyai/orca` の依存を APM 管理から外した後、main（`73763e2`）の清浄な tree で `tests/mattpocock-update-gate.sh` を `TMPDIR=/tmp/codex` で最後まで実行し、`PASS: Matt Pocock managed-set update gate completed for de544d8…`（終了コード 0、全 Bats 893 件、HOME snapshot 比較を含む）を確認した。native lock は unpinned manifest から隔離 runtime で生成し、frozen 前後の SHA-256 不変・`apm audit --ci` 10 件成功。lock の差分は `mattpocock/skills` の 1 依存のみ（`package_type` は `apm_package` → `marketplace_plugin`、runtime/skill-harness.md が許容する経路差。配備 file から `teach/GLOSSARY-FORMAT.md` が消える）。固定値は `apm.yml`・`apm.lock.yaml`・`tests/apm-runtime.bats`・`tests/mattpocock-update-gate.bats`・`runtime/skill-harness.md` を更新した。 |

## 未完了

通常 APM・Waza・flyline の更新確認、Claude Code 2.1.341 などに対する Advisor 再検証、`cf` 1.0.0 の再評価（2026-12-11 19:07Z 以降）は引き続き未実施。更新全体は未完了。
