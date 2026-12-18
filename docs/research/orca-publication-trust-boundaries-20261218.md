# 通常の Codex 隔離を保った Orca の Git 操作と PR 公開（2026-12-18）

## 推奨する最小構成

**日常運用は、初回登録済みのローカル Git 委譲でコミットと検証まで自動化する。** 公開の実証は、確認する内容を固定して表示し、送信先をローカルのダミーに限る。Windows 署名鍵を日常運用の必須部品にする判断は保留する。現行の [ADR-0096](../adr/0096-confirm-publication-with-passkeys.md) は署名を要求しており、パスキーだけで実公開する変更も勧めない。

次に確かめるのは、**会社設定を変えず、同じ Windows 利用者の別アプリから、確認操作と送信権限の両方を守れるか**。保護できる場所がなければ、署名鍵の設定を増やしても公開経路全体は守れない。以下は調査による提案で、採用済みの ADR と [#714](https://github.com/treflebonbon/dotfiles/issues/714) の合格条件は変更しない。

### 既存の仕組みを活かす範囲

- **通常の Codex** は Git 管理領域への書き込み制限とホストの認証情報の隔離を維持する。手入力と自動送信は同じ会話記録になったため、単独の「PR作成」「PR更新」でも候補準備までとする。[ADR-0091](../adr/0091-base-default-codex-permissions-on-workspace.md)・[ADR-0095 の送信元実験](../adr/0095-delegate-git-and-pr-operations-in-orca.md#先に送信元を実証する)
- **配備済みの `orca_local_git`** は Linux／WSL2 の公開 `treflebonbon/dotfiles` に限定する。`start` で条件が合う場合だけ匿名 fetch と新規ブランチ作成、`commit` で指定分の隔離検証とコミット、`verify` で確定済み HEAD の検証を行う。競合や別作業があれば停止する。初期状態では無効で、人による初回登録が必要。[ローカル Git 委譲規約](../conventions.md#orca-でのローカル-git-委譲)
- **公開候補の準備** では委譲先に検証記録を直接照会する。HEAD・tree・main 先端・検証条件と実行経路を照合し、不足時は隔離再検証する。送信先、既定ブランチ、CI・外部連携などの承認条件が変わった場合や照合不能時はローカルまで。GitHub 認証を使う将来の送信側で作業ブランチのコードや hook を実行しない。通常の Linux はローカルまでとする。WSL2 での公開操作も、現在の作業ブランチへの通常 push と PR 作成・更新に限定し、force push、既定ブランチへの直接 push、マージを含めない。[ADR-0095](../adr/0095-delegate-git-and-pr-operations-in-orca.md)・[委譲先の実装](../../private_dot_local/bin/executable_codex-local-git)・[用語集](../../GLOSSARY.md#language)

## 実証結果をどう読むか

[ADR-0096 の先行試作](../adr/0096-confirm-publication-with-passkeys.md) と [Draft PR #725 の受入記録](https://github.com/treflebonbon/dotfiles/pull/725)（`6b974a6`）は別の試験である。調査時点で #714 は開いたまま。固定候補 `demo-0096` は表示・本人確認専用で、ダミーにも送信しない。

| 問い | 観測したこと | 判定 |
| --- | --- | --- |
| PC で使えるか | #725 で PC の 1Password に登録し、固定候補の本人確認に成功。スマホで中止後、同じ登録で PC から再度成功。送信進捗・公開依頼・ダミー受信は各0件 | PC での本人確認は成立。通常の隔離会話から動的候補を送り結果を返す実機試験は未達 |
| スマホでも同じパスキーを使えるか | QR 表示後に `cancelled`。原因不明 | 非対応とは断定できない。未登録 PC・利用者の拒否も実機未確認 |
| 別アプリを拒否できるか | 先行試作の通常鍵では別アプリも署名。保護鍵は画面なしで拒否。#725 では画面ありはパスワード要求で本人が中止し、画面なしは個別結果を観測できなかった | 両条件の拒否は未証明。本人の中止をシステムによる拒否に数えない |
| 再起動できるか | #725 の確認アプリは登録を表示できたが本人確認ボタンが無効。先行試作は監督プロセスを残して送信プロセスを再起動し、ダミーの push と PR 作成を各1件に維持 | 認証値を失ったアプリの署名停止と送信処理の部分復旧を確認。アプリ再起動後の継続利用や監督鍵喪失後の復旧は未証明 |

#725 の動的候補・差し替え拒否・再送防止の証拠は[合成試験](../../tests/helpers/orca-publication.py)とダミー受信結果。先行試作の `NTE_SILENT_CONTEXT` は、画面を使えない条件で処理できなかったことを示す。要求元アプリを識別して拒否した証拠にはならない。[Microsoft の NCryptSignHash 仕様](https://learn.microsoft.com/en-us/windows/win32/api/ncrypt/nf-ncrypt-ncryptsignhash)

## Windows 署名鍵を残すか

| 選択肢 | 得られる保証と限界 | 会社管理 PC での負担・判断 |
| --- | --- | --- |
| 既存のローカル委譲 | Git の書き込み範囲を限定し、GitHub 認証をテストへ渡さない。公開権限を持たせない | 初回登録後は Windows 鍵もパスキーも不要。日常運用に推奨 |
| Windows 署名鍵とパスキーを併用 | 登録鍵の所持と候補への署名をパスキーと独立に照合できる。鍵の非抽出性だけで利用アプリは限定できず、実機の別 PC 排除も未証明 | 鍵の作成・属性検査・利用時の認証・失効・片付けが必要。現行 ADR のダミー実証に限定 |
| 同期パスキーだけで確定 | 登録した認証情報による候補ごとの本人確認は可能。登録 PC・Windows 利用者・正規アプリの操作を独立に証明できない | Windows 鍵の保守は省ける。これらの要件を緩和する ADR 改訂が必要で、現行案には不採用 |
| パスキーと、独立して保護された確認・送信経路 | 登録 PC・利用者・アプリ・明示操作を別経路で検証できれば、候補ごとの Windows 署名鍵を置き換える余地がある | 保護された配備先と呼び出し元の検証が必要。既存の会社環境で利用できるか未確認。代替には ADR 改訂と再実証が必要 |

Windows Hello は対象 PC で利用できず、会社設定の変更と外部確認サイトの新設は [#714](https://github.com/treflebonbon/dotfiles/issues/714) の対象外。PC の 1Password は再現済みの確認手段として残す。[1Password のブラウザー案内](https://support.1password.com/save-use-passkeys/)にある認証手段の切替は、スマホで同じパスキーを使える保証にはならない。スマホの成功要件を外す場合も仕様変更として扱う。

### パスキー単独で成立する範囲

本人確認の手段は一つにできる。WebAuthn の署名はチャレンジを含むクライアントデータに結び付く。同期可能な認証情報は複数端末で使える。利用者検証（UV）が成功しても、登録した Windows アプリが正しい差分を表示し、本人がそこで公開を選んだことまでは分からない。[W3C の認証応答検証](https://www.w3.org/TR/webauthn-3/#sctn-verifying-assertion)・[バックアップ状態](https://www.w3.org/TR/webauthn-3/#sctn-credential-backup)・[NIST の認証意思の定義](https://pages.nist.gov/800-63-4/sp800-63b.html#intent)

署名鍵を省く案でも、次の条件は残す。[ADR-0096](../adr/0096-confirm-publication-with-passkeys.md)・[確認サービスの実装](../../private_dot_local/share/orca-publication/server.py)・[W3C のチャレンジ要件](https://www.w3.org/TR/webauthn-3/#sctn-cryptographic-challenges)

1. 信頼済みの画面で宛先、両ブランチの先端、マージ由来を含む新規全コミットと各差分、最終差分、対象 PR、操作、送信するタイトル・本文を確認できるようにする。同時編集を保護できない項目は送らない。リンクは候補 ID だけを渡し、明示操作後に認証を始める。
2. 検証側が十分にランダムな使い捨てチャレンジを発行し、依頼・会話・作業・登録・候補全体のハッシュ・期限と一対一に対応付ける。登録済みの認証情報、署名、チャレンジ、正確な origin、RP ID のハッシュ、利用者の存在と UV を検証し、一度だけ確定する。各書き込み前にも対象・登録・期限を照合する。main や PR 本文が変われば旧候補を破棄し再提示する。
3. その画面、検証記録、承認状態、送信権限を別アプリが変更・代行できないことを独立に確かめる。ここが成立しない状態でパスキーだけに絞ると、本人が何を見て承認したかを保証できない。

### 別アプリからの無断公開をどこで止めるか

- **鍵と確認画面**。[確認アプリ](../../private_dot_local/share/orca-publication/WindowsClient.cs) は `PCP_USAGEAUTH` の認証値をプロセス内に保持する。利用者単位の [DPAPI](https://learn.microsoft.com/en-us/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata) に保存しても同じ利用者の別アプリを識別できない。[試作の起動処理](../../private_dot_local/share/orca-publication/server.py#L1933) は C# ソースを都度コンパイルする。信頼済みの固定版配備、別アプリからの直接署名拒否、正規画面の操作代行の防止はそれぞれ検証が必要。[Windows の入力制限](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-sendinput)は同等以下の整合性レベルへの入力を一律には禁止しない。
- **ローカル通信**。[検証先](../../private_dot_local/bin/executable_codex-local-git#L308) はホストのネットワークを共有する。[WebAuthn の RP ID](https://www.w3.org/TR/webauthn-3/#relying-party-identifier) にポートは含まれない。ポートを含む origin の厳密な照合は必要だが、localhost への接続や HTTP ヘッダーをアプリ固有の身元証明に使わない。
- **送信権限**。Windows から WSL の実行利用者を指定でき、Microsoft は WSL 利用者の root アクセス制御を未サポートとしている。同じ Windows 利用者の別アプリが対象の WSL を操作できるなら、Linux 内でプロセスを分けるだけで検証記録や GitHub 認証情報を守れるとは判断できない。会社 PC での具体的なアクセス可否と画面の操作代行は未検証。OS や利用者環境全体の侵害は初版の対象外。[WSL 基本コマンド](https://learn.microsoft.com/en-us/windows/wsl/basic-commands)・[企業向け WSL 資料](https://learn.microsoft.com/en-us/windows/wsl/enterprise)

## 再起動と再試行の最小ルール

[ADR-0096 の復旧条件](../adr/0096-confirm-publication-with-passkeys.md#通信切断と再起動後の復旧)に従い、結果照会と書き込み権限を分ける。照会用には依頼番号、宛先、ブランチ、コミット、対象 PR、操作ごとの進捗だけを保護して残す。差分・PR 本文・署名用の秘密をこの記録に入れない。

| 中断点 | 再開時の判断 |
| --- | --- |
| 確認アプリだけが終了 | 新たな署名に必要な認証値を失えば停止。既に成立した依頼は送信側で独立に検証する。アプリの再起動を理由に鍵を自動生成しない |
| 送信プロセスだけが再起動 | 確定から10分以内で、元の承認・登録・対象が有効なら受信先を照会し、未完了と確認できた操作だけ再開する。期限は延長しない |
| 監督プロセスや WSL2 が承認の検証鍵を喪失、期限到達、登録失効 | 旧承認による書き込みを止め、結果だけ照会する。失効時は再登録し、残りだけを新しい候補として改めて確定する |
| push 後に PR 作成の応答を喪失 | 作成済みなら同じ PR を返す。未作成と確認できた場合だけ上記条件で PR 作成を再開する。判別不能なら止める。push は繰り返さない |

**次の判断**は、通常の隔離会話からダミー受信と結果返却までを通せるか、既存の管理環境で確認・送信経路の保護を立証できるかを分けて行う。後者が成立しなければ日常運用はローカル委譲までとし、実公開も別アプリ拒否要件の緩和も自動では行わない。全受入項目を満たしても GitHub への書き込みには別途判断が必要である。[#714 の受入条件](https://github.com/treflebonbon/dotfiles/issues/714)
