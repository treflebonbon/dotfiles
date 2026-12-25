# archify の撤去

[archify の APM 導入](add-archify-20261220.md)で追加した `tt-a1i/archify` の `archify` と `archify-pr` を、オーナーの判断で manifest と lock から外した。

## 理由

2026-12-25 の診断で、調べる repository の git 設定に書かれたコマンドが動き得る箇所を2つ確認した。どちらも同日の上流 main で未修正である。

- `modules/code-analysis/lib/explain.mjs:48` の `git ls-files`（`core.fsmonitor`）
- `pr/story-svg.mjs:326` の `git diff`（`--no-textconv` がないため textconv が動く）

診断で、悪意のあるコードや秘密情報の流出は見つかっていない。オーナーは外部の評判も確認したうえで削除を決めた。

## lock の差分

旧 lock を置いた隔離 runtime で `scripts/generate-apm-lock.sh` を `--update` なしで実行した。差分は2依存と配備記録 1,590 件の削除だけで、残る17依存の全 field は変わらない。frozen install の前後で lock は不変、`apm audit --ci` は17件すべて成功した。

## 配備

隔離 HOME に旧 manifest と旧 lock を実際に install してから、次を確認した。

- archify が残っている状態で新 manifest と新 lock を反映すると、`apm install --frozen` が `orphaned` で exit 1 になる。配備 hook はそこで止まり、4つの skill directory が残る。
- [旧台帳を使う撤去手順](../../runtime/skill-harness.md#apm-dependency-削除時の-live-配備)（新 manifest と旧 lock で `apm prune`、続けて新 lock を反映）では、`~/.claude/skills` と `~/.agents/skills` の両方から消え、他の skill と管理外の entry は残る。directory が先に消えていても成功する。
- 4つの directory を先に削除した状態と新規の HOME では、新 manifest と新 lock の反映だけで成功する。
- 撤去手順の後の再実行も成功する。

実機の `chezmoi apply` は未確認。
