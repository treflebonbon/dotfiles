# Blood の開発環境

このテンプレートは [Blood](https://blood-lang.org/) の compiler、Clang、devShell、`with-env` app を提供する。アプリやテスト自体は生成しない。Nix（flakes 有効）と Git があれば使える。公式の `install.sh` は実行せず、`~/.blood` は作らない。

Blood は初期の pre-alpha で、1.0 まで互換性を保たない。[公式 release](https://github.com/anomalyco/blood/releases) の 0.0.30 を版と hash で固定している。x86_64 Linux で `blood new` / `check` / `test` / `build` / `run` を確認した。ARM Linux と Apple Silicon macOS は未確認（公式の要件は、Linux が glibc 2.27 以降で CPU は x86_64 が Haswell / Zen 以降・ARM が Graviton2 / Raspberry Pi 5 以降、macOS が 15 以降の Apple Silicon）。

## 初回の準備と明示起動

空のディレクトリで展開する（既に展開済みなら `git add` から）:

```bash
git init
nix flake init -t 'github:treflebonbon/dotfiles#blood'
git add flake.nix .gitignore
nix flake lock
git add flake.lock
nix develop .#default
blood new hello
cd hello
blood test
blood run
exit
nix run .#with-env -- blood --version
```

`flake.nix` と生成した `flake.lock` をコミットする。共有 nixpkgs は `nixpkgs-26.05-darwin` 系統、共通 `with-env` は検証済み dotfiles revision に固定する。対応 system は x86_64 Linux、ARM Linux、Apple Silicon macOS。

## 版の固定

この環境の `blood` は `BLOOD_TOOLCHAIN_AUTO=0` を設定している。`package.blood` / `workspace.blood` の `toolchain` が固定版と違う場合は、取得せずに失敗する。ただし公式 installer などで指定の版が `~/.blood` に導入済みの端末では、失敗せずにその版が実行される。`blood update`、`blood toolchain install` は `~/.blood` へ入れるので使わない。

版を上げるには、`flake.nix` の `version` と 3 system の `sha256` を、新しい release の `SHA256SUMS.txt` に合わせ、この文書の版表記も直す。x86_64 Linux で上の手順を通し、移行が必要なら公式の `UPGRADE.md` と `blood guide upgrading` を読む。

## ビルドキャッシュ

home に書くのは `~/.cache/blood`（`XDG_CACHE_HOME` があれば `$XDG_CACHE_HOME/blood`）のビルドキャッシュだけ。10 GiB を超えると古いものから自動で削除する（上限は `BLOOD_CACHE_MAX_GB`、`0` / `off` / `none` で自動削除なし）。確認は `blood cache prune --dry-run`、`blood cache prune --max-gb 0` は管理対象を消すが、管理外の分は残る。全部消すには directory ごと削除する。`BLOOD_CACHE_DIR` で場所を変えられるが、project の checkout 内は指定できない。

## 人間向けコマンドごとの dotenv

実値を使う場合は、固定コードを確認してから Codex の外で実行する。任意の root `.env` は `nix run .#with-env -- <command> [args...]` で指定したコマンドと子だけへ渡す。人間の明示実行に trust 登録は不要。サブディレクトリでは `nix run ..#with-env -- ...` など root の app を指定し、作業ディレクトリはそのまま保つ。

`.envrc` は残せるが、`nix develop` と `with-env` は読み込まない。従来の `dotenv_if_exists .env` によるシェル全体への自動 export は新経路にない。明示的に direnv を併用すると従来の読込みが走るため、既に継承した値も含め、同名変数は起動元 → devShell → `.env` の順で優先する。

`.env` 不在は許容する。現在の Git root 直下だけを読み、親・main・別 worktree は探索しない。root 外への symlink、読取り・解析失敗、Nix / shellHook の準備失敗ではコマンドを起動せず非0終了する。失敗した正式入口を直接コマンドへ置き換えて迂回しない。引数と終了コードはそのまま渡す。

解析は dotfiles の `dotenv.ts`（python-dotenv の文法に合わせた parser）。空値・引用符・複数行・`${NAME}` / `${NAME:-default}` を扱い、`$NAME` や `$(command)` は文字列のまま。`.env` は Git へ追加せず、flake の `builtins.readFile` や shellHook に読ませない。同梱 `.gitignore` は `.env` / `.env.*` を除外し、値を持たない `.env.example` を許可する。

## dev / test app への組込み例

`blood new hello` で `hello/` に package を用意してから、`apps` 定義を次のように拡張できる（`blood new .` は同梱の `.gitignore` があるため失敗する）。これは例で、テンプレートには dev / test コマンドを定義していない。

```nix
apps = forAllSystems (system:
  let
    pkgs = pkgsFor.${system};
    withEnv = dotfiles.packages.${system}.with-env;
    mkApp = name: command: {
      type = "app";
      program = "${pkgs.writeShellScriptBin "${name}-with-env" ''
        exec ${withEnv}/bin/with-env -- ${command} "$@"
      ''}/bin/${name}-with-env";
    };
  in {
    with-env = dotfiles.apps.${system}.with-env;
    test = mkApp "test" "env -C hello blood test";
    dev = mkApp "dev" "env -C hello blood run";
  });
```

人間は `nix run .#test -- ...` / `nix run .#dev -- ...` で実行する。接続先など必須の変数はプロジェクトのコマンド内で検証する。

## AI の信頼登録と再読込み

dotfiles の管理 CLI / hook を導入済みの環境では `devshell-env trust .` で repo を登録し、`devshell-env status .` で確認、`devshell-env untrust .` で解除する。同じ repo の正当な linked worktree は信頼を引き継ぐ。別 clone は再登録する。

Claude は起動後の Bash に秘密を含まない devShell を読み込み、flake 変更後は `devshell-env reload` を実行して次の Bash に反映する。

## Codex とダミー値

通常の Codex（`:workspace`）は、root `.env` や認証ファイルを読める。dotfiles の管理 Codex 設定を導入済みの環境で秘密値を見せたくない作業をするときは、`codex -c 'default_permissions="dotfiles"'` で起動する（`dotfiles` はその設定が定義する profile で、このテンプレートの `with-env` input だけでは導入されない）。`.env` や鍵は名前の pattern で拒否するだけで、別名のファイル、深さ 16 より深いファイル、起動後に作られたファイルは読める。環境変数は継承するので、秘密を持つ変数は起動前に外す。この profile では root `.env` があると `with-env` が読込みに失敗するため、fixture や `env APP_MODE=test command` のようなダミー値を使う。実値が必要な検証は人間が Codex の外で行う。

## output 選択

このテンプレートは browser を含まない `default` devShell のみを提供し、WSL でもそのまま使える。`with-env` は `DEVSHELL_ENV_OUTPUT` を最優先し、未指定時は WSL かつ現在の root に `.wsl-browser-free` がある場合だけ `wsl`、それ以外は `default` を選ぶ。`DIRENV_ROOT` / `IN_NIX_SHELL` は選択に使わない。

`DEVSHELL_ENV_OUTPUT=default nix run .#with-env -- blood --version` で明示できる。別名を指定するなら、その devShell を先に flake に定義する。`.wsl-browser-free` は `wsl` output と対で追加する。存在しない output は失敗する。`nix develop .#default` 自体はこの自動選択を行わないため、直接起動では output を明示する。
