---
type: concept
title: Google Cloud・Cloudflare・GitHub の調査と 1Password CLI の制限
description: 既存の認証を使う調査コマンド、設定の機密項目の除外、未対応操作の実行前確認
tags: [gcloud, cloudflare, github, 1password, codex, claude-code, permissions]
---

# Google Cloud・Cloudflare・GitHub の調査と 1Password CLI の制限

通常の Codex と Claude Code は、既存の認証でアクセスできる Google Cloud プロジェクトと GitHub repo を調査できる。private repo も含む。新しいアクセス権の付与や認証設定の変更は、調査許可に含まれない。

## Google Cloud

自動調査には `gcloud-inspect` を使う。既存の `gcloud` が PATH に必要。操作とオプションを検証してから CLI を呼び、JSON の既知の機密項目を `[非表示]` に置き換える。

通常の `gcloud <引数>` を、リテラルの引数だけで単独に1回呼んだ場合は、PreToolUse hook（`gcloud-inspect-hook`）が `gcloud-inspect <引数>` へ書換える。許可の判定と機密項目の除外は `gcloud-inspect` が行う。次の入力は書換えず、理由つきで拒否する。拒否後は案内に従って呼び直し、直接の `gcloud` や別の実行方法で迂回しない。

- 複合 shell（`cd … &&`、パイプ、`;`、コマンド置換）: `gcloud <引数>` を単独で1回呼ぶ。
- 展開（`$…`、バッククォート、glob、`~`、`{}`）、環境変数の代入、リダイレクト、改行・コメント: リテラルの引数だけにする。
- 先頭の `--reviewed`: ユーザーの確認後に、明示的な `gcloud-inspect --reviewed …` を使う。

`command gcloud`・`env gcloud`・`/bin/gcloud`・`/usr/bin/gcloud`、および hook の失敗・timeout・未信頼では書換えず、元の command が既存の禁止ルールで拒否される。それ以外の絶対パス・別名・interpreter 経由は技術的には遮断されないが、迂回は禁止する（行動契約。[ADR-0073](../docs/adr/0073-allow-investigation-commands.md) の既存の限界と同じ）。Codex は hook の trust が済むまで hook をスキップするため、配備後は trust 済みであることを確認する。`gh` は書換えない。設計の経緯は [ADR-0077](../docs/adr/0077-route-investigation-commands-through-hooks.md)。

```bash
gcloud-inspect logging read 'severity>=ERROR' --project PROJECT_ID --freshness 1h --limit 50
gcloud-inspect run services describe SERVICE --project PROJECT_ID --region asia-northeast1
gcloud-inspect container clusters describe CLUSTER --project PROJECT_ID --location asia-northeast1
gcloud-inspect compute instances describe INSTANCE --project PROJECT_ID --zone asia-northeast1-a
gcloud-inspect projects get-iam-policy PROJECT_ID
```

初期対応は projects、Logging の logs/sinks/metrics/buckets、Monitoring の dashboards/policies、Cloud Run の services/revisions、GKE の clusters、Compute Engine の instances/networks/firewall-rules、IAM の service-accounts/roles の一覧・設定参照。projects、Cloud Run services、IAM service-accounts の IAM policy 参照と `config list` も扱う。正確なコマンド一覧は `gcloud-inspect --help` で確認する。

初期対応外の読み取りは、対象・コマンド・必要な理由をユーザーへ示して回答を待つ。確認後は、先頭に `--reviewed` を付けた同じ入口を使う。`list`・`describe`・`get-iam-policy`・`read` に限り、CLI の help の `NAME` で正式なコマンドであることを検証してから実行する。引数の検証と機密項目の除外は同じ処理を通る。help を確認できない CLI 版や、未対応の引数構造では実行しない。

```bash
# この操作についてユーザーの確認を得た後に実行する。
gcloud-inspect --reviewed compute disks describe DISK --project PROJECT_ID --zone asia-northeast1-a
```

