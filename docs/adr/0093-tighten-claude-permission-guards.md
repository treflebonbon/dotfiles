---
type: decision
title: Claude の permission を誤爆防止の範囲で締め、sandbox は見送る
description: 破壊系 deny と ask、設定ファイルの Edit deny を足し、worktree 削除の直接呼び出しを確認に戻す。権限層の Read deny が Bash を止めない観測を記録し、sandbox の導入は別 ADR に残す
tags: [adr, claude-code, permissions, sandbox]
timestamp: 2026-12-04
status: accepted
---

# Claude の permission を誤爆防止の範囲で締め、sandbox は見送る

`defaultMode: "auto"` では承認の判定が classifier に寄るため、`allow` を足しても承認は減りにくい。transcript の拒否も classifier によるものが大半だった。そこで今回は allow を増やさず、deny / ask の穴を締める。

## 決定

- **deny 追加**: `Bash(rm -fr ~:*)`、`Bash(rm -fr /:*)`（既存の `-rf` に対する表記違い）。`Edit(~/.claude/settings.json)`、`Edit(~/.claude/settings.local.json)`、`Edit(~/.bashrc)`、`Edit(~/.profile)`。配備先の直接編集は chezmoi で上書きされるため実害がなく、Edit ツールと、認識できる Bash のリダイレクト・`tee` による書込みを防ぐ。`python3 -c "open(...)"` のように Python が自分でファイルを開く間接書込みは権限層で止まらず、auto の classifier の判断に委ねられる。これを OS レベルで止められるのは sandbox の `denyWrite` だけで、導入は別 ADR とする。したがってこの deny は誤書込みの防止であり、設定の自己改変を封じる境界ではない。
- **ask 追加**: `Bash(git clean:*)`（`-n` を含め確認する。`-f -d -x` や `-fxd` の表記違いも拾う）、`Bash(git worktree remove:*)`。後者は allow から外した。契約上の正規経路は `orca worktree rm` で、直接呼び出しだけが確認になる。`:*` は先頭一致のため、`git -C <dir> …` の形には `Bash(git -C * clean*)` と `Bash(git -C * worktree remove*)` を別に足した（2026-12-04 に `claude -p` で、`git -C . worktree list` と `git -C . clean -n` が ask に一致して承認待ちになることを確認した。`:*` と途中の `*` を混ぜた形は一致せず、Claude Code が警告する）。`-c`・`--git-dir`・`--work-tree` など `-C` 以外のグローバルオプションは対象外で、classifier の判断に委ねられる。
- **変更しない**: `Bash(gh api:*)` の ask は維持する。`-X GET` の接頭辞では実効 method を保証できず（`-f`・`-F`・`--input` で POST になる）、ADR-0077 も個別確認を定めている。

`rm` の deny は prefix 一致で、`$HOME` や内側の `*` はルール側で展開されない。`rm` と `git clean` の記述は誤爆防止であり、完全な防御ではない。

## 観測

- 2026-12-04、Claude Code 2.1.332、cwd は task worktree。scratchpad のダミー `.env.test`（秘密ではない値）を Bash から読むと、`cat` も `python3 -c "open(...)"` も成功した。`~/.claude/settings.json` に `Read(**/.env*)` の deny があることは確認済み。ADR-0055 は同種の `.pem` で `cat` が拒否され `python3 -c` は読めたと記録しており、`cat` の結果が食い違う。ダミーの位置、cwd、有効だった設定スコープによる差かは未確認で、断定できるのは「`python3 -c` のような解析できない経路は権限層で止まらない」ことだけ。
- 同じダミーに `sandbox.filesystem.denyRead` を指定した一時 settings（`claude -p --settings`）では、`cat` と `python3 -c` の両方が OS レベルで `Permission denied` になった。
- その設定に `~/.config/gh/hosts.yml` を含めると `gh pr view` が失敗した（`gh` が認証設定を読めない）。`chezmoi --version`、`nix --version`、`git status` は成功した。
- 2026-12-04 の追加実測（`claude -p --settings`、Claude Code 2.1.332）。`excludedCommands` に `gh`・`gh auth status`・`gh:*`・`gh *` を指定しても、`gh auth status` は sandbox 内で動き、`hosts.yml` を開けず失敗した（原因は未確認）。`~/.ssh`・`~/.aws` の denyRead と設定ファイル4件の denyWrite を指定した状態では、`lefthook version` と `nix --version` は通った一方、`git fetch` は `.gitmodules` の `Permission denied`、`git push --dry-run` は github.com への `CONNECT tunnel failed, 403`、`gh pr view` は `hosts.yml` の `permission denied` で失敗した（`hosts.yml` は denyRead に含めていないため、原因は未確認）。`git-push-topic` の実 push、`chezmoi apply` の実書込み、`lefthook run test` は未検証。

## 検討した案

- **sandbox の導入（denyRead）**: 解析できない経路を止められる唯一の層だが、`gh` が壊れ、`git-push-topic`・`chezmoi apply`・`lefthook` も書込みとネットワークで影響を受けうる。`excludedCommands` が効かず、既定でネットワークも遮断されるため、`allowedDomains` と書込み許可範囲の設計が済むまで見送る。導入するなら別 ADR とする。見送りは ADR-0055 と整合する。
- **`rm -rf $HOME:*`・`rm -rf *:*`**: ルール内の `$HOME` と `*` が文字どおり扱われ、狙った範囲に一致しないため入れなかった。
- **`Bash(git worktree remove:*)` を allow から外すだけ**: 確認が出るかが classifier 任せになるため、ask まで入れた。

## 結果

- Orca の task worktree の削除境界は、スクリプトやフックでは強制されず `~/runtime/skill-harness.md` の手順文にある。`orca worktree rm` の allow は残るため、selector・merge・未 push の確認は担当 agent の手順遵守に依存する。この依存を受容する。
- Codex の `default.rules` との差は次のとおり整理した（2026-12-04）。
  - **揃えた**: Claude の `ask` に `gh pr close/reopen/merge`、`gh issue reopen/delete`、`gh label delete`、`git-push-reviewed` を追加し、Codex の `prompt` と対象を合わせた。Codex に `git reset --hard`（`forbidden`、Claude の deny と同じ）、`git clean`・`git worktree remove`（`prompt`）を追加した。`git reset --hard` は承認後もユーザーが実行する。
  - **意図的に残した**: 再帰 `rm`（Claude は `~` と `/` が対象のときだけ deny。Codex は `/` と `~` を `forbidden`、その他を `prompt`）。再帰 `rm` を全面確認にするとビルド成果物の掃除で確認が増えるため。`aws`（Claude は `--version` と `sts get-caller-identity` を allow、Codex は全面 `forbidden`）。Codex だけの明示 `allow`（`gh label list`、`gh-review-thread inspect/reply-resolve`）。
  - **揃わない範囲**: Codex の prefix 一致は `git -C <dir> …` と `gh pr --repo … merge` のようにオプションが間に入る形を拾わない。Claude も `git -C` は `*` 入りの別ルールで拾う一方、`gh … --repo` の位置は拾えない。承認の主体も異なり、Claude の `ask` は人への確認、Codex の `prompt` は `auto_review` が審査する。これはルール追加では揃えられない。
- `Edit` の4件が、`/config` や承認保存での Claude Code 自身の設定書込みに影響するかは実機未確認。

関連: [ADR-0048](0048-extend-additional-directories-with-edit-deny-readonly.md) / [ADR-0055](0055-disable-block-reads-outside-working-directories.md) / [ADR-0077](0077-route-investigation-commands-through-hooks.md)
