---
type: research
title: Google 公式 CLI/MCP と AI CLI の配布経路（公式 vs llm-agents）
description: 「Google 公式 CLI/MCP によりサードパーティーは BAN 対象」の事実確認と、Claude Code / Codex / Antigravity CLI を llm-agents 経由から公式配布へ切り替える場合の判断材料を一次情報で整理した調査記録。
tags:
  [
    research,
    google-workspace,
    gws,
    gwq,
    antigravity,
    claude-code,
    codex,
    llm-agents,
    nix,
  ]
timestamp: 2026-11-30
---

# Google 公式 CLI/MCP と AI CLI の配布経路（公式 vs llm-agents）

調査日は 2026-11-30。ユーザーの依頼原文は「ツールの見直し。Google から公式 CLI/MCP が出たことでサードパーティーは BAN 対象。gwq / gws。Claude, Codex, Antigravity は llm-agents 経由ではなく公式からの方がいいのではないか」。

表記: **[確認済み]** は一次情報（公式ドキュメント、公式 repo、規約本文、`gh api`）で確認した事実。**[推論]** は部分的な根拠からの推測。**[未確認]** は確認できなかった事項。**[二次情報]** はブログ・フォーラム要約など、一次情報で裏取りしていないもの。

使えなかった手段・取得上の制約: (1) Antigravity の troubleshooting ページ（`/docs/troubleshooting?tab=cli`）は HTTP 404。(2) WebFetch は小型モデルによる要約を返すため、Workspace Addendum、quota ページ、Workspace Updates blog、Antigravity terms の4件は `curl` で生 HTML を取得し、引用文字列を直接 grep して逐語を確認した。Antigravity FAQ と forum は生 HTML 未確認で、要約経由のまま。forum 返信者の肩書きは確認できなかった。(3) Gemini CLI の利用規約本文は一次情報を取得していない。(4) 実行ホストは Ubuntu 24.04 on WSL2（`/etc/os-release`）で NixOS ではない。

## 結論の要約

- **Q1**: 「公式 CLI/MCP が出たからサードパーティーは BAN」という一般命題は、一次情報では確認できなかった。確認できたのは次の 3 件で、対象も効果も別物である。
  1. Workspace: 2027-02-01 以降、AI agent が駆動する Workspace 利用は Google MCP（blog は MCP か公式 CLI）を使う規約（AI Tools Addendum）になる。REST 直叩きの AI agent は Standard Tier の quota に制限される。Addendum の「制限・停止」条項は、データ保存・学習利用・scraping など (a)-(g) の禁止活動が条件で、MCP 必須条項そのものへの違反が条件とは読めない。
  2. Antigravity / Gemini CLI: 第三者ソフトを使って Antigravity にアクセスすることは規約違反で、アカウント停止の根拠になる。公式 FAQ は `agy` を第三者の coding agent の中から呼ぶ使い方を consumer plan では非対応とする。
  3. `gws` は Google 名義の repo にあるが、公式にサポートされた製品ではないコミュニティ製で、公式 `gwscli` への移行が案内されている。`gws` が BAN されるとは書かれていない。
- `gwq` は Google と無関係の Go 製 git worktree 管理ツール（d-kuro/gwq）で、Google API も認証も使わない。
- **Q2**: 3 つのうち Claude Code と Antigravity は llm-agents が公式 binary を再パッケージしたもので、Codex だけが source build（llm-agents 自身のパッチあり）。公式配布の利点は一次供給元・公式の版指定と署名検証（Claude Code）・Codex の source build 不要。欠点は Nix の hash pin、品質 floor assert、3 system 評価、`verify-ai-tools.py`、Codex 配備 symlink の喪失または再設計、自動更新の抑止が経路ごとに別設定になること。
- Codex の公式 0.162.1 musl package は 2026-10 に cleanup 回帰 8 件中 3 件で失敗した実績があり、その後の再評価記録はない。Antigravity は公式でも版固定の公式手段を docs で確認できなかった。公式への切替は一括でなく CLI ごとに材料が違う。

## Q1. 「Google 公式 CLI/MCP によりサードパーティーは BAN 対象」は事実か

### 1.1 `gws` と `gwq` の正体

