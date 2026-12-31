# 公開 plugin 0.5.2 の採用（2026-12-31）

オーナーの依頼で、公開 plugin `treflebonbon/skills` の固定版を 0.5.1（`70d05f9`）から 0.5.2（`6df4056`）へ更新した。

- タグ `v0.5.2` とリリースは 2026-12-31T12:37:13Z に公開され、タグは `6df405680df61558bf8dd277d31d085470d8549c` を指す。
- `70d05f9` からの差分は、9 個の skill の指示を短くする treflebonbon/skills#263 と、リリース commit（#264）の2件だけである。#263 は指示のほかに、`product-guide` の `collect-evidence.ts` への `--baseline` の追加（指定しなければ出力は変わらない）を含む。
- tree、NAR hash（`nix flake prefetch`）、file count（578）を取り直した。0.5.1 の NAR hash、tree、file count は同じ手順で旧 pin と一致することを確認した。
- 削除されたファイルは `skills/dogfood/references/index.md` だけで、dotfiles の現行の設定・文書・試験は参照していない（移行前コピーの撤去用 manifest は旧配置を指すため変えない）。
- 公開からの待機期間は設けていない。満3日以上の待機は npm package と `cf` の規則で、この plugin は対象外である。
- live 配備（`chezmoi apply`）は行っていない。配備後に `sync-skills-plugin --verify-only` で確認する。
