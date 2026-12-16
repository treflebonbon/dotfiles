# dotfiles ワークフロー

この repo のドメインは chezmoi 管理下の設計→実装ワークフロー（skill harness）そのもの。プロダクトコードではなく、エージェントが辿る手続きと、手続き間で受け渡す成果物の語彙を定義する。

## Language

**ラウンド質問シート**: `ui-grill-with-docs` の1ラウンドで回答可能な全質問と、それぞれの推奨・選択肢・自由記述欄・コメント欄(回答には数えない)をまとめた回答用の成果物。回答済みの履歴を蓄積するものではなく、次のラウンドではその時点の質問に入れ替わる。 _Avoid_: 画面別モックアップ, セッション全体の質問一覧

**ROP フロー図**: 指定した実装をもとに、処理の順序と、成功・失敗の分岐・回復を可視化した成果物。実装理解とレビューを目的に、処理の流れを追う認知負荷を下げる。 _Avoid_: 実行ログ, ROP 教材, レビュー指摘一覧

**プロジェクト環境準備**: 選択した worktree の Git 所属と開発環境の対応を確かめ、利用可能な環境を得る処理。新規の評価と準備済み環境の照合・再利用を含み、dotenv の実値注入、agent の session 管理、隔離の構築とは区別する。 _Avoid_: ユーザー環境キャッシュ, Worktree Activation, dotenv 注入

**ユーザー環境キャッシュ**: direnv 管轄外でユーザー環境のツールを利用するために再利用する評価結果。生成元のソースと選択環境との対応を持ち、プロジェクト固有の環境や Nix のビルド成果物キャッシュとは区別する。 _Avoid_: Nix cache, direnv cache, ビルドキャッシュ

**導入済み AI ツールセット**: ユーザー環境が検証済みの固定版で公開する AI 関連 CLI の集合。版は CLI ごと、または複数の CLI で共有する upstream revision で固定される。 _Avoid_: llm-agents ツール, 全 AI ツール, upstream catalog

**dotfiles 管理ツール**: dotfiles が取得元と配布を管理する、リポジトリ編集用およびユーザー環境用のツールと汎用ランタイム。外部アプリが独自に供給するツールや、個別プロジェクトだけが所有する依存関係は含まない。 _Avoid_: 全インストール済みツール, AI ツールのみ

**自前ビルド不要**: dotfiles 管理ツールを、利用者が管理する端末・CIの双方でソースビルドせず、公式または既存の第三者配布から取得・利用できる状態。以前ビルドした成果物が手元に残っているだけの状態とは区別する。 _Avoid_: ローカルビルドだけ不要, CIへのビルド移管, キャッシュあり

**言語テンプレート**: dotfiles が新規プロジェクト向けに配布する、言語別の開発環境の雛形。展開済みプロジェクトの開発環境とは区別し、雛形の更新は既存プロジェクトへの反映を意味しない。 _Avoid_: テンプレートエンジン, 既存プロジェクトの言語環境

**導入済み Agent Skill セット**: runtime に導入された Agent Skill の集合。公開 plugin と第三者 package の skill を含み、導入を管理する repository と payload の所有者は区別する。 _Avoid_: 全 skill, dotfiles の skill source

**旧ローカル skill**: 独立公開 package へ移管する前に dotfiles が source と runtime 配布を所有していた user-scoped skill。移管後の内容の正本・保守者は公開 package 側にある。 _Avoid_: 現行 dotfiles skill, 第三者 skill

**独立 skill 配布元**: dotfiles を導入していない環境でも skill を取得・導入できる、独立して保守される公開リポジトリ。 _Avoid_: ローカル skill の保管先, dotfiles の複製

**旧 skill 配備**: 移行前の source から作られ、runtime に残っている skill の実体。現行導入の成功だけで所有権や内容の一致を推定しない。 _Avoid_: plugin cache, APM 配備

