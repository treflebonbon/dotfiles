---
type: decision
title: AI CLI を公式 installer へ移し、各 CLI の update コマンドで更新する
description: Claude Code の試行の後、Codex、Copilot CLI、Antigravity CLI も Nix の配布から外す。隔離とテストの Codex は Nix に残す。
tags: [adr, nix, cli, orca, claude-code, codex, copilot, antigravity]
timestamp: 2026-12-22
status: accepted
---

# AI CLI を公式 installer へ移し、各 CLI の update コマンドで更新する

オーナーは、AI CLI を Orca から更新できるようにするため、まず Claude Code だけを試しました。反映後、Orca の更新ボタンは使えませんでした（原因は不明）。オーナーは、ボタンがなくても残りの CLI を移し、更新は各 CLI の update コマンドで行うと決めました。この決定は、[ADR-0094](0094-pin-official-ai-cli-binaries-individually.md) の配布方針と [ADR-0045](0045-separate-llm-agents-and-apm-update-units.md) の品質 floor を、移した CLI の普段使いについて置き換えます。

## 共通の扱い

`install.sh` は必須の CLI がなければ、公式の導入手順をまとめて示して停止します。自動では導入しません。

## Codex

- 普段使いの Codex は公式の standalone installer の版（`~/.local/bin/codex`、実体は `~/.codex/packages/standalone`）を使います。更新は `env -u CODEX_HOME codex update` です。導入と更新は `CODEX_HOME` の下に package を置くので、別の `CODEX_HOME` を持つ端末（Orca が起動する端末など）でそのまま実行すると、管理 profile が許可する場所から外れます。
- ユーザー devShell の `NIX_DEVSHELL_CODEX_BIN` と `minCodex` は残します。隔離実行（`codex-worktree`、`devshell-env codex|admit`）とテストだけが使い、PATH には載せません。
- 公開 skills repo の隔離は Codex が `/nix/store` にあることを要求します。この条件は緩めず、`sync-skills-plugin` がキャッシュの `NIX_DEVSHELL_CODEX_BIN` を PATH の先頭に置いて隔離の入口を起動します。テストは `tests/setup_suite.bash` が同じ版を先頭に置きます。
- Codex は sandbox 内で自分の実体を再実行するため、管理 profile は `~/.codex/packages/standalone` だけを読み取り許可にします。一時 HOME の実測では、許可がないと sandbox が起動せず、許可があるとコマンドが動き、`~/.codex/auth.json` は拒否されたままでした。
- standalone の installer には managed daemon があり、自分の複製を持って自動更新します。管理設定の `features.daemon_auto_start = false` を維持します。認証なしの TUI では daemon の起動まで進まないため、この設定の効果は standalone 版では未確認です。起動時の更新確認の通知は残します。
- 隔離内の Codex は Nix の版、通常は standalone の版になり、版がずれます。

## GitHub Copilot CLI

- 公式の install script の版（`~/.local/bin/copilot`）を使います。更新は `copilot update` です。
- `dot_bashrc.tmpl`（非対話シェルを含む）と `dot_zshrc.tmpl` で `COPILOT_AUTO_UPDATE=false` を設定し、背後の自動更新を止めます。
- 停止の設定で手動更新まで効かなくなる懸念がありましたが、一時 HOME の実測では、この設定のまま `copilot update` が 1.0.110 の binary を 1.0.129 へ置き換え、起動する版も変わりました。
- 公式 script は版の指定（`VERSION=v<版>`）ができます。checksum の取得に失敗すると検証を省略します。
- ADR-0094 の固定 package、切戻し用の llm-agents input、候補検証 script、WSL の管理リンクの公開は撤去します。Orca の Copilot の Command override は `~/.local/bin/copilot` のままで起動できます。

## Antigravity CLI

- 公式の install script の版（`~/.local/bin/agy`）を使います。更新は `agy update` です。
- `dot_bashrc.tmpl` と `dot_zshrc.tmpl` で `AGY_CLI_DISABLE_AUTO_UPDATE=true` を設定し、背後の自動更新を止めます。`1` では止まらないという報告があるので `true` を使います。
- 一時 HOME の実測では、この設定のまま `agy update` が 1.6.0 を 1.6.2 へ更新しました。停止の設定が背後の更新を実際に止めることは未確認です。
- installer は版を指定できず、常に最新版を入れます。古い版を入れる公式の手順は見つかっていません。
- installer は `agy install` を呼び、PATH が通っていても `~/.bashrc`、`~/.bash_profile`、`~/.profile` に追記します。導入後に管理版の shell profile を適用し直します。

## Claude Code

- ユーザー devShell は `claude-code` を配りません。`minClaudeCode` は撤去します。`llm-agents` input と Codex の品質 floor は変えません。
- Claude Code は公式の native installer の版（`~/.local/bin/claude`）を使います。
- 管理設定の `env` で `DISABLE_AUTOUPDATER=1` を設定し、背後の自動更新を止めます。手動の `claude update` は使えます。`DISABLE_UPDATES` は手動更新も止めるので設定しません。
- 更新は端末の `claude update` で行います。Orca の更新ボタンは使えませんでした。
- 最小版 2.1.354 は管理設定の `minimumVersion` に移します。
- Nix の wrapper が設定していた値のうち、`FORCE_AUTOUPDATE_PLUGINS=1` は管理設定へ移し、plugin の自動更新を保ちます。`CLAUDE_CODE_CERT_STORE=system`（既定は `bundled,system`）、`DISABLE_NON_ESSENTIAL_MODEL_CALLS`、`DISABLE_INSTALLATION_CHECKS`、`socat` と `bubblewrap` の PATH 追加は移しません。管理設定は Claude の sandbox を有効にしていません。

## 失う保護

- 版の固定と、ハッシュを含む commit 単位のレビューがなくなります。
- root 所有で読み取り専用の Nix store ではなく、利用ユーザーが書き換えられる `~/.local` の実体を実行します。
- `minimumVersion` は Nix の品質 floor と同じではありません。下限未満への更新を拒みますが、下限未満の版の起動は拒みません。
- 管理設定の Codex の sandbox は実体のある `~/.local/share/claude` は許可していません。Codex の sandbox 内からは `claude` を実行できない見込みです（未確認）。
- 切替直後の実機の版が下限より古い場合は、更新するまで下限を下回ったまま起動します。

- 背後の自動更新を止める環境変数は、管理 shell の設定を読んだ process とその子にだけ届きます。GUI から直接起動した process や、非対話の zsh から起動した CLI には届きません。

## 戻し方

変更を revert し、受入済みの live source から対象パスを `chezmoi apply` します。次に、戻す CLI の公式版の入口（Codex は `~/.local/bin/codex`、Copilot CLI は `~/.local/bin/copilot`、Antigravity CLI は `~/.local/bin/agy`）だけを削除してから、環境キャッシュを必須更新します。戻さない CLI の入口は残します。入口が残っていると管理リンクは作られません。最後に `sync-codex-managed-config` を実行して Orca runtime を再起動します。Claude の native 版は PATH で Nix の版が優先されるので残せます。

## Verification boundary

評価と bats で、devShell に `claude-code`、PATH 上の `codex`、`copilot-cli`、`antigravity-cli` がないこと、隔離用の env 値が upstream output であること、standalone 配置の sandbox 実行と `auth.json` の拒否を確認します。実機の standalone 版への切替、実認証での `codex-worktree`、aarch64 の2 system の実行は未確認です。