| ツール | 正体 | 根拠 |
| --- | --- | --- |
| `gws` | `googleworkspace/cli`。Rust 製の Google Workspace CLI。repo 説明は "Community CLI for Google Workspace APIs."。README は「`gws` は community project で、officially supported Google product ではない」と明記する [確認済み] | `gh api repos/googleworkspace/cli`、[README](https://github.com/googleworkspace/cli) |
| `gwq` | `d-kuro/gwq`。"Git worktree manager with fuzzy finder"。Go 製。Google 製でも Google API の利用者でもない [確認済み] | `gh api repos/d-kuro/gwq`、`private_dot_config/nix-devshell/packages/gwq.nix:12-29` |

この repo での取り込み:

- `gws` 0.22.5 の release binary（x86_64-linux / aarch64-linux / aarch64-darwin）を hash 固定で取得している。`private_dot_config/nix-devshell/packages/gws.nix:10-24,32`、`private_dot_config/nix-devshell/flake.nix:68,118`。
- `gwq` 0.1.2 はソースから `buildGoModule` でビルドし、git と tmux を PATH に載せる wrapper を付けている。`private_dot_config/nix-devshell/packages/gwq.nix:13-17,36-43`、`private_dot_config/nix-devshell/flake.nix:67,119`。
- `gws` の最新 release は v0.22.5（2026-03-31）のままで、release 以降は更新がない（`gh api repos/googleworkspace/cli/releases`）。repo 自体は 2026-11-24 にも push がある。

### 1.2 Google が出した公式 CLI / MCP

[確認済み] 2026-11-24 に Google Workspace Updates blog が、Workspace MCP server と公式 Workspace CLI（`gwscli`）の GA を告知した。

- 告知: [Simplifying agent access while keeping organizations in control](https://workspaceupdates.googleblog.com/2026/11/mcp-servers-cli-standardized-usage-tiers-now-available.html)。「We are making Workspace Model Context Protocol (MCP) servers and the official Workspace CLI generally available」。
- 経緯: MCP server は 2026-05-01 に public developer preview。[Workspace Updates 2026-05](https://workspaceupdates.googleblog.com/2026/05/agent-tools-and-security-updates-for-workspace-developers.html)。対象は Gmail、Drive、Calendar、Chat、People。
- `gwscli` は Google 公式の Workspace CLI。Linux / macOS / Windows の x86_64 と ARM64 に対応する。認証は自分の OAuth client（Desktop app で "Use this client for an AI-powered agent" を選ぶ）か `--oauth_token`。[Get started](https://developers.google.com/workspace/guides/workspace-cli)。MCP server を内包するとはそのページに書かれておらず、`gwscli` は Workspace MCP server を呼ぶ（[quota ページ](https://developers.google.com/workspace/guides/quota-usage-tiers) の "`gwscli`, which calls Google Workspace MCP servers"）。
- 配布: `https://dl.google.com/workspace-cli/{linux,linux_arm64,macos_silicon,...}/gwscli`。install script あり。チェックサム・署名・版指定・自動更新の記述は install 手順の文書には見当たらなかった [確認済み（記載なし）]。出典: `https://dl.google.com/workspace-cli/INSTALL_PROMPT.md`。
- 公式文書は `gws` について「The `gws` command-line tool on GitHub is a separate, community-maintained project」「we encourage you to migrate to `gwscli`」と述べる [確認済み]。

Gemini / Antigravity 側の公式 CLI は `agy`（Antigravity CLI）。install は `curl -fsSL https://antigravity.google/cli/install.sh | bash` [確認済み]（[Getting started](https://antigravity.google/docs/getting-started?tab=cli)）。Gemini CLI の現状は今回確認していない [未確認]。

### 1.3 「BAN」に該当しうる一次情報

「BAN」と呼ばれうる 3 系統を分けて示す。

#### (a) Workspace AI Tools Addendum と Standard Tier 制限（Workspace 向け）

- 規約: [Workspace AI Tools Addendum](https://workspace.google.com/terms/ai-tools)（Last modified: November 24, 2026。生 HTML で逐語確認）。
  - Additional Terms 1: 「The GWS Access Tool must use a Google MCP where the GWS Access Tool is or is driven by an AI Agent, an AI Harness or an AI model or service employing an AI model. You may not obfuscate or otherwise allow any GWS Access Tool to avoid classification as a GWS Access Tool or to circumvent this requirement to use a Google MCP.」
  - Additional Terms 2: (a)-(g) の禁止活動（ユーザーデータの禁止された保存、Google Technical Information の 30 日超保存、scraping・systematic probing、モデル学習・fine-tuning・distillation への利用など）。
  - Additional Terms 3: 「if Google reasonably believes that the GWS Access Tool has engaged in any of the activities in subsections (a) through (g) above, Google may immediately (1) restrict or remove the GWS Access Tool’s access … or (2) suspend or terminate your access …」。**制限・停止の条件は (a)-(g) の活動であり、条項 1（MCP 必須）への違反は条件に挙がっていない** [確認済み: 文面。条項 1 違反の効果は Addendum 本文に別記がなく、技術的 enforcement（quota 制限）で担保されると読める。後者は推論]。
- 発効: blog は「AI agents or similar access tools must use Workspace MCP servers or the Workspace CLI to access Workspace data, rather than calling Workspace REST APIs directly. Technical enforcement begins on February 1, 2027.」（生 HTML で逐語確認）。Addendum の発効日は本文に明記がなく、quota ページの記載（2027-02-01）による。なお Addendum の条項 1 は「Google MCP」とだけ書き、CLI を挙げない一方、blog と quota ページは CLI（`gwscli`）も許容経路とする [確認済み: 文面の差]。
- 帰結: [quota ページ](https://developers.google.com/workspace/guides/quota-usage-tiers) は「AI agents or similar access tools that call Google Workspace REST APIs directly instead of MCP」は「limited to Standard Tier quotas, regardless of the tier selected」と書く。5,000 requests/日（1 project・1 product あたり）は「GA Google Workspace MCP servers」の Standard Tier の上限として書かれている。REST を直接呼ぶ AI agent に適用される具体的な数値は、確認した範囲のページには見当たらない [確認済み（記載なし）]。超過時の挙動は MCP について「throttles requests until the quota window resets」で、停止の記述はない。
- OAuth: Workspace MCP server は agentic として印を付けた OAuth client 以外を拒否する（2026-11-11 以降）。この点は検索結果の要約によるもので、developers.google.com の該当ページ本文では確認できなかった [二次情報、裏取りなし]。
- 課金: Scaled Tier の課金は 2027-04-01 開始（告知）。
- 重要な未確認事項: 「AI agent」の定義は quota ページにない。Addendum の定義は広く、`gws` を人間が手で叩く場合と、AI agent が `gws` を subprocess として駆動する場合の線引きは本文から確定できない。community CLI を名指しした記述は告知にも Addendum にも見つからなかった [未確認]。

#### (b) Antigravity / Gemini CLI の規約（アカウント停止）

- [Antigravity Additional Terms](https://antigravity.google/terms) Clause 6。要約結果によれば「Using third party software, tools, or services to access the Service」は Agreement 違反で、「Such actions may be grounds for suspension or termination of your Antigravity and/or Gemini CLI accounts」。例示は OpenClaw と Antigravity OAuth。ページに発効日・更新日の表示はない [確認済み。生 HTML を grep して逐語を確認。Clause 6 の番号は未照合]。
- [Antigravity FAQ](https://antigravity.google/docs/faq): 「Using third-party software, tools, or services to access Antigravity is a violation of our Terms of Service」「Such actions can result in suspension or termination of your account」。headless mode は「intended for direct scripting and CI workflows」で、「Wrapping `agy` inside third-party coding agents or applications」は consumer plan では非対応。第三者 coding agent で Gemini を使うなら「Gemini Enterprise or Google AI Studio API key」を推奨 [確認済み、要約経由]。
- Google の forum 返信（Rebbanpalli_Naveen、2026-10-16。[スレッド](https://discuss.ai.google.dev/t/clarification-on-consumer-plan-policy-for-invoking-official-agy-via-local-subprocess/189905)）: 第三者 coding agent や app の内側で `agy` を包むことは consumer plan で非対応。個人の直接 script は可 [確認済み、要約経由。返信者の肩書きは確認できず]。
- 実際の停止報告: [Appeal request: Antigravity CLI suspended (no third-party OAuth client)](https://discuss.ai.google.dev/t/appeal-request-antigravity-cli-suspended-no-third-party-oauth-client/197943)（2026-11-03、利用者の投稿のみ。Google 側の返信は取得できなかった）。公式 `agy` バイナリだけを使ったと主張する利用者の停止報告がある [確認済み（投稿の存在）。主張の真偽は未確認]。
- Gemini CLI 規約本文は未取得。「Gemini CLI の terms も同趣旨」という要約は [二次情報、裏取りなし]。

#### (c) 該当を確認できなかったもの

- 「Google が公式 CLI/MCP を出したため、`gws` のようなコミュニティ CLI を一律に禁止／アカウント BAN にする」という規約・告知は、一次情報では見つからなかった [未確認]。`gws` README は「It keeps working, and you can move when you're ready」「Yes, you can continue to use gws. Future development will be concentrated on the official CLI」と述べる [確認済み]。
- `gwq` は Google と無関係のため、Google 規約の対象外 [確認済み]。

### 1.4 この repo で影響を受けうるツール

| ツール | 使う認証・API | 該当する Google 側の論点 | 根拠 |
| --- | --- | --- | --- |
| `gws` 0.22.5 | ユーザー自身の GCP project の OAuth client（Desktop app）。Workspace REST API を直接呼ぶ [推論: README は GCP project の OAuth client を要求し、`gws` は Workspace API の CLI という位置づけ。REST 直叩きと明記した箇所は未特定] | 2027-02-01 以降、AI agent が駆動する場合は Addendum と Standard Tier 制限の対象になりうる（上記 (a)）。非 AI の人間操作は対象外と読めるが、定義が広く確定できない | `packages/gws.nix`、README |
| `gwq` | なし（ローカル git のみ） | 対象外 | `packages/gwq.nix` |
| `antigravity-cli`（`agy`） | Google アカウントログイン（OS keyring）、`GEMINI_API_KEY`、ADC [確認済み: [認証ページ](https://antigravity.google/docs/install?tab=cli)] | 第三者 agent の内側で `agy` を呼ぶ使い方は consumer plan で非対応。この repo の `agy` 使用は skill 同期（`sync_agy`）が中心で、Claude/Codex から subprocess として呼ぶ箇所は grep では見つからなかった [確認済み: grep。網羅は未確認] | `private_dot_config/nix-devshell/modules/ai.nix:121`、`private_dot_local/bin/executable_sync-skills-plugin:1287-1299` |
| `gcloud-inspect` | `gcloud` の Google 認証（Google Cloud 向け） | Workspace Addendum の対象ではない（Cloud API）[推論]。この調査では規約を個別確認していない | `private_dot_local/bin/executable_gcloud-inspect`（存在のみ確認） |
| Gmail / Drive / Calendar 等の Claude コネクタ | claude.ai 側の Google コネクタ | この repo の対象外。Google の MCP 経由かどうかは未確認 | [未確認] |
| `private_dot_gemini/AGENTS.md` | Gemini 向けグローバル指示 | 配備先の CLI が `agy` か Gemini CLI かは未確認 | `runtime/ai-runtimes.md:162` |

## Q2. Claude Code / Codex / Antigravity CLI の公式配布 vs llm-agents

### 2.1 現状の仕組み

観測時点の作業ツリーには、他の作業による未コミット差分がある（`git status` では `flake.nix`、`flake.lock`、`packages/cloudflare-cli*`、`packages/impeccable.nix` ほか。`modules/ai.nix` は差分なし）。AI CLI に関係する差分は `llm-agents` の pin で、品質 floor は HEAD と作業ツリーで同じ（`minClaudeCode` 2.1.296、`minCodex` 0.162.0）。

| 項目 | HEAD | 作業ツリー（未コミット） |
| --- | --- | --- |
| `llm-agents` pin | `0cde3970ab62414aaba209787c74b11b951ec7e8` | `541bbe7336b8a40a5ed2908887fc18d983015441`（`flake.nix:26-28`、`flake.lock`） |

作業ツリーの pin 時点の package 版（`numtide/llm-agents.nix` の `hashes.json`）: claude-code 2.1.332、codex 0.172.0、antigravity-cli 1.5.20 [確認済み]。

仕組み（作業ツリー、`path:line`）:

- 取得元: `inputs.llm-agents.packages.${system}` の output を加工せず使う。`private_dot_config/nix-devshell/modules/ai.nix:13`、`:121`（antigravity）。Numtide cache を再利用する前提。`ai.nix:12`。
- pin: flake input に immutable commit を直接書く。`flake.nix:26-28`。APM だけは別 input `llm-agents-apm` に旧 snapshot を固定している。`flake.nix:32`。更新単位の分離は ADR-0045 ([docs/adr/0045-separate-llm-agents-and-apm-update-units.md](../adr/0045-separate-llm-agents-and-apm-update-units.md))。
- 品質 floor: `minClaudeCode = "2.1.296"`、`minCodex = "0.162.0"`（`ai.nix:52-53`）。`requireQualityFloor` が `lib.versionAtLeast` を assert する（`ai.nix:55-75`）。floor の package 出力検証は ADR-0047（[docs/adr/0047-test-quality-floors-through-package-outputs.md](../adr/0047-test-quality-floors-through-package-outputs.md)）。pin と floor は別物（`runtime/ai-runtimes.md:269`）。copilot-cli と antigravity-cli に floor はない（`ai.nix` 内に `llm.antigravity-cli` を直接列挙、`:120-121`）。
- 3 system: `x86_64-linux` / `aarch64-linux` / `aarch64-darwin`（`flake.nix:42-46`）。x86_64-darwin は ADR-0034 で廃止（[docs/adr/0034-update-ai-toolset-safety-baselines.md](../adr/0034-update-ai-toolset-safety-baselines.md)）。
- Codex 経路: `NIX_DEVSHELL_CODEX_BIN` に store path を渡し（`ai.nix:108`）、`private_dot_config/nix-devshell/lib/refresh-cache.sh:68-100` が WSL で `~/.local/bin/codex` から管理 symlink を張る。
- 独自パッチ: Codex の repo 独自パッチ（FD mask patch、sandbox cleanup patch）は 2026-10-23 に撤去済み（`runtime/ai-runtimes.md:561` 末尾、`:269`）。現在は llm-agents の output を加工せず使う。ただし llm-agents 自身が Codex にパッチを当てている（下記 2.3）。
- 検証: `scripts/verify-ai-tools.py:16-22` が `claude-code`/`codex`/`copilot-cli`/`antigravity-cli`/`apm` を devShell の `pname` で選び、隔離 HOME で実起動を照合する。

### 2.2 公式配布経路（一次情報）

#### Claude Code

出典: [Advanced setup](https://code.claude.com/docs/en/setup)。

- 経路 [確認済み]: native installer（`curl -fsSL https://claude.ai/install.sh | bash`、`bash -s 2.1.89` のように版指定可）、Homebrew cask（`claude-code` は stable、`claude-code@latest` は latest）、WinGet、apt/dnf/apk の署名付き repo、npm（`@anthropic-ai/claude-code`）。
- 版固定: install 時に版番号を指定できる。`autoUpdatesChannel`（`latest`/`stable`）と `minimumVersion` は「下限」のみで、上限固定ではない。上限は managed settings の `requiredMaximumVersion`。native の自動更新は既定で有効。
- 自動更新: `DISABLE_AUTOUPDATER=1` で background check を止められるが、`claude update` は動く。`DISABLE_UPDATES` なら手動更新も止まる。Homebrew・WinGet・Linux package manager は既定で自動更新しない。
- 検証: release ごとに `manifest.json`（全 platform の SHA256）を公開し、Anthropic の GPG 鍵で署名（`manifest.json.sig`、2.1.89 以降）。鍵の fingerprint は `31DD DE24 DDFA B679 F42D 7BD2 BAA9 29FF 1A7E CACE`。macOS は Apple 公証、Windows は Authenticode 署名。**Linux の個別バイナリは code-signed でなく**、manifest 署名か package manager の署名で検証する。
- 対応: macOS 13+、Ubuntu 20.04+、Debian 10+、Alpine 3.19+、Windows 10 1809+。x64 / ARM64。npm の platform は linux-x64・linux-arm64・musl 版を含む。
- Nix・動的リンク: 公式文書に Nix への言及はない [確認済み]。llm-agents は Linux で `wrapBuddy` を使って Nix 向けに調整している（2.3 参照）。公式 binary を Nix/NixOS で素のまま動かせるかは実測していない [未確認]。この調査の実行ホストは Ubuntu 24.04 on WSL2 で NixOS ではない（`/etc/os-release`）。pin 経路と公式 installer 経路のどちらも Ubuntu 上の userspace 実行になり、NixOS 固有の動的リンク問題は本環境では主論点でない [推論]。WSL2 は公式にサポートされ、sandbox は WSL 2 のみ対応（同ページ）。

#### Codex

出典: [openai/codex README](https://github.com/openai/codex)、[最新 release `rust-v0.172.0`](https://github.com/openai/codex/releases/tag/rust-v0.172.0)（2026-11-24）、`https://chatgpt.com/codex/install.sh`（取得して内容確認）、[config-schema.json](https://github.com/openai/codex/releases/download/rust-v0.172.0/config-schema.json)。

- 経路 [確認済み]: `curl -fsSL https://chatgpt.com/codex/install.sh | sh`（既定は `https://releases.openai.com/codex`、失敗時 GitHub Releases にフォールバック）、`npm install -g @openai/codex`、`brew install --cask codex`、GitHub Release の直接 download。Release には `codex-x86_64-unknown-linux-musl.tar.gz` と `codex-aarch64-unknown-linux-musl.tar.gz`、`codex-aarch64-apple-darwin.tar.gz`、各 `.sigstore`、`codex-package_SHA256SUMS` がある。
- 版固定: `install.sh` は `CODEX_RELEASE`（または `--release VERSION`）で版指定できる。
- 検証: `install.sh` は GitHub release metadata の SHA-256 digest で archive を検証し、`codex-package_SHA256SUMS` も参照する。Release には sigstore 署名ファイルがある。Nix 側が sigstore を検証しているかは未確認。
- 自動更新: config に `check_for_update_on_startup`（既定 true、「centrally managed な場合のみ false」と説明）。`install.sh` は `auto-update-version` 状態ファイルを持つ。standalone/app-server-daemon の更新の詳細挙動は今回追っていない [未確認]。
- 対応: Linux は musl の静的バイナリ（x86_64 / aarch64）。そのため Nix 上でもパッチ不要で動く可能性が高い [推論。この repo では 2026-10 に 0.162.1 の x86_64 musl package を実測し、下記の cleanup 回帰が出た]。
- この repo の過去実測 [確認済み、repo 内記録]: 公式 0.162.1 x86_64 musl package は cleanup 回帰 8 件中 3 件で失敗し、採用を見送った（SIGKILL・並行終了・SIGTERM 無視で空の `.env` が残る）。FD 回帰は成功。出典 `docs/research/tool-snapshot-pr-20261013.md:87-90`、`docs/research/codex-binary-distribution-design-20261015.md:60,98-110`。cleanup patch は 2026-10-23 に撤去済みで、その後の公式版・llm-agents 版を同じ cleanup 試験で再評価した記録は見つからなかった [未確認]。

#### Antigravity CLI（`agy`）

出典: [Getting started (CLI)](https://antigravity.google/docs/getting-started?tab=cli)、[認証](https://antigravity.google/docs/install?tab=cli)、[FAQ](https://antigravity.google/docs/faq)。

- 経路 [確認済み]: `curl -fsSL https://antigravity.google/cli/install.sh | bash`（macOS/Linux）、PowerShell/CMD 版。binary は `~/.local/bin/agy`。`agy --version` で確認。
- 対応 OS/arch、自動更新の止め方、版固定、チェックサム: 取得できた公式 docs ページには記載がなかった [確認済み（記載なし）]。CLI 固有の OS/arch 対応は不明 [未確認]。
- 自動更新の止め方: 環境変数 `AGY_CLI_DISABLE_AUTO_UPDATE=true`（literal `true`）という報告が複数の GitHub PR/issue にある [二次情報、公式 docs 本文は取得できず]。`general.enableAutoUpdate=false` だけでは更新されたという報告もある [二次情報]。版固定は、更新 endpoint が現行版のみを返すため、`storage.googleapis.com/antigravity-public/antigravity-cli/<ver>-<buildId>/…` の URL 固定と sha512 検証で行う例がある [二次情報]。llm-agents がまさにこの形で hash 固定している（下記）。
- 注意: 公式配布を使っても、規約上の論点は 1.3(b) のとおり。配布経路を変えても第三者 agent 経由の利用制限は変わらない [推論]。

### 2.3 llm-agents.nix の取り込み方式（package 定義のソース）

出典: `numtide/llm-agents.nix`（MIT）の pin `541bbe73` 時点の `packages/*`（`gh api`）。pin 時点のファイルを読んだ結果。

| ツール | 取り込み | 内容 |
| --- | --- | --- |
| claude-code | **公式 binary の再パッケージ** | `https://storage.googleapis.com/claude-code-dist-…/claude-code-releases/{version}/{platform}/claude` を `fetchurl` 相当で取得し `install -Dm755`。Linux は `wrapBuddy` で Nix 向けに調整。wrapper で `DISABLE_AUTOUPDATER=1`、`DISABLE_INSTALLATION_CHECKS=1`、`CLAUDE_CODE_CERT_STORE=system`（Linux）、PATH に bubblewrap と socat を設定。updater は公式 `manifest.json` の SHA256（`manifest-checksums`）を Nix hash に反映する。GPG 署名（`manifest.json.sig`）の検証は package 定義に見当たらなかった [確認済み（記載なし）]。darwin は codesign teamId を検査 |
| codex | **source build**（Rust） | `openai/codex` の tag `rust-v${version}` を `rustPlatform` でビルド。librusty_v8 は公式 release asset を hash 固定で利用。llm-agents 自身のパッチ: `daemon-nix-store.patch`（app-server-daemon が Nix store の link を扱えるようにする）、`webpki-bump.patch`（0.164.0 未満のみ）。ripgrep と bubblewrap を同梱 `libexec/codex/` に配置。ビルド負荷が大きく、serial rustc などの工夫がある。Numtide cache で回避される前提 |
| antigravity-cli | **公式 binary の再パッケージ** | `storage.googleapis.com/antigravity-public/antigravity-cli/{ver}-{buildId}/…` の tarball（3 system、sha512 固定）を取得し `agy` として install。Linux は `formatelf` を使う。`passthru.updater` は script 方式。license は unfree、`sourceProvenance` は `binaryNativeCode` |

すなわち 3 つのうち 2 つ（Claude Code、Antigravity）は公式 binary の再パッケージで、Codex だけが source build である。Claude Code と Antigravity の再パッケージは「版の pin・hash 固定・自動更新の無効化・Nix 向け ELF 調整・3 system 供給・cache」を提供する層であり、binary の中身は公式のものと同一と読める [推論。binary の同一性は今回検証していない]。

### 2.4 公式配布へ切り替えた場合の利点・欠点

#### 利点（根拠付き）

- 供給元が一次: Claude Code は GPG 署名つき manifest と Linux の署名付き apt/dnf/apk repo で検証できる（上記 2.2）。llm-agents 経由は Numtide の更新（commit）を待つため、公式 release との差が出る。この repo の記録でも「Codex 0.152.0 は snapshot に未収録のため待機せず」（`runtime/ai-runtimes.md:271`）や、pin 版と floor の差の判断がある。
- 公式 docs の版指定・channel 機能を直接使える（Claude Code の `stable` channel、Codex の `CODEX_RELEASE`）。
- Codex は source build が不要になる（公式は musl 静的 binary）。「未キャッシュ Linux での自前ビルド不要は未達」という既存の課題（`docs/research/codex-binary-distribution-design-20261015.md:14`）と直接関わる。ただし 2026-10 の実測では cleanup 回帰が出ており、現行版で再評価していない。
- 第三者（Numtide）という中間層への信頼が減る。supply chain の観点（推論）。

#### 欠点・コスト（根拠付き）

- **Nix による宣言的 pin・再現性を失う。** 現状は commit と `narHash` で固定され、`flake.lock` と `nix flake check` で 3 system を一括評価している（`flake.nix:42-46`）。公式 installer は home 配下に binary を置き、PATH 上の実体は Nix の管理外になる。`~/.local/bin` に置く場合、`refresh-cache.sh:68-100` の「管理 symlink 以外は保持して公開を省略」という既存挙動と衝突する。
- **自動更新の抑止が経路ごとに別。** Claude Code: `DISABLE_AUTOUPDATER` / `DISABLE_UPDATES`。Codex: `check_for_update_on_startup` と installer の状態ファイル。Antigravity: `AGY_CLI_DISABLE_AUTO_UPDATE`（二次情報）。いずれも repo の settings 配備（`private_dot_claude/settings.json.tmpl`、`private_dot_config/codex/`）で個別に管理する必要がある。現状 repo にこれらの設定は無い（grep で未検出）。llm-agents 版は Claude Code の wrapper が `DISABLE_AUTOUPDATER=1` を設定済み。
- **品質 floor の assert を失う。** `requireQualityFloor` は Nix 評価時に package の `version` を見ている（`ai.nix:55-75`）。公式 installer の実体にはこの仕組みがない。floor を守るには別の検証（例: `claude --version` の実行時確認）が必要になる。ADR-0047 は package 出力検証を前提にしている。
- **`scripts/verify-ai-tools.py` と devShell の関係が変わる。** 同 script は devShell の `nativeBuildInputs` から `pname` で package を選ぶ（`scripts/verify-ai-tools.py:16-39`）。公式 install を使うなら、選択元を変える改修が必要。`tests/runtime-security.bats:59,159`、`tests/nix-devshell.bats:149` も `llm.*` の参照を前提にしている。
- **`NIX_DEVSHELL_CODEX_BIN` と Codex 配備経路の再設計。** `ai.nix:108`、`refresh-cache.sh:68-100`、`tests/codex-cli-deployment.bats:29`、`tests/codex-config.bats:731`。
- **Antigravity は公式でも版固定が困難。** 更新 endpoint は現行版のみ（二次情報）。llm-agents が URL＋sha512 で固定している機能は、公式 installer 単独では得られない。
- **未キャッシュ環境の差。** llm-agents は Numtide cache に依存する。公式 binary はそれに依存しない代わりに、各 host で install 手順が必要。
- **3 system 評価。** `nix flake check --all-systems` の評価対象から AI CLI が外れる。aarch64-darwin の公式 binary は Claude Code が Apple 公証済み、Codex は `.dmg`/`.tar.gz` あり。Nix なしの macOS では Homebrew 経由が標準。
- **Codex の公式 musl binary は repo の安全要件で未合格の実績。** 上記 2.2 の cleanup 3 件失敗（0.162.1）。現行版は未再評価。
- **隔離・sandbox の前提。** Claude Code の wrapper が PATH に載せる `bubblewrap` と `socat` は、公式 binary では OS 側に別途必要になる（Claude Code は Linux sandbox で使う）[推論。公式 docs で依存関係を個別確認していない]。Codex は `libexec/codex/codex-resources/bwrap` を同梱（llm-agents）。公式 musl package が bwrap を同梱するか（release に `bwrap-*` asset はある）は未確認。

#### 規約面の補足

公式配布へ切り替えることと、Google の第三者ツール規約への抵触リスクは別問題である。Claude Code・Codex の配布経路は、Antigravity の規約（1.3(b)）にも Workspace Addendum（1.3(a)）にも影響しない [推論]。Antigravity は llm-agents 経由でも公式 binary そのものなので、規約上の扱いは同じ [推論]。

### 2.5 切替時に影響を受ける repo の箇所（一覧）

| 箇所 | 現状 | 影響 |
| --- | --- | --- |
| `private_dot_config/nix-devshell/flake.nix:26-28,32` | `llm-agents` と `llm-agents-apm` の pin | AI CLI を外す場合 input は APM 用に残るか、整理が必要 |
| `private_dot_config/nix-devshell/modules/ai.nix:13,52-75,108,120-121` | `llm.*` 参照、floor assert、`NIX_DEVSHELL_CODEX_BIN` | 参照元と floor の仕組みを再設計 |
| `private_dot_config/nix-devshell/lib/refresh-cache.sh:68-100` | Codex の管理 symlink | 公式 install と共存規則を決める必要 |
| `scripts/verify-ai-tools.py:16-39` | devShell から `pname` で選択 | 選択元の変更 |
| `tests/ai-quality-floor.bats`（ADR-0047 が参照）、`tests/nix-devshell.bats:149`、`tests/runtime-security.bats:59,159`、`tests/codex-cli-deployment.bats:29`、`tests/verify-ai-tools.bats` | `llm.*` と floor の検証 | 期待値の更新 |
| `runtime/ai-runtimes.md:269`（pin と床、Numtide cache 前提）、`:14`、`runtime/skill-harness.md`（`agy` skill 同期） | 運用文書 | 更新単位と手順の再記述。ADR-0045 の更新単位 1（llm-agents snapshot）の再定義 |
| `private_dot_local/bin/executable_sync-skills-plugin:942-1299`（`agy` の探索・同期） | `resolve_cli("agy")` で CLI を解決 | `agy` の場所が変わる場合に確認 |
| 設定配備（`private_dot_claude/settings.json.tmpl`、`private_dot_config/codex/`） | 自動更新抑止の設定なし | 抑止設定の追加が必要 |

## 追加検証（2026-11-30、blog 原文と Addendum 原文）

ユーザーが示した blog を `curl` で取得した生 HTML と、`https://workspace.google.com/terms/ai-tools`（Last modified: November 24, 2026）、`https://developers.google.com/workspace/guides/workspace-cli` の生 HTML から本文を抽出して確認した（WebFetch の要約は使っていない）。

- [確認済み] 公式 CLI の実体名は `gwscli`。「`gwscli` is the official Google Workspace command-line interface. The `gws` command-line tool on GitHub is a separate, community-maintained project. If you're using `gws`, we encourage you to migrate to `gwscli`.」配布は `curl -fsSL https://dl.google.com/workspace-cli/install.sh | bash`（`~/.local/bin`、`GWSCLI_INSTALL_DIR` で変更）。Linux / macOS / Windows の x86_64 / ARM64。1.2 節の記述と一致する。
- [確認済み] blog は「Starting today」と書く。Addendum の Last modified が 2026-11-24 であることは 1.2 節の GA 日と整合する。blog 自体の投稿日付は HTML から直接取り出せていない [未確認]。
- [確認済み] blog: 「AI agents or similar access tools must use Workspace MCP servers or the Workspace CLI to access Workspace data, rather than calling Workspace REST APIs directly. Technical enforcement begins on February 1, 2027.」Scaled tier は 2027-04-01 から利用量課金（無料枠超過分のみ）。「If no action is taken, your projects may be throttled to the published usage quotas.」
- [確認済み・重要] **Addendum 本文は blog より狭い**。追加条項 1 は「The GWS Access Tool must use a Google MCP where the GWS Access Tool is or is driven by an AI Agent, an AI Harness or an AI model...」と **MCP だけ**を挙げ、CLI を許容経路としていない。blog は MCP と CLI の両方を挙げる。両者の食い違いは未解消 [未確認: どちらが優先されるか]。
- [確認済み] Addendum の定義: 「GWS Access Point」に「command line interface」が含まれる。「GWS Access Tool」は「any AI Agent, AI Harness, software, application...」。「AI Harness」は「software layer that can deploy an AI Agent, invoke tools or APIs」。「Third-Party Access Tool」は第三者提供、または第三者の AI Harness 経由で実行されるもの。
- [推論] Claude Code や Codex のような AI harness が `gws` を駆動する利用は、上の定義では「AI Harness に駆動される GWS Access Tool」に当たりうる。`gws` が REST を直接呼ぶなら、条項 1 の要件を満たさない可能性が高い。人が手で実行する `gws` は、定義上は対象外と読めるが確定できない。
- [確認済み] 制限・停止の条件は限定的。条項 3「if Google reasonably believes that the GWS Access Tool has engaged in any of the activities in subsections (a) through (g)」に限り、アクセスの制限・削除や停止ができる。(a)-(g) は、利用者データの規定外の保存・処理、Google Technical Information の30日超の保存、同情報の目的外処理、切断後の保持、scraping・systematic probing、モデル訓練・評価データ作成・蒸留、類似製品の開発。ほかに「obfuscate ... to circumvent this requirement」を禁じる。**MCP 要件への単なる違反が停止条件として列挙されている記述は見つからなかった。** quota 面では Standard tier の上限へのスロットルが明記されている。
- 結論の訂正: 1.3 節の「BAN は確認できない」は維持する。ただし「AI harness が駆動する `gws`」は規約違反になりうる利用形態であり、技術的強制（2027-02-01）で quota 制限を受ける。`gwq` は無関係。

## 論点

1. 前提の再確認: ユーザーが言う「BAN」は、(a) 2027-02-01 の Workspace AI Tools Addendum、(b) Antigravity 規約のアカウント停止、のどちらを指すか。一次情報で確認できた範囲では、`gws` は「BAN」ではなく「公式 `gwscli` への移行が推奨され、AI 駆動で REST 直叩きなら 2027-02-01 以降 quota 制限」である。
2. `gws` を AI agent に使わせているか。使うなら Addendum の「AI Agent が駆動する Access Tool」に該当しうる。人間が手で使うだけなら該当しにくい（定義が広く確定できない）。
3. `gwscli` に移る場合、`gwscli` は curated command で `gws` ほど網羅的でない（README）。必要な API が `gwscli` にあるか。配布が Nix 外の curl install のみで、チェックサム・版固定の公式手段が文書上見当たらない（`gws` の hash 固定と比べて後退）。
4. `agy` を Claude/Codex の中から呼ぶ運用が現在あるか（grep では未検出）。あるなら consumer plan では非対応。
5. AI CLI 3 種の切替は一律にするか、個別にするか。材料の差が大きい: Claude Code は公式 binary の再パッケージなので乖離リスクが小さく、公式 repo は署名検証が整っている。Codex は llm-agents が source build、公式は musl 静的 binary で、cleanup 回帰の実績がある。Antigravity は公式でも版固定手段が弱い。
6. 「llm-agents 経由をやめたい」動機は何か（鮮度、信頼、ビルド負荷、規約）。動機により選択肢が変わる。

## 次に決めること

- Q1 の範囲: `gws` の継続／`gwscli` 併用／撤去のどれを検討対象にするか。`gwq` は Google と無関係なので「サードパーティー BAN」の議論から外すか。
- `gws` を AI agent から使う実態の有無（使わないなら 2027-02-01 までの優先度は低い）。
- Q2 の範囲: 3 CLI 一括か個別か。個別なら最初に評価する対象（情報量の多い Codex の公式 musl 版の再評価、または Claude Code）。
- 再評価するなら受入基準: 品質 floor、cleanup 全 8 件と FD 回帰（`docs/research/codex-binary-distribution-design-20261015.md:98-110` の条件を流用）、3 system 評価、自動更新の抑止、チェックサムまたは署名の検証手段。
- 作業ツリーに他の作業の未コミット差分（`llm-agents` pin が HEAD の `0cde3970` から `541bbe73` へ進む変更）があるため、切替の検討はその受入後の pin を起点にする。

## 判断（2026-11-30、`/grill-with-docs` の合意）

- 論点を 2 本に分ける。A: Google ツール、B: AI CLI 3 種の配布経路。`gwq` は Google と無関係で対象外。
- A: `gws` は未使用のため devShell から外した。公式 `gwscli` は公式 install script で手動導入し（更新も再実行のみ。同梱 skill が必要なら APM の追加候補として扱い、直接配置しない）、dotfiles では管理しない（配布 URL に版がなく、チェックサムの公式手段がない）。Nix 管理への移行は、版付き・チェックサム付き配布が出てから。`agy` は人が直接起動するか skill 同期だけで使う。
- B: 切り替えを見送り、llm-agents 経由を維持する。動機（鮮度・ビルド負荷）は 2026-11-30 時点で解消している（公式 npm の Claude Code 2.1.332、公式 release の Codex 0.172.0 がいずれも pin と同じ。Codex の closure は 723 MiB）。公式配布へ切り替えると Nix の hash pin、品質 floor の assert、3 system 評価を失う。
- B の再検討条件（更新作業のたびに確認する）: (1) 公式の最新版が llm-agents の snapshot より 7 日以上先行している。(2) セキュリティ修正が公式にだけあり snapshot にない。(3) Codex の closure が 1.5 GiB を超える、または全 Bats がビルド負荷でタイムアウトする。数値は今日の実測（差 0 日、723 MiB）と 11-26 の問題値（2.8 GiB）の間に置いた。
- ADR にはしない（元に戻すコストが小さい）。`GLOSSARY.md` への追加用語もない。

## 配布経路の再検討（2026-12-14、`/grill-with-docs`）

Claude Code、Codex、Antigravity CLI（`agy`）、GitHub Copilot CLI の配布経路を再検討する。今回の目的は Orca や IDE に CLI の更新案内が出たときに、実際に使う CLI を更新できるようにすること。ユーザーの画面では Orca のサイドバーに「CLI アップデート 4 件」と表示されていた。

4本とも dotfiles が検証済みの実行版を選ぶ。たとえば Codex にだけ必要な修正版が出たときは、ほかの3本を据え置き、その1本を検証・更新し、必要ならその1本を旧版へ戻せることを条件とする。

通知を見た人が Orca の Quick Commands や IDE 内の端末から dotfiles の管理更新を起動できればよい。Orca 標準の更新ボタンとの連携は任意とする。[Orca の Quick Commands](https://github.com/stablyai/orca/blob/main/docs/site/content/docs/terminal.mdx#quick-commands)

Orca v1.4.309 の公開実装では、更新対象のホストが CLI を解決し、標準の更新処理は CLI ごとのコマンドを選ぶ。Nix の固定版を更新する分岐は確認できなかった。画像の4件が解決した実行ファイルと、ボタンを押した場合の結果は未確認。[ホスト側の更新処理](https://github.com/stablyai/orca/blob/6c21a7f1b26fa222553c9dbaffd73342982b6369/src/main/agent-cli-update/agent-cli-update-service.ts#L213-L272) · [CLI ごとの更新コマンド](https://github.com/stablyai/orca/blob/6c21a7f1b26fa222553c9dbaffd73342982b6369/src/main/agent-cli-update/agent-cli-update-agents.ts#L40-L227)

公式バイナリを CLI ごとに Nix で固定する。対象 CLI の候補取得と検証は管理更新の入口から始め、採用を確認してから反映する。適合する公式配布物や検証結果が揃わない CLI は現行版を使う。11月30日に決めた upstream との版差・セキュリティ修正・closure サイズの確認に加え、対象ホストの新規起動で実際に選ばれる版を照合する。

Copilot から始め、Ubuntu 24.04／WSL2 を先行実機とする。既存3 system の公式配布物と Nix 評価も確認する。例として Copilot 1.0.125 の Linux x64・Linux ARM64・macOS ARM64 の公式 npm メタデータで、版と SHA-512 integrity の公開を確認した。実際に固定する版は採用時の検証を経て決める。設計はユーザーの最終確認を受けて確定した。[公式の版固定手順](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-programmatic-reference#pinning-the-cli-version) · [ADR-0094](../adr/0094-pin-official-ai-cli-binaries-individually.md)