**ローカル skill 撤去対象**: 独立公開 package へ移す際、既知の旧配備から安全に撤去する対象として明示された名前。対象外の user skill や APM 資産とは区別する。 _Avoid_: orphan, 不在の skill, APM 撤去対象

**検証済み Skill Pin**: 公開 plugin の immutable revision と、そこから導入された skill・共用資産の同一性および必要な runtime 契約を確認した版。floating dependency の定期更新とは分け、全対象を再検証したときだけ前進させる。 _Avoid_: 最新版, lock revision, floating pin

**Design Hook 互換性ゲート**: Impeccable の更新候補が、Claude Code / Codex の quiet・fail-soft・per-edit / deep-pass 契約を維持できるかを判定する更新境界。契約変更へ追従できない候補は採用せず、最新の互換 revision に戻す。 _Avoid_: hook test, latest pin, smoke check

**品質 floor**: 導入済み AI ツールについて、運用上不可欠な挙動を保証する最低 release。snapshot の実際の version とは独立し、具体的な品質根拠がある場合だけ引き上げる。 _Avoid_: 最新版, pin version, minimum version

**品質 floor 判定**: 導入済み AI ツールの版が品質 floor を満たしているかで採用可否を決める判定。採用根拠となった機能自体の動作確認とは区別する。 _Avoid_: 機能検証, 品質保証テスト

**更新単位**: 同じ互換性ゲート、検証結果、配備境界、rollback 境界を共有して一緒に採用する導入済み AI ツールセットまたは Agent Skill セットの変更群。payload や workflow 契約が大きく異なる変更は、同じ upstream 更新でも別の更新単位に分ける。 _Avoid_: 一括更新, 全部入り update, upstream の更新

**canonical検証**: dotfilesの変更を公開する前に、確定したsourceと準備済み環境で全テストスイートを一度実行し、その条件と結果の対応を確かめる検証。個別の関連検証や環境構築・配備とは区別し、テストの成否と証拠の充足をそれぞれ確認する。 _Avoid_: 全検証, 関連テスト, 配備確認

**Codex 管理設定**: dotfiles が内容の正本を持ち、Codex の各利用環境へまとめて同期する設定の集合。利用環境に固有の信頼設定や実行状態とは区別する。 _Avoid_: Codex の全設定, Codex home, 更新単位

**Managed Playwright Chrome**: WSL2 上の Playwright 操作専用に管理され、通常利用の Chrome と完全に分離された Windows 側の browser identity。worktree ごとの検証状態を、その identity の排他的な CLI session と Dashboard が再利用する。 _Avoid_: Windows Chrome, Playwright 専用 Chrome, WSL Chrome

**Managed Chrome モード**: Managed Playwright Chrome の同一 identity が、排他的に取る headless または headed の実行形態。別の browser identity や別 profile を意味しない。 _Avoid_: headless Chrome, headed Chrome, 別ブラウザー

**Worktree 検証ブラウザ**: 通常の UI 検証で worktree ごとに所有し、検証対象アプリのログイン状態を次回の利用へ引き継ぐブラウザ。 _Avoid_: session 名, Dogfood profile

**Managed Playwright Dashboard**: Managed Playwright Chrome の headed モードを表示面として使う、CLI session とは独立した Playwright の操作画面。annotation は排他 lease を所有する session にだけ結び付く。 _Avoid_: Dashboard tab, show 画面, headless Dashboard

**Managed Dogfood Chrome**: WSL2 上の dogfood evidence 収集専用に管理され、隔離 profile と CDP endpoint、任意の unpacked extension を所有する Windows 側の browser identity。通常利用の既定ブラウザおよび Managed Playwright Chrome とは状態を共有しない。 _Avoid_: Dogfood browser, extension Chrome, Managed Playwright Chrome

**Dogfood 実行結果**: Dogfood 試行における検査の完了状況、収集済み finding、証跡の充足と収集失敗をまとめた結果。finding の有無、検査の完了、証跡の充足はそれぞれ区別する。 _Avoid_: finding 件数, 検査合格, 証跡一覧

