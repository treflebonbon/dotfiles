# ツール・管理スキルとモデル更新（2026-11-30）

依頼は「`/implement ツールとスキルの更新。claude model を sonnet, adviser を opus に変更`」。Orca の `test/triton` で作業する。開始点は `5d95f9d`。適用する更新単位の分離は [ADR-0045](../adr/0045-separate-llm-agents-and-apm-update-units.md) と [ADR-0047](../adr/0047-test-quality-floors-through-package-outputs.md) に従う。実装範囲は task worktree の commit までで、push・PR・live 配備は含めない。

## 採否

| 更新単位 | 判断 | 根拠 |
| --- | --- | --- |
| Claude モデル | 採用 | `model: sonnet`、`advisorModel: opus` へ変更（`622f0eb`）。render した JSON で子の `CLAUDE_CODE_SUBAGENT_MODEL: sonnet` と experimental advisor 有効化が維持されることを確認。テスト・script に旧値の固定はなかった。`runtime/ai-runtimes.md` の現行説明を更新し、日付付き履歴は維持。実 advisor 呼出しは未確認。 |
| AI snapshot | 採用 | `llm-agents` を [`541bbe7`](https://github.com/numtide/llm-agents.nix/tree/541bbe7336b8a40a5ed2908887fc18d983015441) へ更新。Claude Code 2.1.330 → 2.1.332、Codex 0.170.0 → 0.172.0、Copilot CLI 1.0.114 → 1.0.117、Antigravity CLI 1.5.14 → 1.5.20、Herdr 0.9.5・code-review-graph 2.4.0 は据え置き。Codex の closure は 723.3 MiB で、11-26 に問題となった 2.8 GiB 版から依存分割後の大きさに戻っている。Claude Code 2.1.332 は Numtide cache から取得できた。 |
| Impeccable | 採用 | [スキル 4.12.0](https://github.com/pbakaus/impeccable/releases/tag/skill-v4.12.0)（tag の実 commit `e8bb4435`）と、`scripts/VERSION` が要求する [engine 0.1.32](https://github.com/pbakaus/impeccable/releases/tag/engine-v0.1.32) を一体で採用。3 system（linux-x64 / linux-arm64 / darwin-arm64）の配布物を実際に取得し、SHA-256 が公開 digest と一致することを確認（linux-x64 は Nix の fetch でも検証）。 |
| 通常 APM | 採用 | 隔離 runtime で native 生成（APM 0.35.0 一致）、frozen 前後の lock SHA-256 不変、`apm audit --ci` 10件成功。`verify-apm-deployment.mjs` は 20 dependency・両 target 各46 skill・追加0削除0で PASS。内容が変わったのは Impeccable と Orca `orchestration`（接続失敗時の文言を1行調整）のみ。`orchestration` は差分を確認して採用。 |
| Cloudflare CLI | 採用 | `cf@1.0.0-rc.2`（公開 2026-11-19T13:41Z、満7日経過）。rc.3 以降は満7日未達（rc.3: 11-23T12:32Z）。install script 無効で npm lock を再生成し、`npmDepsHash` を取得、package の build に成功。新 package を PATH に置いた `cloudflare-cli.bats` と `cloudflare-inspect.bats` は全32件成功（既存7操作の schema・固定 endpoint を含む）。PATH 上の旧 rc.1 では版期待値の2件と D1 の1件が失敗するが、これは live 環境が未更新なためで、配備後に解消する。 |
| Matt Pocock | 見送り | 現 pin `6f7f783` と HEAD `255351f` の差は `to-tickets/SKILL.md` の「optional parent」案内のみ（4 commit）。専用ゲート（全835件・`chezmoi` dry-run）を今回は実施していないため pin を維持。次回の更新で採否を判断する。 |
| 公開 plugin | 見送り | 最新 tag は現行と同じ v0.4.2。main の HEAD は version を更新せず payload が変わっているため採用しない。 |
| Waza・flyline | 維持 | 最新は Waza 0.42.0、flyline 1.11.0 で現行と同じ。 |

## 関連検証

- `tests/impeccable-engine.bats`、`tests/apm-runtime.bats`、`tests/nix-devshell.bats` は成功。`apm-runtime.bats` の期待値（Impeccable の commit・content hash、`orchestration` の content hash）と `impeccable-engine.bats` の版は新 lock に合わせた。`restore-tui.patch` は歴史的 commit に固定されたままで変更していない。
- 旧版 `2.1.330` / `0.170.0` / `1.0.114` / `1.5.14` / `0cde397` の固定値が tests・runtime・scripts に残っていないことを grep で確認した。
- Advisor の再検証（Claude Code pin 2.1.330 → 2.1.332）を、PR レビューの指摘を受けて公開 `.claude-wrapped` の `strings` / バイト検索で実施した。確認済み: kill switch（`CLAUDE_CODE_DISABLE_ADVISOR_TOOL` 4件）、experimental env var（4件）、`tengu_sage_compass2`（2件）、候補 `["fable","opus","sonnet"]`。構造は 2.1.327 から変化しており、kill switch に provider 判定が加わり、rank 比較は catalog の runtime 行の `advisor_capability_rank` を優先し、無ければ compile 済み `advisor_rank` を使う。compile 済みの rank は `claude-sonnet-5-5` が 6、`claude-opus-5-5` が 7、`claude-fable-5-2` が 10。比較式は `base.api <= advisor.api` の形で、Sonnet 主モデルに Opus advisor は受理される側と読める［推論: runtime 行の値はオフラインで確認できない］。実 advisor 呼出しは未確認。

## 補足（レビュー指摘と全 Bats の結果）

- APM lock では `animated-arch-diagram` と `find-skills` の floating `resolved_commit` も進んだが、選択内容の `content_hash` は不変。`flake.lock` では `llm-agents` の更新に伴い `nixpkgs`・`treefmt-nix` の推移的 input も進んだ（`nix flake update llm-agents` の結果）。
- 初回の全 Bats（837件）は成功805・失敗7・スキップ25だった。内訳は次のとおり。
  - `cloudflare-cli.bats` の3件は、live 環境の PATH 上にある旧 rc.1 を呼んだため。新 package を PATH に置くと全件成功する。配備後に解消する。
  - `ai-quality-floor.bats` と `sprites-cli.bats` の4件は、新 snapshot が追加した input の取得メッセージ（`unpacking ...`）が `nix eval --json` の出力に混ざったため。`--quiet` を追加して解消した。
  - `ai-quality-floor.bats` の Codex 一致判定は、Codex 0.172.0 が `cargoDeps` を null にして `cargoArtifacts`（crane）へ移ったため、比較対象を `cargoArtifacts` に変更した。

## 別途の調査

「Google の公式 CLI/MCP を理由とする第三者ツール制限」と「Claude / Codex / Antigravity を llm-agents 経由から公式配布へ移す是非」は、本更新の範囲外。[tool-distribution-official-vs-llm-agents-20261130.md](tool-distribution-official-vs-llm-agents-20261130.md) に調査を分離した。判断は未実施で、後続の `/grill-with-docs` で行う。
