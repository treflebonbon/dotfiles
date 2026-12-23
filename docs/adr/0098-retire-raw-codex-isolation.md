---
type: decision
title: Codex の隔離実行を廃止する
description: codex-worktree と devshell-env codex|admit の配線、人間の実値検証手順、secret-isolation の試作を dotfiles から撤去する
tags: [adr, codex, sandbox, secrets]
timestamp: 2026-12-23
status: accepted
---

# Codex の隔離実行を廃止する

## Context

[ADR-0044](0044-runtime-owned-worktree-entry-and-codex-activation.md) 以降、秘密値をファイルごと見せずに Codex に開発させる入口として `codex-worktree` を配ってきた。空の HOME、登録した公開ファイルと Git 履歴、host 側の認証、許可先だけの通信で動く隔離である。2026-12-23 時点で、この入口は使われていない。復旧待ちの隔離 session はなく、hook、設定、CI にも呼び出しがない。オーナーは撤去を決めた。

## Decision

次を dotfiles から撤去する。

- `codex-worktree`、`codex-context`、repo 直下の `codex`（`bun codex`）
- `devshell-env codex|admit`、`with-env --prepared`、`sync-skills-plugin --run-raw`
- nix-devshell の raw launcher、`CODEX_RAW_LAUNCHER*`、`CODEX_ISOLATION_CA_BUNDLE`、`iproute2`
- 人間の実値検証手順（`runtime/human-validation.md`）と、その検証
- #270 の secret-isolation の試作

公開 skills repo と固定版 pin は変えない。通常の devShell、`devshell-env` の `trust`／`untrust`／`status`／`reload`／`with-env`／`claude-hook`、`codex-reviewer` とそのホスト launcher、`git-push-topic`、保護付き検証入口、`~/.local/share/nix/codex-dotfiles`、`bubblewrap` は残す。

## Nix の Codex

隔離がなくなると Nix の Codex を使うのはテストだけになる。テスト用も残さず、`minCodex`、`NIX_DEVSHELL_CODEX_BIN`、品質 floor のテスト、`verify-ai-tools.py` の Codex 照合と `--no-codex-build` を撤去する。テストは PATH の Codex（公式の standalone 版）で動かし、`codex` がなければ理由を表示して失敗させる。`llm-agents` input は `code-review-graph` と `herdr` のために残す。試験する版は固定されなくなる。

## 失う保護

秘密値をファイルごと見せずに Codex に開発させる手段はなくなる。通常の Codex の既定は `:workspace` で、HOME の認証ファイル、worktree の `.env` や鍵、別の checkout を読め、起動元の環境変数を継承する。承認すれば sandbox の外でも実行できる。

## 代わりに使えるものと限界

- `codex -c 'default_permissions="dotfiles"'` で起動すると（`-P dotfiles` は `codex sandbox` 専用。`-c` は導入版の help で非推奨と表示される）、workspace 外の読取りと、名前の pattern に当たる機密ファイルを拒否し（sandbox 起動時の走査で深さ 16 までに見つかった名前が対象で、それより深い名前や起動後に作られたファイルは保護しない）、通信を許可 domain に限る。別名で保存した秘密は読める。環境変数は継承する。承認すれば sandbox の外で実行できる。root `.env` がある repo では、`with-env` が `.env` を読めず停止する（ない repo では動く）。
- `scripts/verify-ai-tools.py` と `scripts/verification_env.py` は、検証コマンドの書込み先を限る。秘密値の読取りは防がない。
- 実値を使う検証は、人間が Codex の外で実行する。

## 反映と戻し方

受入済みの live source で `chezmoi diff` を確認し、この変更の対象だけを `chezmoi apply <配備先パス>` で反映する。無関係な差分は反映せず報告する（[編集・配備ルール](../architecture.md#architecture)）。対象は `~/.local/bin/devshell-env`、`~/.local/bin/sync-skills-plugin`、`~/.local/bin/sync-codex-managed-config`、`~/.local/share/devshell-env`、`~/.config/codex`、`~/.config/nix-devshell`、`~/.claude/settings.json`、`~/runtime` である。続けて環境キャッシュを必須更新し、`sync-codex-managed-config` を実行する。chezmoi は source から消した配備先を削除しないので、`~/.local/bin/codex-worktree`、`~/.local/bin/codex-context`、`~/runtime/human-validation.md` は手で削除する。`~/.local/state/devshell-env/` のデータは削除しなくてよい。

戻すときは撤去の commit を revert し、同じ手順で対象パスを指定して反映する。このとき、上の対象に `~/.local/bin/codex-worktree` と `~/.local/bin/codex-context` を加え、手での削除は行わない。続けて環境キャッシュの更新と `sync-codex-managed-config` を実行する。pin の操作は要らない。

## Verification boundary

残す入口（`with-env`、trust、共用 CLI、reviewer の dispatch、管理設定の同期）は bats で確認する。`/nix/store` の外に置いた Codex での sandbox テストは、公式 installer の導入物ではなく Nix の binary を複製した配置で確認する。opt-in の `tests/helpers/claude-env-preflight.py` と `tests/helpers/template-with-env.py` は raw の段を外したが、実 Nix での実行は未確認である。