**Dogfood 試行**: 対象の検査を開始してから結果を確定するまでの1回の実行。再試行は同じ検査目的と browser identity を引き継いでも別の試行であり、観測と証跡を区別する。 _Avoid_: Dogfood サイクル, profile identity, 再開レビュー

**Managed Chrome 所有権**: 検証・Dogfood の browser identity ごとに利用者・世代・起動状態を記録し、同一 identity または同一実資源の競合を拒否する権利。異なる identity は並行利用できる。Managed Playwright Chrome 内での CLI session の利用権とは区別する。 _Avoid_: Chrome の PID, profile の所有者, CLI session lease

**WSL2 browser boundary**: WSL2 が browser identity を所有せず、人間向け URL 表示は Windows の通常の既定ブラウザ、自動操作は用途別の Managed Playwright Chrome または Managed Dogfood Chrome へ分離して委譲する環境境界。 _Avoid_: WSL Chrome, WSL browser, Windows Chrome only

**PR 画像添付依頼**: 特定の既存 PR のコメントに掲載する説明と画像のひとまとまり。同じ内容での再開・結果照会は同じ依頼に属し、内容変更や不足画像の補完は別の依頼になる。

**Contract**: issue/PRD が定める「目的・AC・非目標・検証方法・関連ファイル/入口・判断済みtradeoff」の6項目。`ready-for-agent` 化の入口契約。 _Avoid_: 仕様, spec, 要件定義

**Environment Contract File**: Repository に追跡され、workspace が必要とする環境変数名と導出規則を秘密値なしで共有するファイル。実値を保持する credential や secret file とは区別する。 _Avoid_: env file, dotenv, secret file

**固定読取り定義**: 利用環境が管理し、人が対象・取得項目・条件・上限を確認する参照操作の定義。共通 helper の実装や公開資料から分離し、実行時の操作承認とは区別する。 _Avoid_: 任意 SQL, 接続設定, 承認そのもの

**Herdr TUI**: 専用のサーバーで端末とエージェントを実行するターミナルアプリ。Herdr App と併用でき、それぞれが端末とエージェントを管理する。 _Avoid_: Herdr（単独表記）, 旧 App

**Herdr App**: herdr-core 上の端末とエージェントを操作する GUI クライアント。Herdr TUI とは別のプログラムを指す。 _Avoid_: Herdr（単独表記）, TUI の GUI 版

**Worktree Owner**: task の worktree を作成・選択し、workflow の全 phase を同じ checkout に留める責務を持つ実行環境。Herdr App、Herdr TUI、Orca、Claude Code、Codex のうち、task を開始した実行環境の native 機構がこの責務を担う。 _Avoid_: worktree launcher, worktree tool, checkout owner

**Worktree Entry Point**: workflow を validated task worktree から始めるための共通の入口契約。worktree の作成・選択と agent の実行環境の準備を区別し、実行環境から対象 checkout を検証して満たす。独立したスキルの名称ではない。 _Avoid_: Orca worktree command, worktree creator, runtime-specific entry

**Worktree Activation**: 作成済みの task worktree を agent session の working root と runtime-owned permission mode に結びつける phase boundary。worktree の作成や shell 内だけの `cd` とは区別する。 _Avoid_: worktree creation, directory change, session resume

**Active Git Metadata Boundary**: 現在の task worktree から解決した worktree 固有 Git dir と Git common dir だけを、その session の書込み対象へ加える権限範囲。別 repository の Git metadata や静的な repository 例外は含めない。 _Avoid_: `.git` write access, repository-wide permission, global Git exception

**Dangling Worktree**: `.git` の `gitdir:` 参照先（親リポジトリ側の `.git/worktrees/`）が存在しない worktree ディレクトリ。親リポジトリ自体の消失に起因する点で、`worktree-gc` の repo-local な孤児判定（`git worktree list` に未登録だが親リポジトリは現存するディレクトリ）とは区別する（[ADR-0056](docs/adr/0056-worktree-gc-home-wide-fanout.md)）。 _Avoid_: 孤児worktree, orphan, 壊れたworktree

