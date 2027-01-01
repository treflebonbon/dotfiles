---
type: concept
title: Orca Sprites recipe の運用
description: sprites-wsl の組織設定、初回認証、doctor と後片付け
tags: [orca, sprites, environment-recipe]
---

# Orca Sprites recipe の運用

`orca.yaml` の `sprites-wsl` は、Orca のワークスペースごとに Fly.io Sprite を新規作成する（[sprites-wsl.sh](../scripts/orca-vm/sprites-wsl.sh)、[sprites-remote.sh](../scripts/orca-vm/sprites-remote.sh)）。

## 組織とセットアップ

WSL で `sprite` にログインし、利用する組織を Git の共通ディレクトリ（`git rev-parse --path-format=absolute --git-common-dir`）の `orca-sprites.json` に `{"org":"組織名"}` の形式で指定する。linked worktree に個別の設定が必要な場合は、その `git rev-parse --absolute-git-dir` が示すディレクトリに同名のファイルを置く。個別設定が優先される。作成した Sprite の管理記録は worktree ごとに分かれる。

Orca の選択画面は primary checkout の `orca.yaml` を読む。Sprite 内では Orca が作成した linked worktree で `scripts.setup` が Nix 設定の確認と `bun install --frozen-lockfile` を行う。検証だけのために dotfiles 全体を配備する必要はない。

## 新しい Sprite での認証

ホストの Git や Codex の認証情報は転送しない。Sprite の接続用 URL は `--url-auth public` で公開される。ペアリング情報を画面やログ、ファイルに残さない。

次の PAT の手順は、origin が `https://github.com/` で始まる場合だけ使える。Sprite を作る前に、WSL で `git remote get-url origin` を確かめる。SSH の URL は Sprite 内にもそのまま設定され、新しい Sprite には SSH 鍵がないので PAT の入力に進めない。その場合は作成前に `git remote set-url origin https://github.com/<owner>/<repo>.git` で切り替える（この設定は同じリポジトリの全 worktree で共有される）。SSH の URL で作成済みの Sprite は、切り替えた後に作り直す。Sprite 内で URL を変えるだけでは、認証キャッシュが設定されない。

1. GitHub で [fine-grained personal access token](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens) を作成する。対象はこのリポジトリだけ、権限は Contents の読み書き、有効期限は作業に必要な最短の期間にする。
2. Sprite 内の作業用ブランチで次を実行する。Git のパスワード欄にだけトークンを入力する。実際にブランチは作成されない。

   ```bash
   git -c credential.username=x-access-token push --dry-run origin HEAD:refs/heads/orca-env-doctor
   ```

   HTTPS の GitHub origin には、リポジトリのパスを区別する [Git のメモリキャッシュ](https://git-scm.com/docs/git-credential-cache) を使う。保持時間は認証成功から1時間で、キャッシュが終了した場合も再入力が必要になる。作業が終わったらトークンを失効させる。

3. Sprite 内で `codex login --device-auth` を実行し、本人が端末に表示された手順で認証する。新規 Sprite にはログイン状態を引き継がない。Claude を使わない場合は `agent.claude` の未ログイン警告を許容する。

## 検証と後片付け

- WSL の対象 worktree で `orca vm recipe doctor sprites-wsl --json` を実行する。静的な検査では組織設定や実際の接続は確認できない。
- `orca vm recipe doctor sprites-wsl --provision --json` は有料で、作成・接続情報の検証・破棄を行う。実行前に承認を得て、終了後に `sprite list` でも検証対象の消滅を確認する。
- Sprite 内の作業用 worktree で `orca vm env doctor --run-setup --json` を実行する。`git.push` は認証済みの dry-run が必要になる。Git の読み取りができても未認証なら失敗する。
- 環境内の診断用に手動で一時 Sprite を作る場合も事前に承認を得る。同じ WSL の worktree で作成と破棄を行う。以下の `instance` は検証ごとに新しくし、作成結果は保存しない。

  ```bash
  instance=$(cat /proc/sys/kernel/random/uuid)
  export ORCA_RECIPE_ID=sprites-wsl ORCA_VM_INSTANCE_ID="$instance"
  ORCA_VM_MODE=create ./scripts/orca-vm/sprites-wsl.sh create >/dev/null
  ```

  管理記録 `$(git rev-parse --absolute-git-dir)/orca-sprites-state-$instance.json` の `org` と `name` で検証対象を特定する。検証後は同じシェルで次を実行し、破棄に失敗した場合は管理記録を残して対象を確認する。

  ```bash
  printf '{"schemaVersion":1,"mode":"destroy","recipeId":"sprites-wsl","instanceId":"%s"}\n' "$instance" |
    ORCA_VM_MODE=destroy ./scripts/orca-vm/sprites-wsl.sh destroy
  ```
