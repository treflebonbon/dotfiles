---
type: concept
title: AI runtimes
description: nix-devshell の AI ツールと Claude Code / Codex マルチランタイム設定、更新経路
tags: [ai, claude-code, codex, nix, llm-agents]
---

# AI runtimes

## nix-devshell の AI ツール

Nix devShell の主要な AI ツールは `modules/ai.nix` で選ぶ。

- **共有 snapshot**: code-review-graph を `github:numtide/llm-agents.nix` から取得する。code-review-graph は CLI のみ常設し、利用はリポジトリ単位で opt-in とする。
- **公式 installer**: Claude Code、Codex、Copilot CLI、Antigravity CLI は公式の installer で `~/.local/bin` へ導入し、各 CLI の update コマンドで更新する（[ADR-0097](../docs/adr/0097-install-claude-code-with-the-native-installer.md)）。

第三者 skill / plugin は APM、`treflebonbon-skills` は固定版の公式 plugin 同期を使う（→ [skill-harness](skill-harness.md)）。Nix devshell は CLI バイナリと dotfiles 固有の配線を供給する。固定版 pin は `~/.config/nix-devshell/skills-plugin.json` に一つだけ置き、共用 CLI・browser 補助資産は同じ immutable source を使う。移行前 copy の撤去許可には、まず `sync-codex-managed-config --verify-only` で各 managed Codex home の exact current version cache grant と deny を現行 config から照合し、続けて `sync-skills-plugin --verify-only` で current pin、source snapshot、receipt、Claude Code・各 Codex home・Antigravity CLI の現在の inventory と payload を照合する。後者の成功 JSON `source` が検証済み source path であり、receipt の過去成功だけでは current install を証明しない。旧 CLI は既知の baseline と一致する固定 snapshot だけへ fallback する。移行・復旧・適用範囲は [ADR-0082](../docs/adr/0082-extract-local-skills-to-public-repository.md) を参照する。

