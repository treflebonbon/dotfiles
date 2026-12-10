# ツール・管理スキルの更新（2026-12-10）

依頼は「`/implement ツールとスキルの更新`」。Orca の task worktree（開始点 `80cc5c2`）で作業する。更新単位の分離は [ADR-0045](../adr/0045-separate-llm-agents-and-apm-update-units.md) の Decision と「2026-10-31 amendment: APMを除いてllm-agentsの出力を更新する」に従う（`llm-agents-apm` は据え置き）。

## 予定した変更

- `llm-agents` snapshot を upstream HEAD へ更新する（`flake.nix` の pin と `flake.lock`）。
- 公開 plugin・`cf`・Matt Pocock・Impeccable は候補を調べ、採否を下表に記録する。通常 APM・Waza・flyline は今回調べていない（下表は「未着手」）。
- 旧版の固定値は `grep -rn` で `541bbe7`、`2.1.332`、`0.172.0`、`1.0.117`、`1.5.20` を探した。tests には残りがなく、`runtime/ai-runtimes.md` の 0.172（174行目）と 2.1.332（517行目）だけが残る。174行目は「0.172 時点（0.175 では未確認）」と注記した。後者は日付付きの履歴で、前者は下記のとおり据え置く。実装範囲は task worktree の commit までで、push・PR・live 配備は含めない。

## 採否

| 更新単位 | 判断 | 根拠 |
| --- | --- | --- |
| AI snapshot | 採用 | `llm-agents` を `541bbe7` から HEAD `e641f80`（2026-12-10）へ更新。Claude Code 2.1.332 → 2.1.341、Codex 0.172.0 → 0.175.0、Copilot CLI 1.0.117 → 1.0.124、Antigravity CLI 1.5.20 → 1.5.27（`nix eval` で両 rev を比較）。Herdr 0.9.5・code-review-graph 2.4.0 は不変。品質 floor（Claude 2.1.296・Codex 0.162.0）は満たす。`nix flake lock` 後に devShell の drvPath 評価に成功。`llm-agents-apm` は ADR-0045 のとおり据え置き。 |
| 公開 plugin | 維持 | 最新 release は v0.4.5（2026-12-05）で現行 pin と同一。 |
| Cloudflare CLI | 見送り | npm の `latest` は 1.1.0（2026-12-10）、1.0.0 は 2026-12-08 19:07Z 公開。`min-release-age` 3 日を満たす版は、調査時点（2026-12-10 17:11Z）で rc.8 まで、同日 20:44Z 以降は rc.9 まで。rc.6 からの中間 rc を採る理由がない。1.0.0 は 2026-12-11 19:07Z 以降に満たすため、そのときに再評価する（2026-12-10 23:11Z に再確認済み）。 |
| Matt Pocock | 採用（`de544d8`） | 現 pin `6f7f783` から HEAD `de544d8`（2026-12-10、36 changeset。上流 plugin manifest の version は 1.3.2 のまま）へ更新。[ADR-0042](../adr/0042-mattpocock-managed-set-update-gate.md) の gate を実行し、lock 生成（APM 0.35.0 一致）・frozen 前後の lock SHA-256 不変・`apm audit --ci` 10件・full-set discovery・workflow payload contract は通過した。gate 内の全 Bats は 892/893 で、失敗した 196 番（Codex execpolicy）は、gate の検証用 HOME が `/tmp/codex` 配下にあるため Codex が `could not create PATH aliases` の警告を JSON の前に出すことが原因（同条件の再現と `--verbose-run` で確認）。Matt の payload とは無関係だが gate はここで停止し、後続の chezmoi dry-run と native lock 採用は手動で実施した。native lock は unpinned manifest から隔離 runtime で生成し、frozen 不変・audit 10件を確認、lock の差分は Matt の 1 依存のみ。ただし Matt の配備 file から `teach/GLOSSARY-FORMAT.md` が両 runtime で消えた（上流の changeset `teach-remove-glossary-format` に対応。`domain-modeling` 側の同名 file は残る）（`package_type` は `apm_package` → `marketplace_plugin`、runtime/skill-harness.md が許容する経路差）。`apm-runtime`・`local-skills`・`run_onchange_before_remove-orphan-claude-skills`・`workflow-contract` の Bats 71 件と、隔離 HOME の `chezmoi apply --dry-run` が成功。固定値は `apm.yml`・`apm.lock.yaml`・`tests/apm-runtime.bats`・`runtime/skill-harness.md` を更新。初回の gate 実行は実行中に作業ツリーを編集して無効にしたため、清浄な tree で再実行した結果を採る。 |
| Impeccable | 採用（4.13.2） | 4.12.0 → skill-v4.13.2（commit `179c391`、2026-12-03 公開）、engine 0.1.32 → 0.1.36。依頼の 4.13.3 は git tag も npm の gitHead もなく commit を確定できないため、利用者の選択で tag 付きの 4.13.2 とした。最新 4.13.7・engine 0.1.41 は 2026-12-10 公開で 3 日ルール未満。4.13.3〜4.13.7 の release note（`https://github.com/pbakaus/impeccable/releases/tag/skill-v4.13.4`〜`skill-v4.13.7`。4.13.3 は tag なし）に security・bug 修正の記載はない（4.13.5 は hook が無編集時に無言になる変更、4.13.7 は `IMPECCABLE_BIN` の fail-closed 化）。engine の 3 asset（linux-x64・linux-arm64・darwin-arm64）は pin 内 `engine-checksums.txt` の値から SRI を導出し、linux-x64・linux-arm64・darwin-arm64 の実 binary を取得して公式ハッシュと一致を確認。隔離 runtime で native lock 生成（APM 0.35.0 一致）、frozen 前後の lock SHA-256 不変、`apm audit --ci` 10件成功。lock の差分は impeccable の 1 依存のみ。候補 runtime と engine 0.1.36 に対し `design-hook`・`impeccable-engine`・`apm-runtime` の Bats 32 件が成功（skip なし）。固定値は `apm.yml`・`impeccable.nix`・両 Bats・`runtime/skill-harness.md` を更新。 |
| 通常 APM（floating） | 未着手 | 隔離 runtime での lock 再生成・frozen・audit を実施していない。 |
| Waza・flyline | 未着手 | 上流の版を確認していない。 |

