---
type: decision
title: AI CLI の公式バイナリを個別に Nix で固定する
description: Orca や IDE の更新案内を起点に、対象 CLI だけを検証・配備し、採用済みの旧版へ戻せるようにする。
tags: [adr, nix, cli, orca, copilot]
timestamp: 2026-12-14
status: superseded
---

# AI CLI の公式バイナリを個別に Nix で固定する

> 2026-12-22: [ADR-0097](0097-install-claude-code-with-the-native-installer.md) が、この配布方針と Copilot の固定・検証・復旧手順を置き換えた。AI CLI は公式の installer で導入し、各 CLI の update コマンドで更新する。以下は当時の判断記録として保持する。

Orca や IDE に更新案内が出たときに、実際に利用する CLI を検証済みの版へ更新できるようにする。Claude Code、Codex、Antigravity CLI、GitHub Copilot CLI の固定版は dotfiles が CLI ごとに選ぶ。共通 snapshot からの移行は Copilot から始め、適合する公式配布物や検証結果が揃うまでは対象 CLI の採用済み配布を使う。[設計対話と既存経路の調査](../research/tool-distribution-official-vs-llm-agents-20261130.md#配布経路の再検討2026-12-14grill-with-docs)

## 更新と復旧

- Orca の Quick Commands や IDE の端末から、対象 CLI の候補取得と検証を始められるようにする。候補の検証は task worktree、採用確認後の配備は受入済みの live source とユーザー環境キャッシュの既存手順を使う。[編集と配備](../architecture.md)
- 公式配布物の出所・版・ハッシュを照合し、Nix で固定する。利用端末と CI の双方で CLI 本体をソースビルドせず、適用される品質 floor や起動時の互換性を確認する。各 CLI の自動更新の扱いは、選択した固定版が実際に起動することを基準にする。[自前ビルド不要の定義](../../GLOSSARY.md) · [ツール更新の検証規約](../conventions.md#ツールスキル更新の追跡とレビュー)
- 復旧時は対象 CLI の採用済み配布定義を旧版へ戻して反映し、残りの CLI の選択版を照合する。確認対象は、新しく開いたセッションで使う CLI の実体と版とする。Orca 標準の更新ボタンとの連携は任意とする。

## Copilot の先行検証

1. 既存の Linux x86_64・Linux ARM64・macOS ARM64 向けに、同じ候補版の公式配布物と公開ハッシュを照合し、Nix 評価を通す。
2. Ubuntu 24.04／WSL2 で、対象 CLI の指定から候補の取得・検証、採用を確認してからの配備までを通す。更新後に開いた Orca のワークスペースと端末で `copilot` の実体と版を確認する。
3. Copilot を旧版へ戻して新規起動を再確認する。更新と復旧の前後で Claude Code、Codex、Antigravity CLI の選択版と実体が一致することを確認する。

## Copilot の更新入口と初回の復旧先

- GitHub が npm で配布する3環境のネイティブパッケージを、同じ安定版と公開 `dist.integrity`（SHA-512）で固定する。Nix パッケージから起動時に `COPILOT_AUTO_UPDATE=false` を設定する。WSL2 では既存のキャッシュ更新で管理リンクも同期し、対話シェルと非対話ログインの両方で Copilot を解決できるようにする。
- Quick Commands または IDE の端末から、dotfiles の task worktree で候補検証を実行する。3環境の配布物と Nix 評価、実行ホストでの `--version` が揃った場合に候補 pin を JSON で出力する。採用を確認してから、その JSON を `private_dot_config/nix-devshell/packages/copilot-cli.json` に反映する。
- 初回移行の復旧は Copilot の pin を `null` に戻す。専用の固定 Numtide input `e641f80b4ed274d2eafaadef87d9fa8590edd6a0` が移行前の Copilot 1.0.124 を選ぶ。以降の公式版間の復旧には直前の検証済み pin を Git 履歴から使う。受入済み live source から対象パスを配備し、環境キャッシュの必須更新後に新規セッションで実体と版を確認する。Claude Code と Codex の復旧先も、適用中の品質 floor を満たす版から選ぶ。
- 起動版が合わない場合は、新規セッションで `type -a copilot` と `copilot --version` を確認する。管理対象外の `~/.local/bin/copilot` が存在する場合は、`ls -ld ~/.local/bin/copilot` で所有者を確認し、リンクなら `readlink ~/.local/bin/copilot` でリンク先も調べる。管理リンクのリンク先は `~/.cache/nix-devshell-global-env.bash.copilot`。管理対象外の入口は導入元も確認する。ユーザーの了承後に、導入元の手順で競合を解消するか、既存の入口を別名に退避する。その後、[環境キャッシュの必須更新](../architecture.md#architecture)を再実行し、新規セッションで実体と版を再照合する。

WSL2 で候補 1.0.125 を検証するコマンドは次のとおり。

```bash
NIX_REMOTE=daemon python3 scripts/verification_env.py "$PWD" -- \
  python3 scripts/verify-copilot-candidate.py 1.0.125
```

Copilot の先行検証を後続3本の配布切替に使う。公式配布への移行に伴い、固定する配布物と Nix 用のパッケージ定義は dotfiles が保守する。4本以外の依存関係に関する判断と APM の独立した更新単位は [ADR-0045](0045-separate-llm-agents-and-apm-update-units.md) に従う。

## WSL2 の Orca Agent Picker

WSL2 の通常端末で公式版 1.0.125 が起動する状態でも、Agent Picker は旧版 1.0.124 を起動した。Agent Picker が継承した `PATH` では旧版の Nix ストアの `bin` が `~/.local/bin` より先にあり、既定の `copilot` コマンドが旧版を選んでいた。

Orca の **Settings → Agents → GitHub Copilot → Command** で、ワークスペースを実行する WSL2 ホストの管理リンク `~/.local/bin/copilot` を絶対パスで指定する。検証端末では `/home/ubuntu/.local/bin/copilot` を指定した。更新・復旧時は環境キャッシュの更新で管理リンクの参照先が切り替わるため、Orca の Command は同じパスを使い続けられる。[Orca のエージェント別起動設定](https://github.com/stablyai/orca/blob/main/docs/site/content/docs/agents/supported.mdx)

2026-12-15 に Agent Picker と同じ起動経路の `orca agent launch --agent copilot` で再確認した。新規セッションに 1.0.125 が表示され、WSL2 の実行プロセスも管理リンク先の Nix パッケージの Copilot を使っていた。