**信頼できる外部ルート**: `$REPO` 外にありながら `worktree-gc` の実削除対象として明示的に許可リスト化された絶対パス（`~/.herdr/worktrees/<repo>`、`~/orca/workspaces/<repo>`）。この2種以外の out-of-root パスは引き続き診断表示のみに留まる（[ADR-0056](docs/adr/0056-worktree-gc-home-wide-fanout.md)）。 _Avoid_: out-of-root, 外部worktree, ホワイトリストパス

**Technical Sandbox Boundary**: Git の checkout 隔離とは独立して、agent の filesystem・network access を runtime が強制する権限境界。full-autonomy permission mode では存在せず、worktree isolation 自体もこの境界には含めない。 _Avoid_: worktree sandbox, repository isolation, permission mode

**Working-Directory Read Fence**: primary working directory と `additionalDirectories` の外側への direct file tool（Read/Grep/Glob）を拒否していた permission 層の境界。静的解析できない Bash コマンド（simple expansion、command substitution 等）にも working directory の内外を問わず同じ理由で human confirmation を要求していた。[ADR-0055](docs/adr/0055-disable-block-reads-outside-working-directories.md) により無効化され、現在この dotfiles では機能していない。`additionalDirectories` 内の Edit/Write の扱い（明示的な `Edit(...)` deny があるパスだけ read-only）は fence とは独立の仕組みで、無効化後も変わらない。 _Avoid_: block reads, sandbox, permission mode

**Runtime Adapter**: raw agent runtime の実行 context を公式 permission・working-root interface へ変換する狭い接続層。Active Git Metadata Boundary を解決できない場合は権限を広げず停止し、workflow policy や Git 操作そのものは所有しない。Worktree Owner が直接提供する built-in agent integration とは区別する。 _Avoid_: custom launcher, wrapper, glue

**gateway 実行資源**: raw Codex の一回の隔離実行で、host と隔離側の通信を支えるために所有する一時資源の集合。終了後の復旧に使う session の成果物とは区別する。 _Avoid_: session, 復旧用 snapshot, 認証情報

**Design Hook**: UI コードに対して決定論的なデザイン検査を行い、修正対象となる finding だけをエージェントの作業文脈へ返す advisory 型の自動フィードバック経路。二層で走る — 編集直後（per-edit）はその場で直すべき機械的な層だけ、残りはセッション終端の deep pass でまとめて返す。変更を拒否する品質ゲートではなく、人間が画面を見て判断する要素指差しフィードバックや、実装後の受入検証とも異なる。 _Avoid_: visual lint, UI review, 見た目確認

**要素指差しフィードバック**: `tdd` の実装サイクル中、人間が画面上の UI 要素を選択し、その場でエージェントへ変更を指示する対話チャネル（Codex app（in-app browser）: Annotation Mode / Orca IDE: Design Mode / Claude Code: `claude-in-chrome`）。実装完了後にエージェントが自律的に行う受入検証とは主体（人間 vs エージェント）とタイミング（実装中 vs 実装後）の両方が異なる。 _Avoid_: UI verification, ブラウザ検証

**履歴検索の所有者**: 対話シェルで `Ctrl-R` の履歴検索を担当するツール。所有者はシェル実装ごとに決め、bash では line editor が持つ場合も、zsh では atuin が持つ場合もある。 _Avoid_: history backend, Ctrl-R integration

**主要機能セット**: bash と zsh の両方で揃える対話シェル体験の最小集合。完全同一の実装や同一の履歴検索所有者ではなく、starship、fzf、zoxide、syntax highlight、autosuggestion、履歴検索の体験が大きく乖離しないことを重視する。 _Avoid_: parity, 同一実装

