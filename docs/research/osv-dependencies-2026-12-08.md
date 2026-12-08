# OSV 依存関係修正の記録（2026-12-08）

[OSV Full Scan の失敗](https://github.com/treflebonbon/dotfiles/actions/runs/47790342597/job/146530738783) は main の `89a7f07` で4パッケージに計5件を報告した。今回の更新単位は、この5件の修正と、変更する CLI の既存の起動経路の検証とする。[ADR-0045 の更新単位](../adr/0045-separate-llm-agents-and-apm-update-units.md#decision) が定める AI ツールと APM の更新は別に扱う。

| 依存関係 | 採用した変更 | OSV ID |
| --- | --- | --- |
| `ws` | `cf@1.0.0-rc.6` を維持し、Miniflare が使う `ws` だけを `8.23.1` に固定 | `GHSA-37g9-w4hg-h9qr` |
| `zod` | `design.md` の上流修正コミットを固定し、`4.6.7` で CLI と linter をビルド | `GHSA-mrhx-c7xc-m3w5` |
| `minimatch` | ROP 実験の `ts-morph` が許容する `@ts-morph/common@0.29.1` に更新し、`11.0.11` に解決 | `GHSA-c859-jr93-m5j4`、`GHSA-g3hv-75wg-m249` |
| `serde_json` | ROP 実験の Cargo lock を `1.0.157` に更新 | `RUSTSEC-2026-0649` |

## Cloudflare CLI の採用判断

候補の `cf@1.0.0-rc.8` は2026-12-07 13:39 UTC 公開で、検証時点では Cloudflare CLI 固有の待機期間（満7日）に達していなかった。`cf@1.0.0-rc.7` の Miniflare も `ws@8.21.0` を固定している。既存の `cf@1.0.0-rc.6` を使い、Miniflare が参照する `ws` だけを、公開後7日以上経過した修正版 `8.23.1`（2026-11-27 18:19 UTC 公開）で置き換える。[Cloudflare の調査手順](../../runtime/investigation.md#cloudflare) · [npm の公開情報](https://registry.npmjs.org/ws/8.23.1)

## design.md の取得経路

npm の最新版 `0.4.0` は Zod 3 を CLI と linter の両方に同梱する。npm の依存解決だけを上書きしても同梱コードは変わらない。修正版の npm 配布を待つ間は OSV の指摘が残るため、引き継ぎ時の候補どおり、上流が Zod 4 に移行したコミット `5c41ad01` を固定し、上流と同じ Bun のバンドルコマンドで再ビルドする。[npm 配布版](https://registry.npmjs.org/@google/design.md/0.4.0) · [上流の修正](https://github.com/google-labs-code/design.md/commit/5c41ad01dcf6fc9db4256e8b31b6afe4f1919035)

キャッシュがない環境では、Nix が固定ソースの取得、npm 依存キャッシュの生成、Bun のバンドルを追加で行う。WSL2 のビルドログではバンドルが30 msで、初回取得を含む追加所要時間は分離計測していない。この経路を更新するときは、上流の revision、ソースのハッシュ、npm 依存とハッシュを合わせて更新する。修正版が npm で公開されたら、従来の配布経路に戻せるかを確認する。

## 検証

- OSV-Scanner 2.5.1 で対象4 lockfile の修正前5件、修正後0件を確認した。オンラインの再帰スキャンも0件だった。
- WSL2 で `cf` と `design.md` を Nix ビルドした。`cf` と `cloudflare-inspect` の版照合、関連 Bats 61件、`design.md` と `designmd` の `help` 出力の一致、`spec`、`lint` を確認した。
- ROP 実験の TypeScript fixture で型診断0件と AST 抽出を確認し、`cargo check --locked` が通った。`minimatch@11.0.11` は Node.js 20 または 22 以降を要求する。今回の devShell は Node.js 24 を使用した。
