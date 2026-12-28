# ツール・スキル・言語の更新（2026-12-28）

起点は #782 の `2575050`。[前回の調査](update-tools-skills-20261225.md)で見送った候補とその後の公開版を再確認する。#775〜#782 の変更を保ち、公式 Nix と Vite / OXC の構成を維持する。

## 調査計画

- [更新規約](../conventions.md#言語バージョンの更新)に沿って両 devShell、言語テンプレート、個別 CLI、開発依存、CI を調べる。公開後の待機期間を満たし、既存の動作・権限と互換性を確認できた安定版だけを対象に、固定値、lock、関連テストと現行文書を合わせる。
- [ADR-0045 の Decision、Verification boundary と12月の追記](../adr/0045-separate-llm-agents-and-apm-update-units.md)に従い、llm-agents、APM 本体と通常の配備を分ける。配備差分がある場合は実行ファイル、外部送信、ローカル指示との整合性を確認する。
- [ADR-0042](../adr/0042-mattpocock-managed-set-update-gate.md) の Matt Pocock 全件検証、[ADR-0053](../adr/0053-separate-impeccable-skill-and-engine.md) の Design Hook、[ADR-0082](../adr/0082-extract-local-skills-to-public-repository.md) の公開 plugin を別々に判断する。

## 採用

- リポジトリ直下の開発依存 [TypeScript 7.0.2 → 7.1.2](https://devblogs.microsoft.com/typescript/announcing-typescript-7-1/) は12月17日公開。宣言内の import 属性に対応し、メモリ使用量と処理速度を改善した。`bunfig.toml` の7日間の待機設定で `bun update typescript --ignore-scripts` を実行した。lock の追加は TypeScript 自身の Android arm64 向け任意パッケージだけ。用途はルートの3ファイルの型検査で、汎用 devShell の TypeScript 5.9.3 と typescript-language-server 5.3.0、Bun テンプレートの LSP は変更しない。
- [action-semantic-pull-request 6.1.4 → 6.1.5](https://github.com/amannn/action-semantic-pull-request/compare/v6.1.4...v6.1.5) は `disallowScopes` に空文字列を禁じる規則を指定した場合の `feat()` 判定を修正した。上流のソースと配布 JS の差分を照合した。ここではその設定を使わず、権限も変わらない。[OSV-Scanner Action](https://github.com/google/osv-scanner-action/releases/tag/v2.8.1) は両 workflow とも最新の 2.8.1。

## スキルと配布ツール

- APM の17依存で、Impeccable 以外の12配布元の既定ブランチを照合した。Matt Pocock の `a4351dd`、modern-web-guidance の `f86bda7` など11件は同じ。shadcn は `3f0c4ac` → `42c55c5` だが `skills/shadcn` の Git tree はともに `b43c780`。配備対象の差分はなく、新しい実行ファイル、指示、外部送信もないため lock を維持した。公開 plugin の [0.5.1](https://github.com/treflebonbon/skills/releases/tag/v0.5.1) も最新。
- [Impeccable 4.13.22](https://github.com/pbakaus/impeccable/releases/tag/skill-v4.13.22) と 4.13.21 はベータ版。4.13.2 とエンジン 0.1.36 の組を保ち、次の安定版でテレメトリの無効化と Design Hook を確認する。[Ponytail 5.4.0](https://github.com/DietrichGebert/ponytail/pull/1633) の追加スキルは `gh api` でレビューを投稿・解決するため、個別承認と `gh-review-thread` 指定に抵触する。5.3.3 を継続する。
- [llm-agents の候補](https://github.com/numtide/llm-agents.nix/commit/9380e09375d8979d0f10c3f59be29fc4bc6ce946) の定義は Herdr 0.9.5、code-review-graph 2.4.0.1 で同版。[APM 1.0.2](https://github.com/microsoft/apm/releases/tag/v1.0.2) は収録されたが、拒否ポリシーの適用範囲がサブディレクトリにも広がり、frozen と監査が失敗する条件も変わる。1.0.1 を維持し、別途3環境のキャッシュと依存、隔離配備、Sprites の組み合わせを確認する。

## 言語と Nix

WSL2 の x86_64-linux で Nix のパッケージ版を評価した。言語用の `5845f98` と [nixos-unstable の候補](https://github.com/NixOS/nixpkgs/commit/08188e72276848880a783b2a36619fe3766f3173) を比較し、テンプレートが共有チャンネルから取るものは [nixpkgs-26.05-darwin](https://github.com/NixOS/nixpkgs/commit/505a3d0ea1cff0c36bfe65abd7497257969d9071) を別に確認した。

- [Python 3.14.11](https://www.python.org/downloads/release/python-31411/) は候補に収録された。共通入力を進めると Python 3.14.10 と一緒に Ruff 0.17.4 → 0.17.6、ty 1.1.0 → 1.5.0、[uv 0.13.13 → 0.14.0](https://github.com/astral-sh/uv/releases/tag/0.14.0) も変わる。uv はキャッシュ方式を変更し、同じ出力先が重複する wheel を拒否する。別 PR でこの移行と全テンプレートを検証する。Python 3.15 系は API 削除も伴う。
- [Rust 1.101.0](https://github.com/rust-lang/rust/releases/tag/1.101.0) は rust-overlay `571aca6` に収録されたが、Cargo の既定の取得方法が Git CLI に変わり、従来通った属性指定の一部もエラーになる。1.100.1 を保ち、別途 Clippy と rust-analyzer（言語入力では 2026-12-07 → 2026-12-21）を合わせて確認する。
- Perl はどちらも 5.42.3 と Perl Navigator 0.8.20 で 5.44.0 に未移行。Bun も 1.4.5 のままで、[1.5.0 の収録 PR](https://github.com/NixOS/nixpkgs/pull/605407) は未マージ。Node.js 24 系は 24.24.0、26 系はメジャー更新。Gleam は 1.19.2 で、1.20.0 は RC。
- 新規展開時に共有チャンネルを解決する Go は 1.27.5、Elixir は 1.20.5 と OTP 29.1.3。言語用の両入力で gopls 0.24.0、golangci-lint 2.16.0、Expert 0.2.6 は同じ。OTP 29.2.1 は unstable 側にあるが、テンプレートの取得元は変更しない。
- 汎用 nixpkgs の候補は 1Password CLI 2.34.0 を維持するが、LazyGit 0.61.1 → 0.66.3 に[コミット確定キーの変更](https://github.com/jesseduffield/lazygit/releases/tag/v0.62.0)がある。リポジトリ用の候補も oxfmt 0.68.0 → 0.82.0 に [TOML 等の非互換変更](https://github.com/oxc-project/oxc/releases/tag/oxfmt_v0.81.0)がある。別途、端末のキー設定と部分ステージの復元を検証する。
- 文書変換用の候補は Defuddle 0.19.6 と MarkItDown 0.1.8 のまま。上流の 0.19.13 と 0.1.10 は収録後に PDF を含む変換を再確認する。

## その他の見送り

- [gwq 0.2.2](https://github.com/d-kuro/gwq/releases/tag/v0.2.2) は入れ子の worktree を保護するが、0.2 系は add の出力、remove の終了コード、子環境、競合の集計を変更する。0.1.2 では未信頼ブランチのセットアップを避け、別 PR で優先的に移行する。gh-poi 0.18.8 は [0.18.0 の prune](https://github.com/seachicken/gh-poi/releases/tag/v0.18.0) と[削除対象の拡大](https://github.com/seachicken/gh-poi/pull/187)を含むため、worktree 保全を確認するまで 0.17.2 を維持する。
- cf 1.4.0 は満3日を過ぎたが、[1.2.0](https://github.com/cloudflare/cf/releases/tag/cf%401.2.0) から `tunnels list` の対象と引数が変わる。1.1.0 を維持し、別途コマンドと検査用 schema を照合する。Sprites CLI は[12月2日の manifest](https://sprites.dev/dl/client/2026-12-02/manifest.json)が直接バイナリを指し、0.0.1-rc48 の tarball から取得方法の移行が必要。最新の日付は未確認。
- Flyline 1.11.0、Playwright CLI 0.1.27、Waza 0.42.9 と design.md のタグ 0.5.0 は同版。nvim-treesitter は GitHub Releases に安定版を確認できず、実験用 ts-morph 29 と syn 3 はメジャー更新。
- 開発依存の oxfmt 0.80.0 と oxlint 1.97.0 は維持する。0.84.0 と 1.99.0 は調査時点で公開から7日未満。待機後も前述の整形変更と [oxlint 1.98.0 の引数なしの `--no-ignore` の変更](https://github.com/oxc-project/oxc/releases/tag/oxlint_v1.98.0)が残る。

## 関連検証とレビュー

- 隔離環境で `bunx tsc --noEmit` が更新前後とも成功し、更新後も対象の3ファイルを確認した。frozen install、oxlint、oxfmt、actionlint、ghalint、公式レジストリの検査と関連 Bats 10 件に合格した。追加で試した `oxlint --type-aware` は初回に glob が展開されず、ファイル指定後も任意の実行ファイルがなく未検証。依存の追加は行っていない。
- 規約のレビューでは更新単位ごとに採否を照合し、現行のテストと runtime に更新前の固定値が残っていないことを確認した。要件のレビューでは `origin/main` との差分を依頼に照らし、変更をリポジトリ用の開発依存、CI の固定値とこの調査記録に限定した。いずれも未対応の指摘はない。

## gwq の個別更新

[ADR-0045 の更新単位の分離](../adr/0045-separate-llm-agents-and-apm-update-units.md#decision)に従い、上で見送った gwq だけを別 PR で 0.1.2 から 0.2.2 に更新する。[gwq.nix](../../private_dot_config/nix-devshell/packages/gwq.nix) の版とソース・Go 依存のハッシュを更新した。上流の `go.mod` が Go 1.27.0 以上を要求し、既定の Go 1.26.8 では依存の取得に失敗したため、このパッケージだけ既存の `buildGo127Module` を使う。flake 入力と Git・tmux のラッパーは維持した。

### Nix store の両版で確認した変更

- `add` 後のコピーとコマンド実行は既定ではどちらも無効。メインリポジトリのパスに最初に一致した `repository_settings` の `copy_files` と `setup_commands` が対象になる。従来どおり、作業ディレクトリの `.gwq.toml` は絶対パスと内容のハッシュを信頼済みの場合か、対話で許可した場合にだけユーザー設定と統合する。
- 旧版はコピー先のリンクを通じて worktree 外に書き込むおそれがあり、展開したブランチ名などをそのまま `sh -c` に渡していた。新版は `os.OpenRoot` で書き込みを新しい worktree 内に制限し、ホスト・所有者・リポジトリ・ブランチ名にシェル特殊文字などがあると展開結果が変わるコマンドを見送る。固定コマンドは動き、`Path` はこの文字検査の対象外。未信頼のブランチでセットアップを実行する設定は引き続き避ける。
- `go.mod` に新しいモジュール名はなく、直接依存では lipgloss、doublestar、x/term が更新された。ライセンスは Apache-2.0 のまま。上流コードの差分に新しい外部通信や権限要求は見当たらない。設定したコマンド自体の通信や書き込みは利用者の権限で行われる。

### 移行の確認

- 3 system（x86_64-linux、aarch64-linux、aarch64-darwin）の `default` と `wsl` で `callPackage` から 0.2.2 の出力を評価した。実ビルドは WSL2 の x86_64-linux で行い、Go 1.27.2 での起動と bash・fish・zsh 補完を確認した。
- 隔離 HOME と合成リポジトリで旧版の worktree と設定を引き継ぎ、一覧、コピー、セットアップを確認した。`add` の成功表示にパスと、取得できた場合は起点と短縮 SHA が加わる。シェル連携時は引き続きメッセージを標準エラーへ送り、移動時だけパスを標準出力へ出す。
- `remove` は対象ごとの失敗をまとめて返す。未追跡ファイルで削除できない場合は終了コードが 0 から 1 に変わった。同じリポジトリの子 worktree が残る親は `--force` でも削除を拒み、両方のファイルが残った。`remove --dry-run` は候補を表示するだけで、実行時のこの検査は行わない。`prune --expired` でも親を保護する。
- `exec` などの子プロセスからリポジトリを固定する Git 環境変数を除く。親の `GIT_DIR` を指定しても `exec` 先のブランチを取得できた。`git -c` の設定は維持する。`status` は未解決の全 7 種類を競合に分類し、両側の追加（`AA`）は追加 1 件から競合 1 件に変わった。
- 規約と依頼範囲の両方で差分を確認した。dotfiles に gwq の利用スクリプト、alias、関数、設定、専用テストはなく、呼び出し側の修正はない。配備は別途行う。
