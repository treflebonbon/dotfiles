---
type: concept
title: Orca Sprites recipe の運用
description: sprites-wsl recipe の doctor 結果と、意図的に受け入れている残課題
tags: [orca, sprites, environment-recipe]
---

# Orca Sprites recipe の運用

`orca.yaml` の `sprites-wsl` は、Orca のワークスペースごとに Fly.io Sprite を新規作成する（[sprites-wsl.sh](../scripts/orca-vm/sprites-wsl.sh)、[sprites-remote.sh](../scripts/orca-vm/sprites-remote.sh)）。

## doctor の結果（confirmed、2026-12-18）

- `orca vm recipe doctor sprites-wsl --provision --json`: create → destroy まで全 check が pass。fail・warn なし。
- Sprite 内の `orca vm env doctor --run-setup --json`: `setup.run`・`git.fetch`・`disk.free` は pass。次の3件は意図的に受け入れる。

| check | 状態 | 運用 |
| --- | --- | --- |
| `git.push` | fail | Sprite へ Git 認証を渡さない設計。push が必要なときは人が認証する |
| `agent.claude` | warn | ワークスペース内で `claude auth login` |
| `agent.codex` | warn | ワークスペース内で `codex login --device-auth` |

認証情報を渡す仕組みは、秘密値の保管場所と権限範囲（GitHub App か専用 PAT か）が決まるまで作らない。Sprite の URL は `--url-auth public` で公開されるため、広い権限の `gh auth token` は渡さない。

## 検証の注意

- ローカルの `orca vm env doctor --run-setup` は linked worktree で実行する。primary checkout では `codex-git-read` が fail closed し、`setup.run` が失敗する（[ADR-0044](adr/0044-runtime-owned-worktree-entry-and-codex-activation.md)）。
- `--provision` は有料。終了後は `destroy` が成功し、Sprite が残っていないことを `sprite list` で確かめる。
- Orca の CLI に recipe を指定してワークスペースを作る手段はない。Sprite 内の doctor を手動で測るときは、同じ worktree で次の順に行う。pairing code（秘密値）は画面とログへ出さず、0600 のファイルへだけ書く。
  1. `create`: `ORCA_VM_MODE=create ORCA_RECIPE_ID=sprites-wsl ORCA_VM_INSTANCE_ID=<id> ./scripts/orca-vm/sprites-wsl.sh create`
  2. 後片付け: `ORCA_VM_MODE=destroy`、同じ `ORCA_RECIPE_ID` と `ORCA_VM_INSTANCE_ID` を設定し、標準入力へ `{"schemaVersion":1,"mode":"destroy","recipeId":"sprites-wsl","instanceId":"<id>"}` を渡して `./scripts/orca-vm/sprites-wsl.sh destroy` を実行する。`instanceId` は `ORCA_VM_INSTANCE_ID` と一致させる。入力が空、または `ORCA_VM_MODE` が `create` のままだと拒否され、有料の Sprite が残る。
