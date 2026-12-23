---
type: decision
title: devshell-env の dotfiles 側 glue を TypeScript（Bun）へ移す
description: 公開 plugin 0.4.4 で lib/python が消えたため、with-env・reload・claude-hook・.env 読込みを lib/bun 上の TypeScript に置き換え、0.4.4 の raw Codex host 前提を devShell で満たす
tags: [adr, devshell-env, bun, typescript, skills-plugin]
timestamp: 2026-12-01
status: accepted
---

# devshell-env の dotfiles 側 glue を TypeScript（Bun）へ移す

> 2026-12-23 に Codex の隔離実行を廃止した（[ADR-0098](0098-retire-raw-codex-isolation.md)）。本文の `codex-worktree`、`devshell-env codex|admit`、`with-env --prepared` に関する記述は当時の判断記録で、現在は使えない。

公開 plugin 0.4.4 は `lib/python` を持たず、Repository・trust・環境準備を `lib/bun` の TypeScript で提供する。0.4.4 の採用は #645 で 0.4.2 へ戻していた。dotfiles が所有する `with-env`・`reload`・`claude-hook`・`.env` 読込みを TypeScript に移し（[#644](https://github.com/treflebonbon/dotfiles/issues/644)）、`TREFLEBONBON_SKILLS_LIB` の consumer も `lib/bun` へ揃えて（[#647](https://github.com/treflebonbon/dotfiles/issues/647)）、pin を 0.4.4 に戻した。upstream の helper は import するだけで、payload をコピーしない（[ADR-0082](0082-extract-local-skills-to-public-repository.md)）。

オーナーの方針は、gap を純 TypeScript/Bun で埋め、Perl と新しい Python 依存は最後の手段にすること。dotfiles の glue に Perl は使わない。

## 決定

- **process 置換**: Bun は process を置換できず、upstream の専用 launcher は未製品化だった。`executable_devshell-env` を薄い bash wrapper にし、TypeScript が環境を計算して `exec-proof-v1` frame（upstream の `writeExecFrame`）を出力し、wrapper が `exec env` で置換する。PID・FD・signal・終了状態が保たれる。frame には `.env` の値が入るので、一時ファイルではなくプロセス置換で受け取る。値が `/proc/<pid>/cmdline` に出ないよう、wrapper の bash が `export` / `unset` してから `exec` する。識別子として使えない名前と readonly 変数だけは `env` の引数に回る。
- **lock**: 短命な hook process が保持中に更新するだけなので、`bun:ffi` で libc の `flock(2)` を直接呼ぶ。upstream の Perl `flock` 方式は使わない。Linux／WSL2 のみが対象。
- **`.env`**: `.env` の文法は、python-dotenv と同じ `export` 接頭辞・引用符（複数行可）・コメント・`${VAR}`・`${VAR:-default}` を自前の parser で扱う。Bun の `util.parseEnv` は変数展開も不正行の検出もしないため使わない。優先順位は起動元、devShell、`.env` の順で変えない。
- **symlink 安全性**: Node/Bun に `openat` が無いので、`realpath` で root 内へ解決し、`O_NOFOLLOW` で開き、`fstat` の dev/ino と再解決した path の照合で差し替えを拒否する。成分ごとの `openat` による保証より弱い。検査と open の間の差し替えは検出するが、防ぐものではない。native C（upstream の `file-safety-native.c`）は `devshell-env` に持ち込まない。
- **Python の残り**: `sync-skills-plugin`（固定版 verifier）は Python のままで、lib の解決（`verify_fixed_source()`）と `codex` / `admit` の `--run-raw` が `python3 -I` で呼ぶ。この Python は新規依存ではなく、移植の範囲外にある既存の verifier への依存。
- **起動元の環境の基準**: 固定版の runner は Bun の起動前に `DO_NOT_TRACK`・`BUN_*`・`NODE_*` などを変える。wrapper が起動前の環境を fd 3 で glue へ渡し、dotenv の展開と exec の差分を旧版と同じ基準で計算する。`nix run` の `with-env` は同梱 Bun を glue の起動にだけ PATH の先頭へ置き（`DEVSHELL_ENV_BUN_BIN`）、対象へは渡さない。
- **起動できないコマンド**: 旧版と同じく終了コード 1 にする（bash の `exec` の 127 にはしない）。
- **lib の解決**: `TREFLEBONBON_SKILLS_LIB` は `lib/bun` を指し、設定されていれば尊重する。未設定なら `sync-skills-plugin` の `verify_fixed_source()` が返す検証済み source を使う。`codex` / `admit` は従来どおり `sync-skills-plugin --run-raw` 経由。

- **Claude 向けの env 名フィルタ**: `CLAUDE_` / `ANTHROPIC_` / `DEVSHELL_ENV_` / `BASH` / `__devshell_` の接頭辞を除く現行の deny-list を、そのまま移した。allow-list への変更はこの移植の範囲外。

## 0.4.4 の raw Codex host が要求する前提

pin を 0.4.4 にすると、次の前提も満たす必要がある。devShell で供給し、テストでも明示する。

- Nix store の `unshare` / `ip` / `setpriv`（`pkgs.util-linux`・`pkgs.iproute2`）。
- `CODEX_RAW_LAUNCHER` と `CODEX_RAW_LAUNCHER_SOURCE_SHA256`。同じ pin の `nix/raw-codex-launcher.nix` をビルドし、user devShell に設定する。
- `lib/bun/run run lib/bun/prepare-file-safety.ts` による file-safety cache の明示準備。cc と Node-API header が必要で、自動ビルドはされない。`TREFLEBONBON_FILE_SAFETY_DIR` で保存先を変えられる。
- 隔離内には Python が無く、コピーされる closure は upstream の隔離用ツールだけ。人間検証の隔離内 fixture は Python から Bun に移した。

host の `with-env --prepared` が使う upstream の launcher の準備と起動は Perl に依存する。この Perl 依存は upstream の host 実行依存としてだけ受け入れ、dotfiles の glue では Perl を使わない。

## 結果

- 外部から見える契約（entry path、hook command、exit code、`systemMessage`、env 名のフィルタ、`/nix/codex-isolation` での `.env` 非読込み）は維持する。エラー文は Python 例外表記との byte 一致を求めない。
- `python-dotenv` への依存を除いた。
- upstream の launcher が製品化されたら、bash wrapper の `exec env` を置き換えられる。
