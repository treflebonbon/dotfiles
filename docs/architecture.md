---
type: concept
title: Architecture
description: chezmoi dotfiles のレイアウトと 2 種類の flake devShell、per-repo 言語テンプレート
tags: [chezmoi, nix, flake, devshell]
---

# Architecture

chezmoi 管理の dotfiles。DevPod / VS Code Dev Containers で自動デプロイ。テーマは Dracula 統一。

**編集・配備ルール**: engineering change は validated task worktree 内の source で行う。`chezmoi source-path` が示す live source は配備元の確認に使い、未 merge の task worktree から `chezmoi apply` しない。

通常配備では live source の `main` を `git -C "$source" pull --ff-only` で更新し、`chezmoi diff` で変更を確認して、指定した配備先 path だけ `chezmoi apply <配備先パス>`・`chezmoi verify <配備先パス>` する。対象外の差分は保持して報告する。配備先にローカル変更がある場合は差分を示し、明示了承を得た後に限り、その path だけ `chezmoi apply --force <配備先パス>` で上書きする。`~/.claude/settings.json` は apply 前に `scripts/settings-diff.sh` で内容を比較し、実機だけにある設定を保全する。Orca のステータス hook はテンプレートが実機から引き継ぐ。path 指定 apply は `run_after_*` と `run_onchange_*` を実行しないため、変更に必要な追加処理だけを明示実行する。`private_dot_config/nix-devshell/` の変更では cache 更新、`private_dot_config/codex/` の変更では [Codex の同期手順](../runtime/ai-runtimes.md#codex-管理設定の同期) に従った `sync-codex-managed-config` が必要になる。完了条件と保留中の script は本書の「配備後の差分確認」を参照する。

Orca の実機引き継ぎは、受入済み live source の `main` から `python3 -I -B "$source/scripts/orca-handoff.py" merge` を実行する別経路である。マージ直前に GitHub の base と PR の HEAD から `git merge-tree` で統合結果を予測し、manifest と照合する。マージ要求では base を固定できないため、実際の squash 差分も再照合する。対象 PR の squash commit まで source を fast-forward し、`changes` manifest の各 path・Git mode・ファイル bytes の SHA-256 が承認済み squash commit と一致する範囲だけを配備する。配備除外の判定と HOME への適用・検証には、更新後の受入済み commit を専用の一時 directory に展開して使う。`chezmoi target-path` で物理 HOME 内の対象を解決し、対象と必要な親 directory だけに `diff`・`verify`・`apply --parent-dirs --recursive=false`・再 verify を行う。同じ通常 `umask` を使い、内容と mode が既に一致する path は apply しない。対象外の差分は receipt に path を報告し、ローカル変更、削除、symlink、Claude の設定取り込みが必要な path は保留する。`run_*` の追加処理、Nix cache 更新、Codex 同期は自動実行せず、理由と未完了 path を報告する。receipt の `source_before` / `source_after` は source 更新、`home_applied` / `home_verified` / `home_unapplied` と `pending_follow_up` は配備・後続処理の状態を示す。途中で配備に失敗した場合も判明した適用結果を返す。exit 2 は配備や後続処理が未完了、または後続処理の手動確認が必要な状態を示す。既に HOME が一致する場合、後続処理は `manual_verification_required` に列挙し、再実行でもその完了を判定しない。再開時は同じ受入済み起点を指定し、その起点が現在の source HEAD の祖先であること、3つの実行 module が起点から変化していないことを確認する。起動例・入力形式・再開方法は [実機引き継ぎの起動手順](conventions.md#実機引き継ぎの起動手順) を参照する。

受入後の公開 skill 移行・撤去も対象限定配備を守る。live source だけを使い、初回の `chezmoi diff` より前に旧 CLI snapshot の保存だけを実行する。`diff` も新しい shim を render するため、切替 preflight に必要な backup を先に用意する。その後の `chezmoi diff` で意図した配備差分を確認し、未知または無関係な差分があれば保留して報告する。移行で5つの CLI shim を差し替える前に、before hook を live source から render して実行し、その後に変更対象の配備先 path だけ `chezmoi apply <配備先パス>` する。全対象の apply 後は after hook を同様に明示実行する。path 指定 apply は onchange hook を起動しないため、after hook の実行が旧 copy の撤去まで完了させる。after hook 自身が mutating な `sync-codex-managed-config` を実行し、続けて `sync-codex-managed-config --verify-only`、`sync-skills-plugin --verify-only` の current state が両方成功した場合だけ `legacy_skills retire-known-skills` を呼ぶ。単独の同期コマンドでは撤去 gate を実行しない。

一時ファイル用の `umask` 変更は、その作成処理の subshell 内に限定する。chezmoi は実行時の `umask` を配備先 mode の計算に使うため、`diff` と `apply` は同じ通常の `umask` で実行する。

配備の完了は次の条件で判断し、完了報告にも結果を記す。

- 変更対象の配備先を指定した `chezmoi verify <配備先パス>...` が成功している。
- 変更内容に必要なキャッシュ更新・Codex 同期と、公開 skill plugin に関わる場合の両 verifier が成功している。
- APMのmanifest・lock・payloadを変更した場合は、`runtime/skill-harness.md` の「live 配備後の APM 確認」で管理対象を照合し、管理外の配備先を保持して報告している。
- `chezmoi status` に残る実行待ち script は、[配備後の差分確認](#配備後の差分確認)に従い「今回必要」「対象外」「必要性が未確認」を理由付きで判定している。今回必要な処理が未実行、または必要性が未確認なら、配備全体を未完了とし、ファイル反映済みの範囲と残る処理を分けて報告する。

hook は chezmoi 自動実行外で明示実行する場合も live source から取得する。以下は移行処理を手動で再現する手順であり、新しい CLI を追加しない。

```bash
set -euo pipefail
live_source="$(chezmoi source-path)"
tmpdir="$(mktemp -d /tmp/codex/skills-retire.XXXXXX)"
# 初回 diff の render に必要な旧 CLI backup だけを保存する。
chezmoi --source "$live_source" execute-template \
  '{{ includeTemplate "local-skills.sh.tmpl" . }}{{ "\n" }}legacy_skills prepare' > "$tmpdir/prepare"
bash "$tmpdir/prepare"
chezmoi --source "$live_source" diff
# 差分が意図した内容だけであることを確認し、未知差分があれば保留する。
# 確認後に before hook を実行し、変更対象だけを apply する。
chezmoi --source "$live_source" execute-template --file "$live_source/run_onchange_before_remove-orphan-claude-skills.sh.tmpl" > "$tmpdir/before"
CHEZMOI_SOURCE_DIR="$live_source" bash "$tmpdir/before"
# 変更対象の配備先 path ごとに apply する。これは対象の一例。
chezmoi --source "$live_source" apply "$HOME/.local/bin/git-push-topic"
# 他の変更対象も、意図した配備先 path だけ apply する。
chezmoi --source "$live_source" execute-template --file "$live_source/run_onchange_after_codex-managed-sync.sh.tmpl" > "$tmpdir/after"
CHEZMOI_SOURCE_DIR="$live_source" bash "$tmpdir/after"
```

Codex の managed 設定だけを変更する場合は、通常の設定同期に `sync-codex-managed-config` を使う。公開 skill 移行では上記 after hook が同期・検証・撤去を一続きで行うため、単独の同期コマンドで置き換えない。`private_dot_config/nix-devshell/` の変更は、path apply 後に上記の Nix cache 更新を続ける。

`runtime/` バンドルは chezmoi が `~/runtime/` へ配備する（agent 向け知識バンドル）。グローバル指示の実体は `private_dot_claude/CLAUDE.md`（→ `~/.claude/CLAUDE.md`）と `private_dot_config/codex/AGENTS.md`（→ `$CODEX_HOME/AGENTS.md`）で、repo 直下の `CLAUDE.md` / `AGENTS.md` は dotfiles repo 編集用として `.chezmoiignore` で非配備にする（[ADR-0078](adr/0078-keep-repo-instructions-out-of-home.md)）。この `docs/architecture.md` 自体は repo ローカル専用（`.chezmoiignore` で `~/docs/` へは非配備）— dotfiles repo 自身の構造説明は他 repo で作業中の agent には価値が無いため。

repo 内の旧 APM 配備物は、現行 lock の配備先と hash が一致する file だけを撤去する。未知・変更済み・読取不能の項目と symlink／mount は保持して理由を報告する。削除する file は親 directory 内の private な `.apm-retire.<ID>/payload` へ退避して再照合し、不一致なら元の path を上書きせずに戻す。競合や中断で退避が残った場合は、報告された path と元の path の内容を確認してから復旧し、退避を一括削除しない。

HOME 内の廃止 skill 名や Codex native location の重複候補は、名前だけでは所有権を確かめられないため保持して path を報告する。APM の所有物は APM 自身の prune に委ねる。既知の旧 symlink と、固定 baseline・現行 plugin の検証を通過した移行対象11件だけを従来の撤去条件で扱う。

## 配備後の差分確認

対象限定配備の後に `chezmoi status` の2列目に `M` や `R` が残ったら、配備したホストの通常のターミナルで確認する。配備時と同じ HOME・`CODEX_HOME`・`umask` を使う。`umask 077` を設定したまま `chezmoi verify` を実行すると、期待する権限が変わり差分と判定されることがある。表示を消すための全体 apply、再同期、実行記録の削除は行わない。

```bash
live_source=$(chezmoi source-path)
git -C "$live_source" log -1 --oneline
chezmoi status
```

### `MM .claude/settings.json`

[Claude 設定テンプレート](../private_dot_claude/settings.json.tmpl) は、イベントごとに管理設定の末尾へ実機の Orca ステータス hook を引き継ぐ。実機の各イベントの末尾1グループを `mustToJson` で正規化し、SHA-256 が[イベント別の許可リスト](../.chezmoitemplates/claude-orca-hooks.json)と一致した場合だけ保持する。JSON の内容が一致すれば元のバイト列を返すため、Orca の登録・解除やキー順・整形の変化だけでは差分が出ない。

照合に合わず引き継げない hook のうち、グループのどこかに `orca`（大小無視）を含むものが1つでもあると、テンプレートは失敗し、`apply`・`diff`・`status`・`verify` は何も上書きせず止まる。Orca の更新、末尾以外への移動、別コマンドとの混在が該当する。`orca` の文字列は停止の判定にだけ使い、保持の条件にはしない。全体の `chezmoi apply` はこの対象で中断するため、先に処理された対象は反映済みになり得る。`scripts/settings-diff.sh` は停止せず差分を表示する。Orca と無関係な実機だけの hook は、従来どおり差分として表示し、上書きには確認が要る。

差分が出たら通常ファイルであることを確認し、`chezmoi verify` で権限を含む配備状態を調べる。`settings-diff.sh` は比較対象を同じテンプレートへ標準入力で渡し、JSON の内容だけを比較する。Orca の更新で停止したら配備を保留する。`scripts/settings-diff.sh` で登録元とグループ全体（コマンド、matcher、timeout など）を確認し、Orca の変更と確認できたイベントだけ許可リストを更新する。実機のコマンドはリポジトリに保存しない。許可リストの値は、そのグループを次に標準入力で渡して得る（出力は hash だけ）。

```bash
jq '.hooks.<Event>[-1]' "$HOME/.claude/settings.json" |
  chezmoi execute-template --with-stdin '{{ mustFromJson .chezmoi.stdin | mustToJson | sha256sum }}'
```

Codex の `hooks.json` は `sync-codex-managed-config` が[別の許可リスト](../private_dot_config/codex/orca-hooks.json)で照合する（[Codex 管理設定の同期](../runtime/ai-runtimes.md#codex-管理設定の同期)）。

```bash
settings="$HOME/.claude/settings.json"
if [[ -L $settings || ! -f $settings ]]; then
  echo '通常ファイルを確認できないため比較を保留'
else
  verify_rc=0
  content_rc=0
  chezmoi verify "$settings" || verify_rc=$?
  "$live_source/scripts/settings-diff.sh" "$settings" >/dev/null || content_rc=$?
  printf '配備状態 %s、JSON 比較 %s\n' "$verify_rc" "$content_rc"
fi
```

- 両方が `0` なら再配備は不要。
- 配備状態が非ゼロで JSON 比較が `0` でも、権限差分は残り得る。`chezmoi diff "$settings" | grep -E '^(old|new) mode [0-7]{6}$'` で権限の変更行だけを確認する。`old mode 100666`（実機）と `new mode 100644`（配備予定）なら権限の修正が必要。権限差分が見つからなければ、ファイルの種類と `chezmoi verify` が失敗した原因を確認するまで配備を保留する。
- JSON 比較が `1` なら実機だけの設定を保全し、内容と権限の両方を確認する。`2` は描画・読み込み・正規化の失敗。検査に失敗した場合や差分を説明できない場合は判定を保留する。

差分には設定値が含まれ得る。共有するのは判定、権限、変更したキー名や hook のイベント別件数に限り、設定値やコマンド全文は載せない。

### Orca 更新後の `.config/codex/config.toml`（2列目が `M`）

Linux / WSL2 では、[設定テンプレート](../private_dot_config/codex/config.toml.tmpl)が `~/.orca/cli/bin/orca` の参照先から、実在する CLI と Node の読み取り許可を生成する。Orca の更新で CLI のパスが変わると、dotfiles に変更がなくても差分が出る。

#### 差分の切り分け

配備元が受入済みの `main` であることを確認し、以下の手順を同じ Bash で実行する。CLI の許可先とファイル権限だけを表示し、その他の差分は行数で確認する。

```bash
config="$HOME/.config/codex/config.toml"
(
  set -euo pipefail
  launcher="$HOME/.orca/cli/bin/orca"
  [[ -f $config && ! -L $config && -f $launcher && ! -L $launcher ]]
  grep -oE '/\.orca-remote/orcad-[0-9.]+\+[0-9a-f]{7,40}/out/cli/index\.js' "$launcher" | sort -u
  chezmoi diff --no-pager --color=false --use-builtin-diff --refresh-externals=never "$config" |
    awk '
      /^(old|new) mode [0-7]+$/ && length($3) == 6 { print; next }
      /^@@ / { h=1; next }
      h && /^[+-]"~\/\.orca-remote\/orcad-[0-9.]+\+[0-9a-f]+\/out\/cli\/index\.js" = "read"$/ {
        match($0, /\+[0-9a-f]+/)
        revlen = RLENGTH - 1
        if (revlen >= 7 && revlen <= 40) { print; next }
      }
      h && /^-/ { d++ }
      h && /^\+/ { a++ }
      END { print "その他の削除行", d+0, "追加行", a+0 }'
)
```

`-` は実機、`+` は配備予定。次の基準で判断する。

- **再配備**は1列目が空白で、旧版の削除と新版の追加が各1行、追加先がランチャーの参照先と一致し、mode 差分がなく、その他が両方0行の場合に限る。
- **配備済み**で差分がなく `chezmoi verify "$config"` が成功する場合は、先に「完了の確認」へ進む。同期先だけが古ければ、次の手順で再配備を省いて同期する。
- **保留**は検査失敗、参照先の不一致、実機での編集など、上記以外の場合。実機の変更を保全し、`--force` で上書きしない。

#### 対象限定の再配備と同期

1. 外部アプリの設定保存を終える。同期先は `~/.codex` と明示した `CODEX_HOME`（同じ実体なら1か所）。[Codex 管理設定の同期](../runtime/ai-runtimes.md#codex-管理設定の同期)に従い、各同期先で `/hooks` または `hooks/list` の登録元・イベント・有効状態・信頼状態と、`config.toml` の `[hooks.state]` を手元に控える。同期前後で同じ作業ディレクトリを使う。
2. 同期は `config.toml` をマージし、`hooks.json`・`AGENTS.md`・`rules/default.rules`・`environments/environment.toml` を置換する（`hooks.json` は照合できた Orca の登録を残す）。各同期先でこの4ファイルを `~/.config/codex/` と比較し、Orca の追加登録以外に差分があれば止める。
3. 直前に差分を再確認し、各同期先の `hooks.json` を権限 `0600` で退避してから配備する。`/tmp/codex` がなければ作成し、本人所有の権限 `0700` のディレクトリ以外（symlink を含む）なら停止する。パス指定の apply では同期用 script が動かないため、同期は明示的に実行する。

```bash
(
  set -eu
  [[ $config == "$HOME/.config/codex/config.toml" && -f $config && ! -L $config ]]
  chezmoi verify "$HOME"/.local/bin/{sync-codex-managed-config,sync-skills-plugin}
  chezmoi verify "$HOME"/.config/codex/{AGENTS.md,hooks.json,orca-hooks.json,rules/default.rules,environments/environment.toml}
  if [[ ! -e /tmp/codex && ! -L /tmp/codex ]]; then
    mkdir -m 700 /tmp/codex
  fi
  [[ $(LC_ALL=C stat -c '%u:%a:%F' /tmp/codex) == "$EUID:700:directory" ]]
  backup=$(mktemp -d /tmp/codex/orca-hooks.XXXXXX)
  printf 'hook 退避先 %s\n' "$backup"
  homes=("$HOME/.codex")
  if [[ -n ${CODEX_HOME:-} && ! $CODEX_HOME -ef ${homes[0]} ]]; then
    [[ $CODEX_HOME == /* ]]
    homes+=("$CODEX_HOME")
  fi
  for i in "${!homes[@]}"; do
    hooks="${homes[i]}/hooks.json"
    [[ -f $hooks && ! -L $hooks ]]
    install -m 600 "$hooks" "$backup/hooks-$i.json"
  done
  state=$(chezmoi status --color=false "$config")
  if [[ -n $state ]]; then
    [[ $state == ' M '* ]]
    chezmoi apply --no-tty --exclude=scripts "$config"
  fi
  chezmoi verify "$config"
  sync-codex-managed-config
)
```

**同期が途中で失敗しても**各同期先の `hooks.json` を確認する。`hooks-0.json` は標準、`hooks-1.json` は別途指定した同期先の退避分。Orca の登録が消えた場合は管理 hook を維持し、退避した定義から失われた登録だけを元の位置に戻す。並行変更があれば上書きせず、退避を保持する。

同期前と同じ条件で hook と `[hooks.state]` を照合し、Ponytail の `SessionStart` も確認する。`Modified` や未信頼の hook は自動承認しない。報告には設定全文、hook の引数・ハッシュ値、退避ファイルを含めない。

#### 完了の確認

各同期先の `config.toml` の `[permissions.dotfiles.filesystem]` で、旧 CLI の許可が消え、新 CLI が `read` になったことを確認する。同期を実行した場合は、同期の成功と hook の登録・有効状態・信頼状態・`[hooks.state]` の一致も完了条件に含める。起動中のセッションに古い権限が残る場合があるため、実際の CLI 利用は新規セッションで確認する。

次の各コマンドが成功し、対象の `chezmoi status` が空であることを確認する。手動同期後も `codex-managed-sync.sh` の `R` は残り得る。

```bash
(
  set -eu
  sync-codex-managed-config --verify-only >/dev/null
  sync-skills-plugin --verify-only >/dev/null
  chezmoi verify "$config"
  chezmoi status "$config"
)
```

### 2列目の `R`

[`R` は次回の全体 apply で実行される印](https://www.chezmoi.io/reference/commands/status/)。パス指定の apply や手動同期では script の実行記録が更新されないため、実行条件と配備先の状態を分けて確認する。

全体 apply で毎回動く `00-refresh-nix-devshell-cache.sh` と `setup-gh.sh` は、[.chezmoiignore](../.chezmoiignore) で `chezmoi status`・`chezmoi diff`・`chezmoi verify` の対象から除外する。`--include=scripts` を付けてもこの2件は対象外のままになる。未実行の `run_onchange_*` は引き続き検出する。`.chezmoi.command` を取得できない環境では2件も確認対象に含まれる。

定例の2件を含めて実行予定を確認するには `chezmoi apply --dry-run --verbose --include=scripts` を使う。

| 表示名 | 実行条件と確認先 |
| --- | --- |
| `00-refresh-nix-devshell-cache.sh` | 毎回。Nix 環境を変更した場合は、更新処理の成功とキャッシュの状態を確認する。 |
| `setup-gh.sh` | 毎回。gh が導入・認証済みなら `gh-poi` の固定版を確認する。 |
| `remove-orphan-claude-skills.sh` | 展開結果が変わったとき。APM 台帳や旧スキルの整理処理を含む。下記で残存を確認する。 |
| `apm-install.sh` | 展開結果が変わったとき。`apm.yml`、`apm.lock.yaml`、上記の整理スクリプトの変更も反映される。[live 配備後の APM 確認](../runtime/skill-harness.md#live-配備後の-apm-確認)で管理ファイルと管理外の項目を確認する。 |
| `codex-managed-sync.sh` | 展開結果が変わったとき。Codex 設定、同期コマンド、公開 plugin の固定版などを含む。下記の照合と両 verifier を使う。 |

`run_onchange_*` の前回記録を調べる例。ほかのテンプレートでは表示名と配備元のファイル名を対で置き換える。展開結果は実行しない。テンプレートではない `run_after_*` の内容を比較する場合は、配備元のファイルを直接 `sha256sum` に渡す。

```bash
(
  set -euo pipefail
  name=apm-install.sh
  template="$live_source/run_onchange_after_apm-install.sh.tmpl"
  previous=$(chezmoi state get --bucket entryState --key "$HOME/$name" | jq -er '.contentsSHA256')
  current=$(chezmoi --source "$live_source" execute-template --file "$template" | sha256sum)
  if [[ $previous == "${current%% *}" ]]; then echo 一致; else echo 変更あり; fi
  chezmoi state get --bucket scriptState --key "$previous" | jq -er '.runAt'
)
```

記録が取れない場合は未確認とする。前回版を特定するには、当時の候補コミットのテンプレートと参照ファイルを一緒に展開して照合する。Orca のランチャーなど実機依存の入力もあるため、日時だけで版を断定しない。

配備先は次の順に照合する。終了コードを1行ずつ確認し、失敗したら原因を調べてから続ける。

```bash
chezmoi verify "$HOME"/{apm.yml,apm.lock.yaml,.config/nix-devshell/{lib/refresh-cache.sh,skills-plugin.json}}
chezmoi verify "$HOME"/.config/codex/{config.toml,AGENTS.md,hooks.json,orca-hooks.json,environments/environment.toml,rules/default.rules}
chezmoi verify "$HOME"/.local/bin/{sync-codex-managed-config,sync-skills-plugin}
sync-codex-managed-config --verify-only >/dev/null
sync-skills-plugin --verify-only >/dev/null
```

各コマンドの成否を個別に記録する。ファイルの一致、Codex のキャッシュ権限、各 runtime の plugin の状態は別々の検査。タイムアウトや失敗を「差分なし」に含めない。

### 旧スキルの削除候補

調査中は before / after hook や `apm prune` を実行しない。次の範囲で、削除候補・保持・旧台帳の残存・未確認を分け、対象のパスと理由を記録する。

1. **旧ローカルスキル**は [ADR-0082 の固定基準](adr/0082-extract-local-skills-to-public-repository.md#旧配備の撤去と再開)の11名を `~/.agents/skills`、`~/.claude/skills`、`~/.codex/skills` と、明示した別の `$CODEX_HOME/skills` で確認する。現行 APM 所有分を除き、親に symlink がない既存の実ディレクトリだけを次の例で照合する。存在しないパスでも helper は成功するので、先に有無を確認する。

   ```bash
   legacy="$live_source/.chezmoitemplates/local-skills-legacy"
   name=rop
   target="$HOME/.agents/skills/$name"
   if [[ -L $target ]]; then
     echo 保持
   elif [[ -d $target ]]; then
     python3 -I "$legacy.py" "$(cat "$legacy.json")" check-skill "$name" "$target" && echo 旧版一致
   else
     echo 不在または実ディレクトリを確認できず
   fi
   ```

2. **旧リンクとマーカー**は [整理スクリプト](../run_onchange_before_remove-orphan-claude-skills.sh.tmpl)の `cleanup_symlinks` の対象（上記と `~/.copilot/skills`）で調べる。移行対象11名を除く APM 管理名・廃止名のうち、`/nix/store/` または `../../.agents/skills/` を指すリンク、リンク切れ、旧 `~/.agents/skills/.managed-by-ai-nix` を確認する。廃止名や重複名だけでは削除しない。
3. **旧 APM 台帳**は更新前に保存した lock と現行 lock の全依存の `deployed_files` をパスで比較する。保存分がなければ、前回の整理スクリプトの展開結果と一致する版の lock を調査用に使える。新旧の各依存で、通常ファイルの hash が `deployed_file_hashes` にない場合は、そのパスを未確認として報告する。
   - 旧版だけにある全パスについて、HOME から順に symlink を辿らずに存在と種類を確認する。親が symlink の場合や、存在・種類を確認できない場合は未確認とする。
   - 残っているパスは種類を問わず残存として記録する。通常ファイルだけを記録のある旧 hash と照合し、[撤去前の所有権確認](../runtime/skill-harness.md#apm-dependency-削除時の-live-配備)に従う。symlink（リンク切れを含む）・ディレクトリ・特殊ファイルは保持し、種類とパスを報告する。
   - 旧台帳が不明な場合や未確認のパスがある場合は、残存ゼロとは判定しない。
4. **配備元の APM 残存物**は [整理処理の対象範囲](../.chezmoitemplates/apm-repo-cleanup.py)で、現行 lock のパスと内容が一致する通常ファイルだけを候補とする。HOME の現行 APM 配備物は除外する。

候補の確認と撤去は別工程。変更済み、不明、読取不能の項目は保持し、撤去時には対象と承認を確認して改めて照合する。隔離環境から実機を参照できない場合は、通常のターミナルで判定と件数を表示し、一時ファイルが失われても結果を引き継げるようにする。

## 2 種類の flake devShell

混同しないこと:

- **リポジトリ自体** (`./flake.nix`) — chezmoi 編集用の devShell（chezmoi / lefthook / cocogitto / shellcheck / shfmt / oxfmt / bats / parallel / bun / playwright-driver など lint・format・test 一式）。validated task worktree の root で `nix develop .#default`、WSL2 では `nix develop .#wsl`（browser binary なし）へ明示的に入る。依存が未導入の worktree では、初回コミット前に devShell 内で `bun install --frozen-lockfile` を実行し、`oxfmt.config.ts` が参照する npm パッケージを揃える。Claude hook・`with-env` は marker `.wsl-browser-free` と WSL を見て `#wsl` を選択する。加えて per-repo flake の `templates` output（go/rust/elixir/perl/gleam/bun/blood）を公開する。
- **ユーザー環境** (`private_dot_config/nix-devshell/flake.nix` → `~/.config/nix-devshell/flake.nix`) — 汎用ランタイム（node / python3 / bun）+ 横断ツール + AI ツール。`.#default` は従来のローカル browser 互換経路、`.#wsl` は Playwright browser を closure に含めず Managed Windows CDP adapter だけを配布する。初回セットアップとユーザー環境キャッシュは WSL2 で `.#wsl` を選択する。bash／zsh はこのキャッシュで共通ツールを利用し、direnv 自動 hook は登録しない。direnv と nix-direnv は既存 `.envrc` の明示利用用に維持する。プロジェクト言語（go/rust/elixir/perl/gleam/blood）の toolchain は持たない。

## 公開 Agent Skills plugin

Agent Skill、共用 CLI、WSL2 browser 資産の正本は公開 `treflebonbon/skills` repository である。dotfiles は `private_dot_config/nix-devshell/skills-plugin.json` の単一 pin を使い、Claude Code、Codex、Antigravity CLI の公式 plugin 導入と、端末固有の Nix / config / dispatch 配線を所有する。dotfiles に skill payload の source copy や独自 dependency resolver を置かない。第三者 skill は従来どおり APM から別途導入する。

pin の完全な識別情報と、更新・旧配備撤去・復旧条件は [ADR-0082](adr/0082-extract-local-skills-to-public-repository.md) を正本とする。現在の導入状態は `sync-codex-managed-config --verify-only` の current cache path / grant / deny 照合後に `sync-skills-plugin --verify-only` で全 runtime の plugin payload を確認する。成功 receipt のみで現在の導入状態や旧配備撤去を許可しない。旧配備の撤去は両 verifier の成功を同じ hook 実行内で確かめた後だけ行う。

`flake.nix` は `modules/*.nix`（node, python, runtimes, shell, editor, git, k8s, security, formatters, testing, docs, ai）を plain fragment として import し、`pkgs.mkShell` に packages / env / shellHook を fold する。ユーザー環境と per-repo template はともに `nixpkgs-26.05-darwin` を使い、x86_64-linux / aarch64-linux / aarch64-darwin の3 system に対応する。code-review-graph は immutable `llm-agents` input の `packages.${system}` を直接使う。consumer 側の package set による再計算や独自 patch を加えず、Numtide の binary cache と derivation を一致させる。更新時は対応3 systemのcacheを確認し、取得できない候補を自前ビルドで補わない。code-review-graph の FastMCP floor は維持する。普段使いの Claude Code、Codex、Copilot CLI、Antigravity CLI は公式 installer が所有し、管理設定が背後の自動更新を止める。テストは PATH の Codex を使う（[ADR-0097](adr/0097-install-claude-code-with-the-native-installer.md)）。CRGのparser依存はllm-agents側の制約緩和に従って1.4.1を使い、以前の`tree-sitter-language-pack<1`検査を終了した。APM は独立した `llm-agents-apm` から未加工の出力を使い、管理スキルとは別に更新する。同梱Node runtimeの版と他言語のgrammar互換性の未確認範囲は[更新記録](research/update-tools-skills-20261031.md)に残す（[ADR-0045](adr/0045-separate-llm-agents-and-apm-update-units.md)）。x86_64-darwin は2026-08-06にサポートを終了した（[ADR-0034](adr/0034-update-ai-toolset-safety-baselines.md)）。

## per-repo 言語テンプレート

プロジェクト言語は per-repo `flake.nix` で供給する。新規 repo は `nix flake init -t 'github:treflebonbon/dotfiles#<lang>'`（go/rust/elixir/perl/gleam/bun/blood）で展開する。テンプレ実体は `templates/<lang>/`、ルート `./flake.nix` の `templates` output で公開（`.chezmoiignore` で home には非配備）。

7テンプレートは共通 `with-env` の検証済み dotfiles revision を flake input に固定し、言語用 nixpkgs を `follows` で共有する。生成先の `nix flake lock` で依存を確定し、`nix develop .#default` と `nix run .#with-env -- command` を `.envrc` なしで使える。各 devShell に同じ package を含める。共有 module は [固定版 plugin](../private_dot_config/nix-devshell/skills-plugin.json) の source を正本とし、Nix 配布はそこから読み込む。独立 repo 向けの手順・言語別 app 組込み例は各テンプレートの `DEVELOPMENT.md`、生成先の dotenv 除外は `.gitignore` に同梱する。共通処理をテンプレートへコピーせず、更新時は7 input の revision と独立展開テストを揃える。

リポジトリ・汎用環境・言語テンプレートの `nixpkgs-language-sources` は同じ revision に固定する。Bun はパッケージ定義だけを共有 nixpkgs へ取り込み、Python と Perl は言語本体と周辺ツールを言語用の package set から取得する。Go は共有 nixpkgs の 1.27 系と、同じ 1.27 系でビルドされた言語用の gopls・golangci-lint を組み合わせる。Gleam は compiler、Rust と Elixir は LSP だけをその package set から選ぶ。共通 `with-env` と formatter は既存チャンネルを使う。Blood は nixpkgs に無いため、テンプレート内で公式配布物を版と hash で固定して包む（`nixpkgs-language-sources` は使わない）。Node.js 24 は `packages/nodejs-bin.nix` で公式配布バイナリと OS／CPU ごとの hash を固定し、本体をコンパイルせずセキュリティ修正を届ける。`overlays/runtime-security.nix` は CLI の起動先と npm builder にも適用する。Bun テンプレートは独立展開のため同じ `nodejs-bin.nix` を持ち、版・hash を一緒に更新する。APM の更新時は3環境で依存を含めたキャッシュの有無と [Brotli 修正](research/cve-2026-111497-brotli-20261027.md)の維持を確認する（[1.0.0](research/apm-1.0.0-20261224.md)・[1.0.1](research/apm-1.0.1-20261224.md) の採用記録）。

## プロジェクト環境準備

固定版 plugin の `lib/bun/devshell-environment.ts` と `git-context.ts` が Repository・trust・環境準備を所有する。dotfiles は Nix shell と `with-env` app から `lib/bun` の場所を供給し、generic CLI（bash wrapper + `private_dot_local/share/devshell-env/*.ts`）がそれを import する。`prepareEnvironment` は準備前後の Git 所属と flake の対応を確認して環境を返し、`.env` の読込み、Claude session の lock・reload/hook、`exec env` による起動の adapter は dotfiles 側に残す（[ADR-0092](adr/0092-port-devshell-env-glue-to-typescript.md)）。

## ツール追加先の使い分け

- chezmoi リポジトリ編集向け（lefthook hooks 等）→ `./flake.nix`
- 横断ツール・汎用ランタイム → `private_dot_config/nix-devshell/flake.nix` と配下の `modules/*.nix`（[ai-runtimes](../runtime/ai-runtimes.md) 参照）
- プロジェクト言語ツール → per-repo flake / `templates/<lang>/`

関連: [shell-environment](../runtime/shell-environment.md) / [skill-harness](../runtime/skill-harness.md) / [adr/](adr/)