## 検証

- `tests/verify-ai-tools.bats` の 59〜63 は、変更前の HEAD（`80cc5c2`）の worktree でも5件とも失敗した（再確認済み）。今回の差分とは無関係。他の対象 Bats（`ai-quality-floor`・`nix-devshell`）は失敗なし。`lefthook run test` は、llm-agents 更新時（`310dc03`）に続き、Impeccable・Matt Pocock 採用後（Matt の `mattpocock-update-gate.bats` の hash 修正 commit `9139d4d` の tree。以降の commit は本記録の追記のみ）も成功 868・失敗 0・スキップ 25・計画 893、終了コード 0（Matt 採用直後の1回目は同 bats の固定 hash 取り残しで1件失敗し、修正して再実行）。入口経由では 59〜63 も通った（直接 `bats` 実行時の失敗は `TMPDIR` 未設定の環境起因とみられるが原因は未確認）。Claude Code 2.1.341 に対する Advisor 再検証も未実施。
- `runtime/ai-runtimes.md` の「Codex 0.172」の記述とフック実装リンク（`rust-v0.172.0`）は、0.175.0 での挙動を確認していないため更新しない。

## 完了判定

更新全体は未完了。未着手の通常 APM・Waza・flyline は、必要な変更の有無を調べていない。Claude Code 2.1.341 などに対する Advisor 再検証も未実施。`cf` は 2026-12-11 19:07Z 以降に 1.0.0 を再評価する。追跡先の PR／Issue は未作成。