`--reviewed` を付けること自体をユーザーの承認の代わりにしない。Codex の prompt、Claude Code の ask にも登録する。通常の `gcloud` は引数の並べ方による秘密取得や出力制限の迂回を防ぐため、一括禁止を維持する。`command gcloud`、`env gcloud`、`/bin/gcloud`、`/usr/bin/gcloud` も禁止する。

一覧とログは既定で最大100件。`--limit` は1〜1000を指定できる。`gcloud-inspect` の共通オプションは `--project`、`--limit`、`--filter`、`--sort-by`、`--freshness`、`--order`、`--region`、`--zone`、`--location`、`--bucket`、`--service`。実際に使えるオプションとその組み合わせは各 gcloud 操作の仕様に従う。出力形式の変更、flags file、認証切替、HTTP ログの出力などは自動許可しない。API の自動有効化も無効にする。

### Cloud Logging のログ検索

`logging read` の検索条件は、全体を引用符で囲み、単一の位置引数として渡す。`gcloud-inspect` は条件式をそのまま gcloud に渡し、Cloud Logging が解釈する。`--freshness` が有効なのは、条件式にタイムスタンプを含めず、降順で検索する場合。[Google Cloud CLI の `logging read` リファレンス](https://docs.cloud.google.com/sdk/gcloud/reference/logging/read)

出力は helper が `--format=json` に固定する。呼び出しに `--format` を付けると gcloud を起動する前に拒否される。整形には出力された JSON を `jq` に渡す。

```bash
gcloud-inspect logging read 'timestamp>="2026-11-01T00:00:00Z" AND httpRequest.requestUrl:"https://example.com/api"' \
  --project example-project --limit 20 | jq .
```

hook 経由で通常の `gcloud logging read` を使う場合は単独で実行し、受け取った JSON は別の呼び出しで `jq` に渡す。

### Monitoring の時系列データ

時系列データは固定した Monitoring API の GET を使う。認証トークンは内部で取得し、コマンド引数・結果・エラーへ出力しない。別の宛先への redirect は追跡しない。

```bash
gcloud-inspect monitoring time-series list \
  --project PROJECT_ID \
  --filter 'metric.type="compute.googleapis.com/instance/cpu/utilization"' \
  --start 2026-10-15T00:00:00Z --end 2026-10-15T01:00:00Z --limit 100
```

開始・終了にはタイムゾーン付きの日時を指定する。1ページの件数は既定100、最大1000。レスポンスに `nextPageToken` があれば、同じ条件に `--page-token TOKEN` を追加して次のページを読む。

## Cloudflare

通常の `cf <引数>` と公式別名 `cloudflare <引数>` は、共通の `gcloud-inspect-hook` が `cloudflare-inspect <引数>` へ書き換える。エージェントは通常のコマンド名から調査でき、操作・引数の許可と機密項目の除外は helper が行う。単独のリテラル引数だけを受理し、複合 shell・展開・代入・リダイレクトなどは Google Cloud と同じく理由つきで拒否する。専用入口の直接呼出しも可能。

一覧・検索として自動許可する API 操作は次の4件。`--page` は1以上、`--per-page` は1〜100（既定100）。コマンドごとの引数は固定版 CLI の確認済みのものだけを通す。Workers の過去ログ検索は後述の制限付き入口を使う。

```bash
cf durable-objects namespaces list --page 1 --per-page 20
cf d1 list --name example
cf r2 buckets list --direction asc --per-page 20
cf workers scripts search --name example
```

`CLOUDFLARE_API_TOKEN` と対象 account の32桁の `CLOUDFLARE_ACCOUNT_ID` を実行環境に安全に注入する。通常の参照は Read 権限だけを使い、過去ログ検索には例外として `Workers Observability Write` が必要になる。token の値をチャット、コマンド履歴、出力、ログに残さない。token がない場合に保存済みのログインへ切り替えない。

token の作成は人が Cloudflare のプロフィール内の API Tokens 画面で custom token を選び、Account 権限の `Workers Scripts: Read`、`D1: Read`、`Workers R2 Storage: Read` を付ける。過去ログ検索を使う場合だけ `Workers Observability Write` を加え、Account Resources を調査対象 account に限定する。作成した値は承認済みの秘密値保管先へ直接登録する。権限付与・token 作成・認証設定の変更は自動調査の許可範囲に含めない。[token 作成手順](https://developers.cloudflare.com/fundamentals/api/get-started/create-token/)

### Workers の過去ログ検索

hook 経由の次の操作を自動許可する。`--worker`、`--start`、`--end` は必須。Worker は1つの名前の完全一致、日時はタイムゾーン付き ISO 8601（小数秒はミリ秒まで）で指定する。開始は1970年以降、終了は現在以前、期間は正の長さで最大24時間。`--limit` は1〜1000（既定100）。名前は英数字・ハイフン・アンダースコアの1〜255文字を受理する。`workers.dev` の DNS 名に対する63文字制限は、過去ログ検索には適用しない。[Worker 名の制限](https://developers.cloudflare.com/workers/configuration/routing/workers-dev/#limitations)

```bash
cf o11y telemetry query --worker example --start 2026-11-01T00:00:00Z --end 2026-11-01T01:00:00Z --limit 100
```

この引数は検査入口の制限付き形式であり、生 CLI の引数へそのまま渡さない。helper が `cloudflare-workers` に固定した dataset、`$metadata.service` の完全一致フィルタ、Unix ミリ秒の期間、取得件数、`view: events`、`dry: true` を固定 JSON に組み立て、同梱 CLI の `--body` に渡す。dataset を固定して、同名の R2 バケットなどのログを検索対象から除く。`dry: true` は検索を実行しつつ結果を保存しない API の指定で、CLI の `--dry-run` とは別。呼出元の `--body`、保存済み query ID、任意の dataset・フィルタ・view・account・ページングによる上書きは受理しない。追加の期間は、各呼出しで同じ制約を検査する。

ログ検索 API は `Workers Observability Write` を要求するため、token 自体は Read のみではない。自動許可の境界は helper の操作・引数検査であり、ログ収集設定の変更、保存クエリの作成・削除、リアルタイム監視、その他の書込みには広げない。過去ログが収集されていない Worker の設定も自動変更しない。[API 仕様](https://developers.cloudflare.com/api/resources/workers/subresources/observability/subresources/telemetry/methods/query/)、[採用判断](../docs/adr/0084-allow-bounded-workers-log-queries.md)

### その他の操作と実行境界

`cf --version` は単独で呼び、検査入口が同じ immutable package 内のCLIの版を照合して返す。認証情報を渡さず、外部APIを呼ばない。追加引数・`--reviewed` との併用や別版へのfallbackは受理しない。`cloudflare --version` と専用入口の `cloudflare-inspect --version` も同じ処理を通る。

`cf cli search` は認証情報を渡さず、`durable objects namespaces`、`d1 databases`、`r2 buckets`、`workers scripts` の固定語彙だけで使う。任意の名前・ドメイン・ID・token は検索語にしない。コマンド検索は同梱 index のローカル処理だが、CLI の使用状況 telemetry は常に `CF_SEND_TELEMETRY=false` と `DO_NOT_TRACK=1` で無効化する。`cf docs search` は今回の許可対象外。

初期対象外の Read 参照は、対象・コマンド・理由を示して人の確認後に `cloudflare-inspect --reviewed` を使う。確認済み追加操作は `d1 get <database-id>`（UUID、任意の `--fields`）、下記の限定形式の `d1 read`、および R2 object の限定一覧である。それ以外は確認後も未対応として停止する。追加操作の正式な schema・権限・引数・出力を確認して helper とテストを更新するまで、生 CLI や別経路で代用しない。

```bash
# この操作・対象について人の確認を得た後に実行する。
cloudflare-inspect --reviewed d1 get 01234567-89ab-cdef-0123-456789abcdef --fields name
```

`--reviewed` は両 runtime の ask / prompt の対象で、hook は自動付加しない。過去ログ検索は `--reviewed` を付けても同じ制約を守る。それ以外の作成・更新・削除・deploy・認証変更・秘密値取得・`--force` は拒否する。既知の `vars`・`bindings`・環境変数・secret/token 類・Authorization・Proxy-Authorization・CF-Access-Jwt-Assertion・X-Auth-Key・Cookie を `[非表示]` にし、実 token の文字列反映も除外する。未知の機密値の完全な自動判別は保証しない。

helper と `cf` は同じユーザー環境の Nix package から配布する。限定 `d1 read` と R2 object list 以外は、helper 自身の実体と同じ immutable package 内の `cf` を絶対パスで起動し、caller の PATH 上の同名 CLI は信用しない。一時 HOME と空の作業ディレクトリで起動し、project の `.env`・実行可能設定・保存済み認証を読ませない。endpoint を公式の public API に固定し、`NODE_OPTIONS`・debug・profile・任意 endpoint の上書きを引き継がない。必要な proxy と CA は保持する。`cf` はユーザー環境の Nix package で exact pin し、CLI を使う操作では token を渡す前に版を照合する。`CF_DELEGATION=1` で project 内の別版への委譲を止める。更新は npm 全体の `min-release-age` と同じ満3日以上経過した公開版で、schema と検査・配線の検証後に行う。

hook の失敗・timeout・未信頼時は元の `cf` / `cloudflare` を禁止ルールが拒否し、helper 不在・失敗時は別経路へ fallback しない。`command` / `env` と既知の `/bin` / `/usr/bin` の別名も禁止する。任意の絶対パスや interpreter まで完全に遮断する sandbox ではなく、拒否の迂回を禁止する行動契約は引き続き適用する。

自動検証と両 runtime のダミー検証では実 credential・実サービスを使わない。実サービスでの接続と必要な token 権限の確認は、受入・live source からの対象限定配備の後の別工程。書込みの 403 を確かめるために破壊的 API を試す場合も、操作・対象・範囲を示して事前確認を得る。未実施の確認は未確認として引き継ぐ。[初期の採用判断](../docs/adr/0083-add-read-only-cloudflare-inspection.md)、[ログ検索の例外](../docs/adr/0084-allow-bounded-workers-log-queries.md)

### D1 の固定読取り定義

`d1 read` は [ADR-0086](../docs/adr/0086-constrain-storage-inspection-definitions.md) で認めた限定入口。単一 SELECT またはその EXPLAIN QUERY PLAN のいずれか1つを、helper 内の固定 HTTP transport から公式 Query API へ POST する。任意 SQL、JSON body、endpoint、認証切替、追加問合せ、retry、redirect、失敗時の fallback は受け付けない。必要な権限は `D1 Read`。[公式 Query API](https://developers.cloudflare.com/api/resources/d1/subresources/database/methods/query/)、[EXPLAIN の説明](https://developers.cloudflare.com/d1/best-practices/use-indexes/)

人は利用環境の Git 管理外の private な場所で定義を編集し、対象・投影列・WHERE/ORDER BY の列と演算子・引数の許可値・上限を内容まで確認する。その時点の生バイト列の SHA-256 を private な承認記録へ控え、操作を承認するときに期待値と照合する。agent が実行直前に計算した hash だけを承認済みと扱わない。helper は承認記録を読み込まず、期待 hash の値だけを受理する。同じ uid の人と agent を機械的に区別する保証ではない。

次は架空の合成 fixture。実際の名称・schema・値・定義・個別計画を公開資料へ写さない。定義・引数は本人所有、mode0600、symlink なしの通常ファイルを絶対 path で指定する。親 path の symlink、hard link、64 KiB 超、重複した JSON key、不正な型や未知の定義項目も拒否する。

```json
{
  "version": 1,
  "account_id": "0123456789abcdef0123456789abcdef",
  "database_id": "01234567-89ab-cdef-0123-456789abcdef",
  "table": "fixture_records",
  "allowed_columns": ["state", "category"],
  "select": ["state"],
  "where": [{ "column": "category", "operator": "=", "parameter": "category" }],
  "order_by": [{ "column": "state", "direction": "asc" }],
  "parameters": {
    "category": { "type": "string", "max_length": 16, "values": ["ready"] }
  },
  "max_rows": 100,
  "max_plan_rows": 100,
  "timeout_seconds": 30
}
```

引数ファイルはこの例なら `{"category":"ready"}`。parameters が空なら省略できる。bind は許可値を列挙した文字列のみで、数値・null・bool を文字列化しない。条件は AND で結び、演算子は `= != < <= > >=`、並び順は1〜16項目の `asc/desc` を固定し、空の order_by は拒否する。投影・条件・並び順の列はすべて allowed_columns 内に固定する。本文・資格情報・個人情報やその生成材料となる列を、人の確認で許可リストから除外する。識別子は英字/underscore で始まる英数字/underscore の128文字以内で、`sqlite_*`・`_cf_*` は使えない。star、JOIN、副問合せ、関数、集計、任意式、PRAGMA、複数 statement、更新、DDL は生成しない。

```bash
# 内容を確認した hash と今回の操作・対象について、人の承認を得た後に実行する。
# CONFIRMED_SHA256 は承認記録から渡す64桁の小文字hexに置き換える。
cloudflare-inspect --reviewed d1 read --definition /absolute/definition.json \
  --sha256 CONFIRMED_SHA256 --params-file /absolute/params.json --mode select --limit 100
```

`--mode explain` は別の承認済み操作として選ぶ。SELECT 時に自動で EXPLAIN を追加しない。SELECT の既定件数は min(100, max_rows)、共通最大1000件。`--limit` は EXPLAIN 時も計画対象の SELECT に適用し、計画行数には適用しない。計画の応答は定義の max_plan_rows（必須、1〜1000、上の例では100）以内の非空の全体だけを受理し、超過時に切り詰めて成功扱いしない。max_rows と max_plan_rows は独立した上限として人が確認する。旧形式の定義には max_plan_rows を加えて内容と hash を再確認する。private 記録の limit は SQL の LIMIT、result_limit は選んだモードの応答行数上限を表す。公開 returned_count も SELECT ではデータ行、EXPLAIN では計画行の件数となる。

全体期限は定義の timeout_seconds（1〜30秒）で、親 process が定義読込みから通信・保存までの子 process を監督する。期限切れの子は停止するが、サーバ側の処理終了を保証しない。取得件数・LIMIT・EXPLAIN を走査量や費用の保証と呼ばない。SELECT の返却件数が LIMIT と同数なら `limit_reached_unknown` として続きの有無を推定せず、N+1 件や cursor で続きを調べない。EXPLAIN は計画行数が上限と同数でも、検証した全体の取得を `complete` と記録する。

HTTP の開始境界で1試行を記録する。送信前の拒否は0試行。送信開始予定を先に flush してから通信し、成功または失敗を確定記録へ更新する。途中切断や不正な status line などの HTTP protocol 例外は、開始済み1試行の `failed / request_failed` として確定し、再送しない。中断・期限切れでは private 記録が `pending / interrupted_or_deadline` のまま残る場合があり、開始予定/開始済みと実際の送信到達・サーバ側の結果を区別する。socket の timeout だけを全体期限と扱わない。HTTP エラーや保存失敗を成功扱いせず、応答・例外の原文をログへ出さない。

HTTP エラーの private 記録には `http_status` を保存する。エラー本文の読取りが通信例外で中断したときは `request_failed` とし、受信済みの `http_status` を保存する。非圧縮の JSON 応答が16 KiB以内で、先頭の `errors[0].code` が正の32ビット符号付き整数なら、`service_error_code` も保存する。公開集計は従来の `http_error` を使う。応答本文・ヘッダー・メッセージは保存しない。

HTTP transport の検査を通過して受信した HTTP 200 応答の JSON 解析または内容検証に失敗した場合、公開 `stop_reason` は従来どおり `invalid_response` とし、private 記録に `response_validation_failure` として `json`、`top_level`、`result`、`row`、`statistics`、`write` の固定分類を残す。transport の検査失敗はこの分類対象ではない。応答本文、例外本文、未知キーや値は分類に含めず、成功記録にはこの項目を加えない。

`response_validation_failure` が `statistics` の場合だけ、private 記録の `statistics_validation_failure` に最初に検出した不一致の固定分類を残す。

- `invalid_meta` は `meta` の型が object 以外。
- `unexpected_meta_fields` は許可一覧外の項目を含む場合。
- `missing_required_fields` は必須の `rows_read`、`rows_written`、`duration` の欠落。
- `invalid_timings` は `timings` の型または項目の不一致。
- `invalid_numeric_value` は数値項目の型または範囲の不一致。
- `invalid_serving_metadata` は処理先に関する項目の型またはリージョン値の不一致。

`meta` 中の `served_by`（文字列）と `total_attempts`（正の整数）は任意項目として検証し、公開結果と private 記録への保存対象から外す。クライアントの HTTP 試行数は送信開始境界の記録を使う。旧版の `unexpected_binding_fields` は、この2項目の片方または両方だけが当時の許可一覧外だった場合の分類。[Worker Binding の仕様](https://developers.cloudflare.com/d1/worker-api/return-object/)

記録は、検査済み `/tmp/codex` 内の一意な `cloudflare-inspect.<乱数>/record.json`（directory は0700、file は0600）だけに保存する。既存ファイル・任意保存先・Git による追跡対象判定は使わない。公開 JSON は status、返却件数、統計、試行開始数、終了理由と、業務名を含まない一般的な記録 locator だけ。許可行・SQL/params・対象・query plan・実効 helper の実体 path/SHA-256・cf exact pin は private 記録で照合する。credential は private 記録にも含めない。実 token の文字列反映は保存前に除外するが、未知の秘密値の自動分類ではなく、人が許可列を選ぶ契約を前提とする。

Python の TLS client は `SSL_CERT_FILE`（未指定なら `NIX_SSL_CERT_FILE`）と `SSL_CERT_DIR` を使い、未指定時は標準 CA を使う。HTTP/HTTPS/ALL_PROXY と小文字形・NO_PROXY の既存設定を使う。proxy URL の scheme は `http://` のみを許可する（例: `HTTPS_PROXY=http://proxy:8080`）。urllib が CONNECT 前に proxy への TLS を開始しないため、`https://` proxy は送信前に拒否する。その他の未対応 scheme も停止し、proxy 認証 challenge の再送は行わない。`NODE_EXTRA_CA_CERTS` は Python の CA とみなさず、`SSLKEYLOGFILE`・Node/debug/profile・任意 endpoint 設定を有効にしない。

R2 object 一覧の契約は [ADR-0087](../docs/adr/0087-allow-constrained-r2-object-listing.md) に定める。実サービスでの受入れは対象・操作・件数・時間・費用範囲を定めた別確認とし、未 merge の task worktree から配備しない。

### R2 object の限定一覧

`r2 objects list` は固定読取り定義に記録した単一 bucket・非空 `/` 終端 prefix・許可 field・上限に対して、S3 `ListObjectsV2` を先頭1ページだけ呼ぶ。[R2 の S3 API](https://developers.cloudflare.com/r2/api/s3/api/)、[ListObjectsV2](https://docs.aws.amazon.com/AmazonS3/latest/API/API_ListObjectsV2.html)。初期範囲は default jurisdiction のみ。REST 一覧や `cf` の汎用 R2 操作、AWS CLI、SDK、object 本文、HTTP/custom metadata、2ページ目以降は使わない。

人は利用環境の Git 管理外に mode0600 の定義を作り、内容を確認してその生 bytes の SHA-256 を承認記録へ控える。agent が直前に計算した値だけでは操作承認にならない。例は全項目が架空である。

```json
{
  "version": 1,
  "account_id": "0123456789abcdef0123456789abcdef",
  "bucket": "fixture-assets",
  "prefix": "reports/",
  "jurisdiction": "default",
  "fields": ["key", "size", "etag", "last_modified"],
  "max_keys": 100,
  "timeout_seconds": 30,
  "max_credential_remaining_seconds": 900
}
```

操作ごとに対象・fields・件数・期限を確認し、承認した hash を指定して `cloudflare-inspect --reviewed r2 objects list --definition PATH --sha256 HASH [--limit N]` を実行する。既定件数は `min(100, max_keys)`、`--limit` は1〜定義上限、`max_keys` は1〜1000、全体期限は1〜30秒、残存資格情報の上限は1〜900秒。`--reviewed` は runtime の人による確認を要求する。`cf` hook はこれを自動追加せず、reviewed なしの呼出しは helper が通信前に拒否する。

親 R2 credential は対象 bucket に限定した Read 権限とし、その secret は人が agent session の外で保持する。人が local signing で `actions: ["ListObjectsV2"]`、単一 bucket、承認済み prefix 1件に限定した一時 credential を発行し、helper に渡すのは `CLOUDFLARE_R2_ACCESS_KEY_ID`、`CLOUDFLARE_R2_SECRET_ACCESS_KEY`、`CLOUDFLARE_R2_SESSION_TOKEN` の3値だけ。親 secret を agent に渡さず、credential 値をチャット・引数・履歴・ログへ出さない。[一時資格情報の形式と local signing](https://developers.cloudflare.com/r2/api/s3/temporary-credentials/)、[公式の発行例](https://developers.cloudflare.com/r2/examples/authenticate-r2-temp-credentials/)。

helper は送信前に JWT の header/claim・derived secret・bucket/prefix/action/audience・有効期限の局所整合性を検査する。これは親鍵による署名真正性の検証でも、人の承認でも、Cloudflare 側の claim 強制の証明でもない。`paths.prefixPaths` は定義の prefix 1件と一致させ、`objectPaths` は省略または空配列だけを許す。`iat` は現在から60秒を超えて先にならず、`exp` は現在より先で定義上限以内でなければならない。session token 自体も secret として扱う。

資格情報の局所検査に失敗した場合は外部サービスへ届かず、private 失敗記録には prefix や対象条件を含めず定義 hash で追跡する。

通信は固定 path-style HTTPS GET、SigV4 region `auto` / service `s3`、`Accept-Encoding: identity`、明示した1 HTTP 試行だけ。retry・redirect・refresh・fallback はしない。応答の namespace/要素・target・件数・prefix・型・継続状態を検査し、未知 XML・DOCTYPE/ENTITY・圧縮・8 MiB 超・不正値は items を保存せず失敗する。`NextContinuationToken` は検証以外に使わず、保存・公開しない。`IsTruncated=true` は `truncated` として終え、続きの要求を送らない。

R2 helper 子 process へ渡す環境は上記3 credential、必要な proxy/CA と locale に限り、`CLOUDFLARE_API_TOKEN`、`AWS_*`、`SSLKEYLOGFILE`、保存済み認証、任意 endpoint/debug 設定を継承しない。これは OS 隔離の保証ではなく、親鍵を agent の実効環境外に置く運用前提も必要である。既存 D1 などの共有 token 配置は変更しない。

private 記録は `/tmp/codex` 下の新規0700 directory と0600 file に固定し、定義・対象・条件・許可 items・試行・写像済み error class を保存する。credential 3値、JWT、raw XML、元の error body、continuation token は保存しない。公開 JSON は匿名の status・returned_count・attempts_started・end_reason・一般的な record locator のみ。件数や期限は走査量・費用の保証ではなく、実 R2 での actions/prefix/audience 強制・実資格情報・配備は別途承認する。

## GitHub

次の `gh` の参照コマンドを自動許可する。

- `pr view/list/diff/checks/status`、`issue view/list`
- `repo view/list`、`search code/issues/prs/commits/repos`
- `run view/list`、`workflow view/list`

```bash
gh pr view 42 --repo OWNER/REPO --comments
gh pr diff 42 --repo OWNER/REPO
gh search code 'QUERY' --repo OWNER/REPO
gh run list --repo OWNER/REPO --status failure
gh run view RUN_ID --repo OWNER/REPO --log-failed
```

`gh api` は `rate_limit` を含めて個別確認する。HTTP method や本文で変更操作になり得るため、任意 REST API・GraphQL は今回の自動許可に追加しない。既存の PR・Issue への定型書込みの承認範囲は、それぞれの依頼と既存の契約に従う。

## 1Password CLI

通常の Linux と macOS では Nix の `op` を使う。WSL2 では [Windows アプリとの連携](https://www.1password.dev/cli/app-integration)のため、Windows に 1Password CLI を導入してアプリの CLI 連携を有効にする。WSL を開き直し、`command -v op.exe` が Windows 版を指すことを確認してから dotfiles を配備する。

WSL 専用の `~/.local/bin/op` は PATH 上の `op.exe` を実行する。見つからなければ終了コード 127 で停止する。Orca の `inject` で指定する `-i` と `--in-file`（`=` 形式を含む）は、WSL 側でファイルを開いて標準入力に渡す。ほかのパスは変換しない。

古いユーザー環境キャッシュでは Linux 版が優先される。[配備手順](../docs/architecture.md)に従ってキャッシュを更新し、Codex 管理設定を同期する。新しい `bash -ilc 'command -v op'` で `~/.local/bin/op` を確認し、Orca の WSL 側の本体を再起動する。

Claude Code と Codex で使えるのは `op --version`、`op --help`、`op.exe --version`、`op.exe --help` の単独実行だけ。認証や秘密値の取得、サブコマンド付きのヘルプ、環境変数の前置き、パイプや連結は認めない。利用者自身のターミナルにはこの制限はかからない。

PreToolUse が上記4形を `gcloud-inspect-hook` 経由に書き換え、実行直前にも引数を照合する。hook が未信頼・失敗・タイムアウトの場合も、直接の両コマンドと `command`・`env` 直後、`/bin/`・`/usr/bin/`、ラッパーや Windows 版のパス、`sh`・`bash` 経由の代表的な呼び出しに禁止規則が残る。Claude はパスのパターン、Codex は配備時のホームと PATH から生成した絶対パスを使う。`op.exe` の場所が変わったら Codex の規則を再配備・同期する。任意の別名、interpreter、複雑なシェル構文やそれ以外のパスを完全には遮断できない。別経路での迂回は禁止する。配備後は Codex の hook の信頼状態と両ランタイムの書換えを確認する。

## 未対応操作と機密情報

自動許可対象外の調査操作は、対象・コマンド・必要な理由をユーザーへ示し、実行前に回答を待つ。CLI の引数や実行方法を変えて拒否を迂回しない。Claude Code の auto 判定を、人間による個別確認の代わりにしない。`gcloud-inspect` が未対応を返した場合も、直接の `gcloud` へ自動で切り替えない。

これらのコマンドルールは、任意のプログラム経由の実行まで遮断する技術的な隔離ではない。認識できないラッパーや interpreter を使った迂回も禁止する。この既存の制約は [ADR-0055](../docs/adr/0055-disable-block-reads-outside-working-directories.md) と同じで、通常の runtime の filesystem・network 境界は変更しない。

Secret Manager の秘密値や認証トークン自体の取得は禁止。credential ファイルの直接参照も既存の保護に従う。設定の環境変数、password/token/private key/credential 類、GKE の masterAuth、Compute Engine の metadata items、過去の適用設定などの既知の機密項目を除外する。

通常ログは閲覧できる。ログ本文や未知の設定項目に誤って書かれた秘密値を完全に判別する保証はなく、この混入リスクは受容している。秘密値の意図的な取得や、既知の機密項目の除外を解除する許可として扱わない。
