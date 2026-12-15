# ツール・スキル・言語の更新（2026-12-15）

依頼は「ツール、スキル、言語の更新」。開始点は `26a4f7f`。既存の配布経路で候補を検証し、更新単位ごとに採否を決める。今回の範囲は task worktree での変更と検証まで。

## 更新計画

- [言語の更新規約](../conventions.md#言語バージョンの更新) に従い、汎用環境・リポジトリ・6言語テンプレートを比較する。Node.js の公式配布と Bun の言語用入力、Rust、Go、各 LSP の版を照合し、関連する lock・テスト・開発手順を揃える。
- [ADR-0045](../adr/0045-separate-llm-agents-and-apm-update-units.md) の Decision・Verification boundary・10月31日追記と [品質 floor](../adr/0047-test-quality-floors-through-package-outputs.md) に従い、Numtide の固定版と独立した APM 本体を区別する。Copilot は [ADR-0094](../adr/0094-pin-official-ai-cli-binaries-individually.md) の個別検証、その他の CLI と開発依存は公開版、待機期間、既存の配線との互換性で判断する。
- [ADR-0082](../adr/0082-extract-local-skills-to-public-repository.md) の公開 plugin と APM の17依存を別々に照合する。通常の配備内容、[Impeccable と engine](../adr/0053-separate-impeccable-skill-and-engine.md)、[Matt Pocock の一括検証](../adr/0042-mattpocock-managed-set-update-gate.md) を分けて判断する。

## 採用した変更

汎用環境とリポジトリの flake、独立展開した6テンプレートについて、Linux x86_64・Linux ARM64・Darwin ARM64 の Nix 出力を評価した。言語用入力は [`5845f988`](https://github.com/NixOS/nixpkgs/commit/5845f98838c97f955775009bea141c8e442b692c) に揃えた。共有チャンネルは維持した。下記の実行確認は Linux x86_64 で行った。

| 対象 | 採用理由と確認結果 |
| --- | --- |
| Node.js・Bun | 同じ系列のセキュリティ更新 [Node.js 24.24.0](https://nodejs.org/en/blog/release/v24.24.0)・[Bun 1.4.5](https://bun.com/blog/bun-v1.4.5) を採用。Node.js の3配布物を公式 SHA-256 と照合し、テンプレート側の定義とテストも更新した。両 devShell で選んだ本体と TypeScript Language Server 5.3.0 の版を確認。Brotli 修正の下限は維持した。 |
| Python | 既存の 3.14 系で両環境を 3.14.7 から 3.14.10 に更新。確認した言語用入力には[公開済みの 3.14.11](https://www.python.org/downloads/) は未収録。uv 0.13.13 でオフライン実行し、Ruff 0.17.4・ty 1.1.0 の検査が通った。 |
| Rust | rust-overlay で [1.100.1](https://blog.rust-lang.org/2026/11/27/Rust-1.100.1/) を選択。rust-analyzer は 2026-12-07 版。vtable 回帰例の実行、Cargo のテスト、nextest、Clippy、fmt が通った。 |
| Go | 生成先で共有チャンネルが解決した `9338f65d` から [Go 1.27.5](https://go.dev/doc/devel/release#go1.27.5) を取得。言語用入力は Go 1.27.4、共有側の gopls は Go 1.26 製だった。周辺ツールは言語用入力から選び、Go 1.27.4 製の gopls 0.24.0 と golangci-lint 2.16.0 で同じモジュールの解析と `go test` が通った。 |
| Elixir・Gleam | 共有側の [Elixir 1.20.5](https://hexdocs.pm/elixir/) と OTP 29.1.3 を使用。両テンプレートの OTP を揃え、[29.2](https://www.erlang.org/downloads) への取得元変更は見送った。Mix 起動、Expert 0.2.6 の `--help` での Eshell 表示と終了、Gleam 1.19.2 のコンパイルと実行を確認。 |
| Perl | [5.44.0](https://www.perl.org/get.html) は言語用入力に未収録。Perl 5.42.3 を維持し、PerlNavigator 0.8.20 は標準入力の EOF で診断出力なく終了コード1を返すことを確認した。 |
| Copilot CLI | 1.0.125 から 1.0.126 へ更新。`verify-copilot-candidate.py` で3配布物の npm SHA-512、3環境の Nix 評価、Linux の起動を確認した。復旧先は維持した。 |
| Playwright CLI | [0.1.26](https://registry.npmjs.org/@playwright/cli/0.1.26) の npm lock と `npmDepsHash` を更新。CLI が指定する playwright-core は 1.66.0-alpha-2026-12-10。既存のソケット用パッチと Chrome 用置換を確認し、Nix パッケージの3テストと版表示が通った。 |
| 開発依存 | Bun の7日間の待機設定で bun-types 1.4.5、oxfmt 0.80.0、oxlint 1.97.0 を採用。TypeScript は 7.0.2。frozen install、型検査、registry lock の検査が通った。 |
| 通常 APM | `security-audit`（`15939b9`）、`modern-web-guidance`（`f86bda7`）、`remotion-best-practices`（`5aa7ec5`）を更新。隔離先で APM 0.35.0 が生成した lock は frozen 前後で一致。audit 10件が通り、17依存、Claude・Codex 各43スキル、ファイル追加136・削除10を配備比較で照合した。隔離先には Git remote がなく組織ポリシーは未評価。 |

## 据え置きと保留

- oxfmt 0.82.0 と 0.81.0 は、部分的にステージした `bunfig.toml` の末尾の空行を整形時に削除し、Lefthook が未ステージのレジストリ変更を復元できなかった。両版で単独実行でも再現したため採用を見送った。更新前の 0.73.0 と同様に空行を保持する 0.80.0 では、フックとテストを変更せずに `tests/registry-locks.bats` の全10件が成功した。
- Numtide の `74eb5047` と調査時の `92ed3c3f` で対象定義と flake.lock に差分はなかった。[Codex 0.177.4](https://developers.openai.com/codex/changelog/) と [Claude Code 2.1.347](https://code.claude.com/docs/en/changelog) の取り込みは保留。0.177.3 と 2.1.346、Antigravity 1.5.30、code-review-graph 2.4.0、Linux の Herdr 0.9.5 を継続する。ADR-0045 の10月31日追記に従い、APM 本体 0.35.0 と Brotli 修正を維持した。
- 公開 plugin は最新タグの 0.4.6（`be872ecc`）を継続。未リリースの変更は取り込まない。cf 1.1.0、Waza 0.42.5、flyline 1.11.0 も据え置く。APM の mizchi/skills と vercel-labs/skills は選択範囲の実体が同じため更新しない。
- Impeccable 4.13.16 候補と engine 0.1.51 は3環境の配布物を照合したが、初回の自己判断手順から検出項目ごとの判断指示が消え、Design Hook は13件中1件が失敗。全13件が通る 4.13.2 と engine 0.1.36 を維持した。
- Matt Pocock の候補 `665a2d0` では、個別検査71件中70件が成功し、1件は `.agents` のマウントによりスキップされた。続く全体検査で Cloudflare CLI の Nix ビルドが WSL の名前解決用ファイルを参照できず失敗し、検証が完了しなかった。ADR-0042 の採用条件を満たさないため `de544d8` を維持する。

## 検証結果と残る作業

- APM・ワークフロー・品質下限の関連テストは初回44件中43件が成功し、1件がスキップされた。リポジトリ直下の `.agents` が存在しないことを確認するテストは、実行環境が同じ場所をマウントしているため、単独で再実行してもスキップされた。現行の Design Hook は13件、汎用 devShell の Playwright パッケージは3件すべてが成功した。新規隔離先での APM 配備と既存環境への反映は別工程。受入後の配備で削除対象が残る場合は [APM の手順](../../runtime/skill-harness.md#配備済みファイルを-apm-が-skip-したとき) に従う。
- Nix が選んだ5本の AI CLI を個別に実行し、版を照合した。Codex は一時 HOME で補助コマンドを作成できない旨を警告した。6テンプレートは独立展開して lock と3環境の選択版を確認し、Linux で各言語のコマンドを個別に実行した。LSP の対話操作と ARM 実機は未確認。
- 隔離セッションでは Nixpkgs の `dns-root-data/root.key` の読み取り、daemon のソケット作成、専用ストアのロック取得がそれぞれ別の試行で拒否された。通常の WSL2 端末から `NIX_REMOTE=daemon` で同じ保護付き検証を実行し、5本の AI CLI のパスと版が候補に一致した。`tests/runtime-security.bats` は APM の出力、Node.js の配布物、ローカル CLI の依存関係を含む全7件が成功した。
- 同時に実行した任意の `tests/template-with-env.bats` は1件が失敗し、合わせて8件中7件成功、終了コード1。Go 1.27.5 の3環境の評価、Linux での `devShell`・`with-env`、隔離環境でのテスト用コミットまでは成功した。再起動の確認中に、初回起動と再起動に共通の制限時間（1,800秒）を超えた。残る5言語はこの一括検証では未実行。制限時間は変更せず、通常の全 Bats を優先する。
- コミット前の事前確認では規約違反や要件の漏れは見つからなかった。PR 分割・公開・live 配備は行っていない。
