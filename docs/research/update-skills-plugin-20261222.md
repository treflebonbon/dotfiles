# 公開 plugin 0.5.1 の採用（2026-12-22）

オーナーの依頼で、公開 plugin `treflebonbon/skills` の固定版を 0.5.0（`9628690`）から 0.5.1（`70d05f9`）へ更新した。

- タグ `v0.5.1` とリリースは 2026-12-22T03:43:59Z に公開され、タグは `70d05f9fc61850b37ce64b4cfb4afdb1aa811669` を指す。
- `9628690` からの差分は、`pr-screenshots` のモデル起動を許可する treflebonbon/skills#261 と、リリース commit（#262）の2件だけである。
- tree、NAR hash（`nix flake prefetch`）、file count（576）を取り直した。0.5.0 の NAR hash、tree、file count は同じ手順で旧 pin と一致することを確認した。
- 公開からの待機期間は設けていない。満3日以上の待機は npm package と `cf` の規則で、この plugin は対象外である。
- `runtime/skill-harness.md` の、固定版を更新するまで `pr-screenshots` を明示的に呼ぶという注記を削除した。
- live 配備（`chezmoi apply`）は行っていない。配備後に `sync-skills-plugin --verify-only` で確認する。
