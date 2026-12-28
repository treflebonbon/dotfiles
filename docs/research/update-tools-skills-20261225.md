# ツール・スキル・言語の更新（2026-12-25）

開始点は #773 の `f7bae15`。[前回](update-tools-skills-20261221.md)以降に変更された公式 installer 管理の Claude Code、Codex、Copilot、Antigravity CLI は版選択の対象外とする。Nix の方式と Vite / OXC の役割は維持する。

## 調査計画

- [ADR-0045 の Decision と Verification boundary](../adr/0045-separate-llm-agents-and-apm-update-units.md) に従い、llm-agents の使用中の出力、APM 本体、通常の APM 配備、Impeccable、Matt Pocock を分ける。通常の APM は選択したファイルに変更がある場合に隔離環境で lock を生成し、12 月 24 日の追記に従い `bin/` も照合する。
- [ADR-0042](../adr/0042-mattpocock-managed-set-update-gate.md) の Matt の全件検証、[ADR-0053](../adr/0053-separate-impeccable-skill-and-engine.md) の Design Hook、[ADR-0082](../adr/0082-extract-local-skills-to-public-repository.md) の公開 plugin を個別に確認する。
- [更新規約](../conventions.md#言語バージョンの更新) に従い、両 devShell と言語テンプレートの入力、CLI、開発依存を比較する。採用した固定版と lock、関連するテストと現行文書だけを揃える。メジャー更新、破壊的変更、ライセンス変更、新規外部依存は除外する。

## 互換性と採否

- [gh-poi 0.18.8](https://github.com/seachicken/gh-poi/releases/tag/v0.18.8) は [0.18.0 の worktree prune](https://github.com/seachicken/gh-poi/pull/184) と [サブモジュールのある worktree の削除](https://github.com/seachicken/gh-poi/pull/187)を含む。削除対象が広がるため、Orca の worktree 保全を確認するまでは 0.17.2 を維持する。
- [Bun 1.5.0](https://bun.com/blog/bun-v1.5.0) は bundler の名前空間解決などに破壊的変更があり、[Nixpkgs の更新](https://github.com/NixOS/nixpkgs/pull/605407)も未マージ。両 devShell、Bun テンプレート、bun-types は 1.4.5 を維持する。
- [cf 1.2.0](https://github.com/cloudflare/cf/pull/993) は SSH CA の取得コマンドと返却型が変わり、Tunnels の既存オプションも廃止された。1.3.0 と 1.4.0 は調査時点で公開から満3日未満。既存のコマンドを移行するまで 1.1.0 を維持する。
- [gwq 0.2.0](https://github.com/d-kuro/gwq/pull/140) は add の出力、remove の終了コード、子プロセスの環境を変更する。0.1.2 は信頼できないブランチでのセットアップに問題があるため、該当の利用を避け、互換性を確認する別更新を優先する。
- [oxfmt 0.83.0](https://github.com/oxc-project/oxc/pull/31344) は Astro の整形が変わり、末尾に空行を足した bunfig.toml の検査も失敗した。部分ステージの復元を守るため 0.80.0 を継続する。
- [oxlint 1.98.0](https://github.com/oxc-project/oxc/releases/tag/oxlint_v1.98.0) は引数なしの `--no-ignore` の意味が変わるため、候補を取り下げて 1.97.0 を維持した。調査時点（12 月 24 日 17:45 UTC）で [TypeScript 7.1.2](https://devblogs.microsoft.com/typescript/announcing-typescript-7-1/)（12 月 17 日 21:07 UTC 公開）、oxfmt 0.84.0、oxlint 1.99.0 は bunfig.toml の7日間の待機期間内。TypeScript は待機期間後に再確認する。

## スキルとローカル上書き

- [treflebonbon/skills 0.5.1](https://github.com/treflebonbon/skills/releases/tag/v0.5.1) と [APM 1.0.1](https://github.com/microsoft/apm/releases/tag/v1.0.1) は最新の安定版。APM は隔離 HOME で Nix 出力と実 CLI が一致した。
- Matt Pocock の安定タグは [1.3.2](https://github.com/mattpocock/skills/releases/tag/v1.3.2) のまま。現行の `6634aff` 以後は [domain-modeling の用語の具体化](https://github.com/mattpocock/skills/pull/1642)と[配備外の文書リンク](https://github.com/mattpocock/skills/pull/1643)だけ。管理する27件に追加・削除・改名・`disable-model-invocation` の変化はなく、上書きとの新しい矛盾もない。未リリースのため見送った。次回は ADR-0042 の隔離 lock、frozen、監査、discovery、関連テスト、全 Bats、dry-run を順に通してから通常の lock を再生成する。
- [Ponytail 5.4.0](https://github.com/DietrichGebert/ponytail/pull/1637) の [新しい明示起動スキル](https://github.com/DietrichGebert/ponytail/pull/1633)はレビューの投稿・スレッド照会に `gh api` を指示する。ローカルの個別確認と `gh-review-thread` 指定に抵触する。さらに [webhook へのタスク名送信が既定で無効](https://github.com/DietrichGebert/ponytail/pull/1322)になるため、5.3.3 を維持して別途移行を判断する。上書きの変更は行わない。
- [Impeccable 4.13.20](https://github.com/pbakaus/impeccable/releases/tag/skill-v4.13.20) は GitHub の prerelease 表示がなくても上流の表題と説明ではベータ版。安定版 4.13.2 と対応するエンジン 0.1.36 を維持する。次の安定版で組み合わせと Design Hook を検証する。
- 通常の APM は隔離したディレクトリで 1.0.1 の native lock を生成した。`--frozen --target claude,codex --https --trust-bin` の前後で lock の SHA-256 は不変。`apm audit --ci` は 17 項目に合格した。隔離先には Git remote がなく組織ポリシーの取得は対象外。既存の archify 配下の不可視文字の警告は今回の更新差分に含まれない。
- 配備内容の差分を確認した。[find-skills](https://github.com/vercel-labs/skills/pull/3226) は `6b41c00` → `cf40f6e` で呼び出し条件を明確にし、外部の検索結果を信用せず導入前の確認を求める。[Remotion](https://github.com/remotion-dev/skills/compare/5aa7ec5dea3e3f8dcb97345393b05a4f43648e1a...2d814248b8204fd4ee081ec67a8d334f020a3b88) は `5aa7ec5` → `2d81424` で Studio のマーカーと可変速再生の説明を追加した。変更は Markdown と YAML のみ。新しい実行ファイル、`bin/` の変更、不審な指示、上書きとの新しい矛盾は見つからなかった。
- `verify-apm-deployment.mjs` で依存19件、Claude・Codex 各45件、追加は両方の `remotion-studio/markers.md`、削除なしを確認した。浮動参照の anthropics/skills（pdf と skill-creator）`c82f95b` → `719bc4d`、mizchi/skills `845c301` → `333f641`、shadcn `c666d3c` → `3f0c4ac` は配備内容が同一だった。

## Nix と言語

- 汎用 devShell の nixpkgs-26.05-darwin `259ae4a` は eza、gh、LazyGit、util-linux が変わる。[LazyGit 0.62](https://github.com/jesseduffield/lazygit/releases/tag/v0.62.0) でコミット確定キーが変わるため現状を維持する。リポジトリ用の nixos-unstable `23bf328` も [oxfmt 0.81](https://github.com/oxc-project/oxc/releases/tag/oxfmt_v0.81.0) の TOML・Angular・README 整形の破壊的変更を含むため見送る。
- llm-agents `ba4eb6d` を評価した。使用する Herdr 0.9.5、code-review-graph 2.4.0.1、独立した APM 1.0.1 に版差なし。Sprites CLI は[前回の配布形式の調査](update-tools-skills-20261126.md)のとおり tarball からの切替が必要であり、公式の新しい日付版は今回未確認。
- 言語用の `5845f98` と候補 `23bf328` は[前回の照合](update-tools-skills-20261221.md)と同じ組み合わせ。Node.js 24.24.0、Python 3.14.10、Go 1.27.5、Gleam 1.19.2、Elixir 1.20.5 / OTP 29.2、Perl 5.42.3、Rust 1.100.1 を維持する。[Python 3.14.11](https://github.com/NixOS/nixpkgs/pull/599539) は候補入力に未収録。[Rust 1.101.0](https://github.com/rust-lang/rust/releases/tag/1.101.0) は調査した rust-overlay の更新より後の公開。収録後に lint と LSP を再確認する。Node.js 26 はメジャー更新、[Python 3.15](https://docs.python.org/3.15/whatsnew/3.15.html) は API 削除を含み、どちらも別途移行判断が要る。
- 文書変換に限る `nixpkgs-ai-sources` を `d6524aa` → `23bf328` に更新した。[Defuddle 0.19.3 → 0.19.6](https://github.com/kepano/defuddle/releases/tag/0.19.6) は Markdown のエスケープやリンク処理、YouTube の言語選択を修正する。[MarkItDown 0.1.7 → 0.1.8](https://github.com/microsoft/markitdown/releases/tag/v0.1.8) は文字コードと RSS の処理を改善する。どちらも現行経路で取得できる版を採用し、直接取得への変更は行わない。
- [design.md 0.4.0 → 0.5.0](https://github.com/google-labs-code/design.md/pull/207) はモーション、トークンのグループ、外部参照を扱える。CSS 名の検査と DTCG 出力も修正された。Apache-2.0 と既存の npm 依存を維持したまま source・lock・両ハッシュを更新し、隔離した WSL devShell で `design.md` と `designmd` がともに 0.5.0 を返すことを確認した。

## CI

- [OSV-Scanner Action 2.5.1 → 2.8.1](https://github.com/google/osv-scanner-action/releases/tag/v2.8.1) を PR・全体スキャンの両方に適用した。スキャンが失敗して結果ファイルがない場合に検査を失敗させる。
- [action-semantic-pull-request 6.1.1 → 6.1.4](https://github.com/amannn/action-semantic-pull-request/releases/tag/v6.1.4) は type と scope の照合、エラーメッセージ出力を修正した。参照する Action の種類とワークフロー権限は同じ。

## 関連検証とレビュー

- x86_64-linux、aarch64-linux、aarch64-darwin の両 devShell の `wsl` 出力を比較した。版差は汎用の design.md、Defuddle、MarkItDown の3件だけ。実起動は WSL2 の x86_64-linux で確認した。`actionlint`、`ghalint run`、`apm-runtime.bats` と `nix-devshell.bats` の計40件が通った。
- 規約の確認では、ADR-0045 の更新単位と12月24日の追記に照らし、APM の配備台帳も独立に比較した。既存3,314件の所有者と有効な所有者に変更はなく、共有所有は0件。文書変換用の入力の期待値を lock から取り、Remotion のテストで重複していた revision を1か所にまとめた。
- 要件の確認では、`origin/main` からの差分を今回の制約と上記の採否に照合した。導入経路の変更、新規の外部ツール追加、ライセンス変更はない。見送った候補のための設定変更や実機への反映は含めない。

## 12月28日の Matt Pocock 再評価

12月25日に見送った Matt Pocock を、HTML レポートの Mermaid 設定を直すために単独で再評価する。[ADR-0045](../adr/0045-separate-llm-agents-and-apm-update-units.md) の更新単位に従い、他の依存と Nix は据え置く。[ADR-0042](../adr/0042-mattpocock-managed-set-update-gate.md) の隔離検証を通してから、manifest、lock、現行の説明とテストの期待値を更新する。

[上流の7コミット](https://github.com/mattpocock/skills/compare/6634aff3416b6cd9cc6ac825ab68349096ff35eb...a4351dd7ce7ab86cc94a183efb05abaccbae2470) で `skills/` 配下の変更は3件と README に限られる。`improve-codebase-architecture` は Mermaid の `securityLevel: "loose"` 指定を外す。`domain-modeling` は同じ文脈で意味が重なる一般名詞に対象の名前を添える。`implement` は振る舞いを変える前に `tdd` を呼ぶ。`tdd` 自体の seam 確認は変わらず、[ADR-0019 の決定4](../adr/0019-builder-evaluator-cross-issue-autonomy.md) と現行の省略条件を維持できる。

隔離した WSL 環境で `tests/mattpocock-update-gate.sh` が両配備先の27件と呼び出し規約、関連73件、全 Bats（成功883件、スキップ32件）、chezmoi の dry-run まで通ったため、`a4351dd` を採用した。通常の manifest と受入済み lock から APM 1.0.1 で再生成し、frozen install 前後の SHA-256 は `0fe729ffac54cf26e70ba1c1121a8878a3edeea6d653593dec350a7e9176ca40` で一致した。監査は17項目に合格した。隔離先に Git remote がないため組織ポリシーの取得は対象外。

規約と要件の両面で差分を確認した。検証用の一時固定は採用せず、他の16依存と配備台帳の所有者は変わっていない。`verify-apm-deployment.mjs` は両配備先で各43件を確認し、ファイルの追加・削除は0件。両方で上記3ファイルの内容を確認した。実機への反映はマージ後に行う。

## PR #774 のレビュー対応

MarkItDown の `--help` だけでは PDF 変換の退行を検出できなかった。Nix の定義で PDF や Office 文書の変換用ライブラリが任意依存に移ったため、通常の6件に `optional-dependencies.all` の14件を加えた。起点 `f7bae15` と修正後で、3環境とも直接依存20件の Nix 出力パスがすべて一致し、追加・削除はなかった。

1ページの PDF を旧版 0.1.7 で変換し、同じファイルで修正前の 0.1.8 が `MissingDependencyException` になることを再現した。新しい回帰テストは作業ツリーの devShell が選ぶ CLI をビルドし、変換された本文を確認する。修正後の 0.1.8 で合格した。
