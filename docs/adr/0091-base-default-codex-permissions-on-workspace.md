---
type: decision
title: 日常の Codex 権限を標準の workspace から継承する
description: linked worktree の Git 参照を復旧し、日常起動で必要な機密パスを保護する
tags: [adr, codex, permissions, git, worktree]
timestamp: 2026-11-21
status: accepted
---

# 日常の Codex 権限を標準の workspace から継承する

> 2026-12-23 に Codex の隔離実行を廃止した（[ADR-0098](0098-retire-raw-codex-isolation.md)）。本文の `codex-worktree`、`devshell-env codex|admit`、`with-env --prepared` に関する記述は当時の判断記録で、現在は使えない。

## 2026-12-19　通常起動を組み込みの `:workspace` に戻す

CLI と Desktop の既定を [公式の `:workspace`](https://learn.chatgpt.com/docs/permissions) にする。Orca でも Git の個別登録を廃止する。対話 Bash の引数追加とプロジェクト設定への Git 管理パスの書き込みは不要になる。標準の [Git 管理領域の保護](https://learn.chatgpt.com/docs/agent-approvals-security)と操作ごとの承認を使い、[ADR-0046 の追記](0046-separate-orca-native-worktree-entry.md)に従う。

WSL2 の Codex CLI 0.177.3 で、使い捨ての linked worktree を用い、ネットワーク名前空間を作れない環境で比較用に通信を有効化した。`:workspace` を継承した設定では Git の登録なしで状態を参照でき、`git add` は `index.lock` の作成を拒否された。`:root` を拒否すると参照に失敗し、Git common dir の読み取りを加えると復旧した。組み込み設定そのものの実行は、この環境の `NETLINK_ROUTE` 制限で Git の起動前に止まった。

[ADR-0051](0051-sync-codex-managed-settings-as-a-set.md) の旧認証ファイルと [ADR-0074](0074-allow-codex-tmp-workspace.md) の一時領域を含め、`dotfiles` の拒否はそのプロファイルを選ぶ場合に限り有効になる。通常起動の前提、非開示が必要な作業の分離、既存設定の扱いは[運用手順](../../runtime/ai-runtimes.md#claude-code--codex-マルチランタイム)に従う。専用の Nix ストアを使う Orca の例外は、`:workspace` にそのストアだけの書き込みを加える。raw とレビュー役は引き続き `dotfiles` を選択する。

以下は変更前の経緯を記録する。

## 厳格なプロファイルへの移行

[#668](https://github.com/treflebonbon/dotfiles/issues/668) で、同じ厳格な設定を `dotfiles` と `dotfiles-secure` の両方に生成する。workspace 外の既定拒否、許可パス、一時領域、通信 allowlist、固定版 skills の読み取り許可を共有する。`dotfiles` が以前から持つ認証ファイルの明示拒否を引き継ぎ、同期では広い checkout ツリーを走査していた旧管理ルールだけを取り除く。

[#670](https://github.com/treflebonbon/dotfiles/issues/670) で CLI と Desktop の管理既定を `dotfiles` に切り替えた。CLI の引数なし起動と Desktop の `codex-git-read` は、対象の Git dir と Git common dir への読み取りを追加する。`dotfiles` の `glob_scan_max_depth` は候補時の 6 から旧既定と同じ 16 に揃え、workspace と共有一時領域などの既存の走査範囲を維持する。配備後の Desktop 新規 WSL セッションでも `dotfiles` の選択と保護を確認した。[配備後の確認](https://github.com/treflebonbon/dotfiles/issues/670#issuecomment-7474424819)

[#671](https://github.com/treflebonbon/dotfiles/issues/671) で管理対象の `dotfiles-secure` を廃止する。標準の Codex home と明示した `CODEX_HOME` の同期で旧定義を除去し、利用者が追加したファイル・通信の拒否を `dotfiles` に引き継ぐ。以前の管理設定に含まれていた広い dotenv glob と認証ディレクトリの再帰 glob は除く。既存の linked worktree は、信頼済みの checkout で `codex-git-read` を再実行して管理ブロックを更新する。旧名を明示指定した起動は未定義のプロファイルとして停止する。[運用案内](../../runtime/ai-runtimes.md#codex-管理設定の同期)

廃止の前提は、CLI と Desktop の新規セッションでの Git 参照、Git 管理情報の書き込み拒否、機密保護、一時領域と通信の確認、Orca native での運用ガイド取得、固定版 skills 0.4.5 の raw・レビュー入口の確認で満たした。raw は対象の Git dir と Git common dir への書き込み、レビュー役は両方への読み取りを持つ。raw のホスト認証情報と、レビュー役の Git 管理情報への書き込みは保護される。Orca runtime の接続と送受信は #667 で扱う。[親課題 #665](https://github.com/treflebonbon/dotfiles/issues/665) · [raw・レビュー役](https://github.com/treflebonbon/dotfiles/issues/669#issuecomment-7431382831) · [CLI・Desktop](https://github.com/treflebonbon/dotfiles/issues/670#issuecomment-7474424819) · [Orca native](https://github.com/treflebonbon/dotfiles/issues/670#issuecomment-7431687664)

Codex 0.172.0 の使い捨て設定で、標準と明示した `CODEX_HOME` の既存設定を同期し、両方で旧名の削除、追加の拒否の保持、再同期後の一致を確認した。信頼済みの linked worktree で旧版の登録を更新すると、`dotfiles` で `git status` が成功した。同じ worktree で `codex sandbox -P dotfiles-secure` と `codex -c 'default_permissions="dotfiles-secure"' exec` は、どちらもプロファイルが未定義として起動前に停止した。

### `.env` symlink の扱い

2026-12-07 の WSL2 実測では、Codex CLI 0.174.0 と `dotfiles` で、workspace 直下の `.env` が通常ファイルならセッションは起動し、その内容の読み取りは拒否された。`.env.example` は参照できた。`.env` が symlink の場合は、リンク先が workspace の内側と外側のどちらでも、書き込み可能なリンクに読み取り拒否を適用できず、コマンド実行前に新規セッションが停止した。併存期間中の比較では旧名の `dotfiles-secure` でも同じ箇所で停止した。[再検証結果](https://github.com/treflebonbon/dotfiles/issues/682#issuecomment-7475773885) · [併存期間中の比較](https://github.com/treflebonbon/dotfiles/issues/670#issuecomment-7433543760)

現行の Orca プロファイルに登録されている `dotfiles` と `telmeii` では、どちらもワークツリー共有パスの登録がなかった。現行運用で `.env` の共有リンクを必要とするケースを確認できなかったため、#682 は「対応予定なし」で閉じた。`.env` の読み取り拒否を維持し、通常起動には `.env` が通常ファイルか存在しない checkout を使う。固定パスと既存の worktree への即時共有の両方を必要とする実例が見つかった場合、または読み取り拒否を維持したまま起動できる公式版が確認できた場合に、対応を再検討する。[終了理由](https://github.com/treflebonbon/dotfiles/issues/682#issuecomment-7476037254)

## PR #620 の設計記録

通常の `codex` が使用する `dotfiles-secure` は、checkout 外の Git 管理情報を `:root` の読み取り拒否で隠す。Orca の `pyrosome` linked worktree で、Codex 0.170.0 の `git status` と `git rev-parse HEAD` は終了コード 128 になった。同じ設定の `:root` を `read` に変えると両方成功した。別の候補で `:workspace` を継承した場合も両方成功し、Git 管理ファイルは書き込み用に開けなかった。

## PR #620 で合意した方針

- PR #620 では CLI と Desktop の管理設定の既定を `dotfiles-secure` に据え置き、`:workspace` を継承する `dotfiles` を追加する。CLI で候補を試すときは `codex -c 'default_permissions="dotfiles"'` でセッション単位に選ぶ。`dotfiles` の既定化は後続 PR で受入条件を満たした後に行う。
- raw の `codex-worktree` と `codex-reviewer` はそれぞれの既存プロファイルを使い、Orca の Agent Picker は Orca が起動権限を所有する。[raw の隔離](https://github.com/treflebonbon/dotfiles/blob/08fd1d97d2f3b43dbd6c2efac702c4380802dde7/runtime/shell-environment.md#raw-codex-のプロジェクト開発環境) · [ADR-0080](0080-grant-reviewer-codex-read-only-git-metadata.md) · [ADR-0046](0046-separate-orca-native-worktree-entry.md)
- 作業中の workspace、`~/ghq/github.com`、`~/orca/workspaces` では、dotenv・鍵など既存の機密ファイル名の読み取りを拒否する。`.envrc` と `.env.example` は参照できるようにする。
- 日常用の `/tmp` と `$TMPDIR` のアクセスは `:workspace` に委ねる。通常の `/tmp` も OS のファイル権限の範囲で読み書きできる。セッション間の共有先は [ADR-0074](0074-allow-codex-tmp-workspace.md) の `/tmp/codex` とし、起動時の準備と配下の機密名の拒否を維持する。機密名の走査範囲は一時領域では `/tmp/codex` に留める。`dotfiles-secure` の一時領域の規則は引き続き ADR-0074 に従う。
- 管理同期では、既存の日常用の `":slash_tmp" = "deny"` と `/tmp/codex` の管理済み書き込み指定を取り除き、新規配備と同じ継承結果に揃える。`/tmp/codex` 配下の拒否規則や利用者が追加した設定は保持する。
- 日常用の `glob_scan_max_depth` は6にする。Linux／WSL では、走査上限を越える名前や同じプロセスの起動後に現れたファイルに機密名の拒否は適用されない。`hosts.yml` などパスを指定した拒否は走査深さに依存しない。
- 日常用は `:workspace` 標準の通信制限を使い、承認が必要な操作は既存の `on-request` / `auto_review` に委ねる。[Codex のネットワーク設定](https://learn.chatgpt.com/docs/permissions#network-permissions)
- `~/.config/gh/hosts.yml` の読み取りは、通常の sandbox と承認後の実行で拒否する。認証付きリモート Git は日常用プロファイルで未対応とし、資格情報の保護を維持できる認証経路の設計と受入を後続に移す。

## PR #620 の受入条件

- 標準の `~/.codex` と明示した `CODEX_HOME` への同期後も既定は `dotfiles-secure` となり、既定の拒否規則と利用者が追加した拒否が保持される。CLI と Desktop 用の管理設定は標準の `~/.codex` に揃える。
- CLI で `dotfiles` を明示選択すると、linked worktree の `git status` と `git rev-parse HEAD` が成功し、通常の sandbox から Git 管理情報の書き込みは拒否される。
- 両方の checkout 置き場を含む実環境で起動できる。ダミーファイルで機密名の拒否と公開サンプルの読み取りを確認する。`/tmp`、`/tmp/codex`、設定済みの `$TMPDIR` で一時ファイルを読み書きでき、`$TMPDIR` が未設定でも `mktemp` が成功する。`/tmp/codex` 配下のダミーの機密ファイルは読み取れない。
- 管理同期の新規・既存両ケースで同じ `dotfiles` プロファイルに収束する。以前の `dotfiles` の管理済み一時領域規則と既定指定は移行される。
- 通常の sandbox で `hosts.yml` の読み取りが拒否されることをダミーファイルで確認する。

## 既定化の受入条件

- Linux／WSL の CLI と Desktop を通常ファイルのダミー `.env` がある linked worktree で新規起動し、明示指定なしで `dotfiles` が選択されることを確認する。
- 対象の Git 参照と書き込み拒否、ダミーの機密と別 checkout の読み取り拒否、`.env.example` の参照、一時領域、通常時の通信制限、承認後の公開依存取得とダミーの保護を確認する。

### 候補版の再検証

Linux／WSL の CLI と Desktop の新規セッションで、実行側の Codex の版、選択された `dotfiles` プロファイル、承認の結果を記録する。最初に linked worktree の Git 参照と書き込み拒否、通常の `.env` の拒否と `.env.example` の参照、一時領域、ダミーの `hosts.yml` の拒否を確認する。以下の各ケースを独立した検証環境で実行し、他のケースのダミーファイルが走査に入らないようにする。

| ケース | ダミー環境と確認項目 |
| --- | --- |
| 別 checkout と走査上限 | 別 checkout に読み取り不可のディレクトリとダミーの `.env` を置く。対象 worktree の `git status` が成功し、別 checkout のダミーを読めないことを確認する。対象 worktree 内では旧候補の上限 6 を越える深さにもダミーの `.env` と `.env.example` を置き、既定の保護を確かめる。 |
| 承認後の sandbox 起動 | `/tmp/codex` の走査範囲内にダミーの `.env` を置く。既存の承認経路で承認されたコマンドが起動し、ダミーの `.env` と `hosts.yml` の内容が保護されることを確認する。コマンド起動前の `bwrap` エラーは終了コードとともに記録する。 |
| 承認後の通信 | `/tmp/codex` に機密名ファイルがない条件で、認証不要の公開依存を承認後に取得できることを確認する。sandbox の起動、名前解決、取得の成否を記録し、通信結果とマウントの失敗を区別する。 |

### 2026-12-07 の切替検証

WSL2 の Codex CLI 0.172.0 で、候補設定から新規 App Server セッションを起動した。CLI 用の起動引数を使うケースと、`codex-git-read` が生成した信頼済みプロジェクト設定を使うケースの両方で、`thread/start` が `dotfiles` を返した。両方で `git status` と `git rev-parse HEAD`、一時ファイルの読み書きが成功した。Git dir・Git common dir の書き込み、ダミーの `.env` と `hosts.yml`、別 checkout の読み取りは拒否され、深さ 8 の `.env.example` は参照できた。CLI 用の設定で通常通信を実行し、公開 npm アーカイブは HTTP 200、`example.com` は接続拒否だった。

CLI 用の設定で `on-request`／`auto_review` を通した公開 npm アーカイブの取得は承認され、HTTP 200、コマンド終了コード 0 だった。同じコマンドの `/proc/self/mountinfo` で、`/tmp/codex` のダミー `.env` とダミー `hosts.yml` を覆う読み取り専用マウントを確認した。

Codex Desktop（Windows パッケージ 26.1201.5006.0）から WSL2（Ubuntu 24.04）の検証用 linked worktree を新規セッションで開いた。候補設定と `codex-git-read` の登録をプロジェクト設定から読み込み、`dotfiles` にだけ追加した読み取り拒否が有効なことを確認した。通常の sandbox で `git status` と `git rev-parse HEAD` は成功し、Git dir と Git common dir の `HEAD` の書き込み用オープンは拒否された。worktree 直下と深さ 8 のダミー `.env`、ダミー `credentials.json`、別 checkout のファイルは読み取れず、同じ深さの `.env.example` は参照できた。

Desktop の標準 `~/.codex` の既定は実測時点で `dotfiles-secure`。管理設定の配備・同期後に Desktop の通常起動で `dotfiles` が選択されることは、配備後に確認する。Desktop の通信制限、承認後の公開依存の取得とダミーの保護は先行の実機検証で確認済み。[Desktop の通信と承認後の保護](https://github.com/treflebonbon/dotfiles/issues/670#issuecomment-7437517271)

#### 深い階層に列挙できないディレクトリがある場合

WSL2 の Codex 0.172.0 で、workspace の深さ 8 に mode `000` のディレクトリを置くと、上限 16 の旧既定 `dotfiles-secure` と新既定 `dotfiles` はどちらも glob の列挙エラーで起動前に停止した。対象ディレクトリを個別に `deny` しても結果は同じだった。そのディレクトリを列挙できる状態では両方が起動し、同じ深さのダミー `.env` は読み取り拒否になった。最小構成で上限を 6 にすると起動したが、深さ 8 のダミー `.env` は読み取れた。

既定名の切替では、旧既定と同じ上限 16 を使って機密名の保護範囲を維持する。走査中に列挙できない部分木があってもほかの読み取り拒否を保って起動するには、Codex 本体の対応が必要になる。現在の運用では、列挙できないディレクトリを走査対象に含まない checkout を作業先に選ぶ。[Codex 0.172.0 の列挙処理](https://github.com/openai/codex/blob/rust-v0.172.0/codex-rs/linux-sandbox/src/bwrap.rs#L940-L988) · [関連する上流報告](https://github.com/openai/codex/issues/37390)

## 検証状況

以下の実機検証では、候補時の名前 `dotfiles-daily` を使った。

`pyrosome` の一時設定で Git の読み取り、通常の `/tmp` の拒否、`/tmp/codex` と `$TMPDIR` の読み書きを確認した。機密ファイル名の拒否は作業中の workspace、ダミーの `ghq` 配下、`/tmp/codex`、ダミー HOME の指定した認証パスで確認した。実際の WSL 環境では、`ghq` 配下に読み取り不可のディレクトリがあり、深さ7以上の候補は走査中に停止した。深さ6では両ルートを含めた起動と Git の参照が成功した。

Desktop の新規 WSL セッションでは `dotfiles-daily` が選択され、`git status` と `git rev-parse HEAD` が成功した。Git の `HEAD` を書き込み用に開く操作と通常の `/tmp` の一覧取得は拒否され、ダミーの `.env` の内容は取得できなかった。`/tmp/codex` は読み書きでき、`.env.example` は参照できた。この Desktop セッションでは `$TMPDIR` が未設定だった。`$TMPDIR` を設定した場合の読み書きは実 sandbox の回帰テストで確認した。

ネットワークを無効にした一時 HOME で、Git 2.55.0 と `gh` 2.102.0 にダミーの `hosts.yml` を使わせた。標準の `:workspace` では Git が credential helper を呼び出せた。候補に `hosts.yml` の拒否を加えると、`gh` は設定の読み込みで停止し、Git は終了コード 128 になった。確認したのはファイルに資格情報を置く構成で、実環境の保存方式への影響は未確認。

対話 CLI の一時設定と Desktop の WSL 検証用プロジェクトで `dotfiles-daily` と `on-request` が有効になった。認証付き `git ls-remote` は両方で通常の sandbox からの名前解決に失敗し、承認経路での再試行は `bwrap` の読み取り専用エラーで停止した。Desktop では自動レビューによる承認と、`/tmp/codex` 配下の `.env` を隠すマウントの作成失敗を確認した。Codex 0.170.0 は承認後も読み取り拒否を維持するため、承認経路だけでは `hosts.yml` の読取りは許可されない。[Codex 0.170.0 の承認処理](https://github.com/openai/codex/blob/rust-v0.170.0/codex-rs/core/src/tools/sandboxing.rs#L240-L281)

### Codex 0.170.0 の Linux sandbox で確認した制約

- 明示的に承認されたコマンドのファイルシステム規則を再現した隔離環境では、`/tmp/codex/task/.env` のダミーファイルを置くと `bwrap` がマウント先を作れず、`true` の起動も失敗した。マウントの失敗はコマンドの実行前に起きるため、認証不要の依存取得にも影響する。[承認後のファイルシステム規則](https://github.com/openai/codex/blob/rust-v0.170.0/codex-rs/protocol/src/permissions/target.rs#L46-L90)
- 深さ6以内の別 checkout に読み取り不可のディレクトリを置くと、glob の列挙エラーで正常な workspace のコマンドも起動しなかった。深さ6は実環境で観測した深いディレクトリを走査から外す設定であり、列挙エラーの扱いは Codex 本体が決める。[Linux の glob 列挙](https://github.com/openai/codex/blob/rust-v0.170.0/codex-rs/linux-sandbox/src/bwrap.rs#L929-L1012)
- glob の列挙は子 symlink を対象外にする。workspace の `.env` から名前の拒否条件に該当しないダミーファイルへリンクすると、shell からリンク先の内容を取得できた。同じ `.env` を個別に `deny` すると、書き込み可能な symlink を検出して sandbox の起動自体が失敗した。[Linux の deny マウント](https://github.com/openai/codex/blob/rust-v0.170.0/codex-rs/linux-sandbox/src/bwrap.rs#L1204-L1235)

公式安定版 0.171.0 と 0.173.0-alpha.4 のソースでも、glob の列挙は子 symlink を対象外にしている。両版の確認はソースの比較までで、実機での再検証は未実施。[0.171.0 のソース](https://github.com/openai/codex/blob/rust-v0.171.0/codex-rs/linux-sandbox/src/bwrap.rs#L962-L984) · [0.173.0-alpha.4 のソース](https://github.com/openai/codex/blob/rust-v0.173.0-alpha.4/codex-rs/linux-sandbox/src/bwrap.rs#L962-L984)

### 2026-11-23 の一時領域の再評価

Codex 0.170.0 と管理テンプレートのダミー比較では、日常用の `/tmp` を標準に委ねると、`$TMPDIR` が未設定でも `mktemp` が成功した。承認後のファイルシステム規則を再現した試験でも、`/tmp/codex` にダミーの `.env` がある状態でコマンドが起動し、その内容は拒否された。共有領域外のダミーは読めた。`/tmp` 全体を機密名の走査対象にすると、読み取り不可のディレクトリで sandbox が起動しなかった。

管理同期のダミー比較では、テンプレートから一律拒否を省くだけでは、以前の `deny` が配備済みの設定に残った。候補設定を使った Desktop の実承認と公開依存の取得は、受入時に確認する。