WSL2 のユーザー devShell（`#wsl`）は、現行の Nix snapshot から Herdr TUI 本体を供給する。App 移行時の独自連携の残存確認は、[切替後の旧 TUI 配備物](#切替後の旧-tui-配備物)を参照する。

## Antigravity CLI で Gemini 4 Neon を使う

Google AI Pro の有料契約、Google AI Ultra、Gemini Enterprise で Gemini 4 Neon を利用できる。新しい CLI セッションで推論強度 `Extra` を指定するには `agy --model gemini-4-neon-xhigh` で起動する。既存のセッションでは `/model` から選択できる。`GEMINI_API_KEY` 接続での Neon 選択は Antigravity CLI 1.5.12 以降で利用できる。[モデル選択](https://antigravity.google/docs/models) · [CLI の変更履歴](https://antigravity.google/docs/changelog?tab=cli)

## WSL2 の Herdr TUI

配備後にグローバル環境キャッシュを更新し、新しい WSL シェルで `command -v herdr` と `herdr --version` を確認してから `herdr` で起動する。TUI の更新は `llm-agents.nix` の固定 snapshot の更新に従う。[キャッシュの更新](shell-environment.md#nix-devshell-グローバル-env-キャッシュ) · [併用方針](../docs/adr/0090-use-herdr-app-and-tui-together.md)

各タスクの worktree は作業を始めた側で管理する。TUI が起動している WSL 環境では、標準の `herdr worktree create` と `herdr worktree open` が使える。作成前に対象 checkout と基点の branch を確認する。App で作成済みの worktree を TUI で使う場合は、既存 checkout の絶対 path を渡す。

```bash
herdr worktree create --cwd /path/to/repo --branch task-example
herdr worktree open --path /path/to/existing-checkout
```

開いたペインで作業ルート・branch・Git common dir を照合する。Codex は対象の linked worktree から実装用の `codex` または読み取り専用の `codex-reviewer` で起動する。必要な環境変数は利用時に明示的に準備する。App に作業を引き継ぐ場合は、App の Open worktree で同じ checkout を開き、そこでエージェントを起動する。

## 切替後の旧 TUI 配備物

TUI で最初に worktree を作る前に、`herdr plugin list --plugin dotfiles.copy-env --json` で旧登録の `plugin_root` と `enabled` を確認し、登録先の `herdr-plugin.toml` の有無を照合する。参照先の manifest が無い環境では、登録を保持したまま環境変数を明示的に準備する。有効な登録と manifest が残る環境では、新しい worktree へ gitignore 済みの `.env` をコピーしうるため、利用前に人が扱いを決める。

受入・merge 後に live source から対象限定の apply と必要な APM frozen 同期を終え、通常環境を再読み込みしてから次を確認する。未 merge の task source から live へ反映しない。

1. `~/.local/bin/herdr-ask`、`~/.claude/skills/herdr`、`~/.agents/skills/herdr` の存在を確認する。dangling symlink も残存として扱う。chezmoi は source から削除したファイルを apply だけでは消さず、`chezmoi diff` が空でも旧コマンドが残る。APM の prune は実際の結果で判断する。
2. 残存する `herdr-ask` は、symlink でない通常ファイルであることを確認し、[ADR-0088 の固定 baseline](../docs/adr/0088-migrate-herdr-tui-to-app.md#切替と復旧) の `private_dot_local/bin/executable_herdr-ask` と内容を照合する。一致した対象・退避先を示して撤去の承認を得た後に、その一件だけを PATH 外の private な退避先へ移す。変更済み・未知・読取不能・symlink は自動で扱わず、path と理由を報告して保留する。
3. APM skill が残る場合も名前だけで削除しない。固定 baseline の配備台帳・hash、現行 APM lock の所有範囲と照合し、既知の旧配備物だけを対象にした撤去案を承認してから、[旧台帳を使う native prune の手順](skill-harness.md#apm-dependency-削除時の-live-配備)に従う。管理外 entry を保持して報告する `verify-apm-deployment.mjs --live` の PASS は、旧 skill の撤去完了を意味しない。
4. 撤去後は上記3パスに通常ファイル・directory・symlink が無いことと、再読み込みした shell の `command -v herdr-ask` が未検出であることを確認する。別の PATH に見つかった場合も対象を広げず報告する。残存や保留があれば切替は未完了と記録し、`~/.herdr` の状態・履歴・既存 worktree は保持する。

一致を確認して承認された旧コマンド一件の退避は、通常 shell から次のように行う。skill の directory や `~/.herdr` をこの操作に追加しない。

```bash
retired_command_backup="$(mktemp -d /tmp/codex/herdr-tui-command.XXXXXX)"
mv -- "$HOME/.local/bin/herdr-ask" "$retired_command_backup/herdr-ask"
```

## Windows Herdr App と WSL2 core

Windows App と local core は[公式ダウンロード](https://herdr.dev/download/)からユーザー単位で導入する。installer は local core がない場合に追加する。WSL2 側の remote core は別 machine として登録する。導入後の正本は App の Help にある同じ版の User Guide と `hc --skill`（core manual）。App の画面・space・terminal 設定は App のユーザープロファイルが所有し、chezmoi には取り込まない。

公式 core は [WSL machine の手順](https://github.com/herdrdev/herdr-core/blob/v0.1.20/docs/machines.md)に沿って Windows の `wsl.exe` 経由で接続できる。接続例は、未使用の machine 名を選んで Windows PowerShell から実行する。この例の distro、Linux user、socket path はこの実機で観測した値なので、別の WSL 環境では `wsl.exe -d <distro> -e sh -c 'id; printf "%s\\n" "$XDG_RUNTIME_DIR"'` などで対象 user と runtime を確認し、remote core が実際に使う socket に合わせる。

```powershell
$hc = Join-Path $env:LOCALAPPDATA 'Programs\herdr-core\hc.exe'
$via = 'wsl.exe -d Ubuntu-24.04 -e sh -c "export HC_SOCKET=/home/ubuntu/.local/run/herdr-core/default.sock PATH=/home/ubuntu/.local/bin:$PATH; exec sh -c \"$0\""'
& $hc machine add --name wsl-ubuntu-24-04 --via $via --install
```

`--via` は SSH ではなく、`wsl.exe` と引数を使う transport である。`--install` は公式 release の core を remote に配置する。既に登録済みなら接続状態を App の machine 一覧か `hc machine ls` で確認し、同名 machine を重ねて追加しない。この環境では素の非 login `wsl.exe -e sh -c` の runtime path が `/run/user/1000`、`PATH` に `~/.local/bin` が含まれず、remote core の socket は `~/.local/run/herdr-core/default.sock` にあったため、machine の transport command で `HC_SOCKET` と `PATH` を補っている。

App の machine を選び、既存 repository を開く。linked worktree も既存 checkout として Open Worktree から選べる。作成と再利用は次の手順に従う。

### App 標準 worktree の作成と再利用

作成前に対象 space の checkout を確認する。App の New worktree は選択した checkout を基点にし、新しい branch はその checkout の HEAD から作られる。App と TUI の既定保存先は、WSL2 上の `~/.herdr/worktrees/<repo>/<branch>` で重なる。同じリポジトリの checkout は同じ Git common dir に登録される。

App で対象 repository の space を右クリックし、New worktree を選んで branch 名を入力する。既存 branch は再作成せず、その branch を checkout する。保存先は repository 名と branch 名から決まり、App のダイアログに個別 path 欄はない。branch が別 checkout で使用中なら Git error で作成が失敗し、保存先 directory が既にあっても App は上書きしない。衝突時は branch・directory・既存ファイルと Git 状態を確認し、強制再作成や自動削除をしない。

TUI で作った linked worktree を再利用するときは、対象 repository の space から Open worktree を選び、一覧の既存 checkout を開く。App に既に表示されている checkout を選ぶと、その表示へ戻る。別の Git worktree を追加したり、path を移動したりしない。保持する checkout に Remove worktree を使わない。

`worktree-gc.sh` の単一 repository 診断は既定では repo-local root を調べる。App worktree と保持した既存 worktree の所有権と既存保護理由を確認するときは、診断対象 `--roots` に対象 repository の `~/.herdr/worktrees/<repo>` を明示して `--diagnose` を実行する。確認は削除を伴わず、保持する worktree に `--apply` を使わない。GC の保護条件と外部 root の扱いは [ADR-0056](../docs/adr/0056-worktree-gc-home-wide-fanout.md) に従い、skill や GC の実装は変更しない。

作成後または既存 checkout を開いた後、App terminal で次を実行し、working root・branch・HEAD・Git metadata・状態を確認する。

```bash
pwd
git rev-parse --show-toplevel
git branch --show-current
git rev-parse HEAD
git rev-parse --git-dir
git rev-parse --git-common-dir
git status --short --branch
command -v bash nix hc claude codex codex-reviewer
```

App の terminal / agent menu はユーザーの login / interactive shell を使うため、この環境では Bash、Nix、`hc`、Claude Code、既存 Codex entry points が解決した。Windows 側の parent `hc run` は別経路で、profile 初期化が必要なら command に `bash -lc` を明示する。例:

```powershell
& $hc run --on wsl-ubuntu-24-04 --cwd /home/ubuntu/orca/workspaces/dotfiles/herdr-app-593 -- bash -lc 'pwd; command -v bash nix hc codex codex-reviewer'
```

#### App terminal からの Codex 起動

App menu の通常 Codex 起動を使わず、接続先 WSL の validated linked worktree を terminal として開き、`pwd` と `git rev-parse --show-toplevel` で root を確かめてから既存 entry point を使う。実装役は `codex`、読み取り専用レビュー役は `codex-reviewer`。どちらも Herdr core の terminal に接続するため `--no-daemon` を渡す。

```bash
# App が開いた linked worktree の terminal で、役割ごとに別 terminal から実行する。
codex --no-daemon
codex-reviewer --no-daemon
```

`codex` は通常の権限で動き、秘密値を隔離しない（[ADR-0098](../docs/adr/0098-retire-raw-codex-isolation.md)）。`codex-reviewer` は対象 worktree の Git dir と common dir を read-only で Codex に加える既存経路で、公開情報のレビューに限って使う（[ADR-0080](../docs/adr/0080-grant-reviewer-codex-read-only-git-metadata.md)）。

親からのレビュー依頼は Windows 側の標準 `hc run` を使い、`--cwd` に同じ validated linked worktree を指定する。WSL の通常 terminal と異なり `hc run` は login shell を自動で通さない場合があるため、`bash -lc` で `hc` と entry point が解決することを確認する。App の表示に出ていない core-only terminal は、Windows App の標準 CLI `herdr-app do terminal.peek --terminal <machine>/<terminal>` で表示する。実機例は `herdr-app do terminal.peek --terminal wsl-ubuntu-24-04/t1c`。App 設定や terminal layout は変更せず、terminal identity と process を照合する。

`hc run` は Windows の公式 CLI `$hc` から次のように起動できる。`--cwd` には検証済み linked worktree の絶対 path を指定し、出力された terminal address（例: `wsl-ubuntu-24-04/t7`）を以降の操作に使う。

```powershell
$worktree = '/home/ubuntu/orca/workspaces/dotfiles/<validated-linked-worktree>'
& $hc run --bg --on wsl-ubuntu-24-04 --cwd $worktree -- bash -lc 'codex-reviewer --no-daemon'
```

`HERDR_ENV=1` は旧 TUI `herdr` skill が pane 操作の前に確認する条件であり、Windows App / core の標準 `hc` 経路の条件ではない。この App 経路のために設定・偽装しない。

#595 の任意 command 起動では、`hc run -- bash -lc '<command>' MARKER` の末尾 `MARKER` が Bash の `$0` になり、`argc=0` だった。`hc get` でも argv に `MARKER` はあったが `template:null` で `first_message` はなく、Codex の依頼 prompt に届かなかった。任意 command の末尾引数を task 配送として扱わない。起動した process argv と `first_message.sent`（表示される場合）を確認し、未配送なら terminal の状態・画面を `hc get` / `hc read` で確かめてから親の `$hc send` で一度だけ依頼する。例:

```powershell
$terminal = 'wsl-ubuntu-24-04/t7'
& $hc get $terminal
& $hc read --lines 100 $terminal
& $hc send $terminal '<公開のレビュー依頼と一意な marker>'
& $hc wait $terminal
& $hc get $terminal
& $hc read --lines 100 $terminal
```

配送失敗後に盲目的に再送しない。`hc wait` の `message`・`timeout`・終了 status を区別する。`message` は親への新しい入力であり `hc read` から取る出力ではない。`timeout` は確認時点の通知なので、必要なら `hc wait` を続ける。今回の依頼に対応する出力を `hc read` で確認し、起動直後の `idle` / `done` や待機の終了だけでは回答完了としない。`hc read` が `incomplete` と示した場合は成功扱いせず、`blocked` の terminal へ強制入力しない。

Claude Code は対象 App terminal の空の prompt から `claude` を実行する。対話画面が開くことを確かめ、モデル接続を opt-in していない場合は task text を送らない。資格情報の値を確認・表示する必要はない。

App を閉じても terminal を保持するのは remote core であり、App window を閉じる前に terminal の address・space・working root を記録する。App を再度開き、machine に接続して同じ terminal が残っていることを確認する。core / WSL を停止すると terminal 内の process も終了するため、再接続確認では App だけを閉じる。既存 TUI の供給・設定・データはこの App の設定から移行・変更しない。App と core の更新はそれぞれの公式配布経路を使い、ソース build や独自の chezmoi 設定同期を追加しない。

### App と core の更新・失敗時の復旧

更新対象は Windows の App、Windows local core、WSL2 remote core の3つに分ける。App の「Settings → Updates」と同版 User Guide を各操作の正本にする。App installer は `%LOCALAPPDATA%\Programs\herdr-app` を PATH に加え、core installer は `%LOCALAPPDATA%\Programs\herdr-core` に `hc.exe` を置く。PowerShell では接続例と同じく `$hc = Join-Path $env:LOCALAPPDATA 'Programs\herdr-core\hc.exe'` を設定する。App 0.1.15 は更新を取得して SHA-256 を検証し、再起動時に適用する。App 更新後の初回起動では、App が所有する同じ generation の Windows local core も更新される。App が package manager 管理と認識した core は自動更新しない。App を更新しただけで WSL2 remote core も更新済みとは扱わない（[App の install/update](https://github.com/herdrdev/herdr-app/blob/v0.1.15/README.md#install)、[App security/update の説明](https://github.com/herdrdev/herdr-app/blob/v0.1.15/docs/security.md)、[Core の Windows install/update](https://github.com/herdrdev/herdr-core/blob/v0.1.20/distribution/install.ps1)、[core machine guide](https://github.com/herdrdev/herdr-core/blob/v0.1.20/docs/machines.md)）。

| 対象 | 更新操作 | 版の確認 | 失敗時 |
| --- | --- | --- | --- |
| Windows App | App の「Settings → Updates」で確認し、SHA-256 検証後に App を再起動する。 | App の Help → About と Updates の表示を記録する。 | download / checksum error を Updates で確認し、接続を直して「Check now」で再試行する。接続確認の失敗は更新確認に失敗した旨が表示され、最新状態とは誤表示されない。自動更新確認は失敗後30分で再試行される。新しい版へ切り替わるのは検証後なので、失敗時は現在の App を維持する。起動できない場合は公式 Windows installer から修復する。 |
| Windows local core | App 更新後の初回起動で、App 所有の core が同じ generation の公式版へ更新される。必要なら PowerShell で `hc.exe update` を実行する。 | App の Updates と `hc.exe --version` を照合する。 | App の Updates に表示される core の失敗状態を確認し、接続を直して「Check now」で再試行する。Updates に package manager 管理と表示された場合は App から更新せず、その所有者の手順に従う。 |
| WSL2 remote core | Windows PowerShell から `hc.exe machine update <machine>` を実行する。remote machine の core を更新して再接続する。 | `hc.exe machine ls` の last observed version を確認し、必要なら `hc.exe exec --on <machine> -- hc --version` でも照合する。 | `machine ls` の接続状態・last error を読み、認証切れなら `hc.exe machine login <machine>`、transport・socket が不正なら登録時の `--via` を確認してから再試行する。machine を削除・再登録せず、失敗した更新の版を成功扱いしない。 |

App の更新と WSL remote core の更新を同じ変更扱いにせず、それぞれの前後の版を記録する。core の更新では既存 terminal を維持する仕様だが、App / Windows / WSL の再起動をまたぐ agent 継続は保証しない。更新に失敗した場合は同じ machine と既存データを保持し、原因と最後に確認できた版を記録する。TUI の設定・履歴・worktree は App の更新・復旧操作から変更しない。

App への移行直後から旧 TUI 構成一式を復旧した検証は、移行時の ADR に記録している。[ADR-0088 の復旧節](../docs/adr/0088-migrate-herdr-tui-to-app.md#切替と復旧)

## Claude Code / Codex マルチランタイム

workflow パイプライン（mattpocock skills）は Claude Code の Skill tool 前提だが、汎用コーディングは Codex でも行える二刀流を維持する。

- **Claude**: `private_dot_claude/settings.json.tmpl` → `~/.claude/settings.json`。`language: japanese`、`effortLevel: high`、`permissions.defaultMode: auto`、`permissions.blockReadsOutsideWorkingDirectories: false`（[ADR-0055](../docs/adr/0055-disable-block-reads-outside-working-directories.md) で無効化、credential 系 `deny` パターン拡充と引き換え）、`model: sonnet` + `advisorModel: opus`（experimental advisor tool、下記参照）、deny ルール群、`enabledPlugins`（LSP / codex / security-guidance / ponytail）。working directory 外の read はもう拒否しない。共通知識の `~/runtime`、background job state の `~/.claude/jobs`、cross-project memory の `~/.claude/projects`、immutable な `/nix/store`、ghq 管理下の repo checkout `~/ghq/github.com`、nix devShell の静的 TMPDIR base `~/.cache/nix-devshell-tmp` は `additionalDirectories` のまま維持し、Auto mode の初回確認プロンプトを省略する。`~/runtime` は `Edit(~/runtime/**)` deny で read-only に保ち、validated task worktree からの更新経路を迂回させない。`~/ghq/github.com` は実装対象の repository 自身（`EnterWorktree` が作る worktree を含む）の置き場でもあるため同じ Edit-deny は適用せず、書込み抑止は validated task worktree を経由してしか実装しないという運用契約だけに委ねる（issue #250、[ADR-0048 の 2026-09-08 追記](../docs/adr/0048-extend-additional-directories-with-edit-deny-readonly.md)）。`~/.claude/projects` と `~/.cache/nix-devshell-tmp` は書込みが必要（前者は memory システム、後者は background task output や PR 本文の一時ファイル）なため read-only にしない。追加・除外の判断根拠は [ADR-0048](../docs/adr/0048-extend-additional-directories-with-edit-deny-readonly.md) / [ADR-0054](../docs/adr/0054-stabilize-nix-shell-tmpdir-base.md) を参照する。permission Auto mode は user settings が所有するため、package launcher alias を介さず `claude` を直接起動する。既存 `PreToolUse` に加え、quiet な Impeccable Design Hook を user-global の `PostToolUse`（per-edit、timeout 5s）と `Stop`（deep pass、matcher なし・timeout 30s）として持つ。個人・端末差分は `~/.claude/settings.local.json`（管理外）。
- **Codex**: `private_dot_config/codex/`（config.toml / rules / AGENTS.md / hooks.json / environments）を `run_onchange_after_codex-managed-sync.sh.tmpl` が `~/.config/codex/` 経由で `~/.codex/`（`$CODEX_HOME`）へマージ配置する。既定モデルは `gpt-6.3-astra` / `high`、subagent は `gpt-6-luna` / `xhigh` とする。推論強度の運用は下記「Codex の推論強度と試行」に従う。experimental context management は opt-in しない。managed `hooks.json` は共有ハブの Impeccable runtime を quiet な `PostToolUse` と `Stop` で呼ぶ（Claude と同じ二層）。4.1.2で導入したruntimeは `turn_id` で Codex を判別し、Stop finding を top-level `decision` / `reason` で返すため、managed command は追加変換せず fail-open で pass-through する。宣言的設定のみ管理しローカル state は保全する。**Codex の hook は entry 単位で trust が要る** — `config.toml` の `[hooks.state]` に `"<hooks.json path>:<event>:<idx>:<idx>"` をキーとして `trusted_hash` が積まれ、未登録の entry は "New hook - review required" として初回に承認を求められる。よって `hooks.json` に event を足した回は、Codex 側で一度承認するまでその hook は走らない。
- **グローバル指示** — Claude Code は `private_dot_claude/CLAUDE.md` → `~/.claude/CLAUDE.md`、Codex は `private_dot_config/codex/AGENTS.md` → `$CODEX_HOME/AGENTS.md`、Gemini は `private_dot_gemini/AGENTS.md`。dotfiles repo 直下の `CLAUDE.md` / `AGENTS.md` は repo 編集用で home へは配備しない（[ADR-0078](../docs/adr/0078-keep-repo-instructions-out-of-home.md)）。

CLI・Desktop の管理既定は公式の [`:workspace`](https://learn.chatgpt.com/docs/permissions)。通常の CLI・Desktop・Orca では、linked worktree の Git 管理領域を個別に登録しない。対話 Bash は `codex` をそのまま起動し、Orca の setup は Git の権限設定を書き込まない。Git の書き込みは[コマンドごとの承認と復旧手順](skill-harness.md#worktree-の開始と復旧)に従う。固定版の `codex-reviewer` は通常の既定に依存せず、厳格な `dotfiles` を明示選択する。

`sync-codex-managed-config` は標準と明示した `CODEX_HOME` の管理対象から `dotfiles-secure` を除去し、追加されていた拒否を `dotfiles` に移す。起動引数で旧名を指定している場合は `dotfiles` に更新する。旧名は同期後の管理設定では未定義となり、指定すると起動が停止する。

**切り替え前の確認**　`:workspace` は作業領域と一時領域に書き込める。通常の OS 権限で読める別 checkout、HOME の認証ファイル、作業中の `.env`、鍵、他の一時ファイルが見える可能性がある。`dotfiles` にある個別拒否・利用者が追加した拒否・通信許可リストは通常起動に引き継がれない。通常起動は信頼できるコードと、読まれてよいファイルだけを含む環境に限る。秘密を見せたくない場合は `codex -c 'default_permissions="dotfiles"'` で起動する（限界は [ADR-0098](../docs/adr/0098-retire-raw-codex-isolation.md)）。レビュー役の Git 読み取り制限だけでは同じ保証は得られない。

既存の worktree にある `.codex/config.toml` は自動で削除しない。旧 `codex-git-read` の管理ブロックは `dotfiles` 専用で、通常の既定には適用されない。解除する場合は旧コマンドの配備中に、登録した worktree で `codex-git-read --remove` を実行する。既存の権限や Nix 設定を含むファイル全体の削除は不要。

Linux／WSL2 の `dotfiles` では、設定生成時に Orca の管理ランチャー `~/.orca/cli/bin/orca` と、それが参照する CLI エントリと同梱 Node を個別に読み取り許可する。Orca のサーバー更新で参照先が変わった場合は、live source から `~/.config/codex/config.toml` を再生成し、[Codex の管理設定を同期](#codex-管理設定の同期)してから Codex セッションを起動し直す。同期は旧版の CLI エントリと Node に対する `~/` 表記の読み取り許可を取り除く。個別に追加する許可には絶対パスを使う。

Orca のネイティブチャットでは、入力欄の権限ピッカーでセッションのモードを確認できる。Codex ターミナルで起動時から権限設定を表示するには、Codex の `/statusline` で `permissions` と `approval-mode` を追加する。権限プロファイルまたはサンドボックスと、承認モードがステータスラインに出る。`[tui]` は Codex の利用者設定として保存する。[Orca のネイティブチャット](https://orca.dev/docs/agents/native-chat)

標準の Orca worktree ディレクトリ（`~/orca/workspaces/`）配下で Codex を開くか再開すると、信頼済みの開始フックが最初のターンで発火する。フックは Codex の `/hooks` で確認する。Codex 0.172 時点（0.175 では未確認）の `permission_mode` は承認ポリシー由来で、`bypassPermissions` は承認要求なしを表す。Codex は通常のシェルツールで Git の状態と Nix のストア情報を取得し、承認モードと結果を報告する。Git の参照に成功したら、worktree 固有の Git dir と common dir の両方で書き込み・検索権限を調べる。試し書きや認証情報の参照は行わない。書き込み不可・判定不能でも Git と Nix の情報取得に成功すれば終了コードは 0 になる。この判定は起動時の権限に限り、個別承認後の成否は実行結果で確認する。コミット・保護付き検証・GitHub 公開の条件は[実装に着手するとき](skill-harness.md#worktree-の開始と復旧)に確認する。

`NIX_REMOTE` がローカルストアを指す場合はそのストアを検査し、daemon は対象外と表示する。ローカルストアを指定していない場合は daemon への接続を検査する。WSL2 のネットワークプロキシ付きサンドボックスでは、ホストにソケットのファイルが存在していても Unix ソケットの作成が拒否される。同じセッションから `codex-startup-check --check` で再確認できる。[Codex 0.172 のフック実装](https://github.com/openai/codex/blob/rust-v0.172.0/codex-rs/core/src/hook_runtime.rs#L1079-L1086) · [Codex の Linux サンドボックス](https://openai.com/index/inside-the-codex-sandbox/)

Linux／WSL2 の dotfiles では、実行ホストに本人所有で mode `700` の `~/.local/share/nix/codex-dotfiles` を用意し、`nix store info --store "local?root=$HOME/.local/share/nix/codex-dotfiles"` で一度初期化する。Orca の `Command source & orca.yaml` で YAML の setup を有効にすると、Python 3.11 以降の setup が新規 worktree の Git 管理外の `.codex/config.toml` に、`[shell_environment_policy.set]` の `NIX_REMOTE` を設定する。ストアは自動作成しない。ホストまたは worktree の `NIX_REMOTE` の明示指定を優先する。別ストアを指定する場合は Orca のプロジェクト環境変数として登録でき、必要な権限もそのストアに合わせて管理する。

初期化済みの専用ストアを選んだ場合、setup は `:workspace` を継承する `orca-nix` と `[sandbox_workspace_write].writable_roots` の両方に専用ストアだけを追加する。Orca Auto が `workspace-write` を明示すると、Codex は後者を使う。既存の書き込み先を保ち、通信や Git の書き込み許可は追加しない。別の `default_permissions` を選んだプロジェクトではどちらの許可も追加しない。

専用ストアの情報取得に失敗し、DB のあるファイルシステムが読み取り専用なら、起動確認に新規セッションの案内が出る。設定変更前の会話を再開すると、Orca の再起動後も Codex が以前の権限を復元することがある。同じ worktree で新しい Codex チャットを開き、起動確認の結果を比べる。新規チャットでも失敗する場合は、worktree の信頼設定、専用ストアの書き込み許可、ホスト側のマウント状態を確認する。

既存の dotfiles worktree ではルートで `python3 -I scripts/setup-orca-nix.py` を再実行できる。設定を安全に編集できない場合は更新前に停止する。別ストアへ切り替えても、手動設定と区別できない既存の許可は残る。専用ストアを使わなくなったら、`orca-nix` と `writable_roots` の両方を確認する。信頼済みの worktree で新しい Codex セッションを開始し、専用ストア利用時は `Nix ローカルストア 情報取得 成功` と `nix develop .#default --command true` の結果を確認する。[Orca の環境変数](https://api.onorca.dev/docs/model/secrets-and-environment) · [Orca の setup](https://api.onorca.dev/docs/model/orca-yaml)

`dotfiles` は workspace 外の既定拒否と通信 allowlist を適用する。`dotfiles` は `~/.config/gh/hosts.yml` と管理対象 Codex home の認証ファイルの明示拒否も引き継ぐ。

Linux／WSL で `dotfiles` を選ぶ場合は、workspace 直下の `.env` が通常ファイルか存在しない checkout を使う。Codex CLI 0.174.0 では、workspace 直下の `.env` が symlink の場合、リンク先が workspace の内側と外側のどちらでも、読み取り拒否を適用できず起動が止まる。現行の Orca プロファイルでは `dotfiles` と `telmeii` に共有パスの登録がなく、共有リンクが必要な実例を確認できなかったため、#682 は「対応予定なし」で閉じた。[終了理由](https://github.com/treflebonbon/dotfiles/issues/682#issuecomment-7476037254) · [ADR-0091 の判断と再検討条件](../docs/adr/0091-base-default-codex-permissions-on-workspace.md#env-symlink-の扱い)

Orca の共有パスを確認するには、対象のプロファイルで **設定 → リポジトリ名 → Worktrees & files → ワークツリー共有パス** を開く。対象リポジトリごとに登録済みのパスを控え、一覧が空なら「設定なし」と記録する。`.env` の登録有無は一覧のパス名だけで確認する。[Orca の共有とコピーの仕様](https://github.com/stablyai/orca/blob/main/docs/site/content/docs/model/orca-yaml.mdx#sharing-versus-copying-ignored-paths)

セッション間で共有する一時ファイルは `/tmp/codex` に置く。`SessionStart` hook が所有者と種類を確認し、mode 700 で準備する。配備後は新しい hook の信頼確認が必要で、未信頼なら準備は実行されない。`mktemp -d /tmp/codex/<task>.XXXXXX` で作業ごとに分ける。`dotfiles` で共有領域とセッションの `$TMPDIR` を利用でき、通常の `/tmp` には拒否を適用する。この拒否と共有領域の機密ファイル名の保護は `dotfiles` に限る。Linux では sandbox 起動時に設定された深さまで走査した既存の名前が対象になる。[ADR-0074](../docs/adr/0074-allow-codex-tmp-workspace.md) · [ADR-0091](../docs/adr/0091-base-default-codex-permissions-on-workspace.md)

### Codex の推論強度と試行

親は通常作業・設計・レビューで `gpt-6.3-astra/high`、子は限定的なレビューを含め `gpt-6-luna/xhigh` を使う。親の既定値の根拠は [ADR-0045](../docs/adr/0045-separate-llm-agents-and-apm-update-units.md) を参照する。実効設定が不明な場合の扱いは、配備先 `~/.config/codex/AGENTS.md` の「Codex reasoning effort」を参照する。リポジトリ内では [管理ソース](../private_dot_config/codex/AGENTS.md#codex-reasoning-effort) が正本であり、切替は人間が行う。モデルを自動変更する仕組みは追加しない。

2026-09-11 に `gpt-6-astra` の `medium` / `xhigh` 比較として速度改善の試行を計画したが、5件の記録は一度も実施されないまま、[ADR-0065](../docs/adr/0065-adopt-gpt-6-sol-and-luna-as-managed-models.md) で既定モデル自体を `gpt-6-astra` から `gpt-6-sol` へ切り替えたため前提が失効した（`medium` はもはや候補設定ではなく、この trial の rollback 条件も成立しない）。旧既定の採否根拠は ADR-0065、`gpt-6.1-sol` の採用根拠は ADR-0070、旧既定の `gpt-6.2-sol` と役割分担の選択は [2026-11-18 の更新記録](../docs/research/update-tools-skills-20261118.md)を参照する。

### GPT-6.3 Astra の利用条件

2026-12-14 のユーザー指定で GPT-6.3 Astra を管理既定とした。ChatGPT 認証で使うには Codex CLI 0.177.1 以上とアカウントのモデル利用権が必要。既存の対話セッションでは `/model` で GPT-6.3 Astra を選択できる。[OpenAI の利用条件](https://help.openai.com/en/articles/20001275-chatgpt-work-and-codex) · [更新記録](../docs/research/update-tools-skills-20261214.md)

### GPT-6.1 Terra の選択

GPT-6.1 Terra を使う場合は `codex -m gpt-6.1-terra` で起動する。既存の対話 session では `/model` から選択する。2026-10-28 の Tool Snapshot は、Terra を bundled catalog に含む Codex 0.165.0 を採用する。候補版・検証範囲は [更新記録](../docs/research/tool-snapshot-terra-20261028.md)を参照する。

### Codex 管理設定の同期

同期先は絶対パスへ正規化し、末尾の `/` や symlink で同じ HOME を指す指定を重複排除する。同じ管理ソースからの同期は `.managed-sync.lock` で直列化する。このロックを共有しない外部アプリケーションとの同時保存は防げないため、外部の設定保存を完了してから同期を実行する。config.toml は適用時にも再読込みしてマージし、そのマージ前後で変更を検出した場合は上書きせず非0終了する。ただし最後の内容比較と `os.replace` の間に外部保存が入る狭い競合窓は残る。競合を検出した場合は、外部保存を終えてから同期を再実行する。

`sync-codex-managed-config` は引数なしで5種類をまとめて同期する。初回配備でも AI CLI を解決できるよう、同期前に既存のユーザー環境キャッシュを読み込む。配備先は `~/.codex` と明示された `CODEX_HOME`。WSL の CLI と Desktop は標準の `~/.codex` を使用し、旧 `~/.codex-app` は明示指定した場合に同期する。config.toml は managed 値を優先してマージし、project trust やローカル state を保持する。他4種類は管理ファイルで置換する。`rules/default.rules` に利用者が追加した allow は置換で消える。

`hooks.json` は置換のとき、Orca が登録したグループのうち[イベント別の許可リスト](../private_dot_config/codex/orca-hooks.json)と一致するものを、元の位置に残す。Codex の信頼記録（`[hooks.state]`）はグループの位置が鍵のため、順序を変えない。照合はコマンド中の HOME を `<HOME>` に置き換えたグループ全体の SHA-256 で行う。一致しないグループのどこかに `orca`（大小無視）が含まれる場合、または `orca` を含む `hooks.json` が読めない場合は非0終了する。元の位置に置けなくなる場合（Orca より前の実機独自グループが置換で消える場合など）も同じ。事前検証で見つかればどのファイルも置換しない。同期の途中で Orca が登録し直した場合は `hooks.json` を置換せず停止し、先に反映した分は残る。Orca と無関係な実機だけの hook は置換で消える。以前の「置換で Orca の hook も消える」という観測（2026-10-23・2026-12-07）は、この照合の追加で陳腐化したため記載を外した。

Orca の更新で停止したら、エラーに表示された `hooks.json` の該当イベントのグループ全体を確認し、Orca の変更と確認できたイベントだけ許可リストを更新し、`~/.config/codex/orca-hooks.json` へ配備してから同期を再実行する。値は、確認した Orca のグループの添字（0 始まり）を指定して次で得る（出力は hash だけ）。実機のコマンドはリポジトリに保存しない。

```bash
jq '.hooks.<Event>[<index>]' '<エラーに表示された hooks.json>' | python3 -I -c '
import hashlib, json, os, sys
group = json.load(sys.stdin)
for hook in group["hooks"]:
    if isinstance(hook.get("command"), str):
        hook["command"] = hook["command"].replace(os.environ["HOME"], "<HOME>")
print(hashlib.sha256(json.dumps(group, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest())'
```

管理ソースまたは同期処理が変わったときに chezmoi の `run_onchange_after_codex-managed-sync.sh.tmpl` が実行する。配備先の手編集や `CODEX_HOME` の変更だけでは再実行されないため、修復・新しい配備先への同期は `sync-codex-managed-config` を明示実行する。公開 Agent Skills の旧配備撤去では live source の after hook を明示実行する。この hook 自身が mutating 同期成功後に `sync-codex-managed-config --verify-only` → `sync-skills-plugin --verify-only` → `legacy_skills retire-known-skills` の順に処理する。path 指定 apply は hook を起動しないため、対象 path の apply 後に hook を render / execute する（手順は [Architecture](../docs/architecture.md#公開-agent-skills-plugin)）。単独の `sync-codex-managed-config` では旧配備を撤去しない。

**手動配備時の hook 確認**

1. 同期直前に、対象の Codex home と作業ディレクトリで `/hooks` または Codex App Server の `hooks/list` を使い、hook の登録元・イベント・有効状態・信頼状態を控える。比較用に `config.toml` の `[hooks.state]` を手元に控える。Orca が hook を登録している場合は、復旧用に `~/.codex/hooks.json` を権限 `0600` のファイルへ退避する。
2. 同期直後に、同じ Codex home と作業ディレクトリで再確認する。`config.toml` の `[hooks.state]` も前後で比較し、報告には変更箇所の名前と状態を残す。hook の本文・引数やハッシュ値は手元の比較に留める。
3. Orca の登録が消えた場合は、管理 hook の更新を保ったまま、退避した定義から Orca の登録を復旧して確認する。`modified` または未信頼の hook は、ユーザーが内容を確認して信頼を判断する。[Codex の hook 確認手順](https://learn.chatgpt.com/docs/hooks#review-and-trust-hooks)

全配備先の出力生成と事前検証が成功してから、ファイルごとに原子的に置換する。失敗時は診断の `prepare` / `apply` と対象パスを確認する。`prepare` の失敗では既存ファイルを置換しない。`apply` 中の障害では成功済みの更新が残るため、原因修正後にコマンドを再実行して揃える。chezmoi 経由の失敗は次回 apply でも再試行する（[ADR-0051](../docs/adr/0051-sync-codex-managed-settings-as-a-set.md)）。

MCP サーバーは `.mcp.json` / `private_dot_mcp.json` で設定（context7 / serena）。

## リポジトリ単位の code-review-graph opt-in

`code-review-graph` の CLI は user devShell へ常設するが、graph build、MCP、hook、daemon は常設しない。上流の `code-review-graph install` は user-global の Codex config / hooks と repository の git hook を直接変更するため実行しない。

まず対象 repository で CLI だけを使い、既存の `rg` / Serena / `code-review` と同じ review task を比較する。

```bash
code-review-graph build
code-review-graph status
code-review-graph detect-changes --brief
```

次を満たす repository だけ利用可とする。

- 対応言語の source が数百 file 以上あり、multi-hop の変更影響や関連 test を繰り返し調べる。
- impacted files / tests の precision・recall が既存手段より改善し、false positive と graph 更新コストを含めても効果が再現する。
- repository 由来データを外部へ送らない stdio / local-only 運用で足りる。

小規模、one-shot review、`*.tmpl` 中心、dynamic dispatch / metaprogramming 中心、または試行で test mapping が改善しない repository は利用不可とする。この dotfiles 自体は `*.tmpl` の解析漏れと related-test の false positive を実測したため、CLI の配備元ではあるが利用対象にはしない。

採用する repository では、まず `code-review-graph build` で repository ごとの DB を作る。worktree 間で DB を共有せず、各 worktree で build / update する。MCP が必要なら read-only tool だけを project config に宣言する。Codex は信頼済み project の `.codex/config.toml` を読むため（[公式 MCP 設定](https://learn.chatgpt.com/docs/extend/mcp.md)）、次を repository に置く。

```toml
[mcp_servers.code-review-graph]
command = "code-review-graph"
args = [
  "serve",
  "--tools",
  "list_graph_stats_tool,query_graph_tool,get_impact_radius_tool,detect_changes_tool,get_review_context_tool",
]
enabled_tools = [
  "list_graph_stats_tool",
  "query_graph_tool",
  "get_impact_radius_tool",
  "detect_changes_tool",
  "get_review_context_tool",
]
```

Claude Code でも利用する repository は、同じ server-side allowlist を project `.mcp.json` に置く。

```json
{
  "mcpServers": {
    "code-review-graph": {
      "command": "code-review-graph",
      "args": [
        "serve",
        "--tools",
        "list_graph_stats_tool,query_graph_tool,get_impact_radius_tool,detect_changes_tool,get_review_context_tool"
      ]
    }
  }
}
```

`apply_refactor_tool` を含む write tool、Codex / Claude hook、git hook、daemon、HTTP transport、cloud embedding は個別の追加判断なしに有効化しない。詳細な調査根拠は [code-review-graph 導入可否](../docs/research/code-review-graph-adoption.md) を参照する。

## AI ツール更新の 2 経路

| 経路 | 対象 | 管理ファイル |
| --- | --- | --- |
| nix devshell binary | code-review-graph 等 | `private_dot_config/nix-devshell/{flake.nix,modules/ai.nix,packages/*}` |
| 公式 installer | Claude Code、Codex、Copilot CLI、Antigravity CLI | `private_dot_claude/settings.json.tmpl`、`private_dot_config/codex/config.toml.tmpl`、`dot_bashrc.tmpl`（自動更新の停止） |
| APM skill / plugin | 外部 skill / Claude marketplace plugin | `apm.yml` / `apm.lock.yaml` |

「AI ツールを更新したい」ときは各経路を確認する。Claude Code は `claude update`、Codex は `env -u CODEX_HOME codex update`、Copilot CLI は `copilot update`、Antigravity CLI は `agy update` で更新し、Bash の `type -aP <CLI 名>`（zsh では `whence -ap <CLI 名>`）の先頭（alias を除く実行ファイル）が `~/.local/bin` の入口であることと `--version` を新しいセッションで確認する（[ADR-0097](../docs/adr/0097-install-claude-code-with-the-native-installer.md)）。

Claude Code は管理設定の `minimumVersion` が更新の下限になるが、下回る版の起動は拒否しない。Codex の品質 floor は Nix の Codex とともに撤去した（[ADR-0098](../docs/adr/0098-retire-raw-codex-isolation.md)）。

**pin と床は別物**として扱う。flake pin は upstream の immutable revision に固定し、床は管理機能に必須の最小版と、運用に必要な修正を根拠に決める。対応 system は x86_64-linux / aarch64-linux / aarch64-darwin。code-review-graph は`llm-agents` inputの`packages.${system}`を加工せず直接使う。Numtide cacheと同じderivationを選び、自前ビルドや独自patchで補わない。APM は独立した `llm-agents-apm` の未加工の出力を使う。依存に修正済みの Brotli が含まれるため、[1.0.0 から専用の上書きを外した](../docs/research/apm-1.0.0-20261224.md)。管理スキルの更新は別単位として残す。CRGのdependency / FastMCP patchと`tree-sitter-language-pack<1`検査は終了し、llm-agents側が制約を緩和して供給する1.4.1を使う。Python以外のgrammar互換性とツール同梱Node runtimeの版は未確認である。当時の採否・既存APMの再利用・検証範囲は[更新記録](../docs/research/update-tools-skills-20261031.md)と[ADR-0045](../docs/adr/0045-separate-llm-agents-and-apm-update-units.md)を参照する。Codexの独自patchは2026-10-23に撤去済み。x86_64-darwinは[ADR-0034](../docs/adr/0034-update-ai-toolset-safety-baselines.md)で廃止した。

2026-09-01 の Tool Snapshot（Issue #204）は、実装入口で upstream default branch を一度だけ再確認し、`llm-agents.nix` の immutable revision `ea1dc2132fb2669899dc8b3cbe6fe82ed10d23d6` を採用した。3 system の metadata は Claude Code 2.1.252、Codex 0.151.0、Copilot CLI 1.0.82、Antigravity CLI 1.1.22、RTK 0.46.0、APM 0.29.0 で一致する。Codex 0.152.0 は snapshot に未収録のため待機せず、repository から `tools.update_plan.enabled` を opt-in しない。OpenCode は upstream snapshot に存在しても user devShell へ配備しない。通常の APM skill manifest / lock payload は別の更新単位として維持する。Codex の direct output は3 systemとも Numtide cache に存在し、x86_64-linux の user devShell は source build対象を持たず shell derivationだけを2.00秒でbuildした。採用判断と検証 matrix は [ADR-0045](../docs/adr/0045-separate-llm-agents-and-apm-update-units.md) を参照する。

同日の Managed Skill Runtime（Issue #205）は、上記 snapshot が供給する APM 0.29.0 を使い、隔離 cwd/HOME の一度の標準 install で通常の18 dependencyを再生成した。selected payloadは Modern Web Guidance `56c61c9e`、Remotion `357a2708`、shadcn `63c1308d`、Effect-TS `2309e6f2`、React View Transitions `063bee94`、Orca `orca-cli` `b44ef1e5` / floating 2件 `41ef1ddd`へ進んだ。Orcaの後続commitは3 selected subtreeを変更しておらず、3 skillとも`b44ef1e5`のpage automationとOS/window-level操作のroutingを持つ。Impeccableのlock blockとMatt Pocockのexact revision・25 skill membership・deployed files/hashesは不変で、OpenCode、追加target、`tools.update_plan.enabled`は導入していない。隔離runtimeだけでClaude/Codex 42/42 skill discoveryを確認し、live HOMEへのapplyは行っていない。詳細な候補gateとVerification Matrixは[調査・実装記録](../docs/research/llm-agents-and-apm-update-2026-09-01-after-pr-202.md)を参照する。

APM 経路の lockfile は `apm lock` ではなく **`apm install` の生成物**を source へ入れる（手順の正は [skill-harness](skill-harness.md)）。`apm lock --update` は `resolved_commit` だけを進め `deployed_files` と content hash を旧 commit のまま残すため、そのまま commit すると `chezmoi apply`（`apm install --frozen` → `apm prune`）のたびに `~/apm.lock.yaml` が書き換わり source と drift する。

**`pbakaus/impeccable` の pin を動かすときは hook 配線とセットで見る**（[ADR-0029](../docs/adr/0029-impeccable-pin-advance-with-stop-hook.md)）。この skill は同梱 runtime を Claude の user-global `PostToolUse` と Codex の managed `hooks.json` から自動実行するため、pin 前進は「どのルールがどのイベントで出るか」を変え得る。上流は per-edit を immediate tier に絞り残りを `Stop` の deep pass へ移したので、`PostToolUse` だけの配線で pin を進めると壊れずに検出範囲だけが静かに狭まる。判定材料は隔離 HOME で取れる。`IMPECCABLE_HOOK_RUNTIME=<新 runtime> bats tests/design-hook.bats` は、いま repo が持っている契約を候補 runtime へ当てるプローブであって、**pass を期待するものではない** — fail はレシピの不具合ではなく、挙動差を指す入口である。落ちた assertion がどの差かを名指しするので、次のどれなのかを切り分けてから配線とテストを直す。

- **per-edit の tier が動いた**（あるルールが immediate tier に出入りした）
- **`Stop` 側の契約が動いた**（deep pass の発火条件・dedupe・再入ガード）
- **dedupe / convergence が動いた**（4.1.2 では両層を持つファイルの交互報告が修正され、初回 deep pass 後は silent になる。ADR-0029 補足を参照）

例: `4d849eb7 → 1cf7d7ab` では 1 番目に当たり、`overused-font` が immediate tier 外へ移ったことで当時の 4 テスト中 2 件が落ちた。テストを候補 runtime 側の契約へ書き換える前にこれを撮る。

`llm-agents` flake input は 2026-07-06 に再度 `nix flake update` で最新化（claude-code 2.1.200 → 2.1.201 が追従、他の消費パッケージ [codex/copilot-cli/antigravity-cli/rtk/apm] は変化なし）。2.1.201 の変更点は「Sonnet 5 セッションで harness reminder の system role を廃止」のみで settings/workflow への影響なし、と確認した上でフロアは 2.1.200 のまま据え置いた。

2026-07-08、v2.1.204 の release note（`SessionStart` hook がヘッドレスセッションでイベントをストリーミングせず、リモートワーカーが hook 実行中に idle-reap してしまう不具合の修正）をきっかけに `nix flake update llm-agents` を実施し、claude-code 2.1.201 → 2.1.204 が追従（他の消費パッケージは変化なし）。今回は 2.1.201 のときと異なり、2.1.202-2.1.204 の変更点を確認した結果、この repo の床根拠（多 agent ワークフロー・worktree 隔離の信頼性）に直撃する修正が複数見つかったため、フロアを `2.1.200` → `2.1.204` へ引き上げた:

- worktree 隔離済み subagent が親 checkout でコマンドを実行してしまうバグ修正（2.1.203）— task worktree の隔離保証そのものに関わる
- background daemon の auto-upgrade 失敗が実行中の全 background session を巻き添えに停止させるバグ修正（2.1.203）
- `claude agents` 復帰時に実行中の subagent を無言で停止し最初からやり直すバグ修正（2.1.203）
- 多数の git worktree を持つリポジトリでの `resuming a session` の遅延/メモリ肥大（2.1.202）、`Bash` の "argument list too long" 失敗（2.1.203）の修正 — `worktree-gc` が対象とする状況と重なる
- ヘッドレスセッションでの `SessionStart` hook イベントストリーミング不具合・idle-reap 誤爆の修正（2.1.204）

2026-07-10 JST、`nix flake update llm-agents` を実施し、`llm-agents.nix` は 2026-07-08 commit (`bd0f91f`) から 2026-07-09 commit (`89b3d6e`) へ進んだ。追従した CLI は `claude-code` 2.1.204 → 2.1.205 と `antigravity-cli` 1.0.16 → 1.1.0。`codex` 0.143.0 / `apm` 0.24.0 / `rtk` 0.43.0 は変化なし。v2.1.205 は release note 上、auto mode の session transcript 改ざん防止、background agent の状態表示・`claude attach`・session-to-PR linking、Windows worktree removal、file watcher crash の修正を含む。いずれも agent 実行の安全性・観測性・worktree 隔離の事故回避に関わるため、フロアを `2.1.204` → `2.1.205` へ引き上げた。Antigravity 1.1.0 については package metadata で version 追従を確認し、追加の dotfiles 設定変更は不要と判断した。

2026-07-10 JST、OpenAI Codex 0.144.0 の release note で GPT-5.6 系表示名更新を確認した。`nix flake update llm-agents` で `llm-agents.nix` を 2026-07-09 commit (`dc712c5`) まで進めても `codex` は 0.143.0 のままだったため、`private_dot_config/nix-devshell/modules/ai.nix` では upstream package definition を使いながら `version` / source `hash` / `cargoHash` だけを local override し、`minCodex = "0.144.0"` を追加した。Codex の管理 config は `model = "gpt-5.6-terra"` へ切り替えた。

2026-07-10 JST、`numtide/llm-agents.nix#6643` が merge され、`nix flake update llm-agents` で `llm-agents.nix` は 2026-07-09 commit (`89b3d6e`) から 2026-07-10 commit (`d17493b`) へ進んだ。package metadata は `claude-code` 2.1.206、`codex` 0.144.1、`copilot-cli` 1.0.70、`antigravity-cli` 1.1.0、`apm` 0.24.0、`rtk` 0.43.0。`codex` は flake pin では 0.143.0、local override では 0.144.0 だったが、0.144.1 は standalone install と code-mode host fallback の修正を含むため、`minCodex` を `0.144.1` へ引き上げ、local override を削除して flake pin のみに戻した。

2026-07-13 JST、両経路（nix devshell binary route と APM skill route）を確認した。APM route は `apm lock` を再実行しても `apm.lock.yaml` に差分なし（全 skill pin 据え置き）。nix devshell route は `nix flake update llm-agents` で `llm-agents.nix` が 2026-07-10 commit (`d17493b`) から 2026-07-13 commit (`3860609`) へ進み、`claude-code` 2.1.206 → 2.1.207、`codex` 0.144.1 → 0.144.3、`antigravity-cli` 1.1.0 → 1.1.1、`apm` 0.24.0 → 0.25.0 が追従（`copilot-cli` 1.0.70 / `rtk` 0.43.0 は変化なし）。

claude-code の release note（2.1.206–2.1.207）を確認した結果、この repo の床根拠（多 agent ワークフロー・worktree 隔離の信頼性）に関わる修正が複数見つかったため、`minClaudeCode` を `2.1.205` → `2.1.207` へ引き上げた:

- `EnterWorktree` が `.claude/worktrees/` 外への worktree 進入時に確認を挟むよう変更（2.1.206）
- background agent が Claude Code 更新直後にバックグラウンドで即時アップグレードされるよう変更、stale-session upgrade の遅延を解消（2.1.206）
- agent teams で不正な teammate mailbox メッセージが 1 秒おきの crash loop を起こすバグを修正（2.1.207）— この repo は `teammateMode: auto` を使うため直撃する
- background session が git worktree 内で resume した状態から cold reopen した際に空表示になるバグを修正（2.1.207）
- 最後の `worktree.sparsePaths` worktree 削除後も `extensions.worktreeConfig` が repo の `.git/config` に残留するバグを修正（2.1.207）— go-git 系ツールを壊す
- rules glob / skill path / `.ignore` / `.worktreeinclude` の不正な bracket pattern がファイル読み込み・worktree 作成を壊すバグを修正（2.1.207）

codex の release note（0.144.2–0.144.3）を確認した結果、0.144.0 で混入した auto-review（Guardian）prompting のリグレッションを 0.144.2 が revert して修正していることが分かった（0.144.1 はこのリグレッションを含んだまま）。0.144.3 は 0.144.2 からの変更なし（version-only リリース）。既知のリグレッションを含む版を床にしておく理由がないため、`minCodex` を `0.144.1` → `0.144.3` へ引き上げた。

`antigravity-cli` 1.1.0 → 1.1.1 と `apm` 0.24.0 → 0.25.0 は package metadata でのバージョン追従のみ確認し、追加の dotfiles 設定変更は不要と判断した（両者とも `ai.nix` の assert 対象外）。

2026-07-14 JST、Classmethod の Claude Code 2.1.208 紹介記事を更新トリガーとして、Anthropic 公式 release note と各 upstream の一次情報を確認してから `nix flake update llm-agents` を実施した。`llm-agents.nix` は 2026-07-13 commit (`3860609`) から 2026-07-14 commit (`5c73869`) へ進み、`claude-code` 2.1.207 → 2.1.208、`codex` 0.144.3 → 0.144.4、`antigravity-cli` 1.1.1 → 1.1.2 が追従した。`copilot-cli` 1.0.70 / `apm` 0.25.0 / `rtk` 0.43.0 は変化なし。

Claude Code 2.1.208 は、background agent への返信が配信失敗時に失われる問題、更新で binary が置換された後に background-session attach が恒久的に失敗する問題、旧 daemon が新しい worker を古い binary で再起動する問題を修正する。さらに agent view の worktree 削除が未 push commit を保護し、再利用した worktree 名の base を現在値へ戻すようになったほか、Remote Control の agent/workflow 可視化、長時間・多 MCP session のメモリ/CPU/転記量も改善された。この repo の多 agent・worktree 中心の運用に直接効くため、`minClaudeCode` を 2.1.207 → 2.1.208 へ引き上げた。

同 release で追加された `axScreenReader`、`vimInsertModeRemaps`、`CLAUDE_CODE_PROCESS_WRAPPER` はいずれも opt-in であり、現行要件では必要ないため `private_dot_claude/settings.json.tmpl` は変更しない。

Codex 0.144.4 は公式 release note が user-facing change なしと明記する patch release のため、flake pin には追従するが `minCodex` は 0.144.3 のまま据え置いた。`antigravity-cli` 1.1.2 は package metadata での追従のみ確認し、追加の dotfiles 設定変更は不要と判断した。

2026-07-17 JST、`nix flake update llm-agents` で `llm-agents.nix` を 2026-07-14 commit (`5c73869`) から 2026-07-16 commit (`b384352`) へ更新した。package metadata は `claude-code` 2.1.208 → 2.1.211、`codex` 0.144.4 → 0.144.5、`copilot-cli` 1.0.70 → 1.0.71、`antigravity-cli` 1.1.2 → 1.1.3 であり、`apm` 0.25.0 / `rtk` 0.43.0 は変化なし。

[Claude Code 2.1.210–2.1.211 の公式 changelog](https://raw.githubusercontent.com/anthropics/claude-code/v2.1.211/CHANGELOG.md)には、worktree 隔離された subagent が main checkout に git 操作できる不具合、auto mode が unsandboxed Bash の `PreToolUse` hook による `ask` 判断を上書きする不具合、background agent の結果報告・plugin MCP 再接続の不具合の修正が含まれる。多 agent・worktree 中心の運用に直接影響するため `minClaudeCode` を `2.1.208` → `2.1.211` へ引き上げた。

[Codex 0.144.5 の公式 release note](https://github.com/openai/codex/releases/tag/rust-v0.144.5)は、強制削除形式を含む危険コマンド検出と拒否理由を改善している。このリポジトリの安全なコマンド実行に直結するため `minCodex` を `0.144.3` → `0.144.5` へ引き上げた。Copilot CLI と Antigravity CLI は package metadata での追従のみ確認し、設定変更は不要と判断した。

なお、今回の更新は chezmoi source dir（`~/ghq/github.com/treflebonbon/dotfiles`）とは別の作業 worktree で行った。`ai.nix` の更新手順コメントが前提とする2経路（source dir で編集して `chezmoi apply` で `~/` へ反映する／デプロイ先 `~/.config/nix-devshell` を直接編集して `chezmoi re-add` で source へ戻す）のどちらでもなく、単に同じ repo の別 git worktree・branch で `nix flake update` を実行し `flake.lock` を編集してそのまま commit しただけである。source dir 側へは通常の merge/pull 経路で反映され、ライブ環境（`~/.config/nix-devshell`）へ反映したい場合はさらに `chezmoi apply` が必要になる。

2026-07-21 JST、共通 package set を Intel Darwin を最後に支える `nixpkgs-26.05-darwin` commit `fca2dbd4`、`llm-agents.nix` を4 platform の source map を保持する commit `533b02e5` へ更新した。package metadata と CLI 表示は `claude-code` 2.1.216、`codex` 0.144.6、`copilot-cli` 1.0.73、`antigravity-cli` 1.1.5、`apm` 0.26.0、`rtk` 0.43.0。Claude Code 2.1.212–2.1.216 は `.claude/worktrees` symlink、`git -C` / `GIT_DIR`、別 project の残存 worktree を介した隔離逸脱を修正したため `minClaudeCode` を 2.1.216 へ上げた。Codex 0.144.6 は GPT-5.6 Sol / Terra / Luna の bundled instructions と context window metadata を修正したため `minCodex` を 0.144.6 へ上げた。Copilot CLI 1.0.73 は追加 directory 設定時も Anthropic subagent が継続する修正を含む。Antigravity / APM / RTK は package metadata 追従のみで設定変更はない。

同じ更新で Playwright CLI 0.1.17、Waza 0.38.3、design.md 0.3.0、Defuddle 0.19.1 へ更新し、MarkItDown は最新の 0.1.6 を維持した。Waza 0.38.3 は `v0.38.3` の4 platform向け standalone CLI assetとhashを固定し、別releaseの`azd` extension artifactとは分離した。26.05 の Defuddle / MarkItDown は 0.18.1 / 0.1.4 のため、この2 package definition だけ commit `421eebfd` から26.05 package set上へ backport する。MarkItDown の依存する `arrow-cpp` は26.05で Intel Darwin broken のため、その sunset system に限り broken package の評価を許可する。4 system の flake 評価と現 host の devShell build、Nix store 上の各 CLI/version を隔離 workspace から確認し、ライブ環境への apply は行っていない。Intel Darwin の security support は 2026-12-31 までであり、この backport / overlay 経路も同日までに廃止判断する。

2026-07-23 JST、Codex 0.144.6 の model catalog と strict config で対応を確認し、管理 config の既定を品質優先の `gpt-5.6-sol` / `xhigh` へ変更した。Claude Code の auto mode に対応するローカル自動化境界として `workspace-write` + `on-request` + `auto_review` は維持する。[OpenAI Codex の discoverable plugin 定義](https://github.com/openai/codex/blob/main/codex-rs/core-plugins/src/discoverable.rs)にある `chrome@openai-bundled` も既定 ON にするが、Chrome 拡張のインストール・pairing・browser/site 権限は端末ごとの明示操作に残す。Codex 0.145.0 への更新は別作業とし、flake pin と `minCodex` は 0.144.6 のまま変更しない。

2026-07-25 JST、Issue #112（Claude Opus 5 対応）を受けて `llm-agents.nix` を4 platform の source map を保持する commit `533b02e5` から `0858b21` へ更新した。package metadata は `claude-code` 2.1.216 → 2.1.219、`codex` 0.144.6 → 0.145.0、`copilot-cli` 1.0.73 → 1.0.75、`antigravity-cli` 1.1.5 → 1.1.6。Claude Code 2.1.217 は background session isolation が symlink 済み working directory を正規化せずワークスペース脱出を許す不具合を修正し、2.1.219 は Claude Opus 5 (`claude-opus-5`) を追加してデフォルト Opus モデルへ変更したため、`minClaudeCode` を `2.1.219` へ上げた。Codex 0.145.0 は今回の目的（Opus 5 対応）に無関係な追従のみで repo 固有の関連修正を確認していないため、`minCodex` は `0.144.6` のまま変更しない（2026-07-23 の判断を継続）。

この commit 更新（`718f56b955bb`、2026-07-21）で `numtide/llm-agents.nix` が claude-code の x86_64-darwin packaging を打ち切ったことを確認した。Anthropic 本家の配布バケットは darwin-x64 バイナリを 2.1.219 でも配布し続けているため、`private_dot_config/nix-devshell/packages/claude-code-darwin-x64.nix` を追加し、x86_64-darwin だけそちらの derivation に差し替えた（[ADR-0028](../docs/adr/0028-claude-code-darwin-x64-local-override.md)）。`minClaudeCode` を上げるたびに、このファイルの `version` / `hash` も手動更新する保守コストが生じる。

上記 claude-code override のレビューで、`v = llm.claude-code.version or null;` が version チェックの前に `llm.claude-code` へアクセスしてしまい x86_64-darwin では条件分岐前に throw する不具合が指摘され、プラットフォーム選択を先に行う `selected` 経由の構造へ修正した。この検証のため devShell 全体を x86_64-darwin 向けに `drvPath` まで深く評価（`nix eval` の浅い評価は `packages` の中身を強制しないため偽陽性になる）したところ、同じ pin bump（`533b02e` → `0858b21`）で **codex・copilot-cli・antigravity-cli の3パッケージも x86_64-darwin サポートを失っていた**ことが判明した。codex は librusty_v8 の hashes.json から x86_64-darwin ハッシュが欠落（`llm.codex.override { librusty_v8 = ...; }` で補完）、copilot-cli / antigravity-cli は hashes.json / `platforms` 定義自体が x86_64-darwin を含まなくなっていた（`overrideAttrs` で `src` / `meta.platforms` を補完）。3パッケージともいずれも直前の pin では x86_64-darwin 定義を持っており、配布元（denoland / npm registry / Google Cloud Storage）に該当バージョンの darwin-x64 バイナリが実在することを実測 hash 込みで確認済み。詳細は [ADR-0028](../docs/adr/0028-claude-code-darwin-x64-local-override.md) に統合した。`nix flake check --all-systems` で4 system 全ての devShell 評価が通ることを確認済み。

2026-07-28 JST、定期メンテとして両経路の drift を解消した。特定機能の獲得は狙っていない。

nix devshell 経路は `llm-agents.nix` を `0858b21` から `64b24c81` へ更新した。`nix eval` 実測での追従は `claude-code` 2.1.219 → 2.1.220、`antigravity-cli` 1.1.6 → 1.1.8、`rtk` 0.43.0 → 0.44.0 で、`codex` 0.145.0 / `copilot-cli` 1.0.75 / `apm` 0.26.0 は変化なし。`minClaudeCode` / `minCodex` はどちらも据え置いた — [2.1.220 の changelog](https://raw.githubusercontent.com/anthropics/claude-code/v2.1.220/CHANGELOG.md) は "Bug fixes and reliability improvements" の一行のみで、床の根拠に当たる記述を確認できないため（2.1.201 / codex 0.144.4 と同じ扱い）。**「中身を検証して問題なしと判断した」のではなく「公開情報から床上げ根拠を確認できないので上げない」という判断**である点に注意。

upstream は依然 claude-code / copilot-cli / antigravity-cli の x86_64-darwin hash を追跡していないため、ADR-0028 の override 2 件を追従させた（claude-code は `version` 2.1.220 と実測 hash、antigravity-cli は 1.1.8 用のビルド ID `5636713813508096` と実測 sha512。両 URL とも HTTP 200 で実在を確認）。`codex` は 0.145.0 据え置きで librusty_v8 も 149.2.0 のままのため、`copilot-cli` は 1.0.75 据え置きのため、いずれも override を触っていない。この回で「床は動かないが pin は動く」ケースを初めて踏み、ADR-0028 初版の保守トリガー記述（床上げ時）が誤りであることが分かったので3ファイルのコメントと ADR を訂正した。

検証は `nix flake check --all-systems`（4 system 通過）、4 system の devShell を `drvPath` まで強制評価、x86_64-darwin の derivation が claude-code 2.1.220 / antigravity-cli 1.1.8 を参照することの確認（skew なし）、現 host（x86_64-linux）の devShell 実ビルドと CLI 実測（claude 2.1.220 / codex 0.145.0 / copilot 1.0.75 / agy 1.1.8 / rtk 0.44.0 / apm 0.26.0）まで。x86_64-darwin は Linux ホストから実ビルドできないため、評価と配布物 hash の実測までで実機動作は未確認。

APM 経路は unpinned な skill を最新へ解決し直し、`mattpocock/skills` の pin を `9603c1cc` から `ed37663c` へ進めた（差分は `to-tickets` から「ticket ごとに context を空けて1件ずつ進めよ」の1文が消えただけで、ADR-0019 / ADR-0022 のローカル方針と方向が一致する）。`pbakaus/impeccable` は `4d849eb7` のまま据え置いた — `1cf7d7ab` までに 324 commits（APM が取得する `.agents/skills/impeccable/` subtree に限れば 74 commits / 88 files。当初「250 commits」と記録していたが測り直した結果 324 が正）あり同梱 hook runtime が全面改稿されているため、Claude の user-global `PostToolUse` と Codex の managed `hooks.json` から自動実行される中身への影響判定を Issue #117 へ切り出した。`resolved_commit` は 37 エントリ中 34 が前進し、実体変更は6 skill（modern-web-guidance の Release v0.0.178、remotion-best-practices のテンプレート同期、react-view-transitions、shadcn の Base UI / Radix 出し分け、effect-ts の参照先訂正、to-tickets）で、いずれも dotfiles 側の設定変更は不要だった。

orphan 化の懸念は隔離 HOME で実測して否定した。`apm prune` は apm.yml から消えたパッケージのみを対象とするが、パッケージ内で上流が削除・移動したファイルは `apm install --frozen` 自身が処理する（`modern-web-guidance/guides/ui-components/` はディレクトリごと、`built-in-ai/prompt-api.md` も除去された）。clean install と旧状態からの増分 install が同一の lock を生成することも確認した。

切り出した impeccable の判定（Issue #117）も同日に済ませた。結論は **pin を `1cf7d7ab` へ進める、ただし `Stop` 配線とセットで**。判定の根拠・隔離 HOME での実測値・代替案の却下理由は [ADR-0029](../docs/adr/0029-impeccable-pin-advance-with-stop-hook.md) にあり、実作業は Issue #119 へ起票した。

2026-07-29 JST、Playwright CLI 0.1.17 package に WSL2 wrapper を追加した。mirrored networking 上では Managed Playwright Chrome（Windows Chrome + 専用 profile + loopback CDP）を標準経路とし、Dashboard も WSL loopback server として同じ browser に表示する。非 WSL は upstream を維持し、WSL2 の local browser override は browser-free 境界で拒否、明示 remote CDP attach だけを許可する。設計境界は [ADR-0038](../docs/adr/0038-keep-wsl2-browser-free.md) と [ADR-0031](../docs/adr/0031-managed-playwright-chrome-on-wsl2.md) を参照。

2026-08-05 JST、Managed Playwright Chrome の通常 `open` を headless 既定に変更した。`open --headed` と Dashboard / annotation は headed とし、両モードは同じ browser identity を排他的に使う。実 process の mode と要求が異なる場合は既存 consumer を変更せず、明示的な cleanup と再起動を要求する。

2026-07-31 JST、導入済み AI ツールセットを `llm-agents.nix` の immutable snapshot `a6dcbf72` へ更新した。ユーザー devShell が直接共有する nixpkgs `fca2dbd4` は据え置き、llm-agents とその推移依存だけを前進させた。実測 version は claude-code 2.1.220、codex 0.146.0、copilot-cli 1.0.77、antigravity-cli 1.1.9、rtk 0.44.1、apm 0.26.0。Codex 0.146.0 は executor-provided skill の discover/read、context pressure 下での skill catalog 保持、MCP server の refresh/reconnect を含むため `minCodex` を 0.144.6 から 0.146.0 へ上げた。`minClaudeCode` は 2.1.219 のまま、他 CLI に新しい床は設けていない。

x86_64-darwin override は copilot-cli 1.0.77 と antigravity-cli 1.1.9 の vendor artifact を直接取得して hash を更新した。claude-code は 2.1.220 のまま、codex 0.146.0 が要求する librusty_v8 も 149.2.0 のままなので両 override の artifact 値は変更していない。Linux host からの x86_64-darwin 検証境界は従来どおり derivation 評価と vendor artifact hash までで、実機実行を確認したとは扱わない。

同日の APM 経路では、runtime layout を再現した隔離 HOME で floating dependency を再解決した。Impeccable は実装開始時点の HEAD `32930818a109fafa87199babe92fa8e530cff5d3`（4.0.4）を Design Hook 互換性ゲートへ通し、quiet / immediate tier / Stop deep pass / dedupe / edit threshold / sensitive・generated path filter / Stop re-entry の runtime 契約を 7/7 テストで維持した。未配備・内部失敗時の fail-soft は managed hook の fail-open テストで別途確認できたため、検証済み Skill Pin として採用した。both-tiers Stop の既知の交互報告 defect は残っているので characterization test を維持し、hook wiring は変更していない。

floating dependency の selected skill payload が変わったのは Impeccable、Remotion（`4951f6ac`、4.0.503）、Supabase（`12077673`）である。Shadcn（`cb2bcd88`）、Orca 3 skill（`79251d7a`）、find-skills（`1164afa5`）は repository revision のみ進み、各 selected skill subtree の content hash は不変だった。Matt Pocock の選択済み skill 群は `ed37663cc5fbef691ddfecd080dff42f7e7e350d` のまま。生成した lock は同じ隔離 runtime layout の `apm install --frozen` で書き戻しなく再現できることを確認し、ライブ配備と `chezmoi apply` は行っていない。

2026-08-06 JST、導入済み AI ツールセットを `llm-agents.nix` の immutable snapshot `efa77d0f` へ更新した。共有 nixpkgs は `fca2dbd4` のまま据え置き、導入 version は claude-code 2.1.222、codex 0.146.1、copilot-cli 1.0.78、antigravity-cli 1.1.10、rtk 0.44.2、apm 0.28.0 となった。worktree 隔離と PreToolUse restriction の迂回を修正する Claude Code 2.1.222、cyber-capable model の auto-review 既定値を安全側へ修正する Codex 0.146.1 はこの repo の安全境界に直結するため、両品質 floor も同じ version へ引き上げた。

同じ更新で x86_64-darwin サポートを終了し、repo / ユーザー環境 / 言語テンプレートを3-system化した。これにより Claude Code 専用 derivation、Codex / Copilot CLI / Antigravity CLI の local override、`allowBroken` 例外、Intel向け release asset/hash追跡を削除した。採用判断は [ADR-0034](../docs/adr/0034-update-ai-toolset-safety-baselines.md) を参照する。

同日の APM 経路では、APM 0.28.0 の隔離 runtime layout で floating dependency を再解決した。Impeccable HEAD `a075d89bdbe60b2b00220cb0527fb5091e84215e`（4.0.4）は Design Hook 互換性ゲート 7/7 と managed hook の fail-open 契約を維持したため、検証済み Skill Pin として採用した。selected skill payload が変わったのは Impeccable、Modern Web Guidance（`684ab9d7`）、Remotion（`7809e793`）である。Shadcn（`b1c580c6`）、Orca 3 skill（`79896cb9`）、find-skills（`a4d243c3`）は repository revision のみ進み、selected subtree の content hash は不変だった。Matt Pocock の選択済み skill 群は `ed37663cc5fbef691ddfecd080dff42f7e7e350d` を維持した。生成した lock は同じ環境の `apm install --frozen` で書き戻しなく再現できた。

2026-08-12 JST、導入済み AI ツールセットを `llm-agents.nix` の immutable snapshot `8651bf95` へ更新した（`numtide/llm-agents.nix` main HEAD、2026-08-12 時点）。共有 nixpkgs は `fca2dbd4` のまま据え置き（`flake.lock` の `nixpkgs_2` ノードで確認）、導入 version は claude-code 2.1.228、codex 0.147.0、copilot-cli 1.0.79、antigravity-cli 1.1.12、rtk 0.45.0、apm 0.28.0（変化なし）となった。

Claude Code 2.1.223-2.1.228 の公式 CHANGELOG を確認した結果、タブ・不可視 Unicode による permission dialog 迂回・workflow sandbox の動的 `import()` 脱出・`bypassPermissions` の org ポリシー無視を修正する 2.1.223、sandbox filesystem deny の末尾スラッシュ迂回と sandbox violation 詳細非表示を修正する 2.1.224、auto mode の safety-filter refusal が consecutive-block limit へ誤加算される不具合を修正する 2.1.225 が見つかった。いずれも worktree 隔離・auto mode というこの repo の主用形態の permission/trust boundary に直結するため、`minClaudeCode` を `2.1.222` → `2.1.228` へ引き上げた。2.1.226-2.1.228 は床上げの具体根拠を確認できなかった（2.1.226 は "Bug fixes and reliability improvements" のみ、2.1.228 の claude.ai 同期 skill hardening はこの repo が skill を apm / chezmoi / nix 経由でのみ取得するため対象外）。pin 自体は 2.1.223-2.1.225 の修正で 2.1.228 まで進むため、床もその version に揃えた。

Codex 0.147.0 の release note には、不慣れな local project への明示的 trust 要求と managed authentication 制約の credential 使用前強制、Agent Plugin runtime の isolation 強化（policy 更新失敗時のネットワーク拒否含む）、表示コマンド・履歴再生からの secret / bearer token redaction 強化が含まれる。この repo が主用する多 agent・外部 skill・plugin 運用の trust boundary に直結するため、`minCodex` を `0.146.1` → `0.147.0` へ引き上げた。copilot-cli 1.0.79・antigravity-cli 1.1.12・rtk 0.45.0 は package metadata での追従のみ確認し、追加の dotfiles 設定変更は不要と判断した（3 CLI とも `ai.nix` の quality-floor assert 対象外）。

検証は `nix flake check --all-systems`（x86_64-linux / aarch64-linux / aarch64-darwin の3 system で新 pin・新 floor が通過）と、3 system それぞれで `pkgs.llm-agents.<pkg>.version`（`modules/ai.nix` と同じ `shared-nixpkgs` overlay 適用後の経路）を深く評価し6 packageの version が3 system で一致することの確認まで（ADR-0028 の教訓どおり、devShell を `.drv` まで force する deep eval を使用）。aarch64-darwin の実機実行は未確認。採用判断は [ADR-0035](../docs/adr/0035-update-llm-agents-snapshot-and-trust-boundary-baseline.md) を参照する。

同日の APM 経路では、更新した llm-agents pin から取得した APM 0.28.0（変化なし）の隔離 runtime layout で floating dependency を再解決した。`pbakaus/impeccable`（`a075d89b`）と Matt Pocock の選択済み skill 群（`ed37663c`）はいずれも `apm.yml` 上で rev-pin 済みのため今回も前進しなかった——ADR-0029 が禁止する「pin だけの前進」はそもそも発生していない。floating dependency で selected payload が変わったのは Effect-TS（`28822c9e`。上流 "Simplify Effect skill guidance" commit により `SKILL.md` に一本化され、reference ガイド10本が削除された。upstream の意図的な簡素化と確認済み）、Modern Web Guidance（`9e70fa4c`。`css-layout` ディレクトリ配下のガイドが `css` へ改名され、`ui-atoms/state-aware-sticky-headers.md` が新規追加）、Remotion（`b12104ef`）、Orca の `orca-cli`（`4b9fb466`。他2 skillは repository revision のみ前進で content hash 不変）である。Anthropic skills（`pdf`/`skill-creator`、`f17010c9`）、Shadcn（`efac5987`）、find-skills（`c6f69c63`）は repository revision のみ進み selected subtree の content hash は不変だった。Supabase・vercel-labs 系・web-design-guidelines は floating のまま resolved_commit も不変だった。生成した lock は同じ環境の `apm install --frozen` で「No changes」として書き戻しなく再現できた。ライブ skill directory と `chezmoi apply` には触れていない。

2026-08-15 JST、一次情報調査で固定した `llm-agents.nix` snapshot `9b760dd7` へ更新した。共有 nixpkgs `fca2dbd4` と3-system境界は維持し、導入 version は claude-code 2.1.232、codex 0.147.0、copilot-cli 1.0.80、antigravity-cli 1.1.13、rtk 0.45.0、apm 0.28.0、code-review-graph 2.3.7 となった。Claude 2.1.232 の PowerShell / Git Bash symlink / nested repository trust / cross-session `/tmp` symlink / Linux protected-path の bypass 修正と token redaction強化がこの repo の trust boundary に直結するため、`minClaudeCode` を 2.1.228 から 2.1.232 へ上げた。Codex floor は 0.147.0 を維持する。3 system の `nix flake check` と deep version / devShell eval、Linux host の CLI smoke、code-review-graph FastMCP gateを通過した。aarch64-darwinの実機実行、Claude interactive sessionのbackground / fork既定化とwait / message delivery / context継承、version固有 changelogを確認できなかった Antigravity 1.1.13 の詳細は未確認である。

同日の APM 経路では、Impeccableを `5a149f3f`（4.1.1）へ更新し、session初回の full policy footerと以後のshort footer、理由付き`ignore-value`の`detector.ignoreValues`限定保存、`ignore-file` / `ignore-rule`の明示承認境界を含む Design Hook 9/9、managed fail-openを通した。`ignore-value` は確信のある false positive / 許容済み例外に限る自己適用を認めて根拠を開示する。selected payloadが変わったのは Impeccable、Remotion（`2a204c9b`）、Vercel React View Transitions（`b8caa260`）。Matt Pocockの20 skillは、`writing-great-skills` のaliasなしrenameとworkflow差分のため `ed37663c` に据え置いた。APM 0.28.0の隔離runtime layoutで全37 dependencyをmaterializeし、`apm install --frozen --https`が`No changes`となることを確認した。判断根拠は [ADR-0036](../docs/adr/0036-update-llm-agents-and-validated-skill-pins.md)、一次情報と全依存差分は [調査ノート](../docs/research/llm-agents-and-apm-update-2026-08-15.md) を参照する。

2026-08-18 JST、`llm-agents.nix` の immutable snapshot `5b3a7eff` を隔離した実装worktreeで更新候補として評価した。共有 nixpkgs `fca2dbd4` と3-system境界は維持し、直接消費する7 packageのうち変わるのは claude-code 2.1.232 → 2.1.233 だけである。2.1.233 は NT `\\??\\` device path による UNC validation bypass / NTLM credential leak、skill / command argument の template marker 再展開、Linux sandbox idle CPU、MCP v2 reconnect を修正するため、候補の`minClaudeCode`を2.1.233へ上げた。一方、2.1.232のCygwin-style symlinkとinput redirectionのpermission変更はrevertされたため、securityの単調増加とは扱わない。新しいmodelではTaskCreate/Get/Update/ListとTodoWriteが既定で無効になる。Codex floorは0.147.0を維持し、必要性が実測されるまでcompatibility flagは追加しない。候補は`nix flake check --all-systems`、3 systemのdeep version / devShell eval、Linux hostの7 CLI smoke、CRG graph build + stdio MCP initializeを通過した。aarch64-darwin実機は未確認である。

同日の APM 経路では、Impeccable `5c5553b1`を隔離runtimeで更新候補として評価した。Design Hook core / footer / admin interfaceは同一 blobで、候補runtimeに対する Design Hook 9/9 と managed fail-open 1/1を維持する。Remotionは`9f0faa50`（version marker 4.0.509 → 4.0.512のみ）、Orcaはlock生成時の`a1cd7eaa`へ進み、選択した3 skillのうち内容が変わるのは`orca-cli`のdiscovery descriptionだけである。Matt Pocockの20 skillはrename、frontier interview、prototype、phase-boundary migrationが未調停のため`ed37663c`に据え置いた。APM binaryは0.28.0を維持し、隔離runtimeの`apm install --frozen --https`でlockが書き戻されないことを確認した。全Bats suiteは309/309で通過した。Claude interactive smokeはOAuth token expiredで完了できなかったため、配備sourceはacceptedなsnapshot `9b760dd7`、Claude floor 2.1.232、Impeccable `5a149f3f`と対応lockを維持し、候補revisionはADRと調査ノートだけに置く。判断根拠は [ADR-0037](../docs/adr/0037-update-llm-agents-and-compatible-skill-pins.md)、一次情報と全依存差分は [調査ノート](../docs/research/llm-agents-and-apm-update-2026-08-18.md) を参照する。

2026-08-24 JST、一次情報調査で固定した `llm-agents.nix` snapshot `3c16acbe5229040ee8f4d6f7b85de757e14b4bda` へ更新した。共有 nixpkgs（`nixpkgs_2` ノード、`fca2dbd4`）と3-system境界は維持し、導入 version は claude-code 2.1.241、codex 0.149.0（変化なし）、copilot-cli 1.0.80（変化なし）、antigravity-cli(`agy`) 1.1.19、rtk 0.45.0（変化なし）、apm 0.28.0（変化なし）となった。Claude 2.1.239 の `extensions.worktreeConfig` 設定 repo での Linux sandbox `.git/config.worktree` 誤判定・working directory 削除後の hook ENOENT・`ListAgents`/`SendMessage` の自己名解決と live teammate 一覧の修正が `teammateMode: auto` と worktree 隔離の信頼性に直結するため、`minClaudeCode` を 2.1.238 から 2.1.239 へ引き上げた（pin 自体は 2.1.240-2.1.241 まで進むが、この2 versionは release note に床上げ根拠となる具体記述がない）。Codex floor は 0.149.0 を維持する。Antigravity CLI 1.1.19 は package metadata の追従のみで、version固有の公式changelogは未確認のまま。3 systemの `nix flake check --no-build --all-systems`、x86_64-linux hostでの `nix develop` 実ビルドとCLI実測（claude 2.1.241 / codex 0.149.0 / copilot 1.0.80 / agy 1.1.19 / rtk 0.45.0 / apm 0.28.0）で確認した。2.1.239の床上げ根拠そのもの（worktree/teammate messagingの機能的smoke）は実施しておらず未確認のまま（[ADR-0043](../docs/adr/0043-update-llm-agents-and-impeccable-update-unit.md)の「未確認事項」参照）。

同日の APM 経路では、Impeccable `5a149f3fdb1b5793f10567233b1dcab98fc305fd` を候補 `c39b6425fa54a093749b9a236adcd003818167c1` へ進めた。`apm.yml` を隔離ディレクトリへコピーし隔離 `$HOME` で `apm install --https` を実行して lock を再生成、同じ環境の `apm install --frozen --https` が SHA-256 一致で書き戻しなし、`apm audit --ci` は10 checks全て通過した。候補 runtime の `scripts/hook.mjs` を `IMPECCABLE_HOOK_RUNTIME` に指定した `tests/design-hook.bats` は9/9、managed hookのfail-openテストも通過したため、新しい検証済み Skill Pin として採用した（[ADR-0029](../docs/adr/0029-impeccable-pin-advance-with-stop-hook.md) 補足参照）。floating dependencyの再解決ではpdf/skill-creator/shadcn/orcaの`computer-use`/`orchestration`/vercel-labs 4skill/find-skillsのresolved_commitが現在のupstream HEADへ進んだが、selected subtreeの content_hash はいずれも不変で実体変更なしと確認した。Matt Pocockの選択済みskill群とRemotion（`baf0b919`、version markerのみの更新）はこのラウンドの対象外とし、現行pinを維持した。採用判断は[ADR-0043](../docs/adr/0043-update-llm-agents-and-impeccable-update-unit.md)、一次情報と全依存差分は[調査ノート](../docs/research/llm-agents-and-apm-update-2026-08-24.md)を参照する。

2026-08-27 JST、実装入口で upstream stable/default branch HEAD を一度だけ再確認し、`llm-agents.nix` の immutable snapshot `4a9441120caf6c6aff273af68995267a35c20fcd` に固定した。ユーザー devShell が直接共有する nixpkgs（`nixpkgs_2`、`fca2dbd4`）と x86_64-linux / aarch64-linux / aarch64-darwin の境界は維持した。3 system の package metadata は claude-code 2.1.247、codex 0.150.0、copilot-cli 1.0.80（変化なし）、antigravity-cli(`agy`) 1.1.21、rtk 0.46.0、apm 0.28.0（変化なし）、code-review-graph 2.3.8 で一致する。Claude 2.1.243 / 2.1.246 / 2.1.247 の cross-session messaging、background subagent、worktree retention、approval、credential telemetry、chezmoi/Nix 管理 settings symlink、subagent fallback、hook output overflow の修正がこの repo の配備・worktree・多 agent 契約に直結するため `minClaudeCode` を 2.1.247 へ、Codex 0.150.0 の untrusted project instruction、managed deny-read、credential redaction、remote MCP、Unix shutdown の修正を根拠に `minCodex` を 0.150.0 へ上げた。CRG の local package は2.3.8で変わった parser subprocess probe（`sys.executable -c`）を固定Python環境へ差し替えるよう追従した。3-system eval、x86_64-linux host build、7 CLI version/startup、CRG graph build、read-only allowlistでの stdio MCP `list_graph_stats_tool`、full Bats suite 389/389（runtime mount条件の1件はskip）を通過した。scoped `chezmoi apply` 後のlive devShellでも7 CLI versionは一致した。aarch64-linux / aarch64-darwin の実機実行、Claude 2.1.247 と Codex 0.150.0 の根拠機能を実際の interactive agent sessionで再現する機能的smoke、Antigravity CLI 1.1.21 の version固有changelogは未確認である。判断と更新単位は [ADR-0045](../docs/adr/0045-separate-llm-agents-and-apm-update-units.md) を参照する。

Issue #188 の最終配備では、更新済み source を live HOME へ apply し、live devShell の `claude` 2.1.247、`codex` 0.150.0、`copilot` 1.0.80、`agy` 1.1.21、`rtk` 0.46.0、`apm` 0.28.0、`code-review-graph` 2.3.8 の version / help startup を再確認した。対応3 systemのNix evaluationとLinuxのCRG graph build・read-only MCPも再実行して成功した。最終APM lockはlive writebackを採用せず、実manifestを新しい隔離cwd/HOMEでnon-frozen installして生成し、同じ環境のfrozen SHA-256不変とaudit 10/10を確認してからsourceへ戻して再applyした。Codex/Claudeのmanaged hooksとImpeccable 4.1.2 runtimeは配備済みで、公開event seamのnative Codex Stop output、silent convergence、fail-openを確認した。ただしCodexの実セッションでは新しいhook entryの初回trust approvalが必要で、`[hooks.state]` はまだ生成されていない。安全な再確認は新規Codex sessionで各entryをreview・approveしてUI fixtureを編集後にStopさせることであり、`--dangerously-bypass-hook-trust`は使わない。aarch64-linux / aarch64-darwin実機とClaude/Codexのversion根拠機能のinteractive再現も引き続き未確認である。

同日の通常 APM payload更新単位では、全18 dependencyのaccepted lockと候補materializationを比較した。実体差分はModern Web Guidance `460e5536` → `457c381d`（global `Translator` API、availability/download gesture、CSS sibling functionsのBaseline）とRemotion `7fc6dea3` → `7a3d0ca4`（4.0.518、caption `pageBreakAfter`、token key、Mediabunny例）の2件だけで、両方をexact pinへ進めた。Shadcn `ac60ef5c` → `683a5a9b`、Orca `computer-use` / `orchestration` `5bcbafff` → `9c01e09e`はselected hash不変のrevision-only進行としてfloating lock生成へ自然反映した。残る13 dependencyはcommit/hashとも不変で、Impeccable `c39b6425`、Matt Pocock `6acc160e`、Orca CLI `5ca747da`のexact pinも維持した。APM 0.28.0の隔離cwd/HOMEで生成したlockはfrozen install前後のSHA-256が`d43138a744099027b61ad50150b4a36246f747214d23761c9f970b3a38d03720`で一致し、audit 10/10とClaude/Codex両targetのModern Web Guidance 141 files / Remotion 137 files discoveryを通過した。live skill directoryと`chezmoi apply`は後続の最終配備ticketまで変更しない。全entryの比較は[ADR-0045](../docs/adr/0045-separate-llm-agents-and-apm-update-units.md)を参照する。

同日の Impeccable 更新単位では、4.1.2 tagの exact revision `63b04e2530f5c7b41ea83c133daab24f34912456`、selected content hash `sha256:eaf9d73a3348cbda6774b1a8268645c17f4d8cf5b5231743d2c44d71212cd755`を採用した。Codex Stop の旧`additionalContext`変換を除去し、`turn_id`を認識するcandidate runtimeのtop-level `decision` / `reason`をfail-openでpass-throughする。Claude Stopのschema、PostToolUse immediate tier、Stop deep pass、quiet/filter/dedupe/threshold/re-entry契約は維持し、both-tiers Stopは初回報告後silentに収束する。APM 0.28.0の隔離runtimeでDesign Hook 10/10、managed hook 3/3、frozen lock SHA-256 `fed402d5e258b8a7347b8995d0396d5be72da39856157a16f8554ea5feb1d451`のno-rewrite、audit 10/10を通過した。non-Impeccable lock entryはIssue #185 baselineから変更していない（→ [ADR-0045](../docs/adr/0045-separate-llm-agents-and-apm-update-units.md)）。

同日の Matt Pocock workflow 更新単位では、上流 default branch `main` の HEAD `6654f6b60cd9d5be8b54c6fafe44346dabeb3b76` を一度だけ固定し、plugin version `1.2.3` と25-skill membershipを維持した。plugin未収録の`implement-spec` / `retro`は導入していない。selected content hashは`sha256:30aaf1538e75a717db8608778e06e1c47ce38578f46fe88e53e599818cf30c9f`で、明示的なSkill tool呼出し、frontier question separator、setup未済時のuser pointerを含む。専用ordered gateはfrozen no-rewrite、audit 10/10、related contract 48/48、full Bats 396/396（Impeccable materialization 9件skip）、Claude/Codex両targetの25-skill discovery、isolated chezmoi dry-runを通過した。live skill directoryへのapplyは親initiativeの最終配備境界に残す（→ [ADR-0045](../docs/adr/0045-separate-llm-agents-and-apm-update-units.md)）。

2026-09-02 JST、Claude Code v2.1.257 の公式 release note（[GitHub Releases](https://github.com/anthropics/claude-code/releases/tag/v2.1.257)）を更新トリガーとして、実装入口で upstream default branch HEAD を一度だけ再確認し、`llm-agents.nix` の immutable revision を `ea1dc2132fb2669899dc8b3cbe6fe82ed10d23d6` から `775405507404a6c28246aec9a848e091d3d8478c` へ更新した。共有 nixpkgs（`nixpkgs_2` ノード）は据え置き、llm-agents とその推移依存（`bun2nix` を含む）だけを前進させた。3 system（x86_64-linux / aarch64-linux / aarch64-darwin）の package metadata は Claude Code 2.1.258、Codex 0.152.0、Copilot CLI 1.0.82（変化なし）、Antigravity CLI 1.1.23、RTK 0.46.0（変化なし）、APM 0.29.0（変化なし）、code-review-graph 2.3.8（local override、変化なし）で一致した。

Claude Code 2.1.257 の公式 CHANGELOG を確認した結果、auto mode への Containment Escape rule 追加（cloud metadata-credential 取得・egress 回避・cross-tenant reach の自動承認停止）、working directory 外への最初のファイル読み取り前の one-time prompt（`permissions.blockReadsOutsideWorkingDirectories`）、compound command / subshell 内での `permissions.ask` 迂回、`Read()`/`Edit()` deny ルールが `< file` リダイレクトや `tac`/`egrep` に適用されない不具合、plugin の command/agent/skill/hooks コンポーネント path が symlink 経由で自 plugin 外を読める不具合、linked worktree で sandboxed git が subdirectory `cd` 後に共有 `.git` 書込み権限を失う不具合、worktree 隔離 session が git 非関与の Bash loop / `$VAR` / `"$(…)"` / heredoc を「worktree 内に留まることを検証できない」として拒否する false-positive、teammate permission request の mailbox 競合二重応答、background daemon の複数安定化（起動失敗の待機、detach した background command の残存防止、stop 済み background subagent の monitor 残存防止、旧 binary background session の retire）が見つかった。worktree 隔離・auto mode の trust boundary・teammateMode: auto の信頼性に直結するため `minClaudeCode` を `2.1.252` から `2.1.257` へ引き上げた。pin 自体は 2.1.258 まで進むが、その内容（macOS 12 起動regressionと再送 permission approval のcontent欠落の2件のみ）に床上げ根拠となる記述がないため、床は 2.1.257 に留めた。

Codex 0.152.0 の公式 release note を確認した結果、cloud task request が信頼できない backend URL を拒否し redirect を無効化して保存済み credential を保護する修正、MCP tool のキャッシュ更新・remote plugin 変更をまたいだ可用性維持と認証再試行時の refreshed header 使用が見つかった。credential/trust boundary に直結するため `minCodex` を `0.151.0` から `0.152.0` へ引き上げた。同版で `tools.update_plan.enabled` が既定 disabled の opt-in 設定へ変わったが、この repo は ADR-0045 の判断のとおり元々同 flag を設定しておらず、挙動への影響はないため追加の設定変更はしない。

検証は `nix flake check --no-build --all-systems`（3 system で新 pin・新 floor が通過）、3 system の `nix build --dry-run` による7パッケージの version/store path 一致確認、x86_64-linux host での実 `nix develop` build と7 CLI (`claude` 2.1.258 / `codex` 0.152.0 / `copilot` 1.0.82 / `agy` 1.1.23 / `rtk` 0.46.0 / `apm` 0.29.0 / `code-review-graph` 2.3.8) の version 実測、`tests/nix-devshell.bats` 32/32、`tests/workflow-contract.bats` 16/16（Issue #204 時点の14/14から、後続の PR #209で2 testが増えた分）、full Bats suite 407中399/407まで行った。残る2件（`code-review-graph` FastMCP floor test、dogfood browser ownership test）はこのセッションのシェル環境の `FORCE_COLOR=3` に起因することを実験で確定（`FORCE_COLOR=0` で後者は7/7通過、前者は装飾を剥がした手動呼出しで正しい構造化出力を確認）。同じ実行で `tests/mattpocock-update-gate.bats` の6 testも一時的にfailしたが、原因は `LANG=en_US.UTF-8` によるロケール依存の GNU `sort` 収集順序差で、`LC_ALL=C` 実行で13/13通過を確認した。計8件はいずれもこの Tool Snapshot 差分と無関係な、このセッション固有の環境変数に起因する事象と確認済み（詳細は [ADR-0045](../docs/adr/0045-separate-llm-agents-and-apm-update-units.md) 追記）。aarch64-linux / aarch64-darwin の実機実行、2.1.257 の床上げ根拠そのもの（Containment Escape rule 等の機能的smoke）の interactive 再現は未確認のまま。APM manifest/lock は変更していない（別更新単位、ADR-0045）。判断根拠は [ADR-0045](../docs/adr/0045-separate-llm-agents-and-apm-update-units.md) の追記を参照する。

2026-09-04 JST、GPT-6 Astra を明示設定できる Codex 0.153.1 と Fast tier 表示を訂正した 0.153.2 の公式 release note を確認した。実装入口で再確認した `llm-agents.nix` default branch HEAD `10e3dca999e12a0d07f1e9e470707f4386dc3178` は Codex 0.153.0 までのため、既存 pin と他 CLI を動かさず、direct Codex package の `version` / source hash / `cargoHash` だけを 0.153.2 へ local override した。V8 は pin 側と同じ 150.4.0 なので3 systemの既存 artifact hashを再利用する。`minCodex` と既定モデルはそれぞれ `0.153.2` / `gpt-6-astra` へ上げ、`xhigh`、subagent の `gpt-5.6-luna` / `high`、experimental context management を設定しない契約は維持する。upstream が 0.153.2 以上を収録した snapshot へ次回更新するとき、この一時 override を削除する。

検証は Codex 管理設定 63/63、nix-devshell 32/32、`nix flake check --no-build --all-systems`、3 system の devShell closure がそれぞれ `codex-0.153.2` derivation を参照すること、x86_64-linux host の実 devShell buildと `codex-cli 0.153.2`、`gpt-6-astra` / `xhigh` override の strict-config 読み込みまで通過した。aarch64-linux / aarch64-darwin は derivation 評価のみで実機実行は未確認、GPT-6 Astra の実リクエストは段階的 rollout と利用資格に依存するため未確認である。未 merge の task worktree から live HOME への `chezmoi apply` は行っていない。

同日の follow-up 診断では、Codex 0.153.2 の bundled catalog に `gpt-6-astra` が含まれていても非表示であり、この ChatGPT 認証アカウントの更新 catalog には同モデルがなく、明示リクエストも unsupported model の 400 応答になった。[OpenAI の GPT-6 Astra model page](https://developers.openai.com/api/docs/models/gpt-6-astra) も Trusted Access Program から各プラン/APIへ段階展開中としているため、CLI 対応と account availability を別の gate として扱う。0.153.2 local override は維持し、管理 config の既定モデルだけを実リクエスト確認済みの `gpt-5.6-sol` / `xhigh` へ戻す。Astra は認証後 catalog への出現と実リクエスト成功を確認してから別変更で既定化する。

2026-09-05 JST、`llm-agents.nix` の default branch HEAD を一度だけ確認し、immutable revision `896d09ccef580902e01e716e6f4646421087c252` へ更新した。3 system の package metadata は Claude Code 2.1.261、Codex 0.153.4、Copilot CLI 1.0.83、Antigravity CLI 1.1.27、RTK 0.48.0、APM 0.29.0、code-review-graph 2.3.8 で一致する。Codex 0.153.4 が Astra の bundled picker 表示と model 未指定時の default を修正したため、0.153.2 の local override を削除して cacheable な direct upstream package へ戻した。

Claude Code は 2.1.260 で `permissions.blockReadsOutsideWorkingDirectories` が macOS の user git config と worktree-isolated subagent 自身の checkout を隠す不具合を修正し、2.1.261 で background agent resume の tight loop、agent-team teammate の tool/skill announcement 再送、危険な `rm -rf` 検出を修正・強化したため、`minClaudeCode` を 2.1.261 へ上げた。managed settings では同 block を有効にし、global contract に必要な `~/runtime` と既存 job state の `~/.claude/jobs` だけを additional directory にした。`~/runtime` への file edit は `Edit(~/runtime/**)` deny で拒否し、読み取りだけを許可する。`~/.agents/skills`、`~/.gitconfig`、共有 `.git` は境界へ追加しない。詳細は [調査ノート](../docs/research/claude-code-block-reads-2026-09-05.md) を参照する。

同日の account model catalog では `gpt-6-astra` が visible になり、Codex 0.153.2 の `codex exec --model gpt-6-astra` も実応答に成功した。OpenAI Docs は Astra を複雑な推論・coding の第一候補、Terra を品質とコストの均衡、Luna を cost-sensitive/high-volume 向けとしているため、managed main model を `gpt-6-astra` / `xhigh`、default subagent を `gpt-5.6-terra` / `high` にする。official docs が列挙しない `ultra` は管理値にせず、repository の delegation policy を維持する。

候補runtimeではClaude Code 2.1.261のprimary/additional direct read、outside/symlink/Bash redirectの拒否、global git configを値非表示で参照するGit操作、worktree-isolated subagent own checkoutのreadを確認した。Codex 0.153.4はmanaged configのstrict parseが成功し、`gpt-6-astra`実リクエストも`ASTRA_01534_OK`を返した。詳細なClaude matrixと未確認axisは[調査ノート](../docs/research/claude-code-block-reads-2026-09-05.md)を参照する。

2026-09-08 JST、Issue #243 の第1更新単位として `llm-agents.nix` を `868527bc9eb4e8bee8610fa1d4027fbb37cfc012` へ更新する。Claude Code 2.1.263、APM 0.30.0、Herdr 0.9.0 が候補となり、Codex 0.153.4、Copilot CLI 1.0.83、Antigravity CLI 1.1.27、RTK 0.48.0 は不変。品質 floor とモデル・権限設定を維持し、通常スキルと Impeccable はそれぞれ前段の merge を待つ別単位にする。全6 devShell の評価、Linux 両 shell の build / 7 CLI 起動、隔離 Herdr の再接続・server 再起動が成功した。採用範囲と残る gate は[Verification Matrix](../docs/research/ai-tool-snapshot-243.md)を参照する。

## Google Workspace CLI（gwscli）

コミュニティ製 `gws` は devShell から外した。Google 公式の Workspace CLI は `gwscli` で、Nix では管理せず、公式 install script（`curl -fsSL https://dl.google.com/workspace-cli/install.sh | bash`、`~/.local/bin`、`GWSCLI_INSTALL_DIR` で変更）で手動導入する。更新は install script の再実行だけで行う。配布 URL に版がなく、公式文書にチェックサム・署名の手段がないため Nix の hash 固定は採らない。同梱 skill が必要になった場合は、直接配置せず `apm.yml` への追加候補として提示する。

2027-02-01 から AI agent が駆動する Workspace 利用に Google MCP / 公式 CLI の要件が技術的に強制される。AI agent に `gwscli` を使わせる前に規約の最新版を確認する。`gwq` は Google と無関係で、`agy` は人が直接起動するか skill 同期（`sync_agy`）だけで使う。AI CLI は公式 installer で導入する（[ADR-0097](../docs/adr/0097-install-claude-code-with-the-native-installer.md)）。判断の根拠と再検討の条件は [調査記録](../docs/research/tool-distribution-official-vs-llm-agents-20261130.md) を参照する。

## claude-code 2.1.199 以降の挙動変更（設計→実装ワークフローへの影響）

以下は release 更新時の認識記録であり、現在の managed settings は上記「Claude Code / Codex マルチランタイム」を正とする。ワークフロー側ドキュメント（CLAUDE.md の設計→実装ワークフロー / [skill-harness](skill-harness.md)）からはここを参照する。

- **subagent が既定で background 実行**（2.1.198）— 委譲中も本流が進み完了通知が来る。`teammateMode: auto` と整合。
- **worktree 完了時に自動 commit / push / draft PR**（2.1.198）— `claude agents` 起動の background agent は worktree でのコード作業を終えると停止して尋ねず自動で draft PR を開く。native worktree での作業と `implement-spec` の draft PR 作成やユーザー依頼による PR 公開が重なるため、公開前に同じ topic branch の既存 PR を確認する。
- **stacked slash-skill が先頭 5 個までロード**（2.1.199）— `/skill-a /skill-b ...` で先頭 skill だけでなく先頭 5 個を全ロード。user-invoked チェーンの連結起動に効く。
- **subagent の error 伝搬修正**（2.1.199）— rate-limit / API error を「成功」と誤報せず親へ正確に伝える。多 agent 実行の信頼性が上がる。
- **Explore agent が main model を継承**（opus cap, 2.1.198）／**`/agents` wizard 削除**（`.claude/agents/` 直接編集 or Claude に依頼）。
- **default permission mode が `"default"` → `"Manual"` へ変更**（2.1.200）— 当時は `defaultMode` を明示せず upstream default を受けていた。現在は user settings の `permissions.defaultMode: auto` で直接起動時の既定を固定し、`skipDangerousModePermissionPrompt` / `skipAutoPermissionPrompt` と併用する。
- **AskUserQuestion がアイドルでも既定で自動継続しなくなった**（2.1.200）— `CLAUDE_AFK_TIMEOUT_MS` でアイドル自動継続へオプトイン可能だが、選択は自分で行いたいため意図的に設定せず、既定（自動継続しない）のままにしている。
- **background session の安定化**（2.1.200）— sleep/resume 後や stale セッション再開時の途中終了、stale daemon による乗っ取りを修正。
- **`/review <pr>` が単一パスに戻り、複数エージェントレビューは `/code-review <level> <pr#>` に変更**（2.1.202）— `code-review` は Claude Code 本体の built-in skill 名でもあり、この repo は同名の `code-review` skill（mattpocock 経由 vendored、`~/.claude/skills/code-review`）を導入済み。2.1.204 バイナリの文字列解析で「同名の project skill は built-in skill を完全に shadow する（例外は project-specific な追記を許す `verify` のみ）」という設計文言を確認済み。`code-review` は例外に含まれないため、この repo の `/code-review` は常にこの repo 自身の Standards/Spec レビュー skill が実行され、ネイティブの multi-agent ultra-review には衝突しない。
- **worktree 隔離済み subagent が親 checkout でコマンドを実行してしまう不具合を修正**（2.1.203）— task worktree の隔離保証そのものに関わるバグ。
- **background daemon の auto-upgrade 失敗が実行中の全 background session を巻き添えに停止させる不具合を修正**（2.1.203）。
- **`claude agents` 復帰時に実行中の subagent を無言で停止し最初からやり直してしまう不具合を修正**（2.1.203）— 進行中の作業が黙って失われる問題。
- **多数の git worktree を持つ repo でのセッション再開の遅延/メモリ肥大**（2.1.202）・**`Bash` の "argument list too long" 失敗**（2.1.203）を修正 — `worktree-gc` が対象とする「worktree が溜まった」状況と重なる。
- **background agent の working directory が削除/置換/無効化された場合、crash-loop せず明確なエラー1回で失敗するよう変更**（2.1.203）— `worktree-gc` が worktree を回収した後もその worktree で agent が生きていたケースに対応。
- **ヘッドレスセッションで `SessionStart` hook のイベントがストリーミングされず、リモートワーカーが hook 実行中に idle-reap してしまう不具合を修正**（2.1.204）。
- **auto mode が session transcript file の改ざんをブロック**（2.1.205）— transcript 上の偽承認や履歴改ざんを前提にした権限逸脱を防ぐ方向の修正。
- **background agent の状態表示・attach・PR linking を修正**（2.1.205）— resumed agent が failed/completed のまま残る表示、mid-upgrade restart 中の `claude attach` error、30K inline limit を超える Bash output 内で作られた PR の session linking 漏れに対応。
- **Windows worktree removal / file watcher crash を修正**（2.1.205）— worktree 内の NTFS junction / directory symlink で worktree 外を削除する事故、directory scan 中に watcher が閉じた場合の crash を修正。
- **`EnterWorktree` が `.claude/worktrees/` 外への進入時に確認を挟むよう変更**（2.1.206）— native 管理外の既存 worktree へ進入する際の確認に関わる変更。
- **background agent が Claude Code 更新直後にバックグラウンドで即時アップグレードされるよう変更**（2.1.206）— attach 時の stale-session upgrade 待ちを解消。
- **agent teams で不正な teammate mailbox メッセージによる crash loop を修正**（2.1.207）— 1 秒おきにエラーを繰り返しメールボックスファイルの手動削除が必要だった不具合。`teammateMode: auto` を使うこの repo に直撃する。
- **background session が git worktree 内で resume した状態から cold reopen した際に空表示になる不具合を修正**（2.1.207）。
- **最後の `worktree.sparsePaths` worktree 削除後も `extensions.worktreeConfig` が repo の `.git/config` に残留する不具合を修正**（2.1.207）— go-git 系ツール（`tea` 等）を壊す。
- **rules glob / skill path / `.ignore` / `.worktreeinclude` の不正な bracket pattern がファイル読み込み・ファイル候補提示・worktree 作成を壊す不具合を修正**（2.1.207）。
- **background agent への返信を配信失敗時に保存し、session restart 後に再送**（2.1.208）— agent への steer が無言で失われる問題を修正。
- **更新後の background-session attach と daemon の世代管理を修正**（2.1.208）— 実行中の `claude agents` が起動元 binary の置換後に attach 不能になる問題を直し、旧 daemon が新 worker を古い binary へ巻き戻さないようにした。
- **agent view の worktree 削除を安全化**（2.1.208）— rename 済み branch の worktree も削除でき、未 push commit は破壊せず、worktree を保持した session row も残す。再利用した worktree 名は現在の base へリセットされる。
- **Remote Control の background agent / workflow progress 可視化を修正**（2.1.208）— terminal-hosted session へ attach した client が task state の変化まで進捗を見られない問題を修正。
- **長時間・多 agent・多 MCP session の資源使用を抑制**（2.1.208）— MCP/LSP/hook/tool-result のメモリリーク、agent view の画像保持、tool-pool 再構築コスト、edit-heavy transcript/checkpoint 肥大を修正・削減。
- **worktree 隔離と background agent の tool restriction を強化**（2.1.222）— worktree session / subagent が main checkout に destructive git command を実行できる問題と、background task で PreToolUse auto-allow hook が tool restriction を迂回できる問題を修正。
- **auto mode に Containment Escape rule を追加**（2.1.257）— cloud metadata-credential 取得・egress 回避・cross-tenant reach を、環境が想定済みと明示しない限り自動承認しなくなった。`permissions.defaultMode: auto` を主用するこの repo の trust boundary に直結する。
- **auto mode で working directory 外への最初のファイル読み取り前に one-time prompt を追加**（2.1.257）— `permissions.blockReadsOutsideWorkingDirectories` でブロックも選べる。worktree 隔離を前提にする運用でも、隔離外の read が無条件で自動承認されないよう変わった点に注意。
- **`CLAUDE_CODE_SUBAGENT_MODEL_FORCE` を追加**（2.1.257）— `CLAUDE_CODE_SUBAGENT_MODEL`（またはメインモデル）を per-spawn / agent 定義の model override を無視して全 subagent に強制適用できる。現状 `settings.json.tmpl` では未設定。
- **worktree 隔離済み session が git に触れない Bash loop / `$VAR` 参照 / `"$(…)"` / heredoc を「worktree 内に留まることを検証できない」として拒否していた false-positive を修正**（2.1.257）— 本 Tool Snapshot 更新作業そのものが `nix eval` を含む単純な単発コマンドまで拒否される事例に遭遇しており、2.1.257 はこの種の拒否を軽減するが根絶するものではない（`nix eval` 自体は 2.1.257 到達後もこの session で拒否され続けた）。

### Advisor tool（experimental, 2.1.200 時点でも undocumented）

`settings.json.tmpl` の `CLAUDE_CODE_ENABLE_EXPERIMENTAL_ADVISOR_TOOL` + `advisorModel: "opus"` で、より高性能なモデル（advisor）が会話全体を読んで途中で助言する [Advisor tool](https://platform.claude.com/docs/en/agents-and-tools/tool-use/advisor-tool)（Anthropic API 側の beta 機能）を Claude Code 本体にも既定で有効化している。

- 2026-07 の調査時点では GitHub Release Notes（v2.1.200）に記載のない機能だった。インストール済みバイナリの文字列解析で存在と挙動を確認: env var 未設定でも内部の段階的ロールアウトフラグ（`tengu_sage_compass2`）で一部セッションは既に有効化されうる。env var を明示すると (a) そのロールアウトフラグをバイパスして強制 ON、(b) `advisorModel` の互換性チェック（advisor はベースモデル以上の能力が必要、という catalog 上の rank 比較）も丸ごとスキップされる。
- 緊急停止用に `CLAUDE_CODE_DISABLE_ADVISOR_TOOL` という kill switch も存在する。
- advisor 呼び出しは advisor モデルのレートで別課金され、コスト・レイテンシが増える（`effortLevel: high` と方向性は同じだが二重に効く）。
- `tengu_sage_compass2` フラグや互換性チェックのバイパス挙動は、公式ドキュメントではなくインストール済みバイナリの文字列解析から得た非公式情報。再検証のトリガーは `minimumVersion` の引き上げではなく **実際に動く `claude --version` の変化**（native installer の版は下限と別に進む）。版が変わったらこの節も併せて確認し、内部実装が変わっていないかを見ること。

2026-11-18 時点では [Claude Code の公式 advisor 資料](https://code.claude.com/docs/en/advisor)が `advisorModel` と Opus 5.5 → Fable の組合せを説明している。2026-11-30 に実行 `sonnet`、advisor `opus` へ戻した（Opus は候補 alias で Sonnet 以上の rank。公式対応表での照合は未実施）。以下のバイナリ調査は各日付の履歴であり、現行版の内部構造を保証しない。2026-11-18 の Fable 構成で必要だった利用資格・usage credits の同意は、現行の管理値には不要。実 advisor 呼出しは未確認。

- 2026-07-08、床上げ（2.1.200→2.1.204）に伴い 2.1.204 バイナリ（`.claude-wrapped`）を `strings` で再検証。kill switch（`CLAUDE_CODE_DISABLE_ADVISOR_TOOL`）→ env var バイパス（`CLAUDE_CODE_ENABLE_EXPERIMENTAL_ADVISOR_TOOL`）→ `tengu_sage_compass2` フラグ判定、advisorModel のランク互換性チェックという構造は変化なし。v2.1.204 の GitHub Release Notes にも記載なし（undocumented のまま）。
- 2026-07-10、床上げ（2.1.204→2.1.205）では release note 上 advisor tool への言及が無く、設定変更も行わない。
- 2026-07-13、床上げ（2.1.205→2.1.207）に伴い 2.1.207 バイナリを再検証しようとしたところ、Claude Code の auto mode 分類器が「バイナリの kill switch / bypass 挙動を探すリバースエンジニアリング」と判定し、周辺文脈を抽出する詳細解析コマンドをブロックした。ブロック前に取得できたのは4トークンの出現回数（`CLAUDE_CODE_DISABLE_ADVISOR_TOOL` 3件、`CLAUDE_CODE_ENABLE_EXPERIMENTAL_ADVISOR_TOOL` 4件、`tengu_sage_compass2` 2件、`advisorModel` 18件、いずれも 0 ではない）のみで、これは各文字列が バイナリ内に存在することしか示さない。kill switch → env var バイパス → `tengu_sage_compass2` 判定 → advisorModel のランク互換性チェックという**構造・挙動そのものは 2.1.207 で未検証**（2.1.204 時点の構造と一致するとは断定できない）。次回の床上げ時に必要なら、ユーザー自身の手元での `strings` 実行に切り替えること。v2.1.205–2.1.207 の GitHub Release Notes にも advisor tool への言及はない（undocumented のまま）。
- 2026-07-14、床上げ（2.1.207→2.1.208）では公式 release note に advisor tool への言及がなく、前回と同じ理由で binary の詳細解析は行っていない。2.1.204 時点で確認した内部構造が 2.1.208 でも同じとは断定せず、設定変更もしない。
- 2026-07-28、pin 更新（claude-code 2.1.219→2.1.220）では changelog が "Bug fixes and reliability improvements" の一行のみで advisor tool への言及がない。床は据え置いたが、実際に動く binary は 2.1.220 になる。binary の詳細解析は 2026-07-13 と同じ理由（auto mode 分類器がリバースエンジニアリング判定でブロックする）で行っていないため、**2.1.204 時点で確認した内部構造が 2.1.220 でも同じかは未確認**。設定変更もしない。
- 2026-09-02、床上げ（2.1.252→2.1.257、pin は 2.1.258）に伴い再検証トリガーを踏んだ。今回は初めて GitHub Release Notes（v2.1.257）に advisor 機能が間接的に言及された：「Fixed sessions with an advisor model set missing the prompt cache on background requests (compaction, `/recap`, prompt suggestions) and re-sending the full conversation uncached each time」。これは kill switch / bypass / `tengu_sage_compass2` の構造そのものではなく、advisor model 設定済み session の background request（compaction 等）でのプロンプトキャッシュ欠落を修正したという、機能面の changelog 記載であり、advisor tool の存在自体が undocumented であることに変わりはない。binary の `strings` 再検証は本更新のタスク（floor bump とその検証)のスコープ外として実施しておらず、2.1.204 時点で確認した kill switch → env var バイパス → `tengu_sage_compass2` 判定 → advisorModel ランク互換性チェックの構造が 2.1.257/2.1.258 でも同じかは**引き続き未確認**。次回この節を扱う回で、ユーザー環境での `strings` 実行に切り替えて再検証すること。
- 2026-09-23、Opus 5.5 対応のための床上げ（2.1.277→2.1.280、pin も 2.1.280）を機に再検証トリガーを踏んだ。2.1.280 バイナリ（`.claude-wrapped`）を `strings` で再検証したところ、今回は auto mode 分類器にブロックされず周辺コードの直接取得に成功した（2026-07-13/07-28/09-02 は件数のみでブロックされていた）。4トークンの出現回数は `CLAUDE_CODE_DISABLE_ADVISOR_TOOL` 4件・`CLAUDE_CODE_ENABLE_EXPERIMENTAL_ADVISOR_TOOL` 4件・`tengu_sage_compass2` 2件・`advisorModel` 38件で、いずれも 2.1.204 時点から変化なし。取得できたコードから、`qb()`（kill switch `CLAUDE_CODE_DISABLE_ADVISOR_TOOL` → env var `CLAUDE_CODE_ENABLE_EXPERIMENTAL_ADVISOR_TOOL` → `tengu_sage_compass2` フラグの順で判定）・`hm()`（env var の直接読み取り）・advisor モデル候補 `NB() = ["fable","opus","sonnet"]` を `advisor_rank` の有無でフィルタ・rank 比較（`zH=2` を閾値とする `Dk()`/`hne()`）という構造が 2.1.204 時点の記述と一致することを確認した。これは kill switch → env var バイパス → `tengu_sage_compass2` 判定 → advisorModel ランク互換性チェックという構造そのものをコードレベルで裏付けた初めての再検証である。`settings.json.tmpl` の `advisorModel: "opus"` は `NB()` の候補セットに含まれる generic alias のままであり、2.1.280 がデフォルト Opus モデルを Opus 5.5 に変更したことと合わせて、pin 更新だけで advisor が Opus 5.5 を使うようになる経路が構造面でも裏付けられた。
- 2026-09-24、床上げ（2.1.280→2.1.281、pin も 2.1.281）を機に再検証トリガーを踏んだ。2.1.281 バイナリ（`.claude-wrapped`）を `strings` で再検証したところ、今回も auto mode 分類器にブロックされず取得に成功した。4トークンの出現回数は `CLAUDE_CODE_DISABLE_ADVISOR_TOOL` 4件・`CLAUDE_CODE_ENABLE_EXPERIMENTAL_ADVISOR_TOOL` 4件・`tengu_sage_compass2` 2件・`advisorModel` 38件で、2.1.280 時点から変化なし。取得できたコードは（minifier が振る変数名自体は 2.1.280 の `qb()`/`hm()`/`NB()`/`zH`/`hne()`/`Dk()` から変わっているが）構造として同一で、kill switch（`if(a.CLAUDE_CODE_DISABLE_ADVISOR_TOOL||...)return!1`）→ env var バイパス（`if(a.CLAUDE_CODE_ENABLE_EXPERIMENTAL_ADVISOR_TOOL)return!0`）→ `tengu_sage_compass2` フラグ判定（`x("tengu_sage_compass2",{}).enabled??!1`）という順序、advisor モデル候補配列 `["fable","opus","sonnet"]`、rank 比較の閾値 `2`、"has no advisor rank in the model catalog. Switch to a public model alias (opus, sonnet, fable)..." という fallback メッセージ文言をいずれも確認した。`settings.json.tmpl` の `advisorModel: "opus"` は引き続きこの候補配列に含まれる generic alias であり、pin 更新後も advisor 経路は変化しない。
- 2026-09-26、床上げ（2.1.281→2.1.283、pin も 2.1.283）を機に再検証トリガーを踏んだ。2.1.283 バイナリ（`.claude-wrapped`）を `strings` で再検証したところ、今回も auto mode 分類器にブロックされず取得に成功した。4トークンの出現回数は `CLAUDE_CODE_DISABLE_ADVISOR_TOOL` 4件・`CLAUDE_CODE_ENABLE_EXPERIMENTAL_ADVISOR_TOOL` 4件・`tengu_sage_compass2` 2件で 2.1.281 時点から変化なし（`advisorModel` は 38→39 件、モデルカタログへのエントリ追加分と見られ advisor 経路とは無関係）。取得できたコードは（minifier が振る変数名自体は 2.1.281 の識別子から変わっているが）構造として同一で、kill switch（`if(a.CLAUDE_CODE_DISABLE_ADVISOR_TOOL||Oj())return!1`）→ 追加条件（`Pe()==="firstParty"&&cg()`）→ env var バイパス（`if(a.CLAUDE_CODE_ENABLE_EXPERIMENTAL_ADVISOR_TOOL)return!0`）→ `tengu_sage_compass2` フラグ判定（`x("tengu_sage_compass2",{}).enabled??!1`）という順序、advisor モデル候補配列 `["fable","opus","sonnet"]`、"has no advisor rank in the model catalog. Switch to a public model alias (opus, sonnet, fable) or set CLAUDE_CODE_ENABLE_EXPERIMENTAL_ADVISOR_TOOL=1." という fallback メッセージ文言、model catalog の `advisor_rank` フィールド（例: `claude-sonnet-5` は `advisor_rank:2`）をいずれも確認した。`settings.json.tmpl` の `advisorModel: "opus"` は引き続きこの候補配列に含まれる generic alias であり、pin 更新後も advisor 経路は変化しない。
- 2026-09-29、Sonnet 5.5 対応のための床上げ（2.1.283→2.1.284、pin も 2.1.284）を機に再検証トリガーを踏んだ。2.1.284 バイナリ（`.claude-wrapped`）を `strings` で再検証したところ、今回も auto mode 分類器にブロックされず取得に成功した。4トークンの出現回数は `CLAUDE_CODE_DISABLE_ADVISOR_TOOL` 4件・`CLAUDE_CODE_ENABLE_EXPERIMENTAL_ADVISOR_TOOL` 4件・`tengu_sage_compass2` 2件・`advisorModel` 39件で、2.1.283 時点から変化なし。取得できたコードは（minifier が振る識別子自体は変わっているが）構造として同一で、kill switch（`function xat(){if(a.CLAUDE_CODE_DISABLE_ADVISOR_TOOL||RK())return!1;return Ie()==="firstParty"&&wg()}`）→ env var バイパス（`function Rw(){if(!xat())return!1;if(a.CLAUDE_CODE_ENABLE_EXPERIMENTAL_ADVISOR_TOOL)return!0;return x("tengu_sage_compass2",{}).enabled??!1}`）という順序、advisor モデル候補配列 `var AK=["fable","opus","sonnet"]`、rank 比較の閾値 `var vK=2`、"has no advisor rank in the model catalog. Switch to a public model alias (opus, sonnet, fable) or set CLAUDE_CODE_ENABLE_EXPERIMENTAL_ADVISOR_TOOL=1." という fallback メッセージ文言をいずれも確認した。model catalog に `{id:"claude-sonnet-5-5",family:"sonnet",display_name:"Sonnet 5.5",...,advisor_rank:3}` が追加され、`aliases.sonnet.default` が `claude-sonnet-5` から `claude-sonnet-5-5` に変わったことを確認した。`settings.json.tmpl` の `advisorModel: "opus"`（advisor 用）と `"model": "sonnet"`（実行モデル用）はいずれもこの候補配列・alias 解決に含まれる generic alias のままであり、pin 更新だけで実行モデルが Sonnet 5.5 に追従し、advisor モデル経路（Opus 5.5 のまま）は変化しないことが構造面でも裏付けられた。あわせて、Sonnet モデルの safeguard 通知定数に `PREV_SONNET_ID` / `PREV_SONNET_NAME` が `SONNET_ID` / `SONNET_NAME` と対で新設されたことを確認した（2.1.284 の CHANGELOG にある "Changed the notice shown when a Sonnet model's safeguards flag a message to explain why it happened and to offer editing and retrying" に対応する構造変化）。
- 2026-11-18、pin 2.1.327 の公開 `.claude-wrapped` を再検証した。kill switch → experimental env var → `tengu_sage_compass2` の順序、候補 `fable` / `opus` / `sonnet`、`advisor_rank` の取得と比較・閾値2を確認した。出現件数は kill switch 4、experimental env var 6、feature flag 2、`advisorModel` 103。provider 判定に加えて利用資格・Fable の同意に関わる追加条件があり、rank 比較の env var バイパスを利用資格の保証とは扱わない。管理設定の Opus / Fable は公式の対応表で照合し、実 advisor 呼出しは未確認とする。
- 2026-11-30、pin 2.1.332 の公開 `.claude-wrapped` を再検証した。kill switch・experimental env var（出現4件）・`tengu_sage_compass2`（2件）・候補 `["fable","opus","sonnet"]` を確認した。構造は変化しており、kill switch に provider 判定が加わり、rank 比較は catalog の runtime 行の `advisor_capability_rank` を優先し、無ければ compile 済みの `advisor_rank` を使う。詳細と結果は [更新記録](../docs/research/update-tools-skills-20261130.md) を参照する。
- 2026-12-11、pin 2.1.341 の公開 `.claude-wrapped` を再検証した。出現件数は kill switch `CLAUDE_CODE_DISABLE_ADVISOR_TOOL` 1、experimental env var 2、`tengu_sage_compass2` 1、`advisorModel` 3、`advisor_capability_rank` 1、`advisor_rank` 1 で、2.1.332 時点（4／4／2／ほか）から大きく減った。kill switch と experimental env var の初出は環境変数名の一覧表の中、`tengu_sage_compass2` はフラグ名の一覧表の中、`advisor_capability_rank` はフィールド名の一覧表の中にあり、判定の分岐を含む JS 文面は文字列として取り出せなかった。判定の順序と rank 比較の式は確認できていない（構造は未検証）。確認できたのは次のユーザー向け文言: `…has no advisor rank in the model catalog. Switch to a public model alias (opus, sonnet, fable) or set CLAUDE_CODE_ENABLE_EXPERIMENTAL_ADVISOR_TOOL=1.`、`(advisor must be at least as capable as the base model) is not a valid advisor model`、`[AdvisorTool] Server-side tool enabled with`。これらから、env var による catalog 外 model の許容と、advisor は主 model 以上の能力が必要という条件が残っていると読める［推論］。管理値は `model: sonnet`、`advisorModel: opus`（Opus は Sonnet 以上の候補）。実 advisor 呼出しは未確認。次回の再検証では、静的解析ではなく実行時の挙動で確認する方法を検討する。
- 経緯・判断根拠は [ADR-0005](../docs/adr/0005-advisor-tool-default-enable.md)、今回の再検証は [2026-11-18 の更新記録](../docs/research/update-tools-skills-20261118.md)を参照。過去の再検証は [ADR-0069](../docs/adr/0069-update-llm-agents-snapshot-for-sonnet-5-5.md) / [調査ノート 2026-09-29](../docs/research/llm-agents-and-apm-update-2026-09-29.md)、[ADR-0068](../docs/adr/0068-update-llm-agents-snapshot-and-apm-payload-20260926.md) / [調査ノート 2026-09-26](../docs/research/llm-agents-and-apm-update-2026-09-26.md) を参照。

関連: [architecture](../docs/architecture.md) / [skill-harness](skill-harness.md)

2026-09-08 JST、Issue #243 第3単位は通常APM更新のmerge `b6d0030`から開始する。Impeccable skill 4.2.2 / launcherをAPM、engine 0.1.3をNixの固定release assetで供給し、`IMPECCABLE_BIN`経由で既存のClaude / Codex global PostToolUse・Stopを継続する。engine未配備時はlauncherに入らず、正常なfindingは透過、失敗出力は破棄する。理由付き抑制とproject設定・cacheの所有先を維持する。上流contextがglobal manifestを探索しない既存の制限と、live配備前に確認した実体・検査範囲は[ADR-0053](../docs/adr/0053-separate-impeccable-skill-and-engine.md) / [Verification Matrix](../docs/research/impeccable-engine-243.md)に記録する。

2026-09-10 JST、Issue #288でAI snapshotを`e320800dd9dc2b156bfa77fbeeb00e9e7295f3a9`へ更新し、Claude Code 2.1.267、Codex 0.154.0、Antigravity CLI 1.2.0を採用した。Copilot 1.0.83、Herdr 0.9.0、RTK 0.48.0、APM 0.30.0、CRG 2.3.8と品質floorは維持する。既存source-only inputからFastMCP 3.4.7、defuddle 0.19.3、markitdown 0.1.7を取得し、parser 0.13.0との組み合わせでCRG buildとread-only MCPを確認した。3system評価、host build・25CLI probe、隔離Herdr、関連36テスト、新Codexの管理config parserを検証した。モデル・権限設定やadvisorの利用方針は変更せず、非公開内部構造は引き続き未確認とする。source/live境界と版ごとの結果は[更新記録](../docs/research/update-288-ai-tools.md)を参照する。

2026-09-15 JST、AI snapshot を `1dedf84794052aa7569df5b8335de60aee97af35` へ更新し、Claude Code 2.1.270、Antigravity CLI 1.2.2、RTK 0.49.0 を採用する。Codex 0.154.0、Copilot 1.0.83、Herdr 0.9.0、APM 0.30.0 と品質 floor は維持する。APM 全19依存は配布対象が不変のため pin / lock を維持する。3 system 評価、Linux build、隔離 HOME の7 CLI 起動と RTK の承認判断を保持する hook 出力を確認した。モデル・権限・advisor 設定は維持し、advisor の非公開内部構造は未確認のままとする。全テストと受入・live apply の状況は[今回の更新記録](../docs/research/update-tools-skills-20260915.md)を参照する。

2026-09-16 JST、AI snapshot を `52aac5d0a0c206feaeb1889cbec62ad37dc8843e` へ更新し、Claude Code 2.1.272、Antigravity CLI 1.2.3 を採用する。Codex 0.154.0、Copilot 1.0.83、RTK 0.49.0、Herdr 0.9.0、APM 0.30.0 と品質 floor は維持する（Claude Code の関連リリースノートに trust boundary 直結の根拠なし）。APM は別更新単位として、19依存中 `remotion-dev/skills/skills/remotion-best-practices` のみ selected subtree の content hash 変化（version marker のみ）を確認し pin を `3b9e6561dababf40a485772a7cd641268bb7c365` へ進めた。他18依存は manifest の exact pin を維持する。うち `stablyai/orca` の `computer-use` / `orchestration` と `vercel-labs/skills/find-skills` は floating `(default)` 依存のため、selected subtree の content hash は不変のまま `apm.lock.yaml` の `resolved_commit` だけ revision-only に自然再解決された。残り15依存は lock の `resolved_commit` も無変化。3 system 評価、Linux build、隔離 HOME の7 CLI 起動、隔離 APM install の frozen no-rewrite・audit 10/10・両 target discovery を確認した。full suite は既知原因（`LANG=en_US.UTF-8` による mattpocock-update-gate 6件、main でも再現する dogfood/local-skills 10件の既存失敗）を除き成功した。全テストと受入・live apply の状況は[今回の更新記録](../docs/research/update-tools-skills-20260916.md)を参照する。

2026-09-22 JST、`private_dot_config/nix-devshell/flake.nix` の `llm-agents.url` に埋め込まれた exact revision を upstream default branch HEAD `9032892fd4d89bdad79c858a81aae1268ad2d191`（2026-09-21）へ書き換えて再ロックした（この設計では `nix flake update llm-agents` 単体では進まない）。3 system の package metadata は claude-code 2.1.278、codex 0.155.1、copilot-cli 1.0.87、antigravity-cli 1.2.7、rtk 0.49.0（変化なし）、apm 0.31.0、herdr 0.9.1、code-review-graph 2.3.9 で一致した。

Claude Code 2.1.273–2.1.277 の公式 CHANGELOG から、worktree 隔離済みセッションが nested shell expansion を含む Bash コマンドを受理してしまう不具合の修正（2.1.274、worktree 隔離破れ）、special な shell 変数を loop/assign するコマンドが permission check をすり抜けていた不具合の修正（2.1.274、permission bypass）、subagent/background agent の streamed reply が token usage・model id を欠く場合に結果配信されず failed 報告される不具合の修正（2.1.273、多 agent の error 伝搬）、plugin の LSP server 終了時に background session (`claude --bg`) ごと終了する不具合の修正（2.1.277、この repo は `enabledPlugins` に LSP を含むため直撃）、`--worktree` session でメイン repository の project skill が `.claude/skills` untracked のため読み込まれない不具合の修正（2.1.277、skill discovery）を確認した。いずれもこの repo の floor 判断基準（多 agent ワークフロー・worktree 隔離・permission/trust boundary の信頼性）に直結するため `minClaudeCode` を `2.1.261` から `2.1.277` へ引き上げた。pin 自体は 2.1.278 まで進むが、その内容（auto mode server-side classifier の billing 変更のみ）に床上げ根拠はない。

Codex 0.155.0 の公式 release note から、restricted WSL sandbox からの Windows-process escape 遮断と brokered shell snapshot の credential exposure 強化（この repo は WSL2 上で稼働するため直撃）、Unix SIGTERM 受信時の app-server stdio shutdown の graceful 化を確認した。この repo の Codex floor 判断基準（untrusted project instruction・managed deny-read・credential redaction・remote MCP・Unix shutdown）に合致するため `minCodex` を `0.153.4` から `0.155.0` へ引き上げた。0.155.1 は TUI の reasoning summary 既定値 revert のみで床上げ根拠にはならない。Copilot CLI・Antigravity CLI・RTK・code-review-graph は package metadata の追従のみで quality floor 対象外、Herdr 0.9.1 は bugfix のみで設定変更不要と判断した。

同日の通常 APM payload更新単位では、apm 0.31.0 の隔離 cwd/HOME で floating dependency を再解決した。`mizchi/skills` の upstream が `meta/` サブディレクトリを廃止しフラット構成へ移行したため、`apm install` が `Subdirectory 'meta/empirical-prompt-tuning' not found` で失敗した。`apm.yml` の依存パスを `mizchi/skills/meta/empirical-prompt-tuning` から `mizchi/skills/empirical-prompt-tuning` へ追従し、再解決に成功した。このパス追従でパッケージ全体の `content_hash` は `sha256:20e7fba9...` から `sha256:26042612...` へ変化する（`README.md` の install 例3箇所が新パスへ書き換わっただけで、`SKILL.md`/`SKILL-ja.md` の hash は不変）。実体差分は `stablyai/orca` の floating `orchestration` / `computer-use` の2件で、いずれも `SKILL.md` の routing 文言が upstream で更新されていた（`computer-use` は accessibility tree 操作の説明・programmatic path 優先の明記を含む全面改稿、`orchestration` は Playwright/CDP 誘導文言の簡素化）。`shadcn` / `find-skills` は resolved_commit のみ revision-only に前進し selected content hash は不変。`orca-cli` は exact pin `de0a91b9` のまま resolved_commit・content hash とも不変。他13依存（Impeccable skill・Matt Pocock full set・Effect-TS・modern-web-guidance・remotion-best-practices・herdr skill 等の exact pin 群）は不変のまま維持した。生成した lock は同じ隔離環境の `apm install --frozen --https` で SHA-256 一致・書き戻しなし、`apm audit --ci` 10/10 を確認した。

Impeccable skill pin（`cb56ed6c`）と Matt Pocock managed set（`6654f6b6`）はいずれも upstream default branch HEAD が進行していることを確認した（それぞれ `83c2c735...`、`c55ee460...`）が、専用の互換性ゲート（Design Hook 契約差分、workflow migration の ordered gate）が本更新単位のスコープ外のため据え置いた。採用判断と Verification Matrix は [ADR-0063](../docs/adr/0063-update-llm-agents-snapshot-and-worktree-trust-boundary.md)、一次情報と全依存差分は[調査ノート](../docs/research/llm-agents-and-apm-update-2026-09-22.md)を参照する。

2026-09-23 JST、OpenAI が GPT-6 Sol / GPT-6 Luna を発表し（[Introducing GPT-6 Sol and Luna](https://openai.com/index/introducing-gpt-6-sol-and-luna/)）、Codex 0.156.1（`codex doctor` 上で確認、pin は 0.155.1 のまま未変更）がモデルピッカーへ両モデルを追加した。GPT-6 ファミリーは Astra（最重要タスク向け flagship）/ Sol（complex coding・agentic workflows）/ Luna（cost-sensitive・high-volume）の3モデル構成となり、GPT-5.6 Terra に GPT-6 後継が存在しないことを確認した。既存インストール済み `codex 0.155.1`（`minCodex` 据え置き、pin 未変更）から `codex exec -m gpt-6-sol -c model_reasoning_effort=high` / `-m gpt-6-luna -c model_reasoning_effort=xhigh` を実行し、いずれも 400 にならず実応答（`SOL_HIGH_01551_OK` / `LUNA_XHIGH_01551_OK`）を確認した。0.156.1 の release note はモデルピッカーと rate-limit 切替文言のみでセキュリティ内容を含まないため、`minCodex` は[床上げ基準](../docs/adr/0047-test-quality-floors-through-package-outputs.md)を満たさず据え置く。managed main model を `gpt-6-astra` / `medium` から `gpt-6-sol` / `high` へ、subagent を `gpt-5.6-terra` / `high` から `gpt-6-luna` / `xhigh` へ変更した（人間の明示指示。Astra 継続案の検討は [ADR-0065](../docs/adr/0065-adopt-gpt-6-sol-and-luna-as-managed-models.md) を参照）。設計・レビュー時の提案先も `astra/xhigh` から `sol/xhigh` へ移る。採用判断と検証範囲は ADR-0065 を参照する。

2026-09-24 JST、`llm-agents.nix` を upstream default branch HEAD `8bec0ce1cbb0a39f8f08dc97a7635af847779f99`（2026-09-24）へ更新した。3 system の package metadata は claude-code 2.1.281、codex 0.156.1、copilot-cli 1.0.88、antigravity-cli 1.2.10 で一致し、rtk 0.49.0・apm 0.31.0・herdr 0.9.1・code-review-graph 2.3.9 は変化なし。

Claude Code 2.1.281 の公式 CHANGELOG から、auto mode / `--dangerously-skip-permissions` で削除対象がコマンド置換結果のみの再帰 `rm`（例: `rm -rf "$(pwd)"`）が Bash allow ルールに関わらず無承認実行されていた permission bypass の修正、NUL byte を含む permission rule がワイルドカード一致へ展開されていた不具合の修正、sandbox `excludedCommands` が `git rev-parse --git-dir` 等の正当な呼び出しに一致しなかった不具合の修正を確認した。この repo は `defaultMode: auto` を既定にしているため直撃する。`minClaudeCode` を `2.1.280` から `2.1.281` へ引き上げ、pin も同じ `2.1.281` に揃える。

前回（2026-09-23、ADR-0065）は Codex 0.156.1 の release note（0.156.0→0.156.1 の hotfix 差分、GPT-6 モデルカタログ追加のみ）だけを確認して `minCodex` を `0.155.0` に据え置いたが、実際に進んだ差分は `0.155.1`→`0.156.1` であり、0.156.0 自体の公式 release note を見落としていた。今回 `0.156.0` の GitHub Releases 本文を確認したところ、"Close sandbox isolation gaps involving inbound Windows connections, privileged Linux/macOS sockets, and writes through read-only macOS file handles" という sandbox isolation の修正があり、この repo の Codex floor 判断基準（sandbox・trust boundary の信頼性）に合致する。`minCodex` を `0.155.0` から `0.156.0` へ引き上げる（前回エントリの見落としを本エントリで訂正する）。0.156.1 自体は GPT-6 モデルカタログ追加のみで追加の床上げ根拠はない。Copilot CLI 1.0.87→1.0.88、Antigravity CLI 1.2.9→1.2.10 は非公開 changelog のため package metadata の追従のみとし quality floor 対象外。

同日の通常 APM payload 更新単位では、`apm outdated` が示した6件のうち4件で selected subtree の実差分を確認し pin を進めた。`herdrdev/herdr/skills/herdr` は同梱 Herdr バイナリが 0.9.1 になって以降 pin が 0.9.0 相当の `b99002ac` のまま据え置かれていたため、`--machine` 経由のリモート SSH machine 操作手順の追加を含む実差分を確認し `065ef9d6`（v0.9.1）へ進めた。`stablyai/orca/skills/orca-cli` は discovery 文言の簡素化（"Use Computer Use only when a visible window needs GUI control that a CLI, filesystem, or API cannot do."）を確認し、`apm` 自身が解決した commit `4a5afd70`（tag `v1.4.210` の commit `0afcaccc` と tree 内容は同一だが commit object が異なり、`apm audit --ci` の ref-consistency check は `apm` が解決した側の SHA を要求する）へ進めた。`remotion-dev/skills/skills/remotion-best-practices` は connected-compositions パターンの新設、multi-scene 構成の全面改稿、`Audio`/`Video` の `from` prop 移行、`render --frames` の追加を確認し `4.0.525`→`4.0.528`（commit `41b22eec`）へ進めた。`GoogleChrome/modern-web-guidance` は Anchor positioning・Grid lanes（masonry）の Baseline 状況更新を含む browser-support 記述の広範な更新を確認し `22ab18df`（v0.0.190）へ進めた。floating `(default)` 依存の `stablyai/orca` の `orchestration` / `computer-use` は前回サイクルと異なり resolved_commit が `059ee59a`→`122b8c25` へ進み selected content hash も変化した（lock 再生成時に自然反映、apm.yml は変更なし）。`mattpocock/skills` の pin `6654f6b6` は `apm outdated` が示す最新 tag `v1.2.3`（`6acc160e`）より39 commit 先行しており（`gh api .../compare` で実測）、既知の tag 専用比較に起因する false positive と確認した。生成した lock は同じ隔離環境の `apm install --frozen --https` で SHA-256 一致・書き戻しなし、`apm audit --ci` 10/10 を確認した。

採用判断と Verification Matrix は [ADR-0067](../docs/adr/0067-update-llm-agents-snapshot-and-apm-payload-20260924.md)、一次情報と全依存差分は[調査ノート](../docs/research/llm-agents-and-apm-update-2026-09-24.md)を参照する。

2026-09-26 JST、`llm-agents.nix` を upstream default branch HEAD `bbb0f9a24c3a5ce918f3d8103397ce08b20300e1`（2026-09-26、195 commit 先行）へ更新した。3 system の package metadata は claude-code 2.1.283、codex 0.157.1、antigravity-cli 1.2.11、rtk 0.50.0、apm 0.32.0 で一致し、copilot-cli 1.0.88・herdr 0.9.1・code-review-graph 2.3.9 は変化なし。

Claude Code 2.1.283 の公式 CHANGELOG から、managed `sandbox` settings のネストされた値が1つでも不正だとブロック全体が無視されていた fail-open な挙動を修正し、不正な値だけを fail closed（無効化）して残りのブロックは引き続き適用されるようにした修正を確認した。`minClaudeCode` を `2.1.281` から `2.1.283` へ引き上げ、pin も同じ `2.1.283` に揃える。

Codex は公式 GitHub Release Notes（`rust-v0.157.0`）から "Enforced network restrictions across redirects and ongoing HTTP and WebSocket traffic, including cancellation when policy changes revoke access." を確認した。redirect 追従中や実行中の HTTP/WebSocket 通信でのネットワーク制限適用漏れとポリシー変更時のアクセス取消漏れの修正であり、Codex floor 判断基準（sandbox・trust boundary の信頼性）に合致する。`minCodex` を `0.156.0` から `0.157.0` へ引き上げる。`0.157.1`（`gh api .../compare` で実測）は Windows daemon 起動まわりの修正のみで Linux/macOS に追加の床上げ根拠はない。Antigravity CLI 1.2.10→1.2.11、RTK 0.49.0→0.50.0、APM 0.31.0→0.32.0 は非公開 changelog または floor 対象外のため package metadata の追従のみとした。

同日の通常 APM payload 更新単位では、`remotion-dev/skills/skills/remotion-best-practices` が upstream default branch で `41b22eec`→`cf49eff5` へ1 commit 進み、`@remotion/motion-blur`（`<HtmlInCanvasMotionBlur>`、Remotion 4.0.529 で追加）の使用ガイダンス新設という実差分を確認し pin を進めた。`stablyai/orca/skills/orca-cli` は `apm outdated` が最新 tag `v1.4.212` を示すが `gh api .../compare` で pin が69 commit 先行・0 commit 遅れと確認し pin を維持、`GoogleChrome/modern-web-guidance` は upstream HEAD が不変のため維持、`mattpocock/skills` は前サイクルと同型の tag 専用比較 false positive（`ahead_by: 39, behind_by: 0`）を確認し維持した。floating `(default)` 依存（anthropics/skills の pdf・skill-creator、stablyai/orca の orchestration・computer-use、mizchi/skills/empirical-prompt-tuning）は resolved_commit が前進したが selected subtree の content hash はすべて不変（revision-only）と確認した。

隔離 APM install で、既存の配備済みファイルが残った状態から `apm install`（non-frozen）を再実行すると増分解決になり `deployed_file_hashes` が19依存中1件しか記録されない不完全な lock が生成されることを確認した。隔離ディレクトリを完全に空にしてから実行し直すことで、19依存すべてに `deployed_file_hashes` を含む完全な lock（`apm_version: 0.32.0`）を得た。生成した lock は同じ隔離環境の `apm install --frozen --https` で SHA-256 一致・書き戻しなし、`apm audit --ci` 10/10 を確認した。

採用判断と Verification Matrix は [ADR-0068](../docs/adr/0068-update-llm-agents-snapshot-and-apm-payload-20260926.md)、一次情報と全依存差分は[調査ノート](../docs/research/llm-agents-and-apm-update-2026-09-26.md)を参照する。

2026-09-28 JST、`llm-agents.nix` を upstream default branch HEAD `e28ea84e78517e5d05ae0c399da00e848e207261` へ更新した。導入済みツールの差分は Antigravity CLI 1.2.11→1.2.12 のみ。Claude Code 2.1.283、Codex 0.157.1、Copilot CLI 1.0.88、RTK 0.50.0、APM 0.32.0、Herdr 0.9.1、code-review-graph 2.3.9 と quality floor は維持した。

同日の通常 APM 更新では、`stablyai/orca/skills/orca-cli` を `aedb9305` へ進め、`runtime_access_denied` 時の案内を採用した。empirical-prompt-tuning、shadcn、Orca の computer-use / orchestration、supabase-postgres-best-practices は floating revision のみ前進し、selected content hash は不変。隔離 APM lock の frozen no-rewrite と audit 10/10 を確認した。採否と検証結果は[更新記録](../docs/research/update-tools-skills-20260928.md)を参照する。

2026-09-29 JST、Anthropic が Claude Sonnet 5.5（`claude-sonnet-5-5`）を発表した（Opus 5.5 に次ぐ Claude 5.5 ファミリー第2弾、Sonnet 5 と同一課金・1M context）。`llm-agents.nix` を upstream default branch HEAD `ee7041016e9b6de43f7ba4cce04272518f7cfaa9`（2026-09-28、62 commit 先行）へ更新した。3 system の package metadata は claude-code 2.1.284、codex 0.158.0、copilot-cli 1.0.89、antigravity-cli 1.2.12 で一致し、rtk 0.50.0・apm 0.32.0・herdr 0.9.1・code-review-graph 2.3.9 は変化なし。

Claude Code 2.1.284 の公式 CHANGELOG から "Added Claude Sonnet 5.5 (`claude-sonnet-5-5`), now the default Sonnet model on the Anthropic API" を確認した（今回の直接動機）。`minClaudeCode` を `2.1.283` から `2.1.284` へ引き上げ、pin も同じ `2.1.284` に揃える。

Codex は公式 GitHub Release Notes（`rust-v0.158.0`）から "Terminal input approval is enabled by default for commands running with elevated permissions; runtime-only grants no longer cause unnecessary reviews." と "Secure direct exec-server WebSocket connections with bearer tokens, including connections configured through app-server." を確認した。前者は昇格権限コマンドの承認フローのデフォルト強化、後者は exec-server の WebSocket 接続認証強化であり、Codex floor 判断基準（sandbox・trust boundary の信頼性）に合致する。`minCodex` を `0.157.0` から `0.158.0` へ引き上げる。Copilot CLI 1.0.88→1.0.89、Antigravity CLI 1.2.12（変化なし）は非公開 changelog または floor 対象外のため package metadata の追従のみとした。

`settings.json.tmpl` の `"model": "sonnet"` は generic alias のため、この pin 更新だけで実行モデルが Sonnet 5.5 に追従する（advisor モデル経路の Opus 5.5 追従を確認した [ADR-0064](../docs/adr/0064-update-llm-agents-snapshot-for-opus-5-5.md) と同型の経路）。設定ファイル自体の変更は不要と判断した。

採用判断と Verification Matrix は [ADR-0069](../docs/adr/0069-update-llm-agents-snapshot-for-sonnet-5-5.md)、一次情報と全依存差分は[調査ノート](../docs/research/llm-agents-and-apm-update-2026-09-29.md)を参照する。

同日の定期的なツール・スキル更新では、`llm-agents.nix` を `a621acfa43a25731694a8ef64fcbd5a00241e085` へ進め、Antigravity CLI 1.2.13 を採用した。Claude Code 2.1.284、Codex 0.158.0、Copilot CLI 1.0.89、RTK 0.50.0、APM 0.32.0、Herdr 0.9.1 と品質 floor は維持する。通常 APM では Modern Web Guidance の選択済み payload の実差分を `84ae7251ee919239d5ea85aef25897983f26601e` で採用した。Anthropic の2スキル、Orca の2スキル、find-skills は選択済み内容が不変のまま floating revision のみ進んだ。採否と検証は[更新記録](../docs/research/update-tools-skills-20260929.md)を参照する。

2026-10-01 JST、`llm-agents.nix` を upstream default branch HEAD `84dbb5ce943e2830e622a37b52604798f9aa2be5` へ更新した。Claude Code 2.1.286、Codex 0.159.2、Copilot CLI 1.0.90、Antigravity CLI 1.2.14、Herdr 0.9.3 を採用し、RTK 0.50.0、APM 0.32.0、code-review-graph 2.3.9 は維持する。秘密値の伏字修正を根拠に `minClaudeCode` を 2.1.286 へ上げ、`minCodex` 0.159.1 と Linux の独立 FD パッチは維持する。Impeccable skill 4.4.0／engine 0.1.8 は同じ互換性ゲートで検証し、Remotion 4.0.531、Herdr 0.9.3 同梱スキルと通常 floating dependency の lock 更新を採用した。採否と検証範囲は[更新記録](../docs/research/update-tools-skills-20261001.md)を参照する。

2026-10-05 JST、`llm-agents.nix` を snapshot `59d0417c2017794f8872b5556f133c8b0b413734` へ更新し、Claude Code 2.1.289、Codex 0.160.0、Copilot CLI 1.0.91、Antigravity CLI 1.2.16、RTK 0.51.0、APM 0.33.0 を採用した。Read deny／Bash deny・ask の修正を根拠に Claude floor を2.1.289へ上げ、Codex floor 0.159.1とLinuxの既存2パッチを維持する。Codexの配布済み0.160.0は両回帰ケースが失敗したため、llm-agents packageへパッチを加えたsource buildを1並列で完了し、sandbox回帰9/9を確認した。ADR-0045 の更新境界に従い、APM manifest／lock、Impeccable engine、通常 APM payload と Matt Pocock managed set は main の採用済み内容を維持する。スキルの検証済み候補はツール更新の main への merge 後に別 PR で再検証・採用する。採否、停止時のモデル容量エラーとWSL負荷の切り分けは[更新記録](../docs/research/update-tools-skills-20261005.md)を参照する。

2026-10-09 JST、`llm-agents.nix` を snapshot `2109db8971dc18137ff1ac9393627c761609600d` へ更新し、Claude Code 2.1.293、Codex 0.161.0、Copilot CLI 1.0.93、Antigravity CLI 1.3.1 を採用した。APM 0.33.0 と Herdr 0.9.3 は維持し、品質 floor も変えない。新 snapshot の `apm` package は stable nixpkgs に無い `installAgentSkills` hook を要求するため、shared overlay ではなく同じ input の direct package を使う。APM manifest／lock、Impeccable、Matt Pocock は別の更新単位として扱う。direct package の例外は `docs/architecture.md` にも反映した。詳細は[更新記録](../docs/research/update-tools-skills-20261009.md)を参照する。

2026-10-13のTool Snapshot PR分割では、採用済みimmutable revision `998b9f267c671917a0b9a88b01e287c3168f3c24` を維持し、Claude Code 2.1.296／Codex 0.162.1／Copilot CLI 1.0.96／Antigravity CLI 1.3.3を独立単位としてsourceへ採用する。品質floorはClaude 2.1.296／Codex 0.162.0。上流へ統合済みのdeny mask FD patchの適用を終了し、cleanup supervisor patchとsingle-job buildを維持する。通常APM・Impeccable・Matt・一般Nix／npm・検証helperは別単位とする。分割後の検証と未採用差分の対応は[PR分割の記録](../docs/research/tool-snapshot-pr-20261013.md)を参照する。公式0.162.1 musl packageとNumtideのパッチなしcache outputはcleanup回帰3件で失敗したため採用しない。既存outputを再利用できる環境ではRust再buildを避けられるが、未キャッシュLinux環境ではsource buildが必要。live applyは未実施。（この cleanup patch は2026-10-23に撤去した。）

2026-12-22 JST、Claude Opus 5.6（`claude-opus-5-6`）と Claude Sonnet 5.6（`claude-sonnet-5-6`）への対応として、`llm-agents.nix` を `0514d242` から `7d5bc99b10c70416faeb2003124c8c4defaee5f2`（同日 HEAD）へ更新し、`minClaudeCode` を `2.1.296` から `2.1.354` へ上げた。Claude Code 2.1.354 の公式 CHANGELOG が両モデルを既定の Opus / Sonnet として追加している。直接消費する package のうち変わるのは claude-code 2.1.353 → 2.1.354 だけで、codex 0.179.0・copilot-cli 1.0.129・antigravity-cli 1.6.1・herdr 0.9.5 などは現 pin と同一だった。`settings.json.tmpl` の `model` / `advisorModel` / `CLAUDE_CODE_SUBAGENT_MODEL` は generic alias のままで、設定変更は不要。Advisor tool のバイナリ再検証（pin 変化時の義務）は今回行っていない。経緯は [ADR-0096](../docs/adr/0096-update-llm-agents-snapshot-for-opus-5-6-and-sonnet-5-6.md) と[調査ノート](../docs/research/update-tools-skills-20261222.md)を参照する。
