# ツール・管理スキルの更新（2026-12-12）: Cloudflare CLI `cf` 1.0.0 の採用

[2026-12-11 二回目の更新](update-tools-skills-20261211-2.md)で残した `cf@1.0.0` を採用した。手順は [2026-11-30 の rc.6 採用](update-tools-skills-20261130-2.md)と同じである。実装範囲は task worktree の commit までで、live 配備は含めない。

## 待機期間の規則

`cf@1.0.0` は 2026-12-08T19:07:20Z に公開され、作業開始時（2026-12-11T19:08Z）に npm 全体の `min-release-age=3` を満たした。一方、[`runtime/investigation.md`](../../runtime/investigation.md) の Cloudflare 節には `cf` 固有の「満7日以上」の規則が残っていた。2026-11-30 の rc.6 採用は3日で判断し、2026-12-08 の [OSV 対応](osv-dependencies-2026-12-08.md)は7日で rc.8 を見送っており、運用が食い違っていた。maintainer の判断で `cf` 固有の規則を3日へ揃え、[ADR-0083](../adr/0083-add-read-only-cloudflare-inspection.md) に改訂を記録した。

## 変更と検証

| 項目 | 内容 |
| --- | --- |
| 版 | `1.0.0-rc.6` → `1.0.0`。最新の dist-tag は 1.1.0（2026-12-10T16:50Z 公開）で、待機期間を満たさないため対象外。 |
| npm lock | install script 無効、`min-release-age=3`、`registry.npmjs.org` を指定して再生成した。`resolved` は全65件が `registry.npmjs.org` を指す。Miniflare は 5.20261207.0、`ws` は 8.23.1 に解決された。 |
| `ws` の override | 1.0.0 が依存する Miniflare 5.20261207.0 自体が `ws@8.23.1` を固定しているため、OSV 対応で追加した `overrides` を削除した。lock 内の `ws` は 8.23.1 の1件だけである。 |
| Nix package | `version` と `npmDepsHash`（`sha256-U7g7C5Qp9xMvKfphhDTomvjD+7+mJtOlTRT3DsGim0g=`）を更新し、build に成功した。説明文から beta の表記を外した。 |
| helper | `cloudflare-inspect.py` の版期待値を `1.0.0` に更新した。 |
| Bats | 新 package を PATH に置いた `cloudflare-cli.bats`・`cloudflare-inspect.bats`・`cloudflare-d1.bats` は全56件成功、skip なし。固定版の schema と既存操作の GET 定義、同梱 D1 schema と固定 endpoint の一致を含む。 |

## 未完了

live 配備（devShell cache の更新を含む）は merge 後に行う。