**Planner**: 設計協働フェーズ（`grill-with-docs`→`to-spec`→`to-tickets`）の呼称。`grilling` の frontier round で依存関係が解決済みの質問をまとめて提示し、人間の回答を待って次の frontier を開く主体であり、確認ポイントは削減しない（[ADR-0019](docs/adr/0019-builder-evaluator-cross-issue-autonomy.md), [ADR-0022](docs/adr/0022-align-mattpocock-v1-1-workflow.md), [ADR-0041](docs/adr/0041-adopt-mattpocock-v1-2-3-workflow-semantics.md)）。 _Avoid_: 計画フェーズ, 設計フェーズ

**Builder-Evaluator**: ticket の実装と検証を担う主体。個別実装では ticket 単位、一括実装では仕様全体を Integration Branch に集約した単位でレビューする。 _Avoid_: Planner, 設計協働

**Phase Boundary**: phase 間だけで選ぶ公式5択。`Continue → /clear → /handoff → Subagent → /compact` の順に、同じ phase の途中では判断しない。`Continue` を最初に検討し、同じ harness / directory の relevant context は `/compact`、portability が必要な場合だけ `/handoff` とする。 _Avoid_: phase 中の compact, handoff の常用

**Prototype Primary Source**: 設計上の state model を検証する single self-contained HTML。build / server 不要で、検証した decision を本実装へ反映した後も、prototype 全体は throwaway branch に primary source として残し、implementation issue から参照する。main branch には決定だけを残す。 _Avoid_: prototype の本番化, モックを仕様の正本にすること

**Ticket Hierarchy**: 親 issue と child ticket の関係。GitHub native subissues を正本とし、ticket 本文の `Parent` は人間向けの写しとして照合に使う。 _Avoid_: Parent link, body hierarchy

**公開の事前承認範囲**: 人がリポジトリ、送信先、既定ブランチ、CI・外部連携を確認し、作業ブランチが変わっても再利用を認めた条件の集合。個々の作業を公開する意思は **公開依頼** で示す。 _Avoid_: 公開の一任, 無条件の公開許可

**公開用の検証記録**: 信頼済みの委譲先が、対象コミットと検証条件を隔離環境での実行結果に結び付けた記録。公開する側が検証の成立を直接照合するために使う。 _Avoid_: テストの成功メッセージ, 公開許可

**公開候補**: 利用者が公開するかを判断できるように、送信先、作業ブランチとマージ先の名前と各先端のコミット、今回新たに送る全コミットと各差分、対象 PR、実行する操作、送信するタイトル・本文を固定したもの。候補を用意しただけでは公開を許可しない。 _Avoid_: 公開依頼, 公開許可

**公開依頼**: 利用者本人が **公開候補** の内容を確認し、その対象の公開を明示的に確定した依頼。PR の作成・更新に必要な作業ブランチへの push を含む。 _Avoid_: チャットの定型文, 検証成功, **公開の事前承認範囲**

**Review Round**: 選択した unresolved review thread 群を、修正または説明の確認から、検証・1 commit・topic push・日本語返信・resolve まで一括処理する単位。説明のみなら空 commit を作らず、thread 単位の失敗は残りの処理を止めない。 _Avoid_: コメント対応, review fix

**Integration Branch**: 一つの仕様に属する全 ticket の実装を集約するブランチ。仕様全体をまとめた PR の元となり、個々の ticket を実装するブランチとは区別する。 _Avoid_: ticket branch

**ローカル skill 上書き**: 外部 skill を fork せず、その repo の指示層で実運用に必要な差分だけを優先規則として定義すること。外部 skill 本文の一般手順は維持し、上書き範囲を明示できる場合に限る。 _Avoid_: skill fork, upstream patch, vendored skill 改変

**実効契約**: system/developer 指示、runtime に対応する project 指示（`AGENTS.md` または `CLAUDE.md`）、呼び出された skill を優先順位どおりに解決した、その実行でエージェントが従うべき契約。下位文書との不一致だけでは実行逸脱としない。 _Avoid_: skill contract, 単一指示ファイル
