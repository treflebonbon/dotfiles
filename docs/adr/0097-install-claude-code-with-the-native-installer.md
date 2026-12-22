---
type: decision
title: Claude Code を native installer へ移し、Orca から手動で更新する
description: Claude Code だけを Nix の配布から外して試行し、結果を見て Codex、Copilot CLI、Antigravity CLI を決める。
tags: [adr, nix, cli, orca, claude-code]
timestamp: 2026-12-22
status: accepted
---

# Claude Code を native installer へ移し、Orca から手動で更新する

オーナーは、AI CLI を Orca から更新できるようにするため、まず Claude Code だけを試すと決めました。これは試行です。結果を見て、残りの Codex、Copilot CLI、Antigravity CLI の扱いを決めます。この決定は、[ADR-0094](0094-pin-official-ai-cli-binaries-individually.md) の配布方針と [ADR-0045](0045-separate-llm-agents-and-apm-update-units.md) の Claude Code の品質 floor を、Claude Code についてだけ置き換えます。

## Decision

- ユーザー devShell は `claude-code` を配りません。`minClaudeCode` は撤去します。`llm-agents` input と Codex の品質 floor は変えません。
- Claude Code は公式の native installer の版（`~/.local/bin/claude`）を使います。
- 管理設定の `env` で `DISABLE_AUTOUPDATER=1` を設定し、背後の自動更新を止めます。手動の `claude update` は使えます。`DISABLE_UPDATES` は手動更新も止めるので設定しません。
- 更新は Orca の更新ボタンで行います。使えない場合は端末で `claude update` を実行します。
- 最小版 2.1.354 は管理設定の `minimumVersion` に移します。
- Nix の wrapper が設定していた値のうち、`FORCE_AUTOUPDATE_PLUGINS=1` は管理設定へ移し、plugin の自動更新を保ちます。`CLAUDE_CODE_CERT_STORE=system`（既定は `bundled,system`）、`DISABLE_NON_ESSENTIAL_MODEL_CALLS`、`DISABLE_INSTALLATION_CHECKS`、`socat` と `bubblewrap` の PATH 追加は移しません。管理設定は Claude の sandbox を有効にしていません。
- `install.sh` は `claude` がなければ、公式の導入手順を示して停止します。自動では導入しません。

## Orca の手動更新が動く根拠

Orca 1.4.317 の bundle を静的に読むと、`DISABLE_AUTOUPDATER` と `minimumVersion` は自動更新の判定だけが参照し、更新ボタンの経路は `claude update` を実行します。公式 docs は、`DISABLE_AUTOUPDATER` を設定しても `claude update` が動くと説明しています（[環境変数](https://code.claude.com/docs/en/env-vars)、[更新](https://code.claude.com/docs/en/setup)）。更新ボタンの実機確認は、この決定の時点では未実施です。Orca で Claude の Command override を設定すると、更新は提示されません。

## 失う保護

- 版の固定と、ハッシュを含む commit 単位のレビューがなくなります。
- root 所有で読み取り専用の Nix store ではなく、利用ユーザーが書き換えられる `~/.local` の実体を実行します。
- `minimumVersion` は Nix の品質 floor と同じではありません。下限未満への更新を拒みますが、下限未満の版の起動は拒みません。
- `minimumVersion` があると、Orca の自動更新は無効になります。今回は手動更新を選ぶので支障はありません。
- 管理設定の Codex の sandbox は `/nix` と `~/.local/bin` を読めますが、実体のある `~/.local/share/claude` は許可していません。Codex の sandbox 内からは `claude` を実行できない見込みです（未確認）。
- 切替直後の実機の版が下限より古い場合は、更新するまで下限を下回ったまま起動します。

## 戻し方

この変更を revert し、受入済みの live source から対象パスを `chezmoi apply` して環境キャッシュを必須更新し、Orca runtime を再起動します。PATH では Nix の版が優先されるので、native installer の版は残せます。

## Verification boundary

評価と bats で、devShell に `claude-code` がないこと、管理設定の3値、`claude` がないときの `install.sh` の停止を確認します。実機の native 版への切替、Orca の更新ボタン、aarch64 の2 system の実行は未確認です。
