#!/usr/bin/env bats

load 'test_helper'
load 'helpers/outside-tmpdir'

setup() {
  setup_test_env
  local project_root
  project_root="$(cd "$BATS_TEST_DIRNAME/.." && pwd)"
  local base="$BATS_TEST_TMPDIR/base"
  fixture_root=$(make_outside_tmpdir)
  export SOURCE="$fixture_root/worktree"
  mkdir -p "$base/scripts" "$base/tests"
  cp "$project_root/scripts/test.sh" "$project_root/scripts/verification_env.py" "$project_root/scripts/scratch-tmpdir.sh" "$project_root/scripts/runtime_test_checks.py" "$base/scripts/"
  cp "$project_root/tests/codex-repo-state.bats" "$base/tests/"
  if [[ -f "$project_root/scripts/verify-canonical.py" ]]; then
    cp "$project_root/scripts/verify-canonical.py" "$base/scripts/"
  fi
  printf 'tmp/\n' >"$base/.gitignore"
  printf 'initial\n' >"$base/tracked-file"
  ln -s tracked-file "$base/tracked-link"
  git init --quiet --initial-branch=main "$base"
  git -C "$base" add .
  git -C "$base" -c user.name=Fixture -c user.email=fixture@example.test commit --quiet -m fixture
  git -C "$base" update-ref refs/remotes/origin/main HEAD
  git -C "$base" worktree add --quiet -b task "$SOURCE"

  export IMPECCABLE_HOOK_RUNTIME="$BATS_TEST_TMPDIR/hook"
  export IMPECCABLE_BIN="$BATS_TEST_TMPDIR/impeccable"
  export TEST_PLAYWRIGHT_PACKAGE="$BATS_TEST_TMPDIR/playwright"
  mkdir -p "$TEST_PLAYWRIGHT_PACKAGE"/{bin,libexec,share/playwright-cli}
  local executable
  for executable in "$IMPECCABLE_HOOK_RUNTIME" "$IMPECCABLE_BIN" \
    "$TEST_PLAYWRIGHT_PACKAGE/bin/managed-chrome-owner" \
    "$TEST_PLAYWRIGHT_PACKAGE/libexec/playwright-runtime"; do
    printf '#!/bin/bash\nexit 0\n' >"$executable"
    chmod +x "$executable"
  done
  touch "$TEST_PLAYWRIGHT_PACKAGE/share/playwright-cli/"{browser-lock,playwright-runtime}.mjs

  export CANONICAL_FIXTURE_TAP="$BATS_TEST_TMPDIR/fixture.tap"
  cat >"$CANONICAL_FIXTURE_TAP" <<'TAP'
1..16
ok 1 materialized quiet Design Hook reports an immediate-tier finding on the edit
ok 2 materialized quiet Design Hook emits the full self-serve policy once per session
ok 3 materialized Design Hook self-serve ignore persists only a reasoned detector value
ok 4 materialized quiet Design Hook stays silent for clean, non-UI, sensitive, and generated files
ok 5 materialized quiet Design Hook defers non-immediate findings to the Stop deep pass and surfaces them once
ok 6 materialized quiet Design Hook emits native Codex Stop output for a turn-scoped deep-pass finding
ok 7 global materialized hooks check new projects without opt-in for both providers
ok 8 materialized Codex apply_patch checks a symlinked monorepo target and converges
ok 9 materialized hooks preserve project config and disposable cache ownership
ok 10 materialized quiet Design Hook Stop pass converges silently on a file with findings in both tiers
ok 11 materialized quiet Design Hook Stop pass stays silent for an untouched session and when re-entered
ok 12 materialized quiet Design Hook dedupes repeated findings and suppresses a new finding after the edit threshold
ok 13 Design Hook remains unwired for Antigravity, Cursor, and GitHub Copilot
ok 14 Playwright runtime keeps locks and fails closed across records and process failures
ok 15 distributed Playwright package protects the direct CLI and retains shared FDs
ok 16 optional # skip 未設定
TAP
  export LEFTHOOK_ENV_LOG="$BATS_TEST_TMPDIR/lefthook-env.log"
  export BATS_ARGS_LOG="$BATS_TEST_TMPDIR/bats-args.log"
  cat >"$TEST_BIN_DIR/lefthook" <<'SH'
#!/bin/bash
printf 'lefthook %s\n' "$*" >> "$TEST_LOG"
printf '%s %s\n' "${DOTFILES_CANONICAL_PATH_RECEIPT-unset}" "${DOTFILES_CANONICAL_SOURCE_TEST_COUNT-unset}" >> "$LEFTHOOK_ENV_LOG"
status=0
bash "$SOURCE/scripts/test.sh" || status=$?
if [[ ${CANONICAL_FIXTURE_MODE:-} == empty-runtime ]]; then
  directory=$(cat "$DOTFILES_TEST_RUN_RECEIPT")
  : > "$directory/environment"
elif [[ ${CANONICAL_FIXTURE_MODE:-} == foreign-receipt ]]; then
  directory="$SOURCE/tmp/test-run.foreign"
  mkdir -p "$directory"
  printf 'previous-receipt\n' > "$directory/canonical-receipt"
  printf '%s\n' "$directory" > "$DOTFILES_TEST_RUN_RECEIPT"
elif [[ ${CANONICAL_FIXTURE_MODE:-} == missing-receipt ]]; then
  mv "$DOTFILES_TEST_RUN_RECEIPT" "$DOTFILES_TEST_RUN_RECEIPT.saved"
elif [[ ${CANONICAL_FIXTURE_MODE:-} == exit-mismatch ]]; then
  exit 2
fi
exit "$status"
SH
  cat >"$TEST_BIN_DIR/bats" <<'SH'
#!/bin/bash
printf '%s\n' "$*" >> "$BATS_ARGS_LOG"
cat "$CANONICAL_FIXTURE_TAP"
case ${CANONICAL_FIXTURE_MODE:-} in
  source-change) printf 'changed\n' > "$SOURCE/tracked-file" ;;
  head-change) git -C "$SOURCE" -c user.name=Fixture -c user.email=fixture@example.test commit --quiet --allow-empty -m changed ;;
  runtime-change) printf '# changed\n' >> "$IMPECCABLE_BIN" ;;
  treesitter-change)
    printf '%s\n' '-- changed' >> "$NVIM_TREESITTER_RUNTIME/lua/nvim-treesitter/init.lua"
    git -C "$NVIM_TREESITTER_RUNTIME" add .
    git -C "$NVIM_TREESITTER_RUNTIME" -c user.name=Fixture -c user.email=fixture@example.test commit -qm 'test: change plugin'
    ;;
  exit-mismatch) exit 1 ;;
esac
SH
  chmod +x "$TEST_BIN_DIR/lefthook" "$TEST_BIN_DIR/bats"
  stub_cmd bun
}

teardown() {
  [ -z "${fixture_root:-}" ] || rm -rf -- "$fixture_root"
}

run_canonical() {
  run env PATH="$TEST_BIN_DIR:$PATH" python3 "$SOURCE/scripts/verify-canonical.py"
}

change_treesitter() {
  mkdir -p "$SOURCE/private_dot_config/nvim/lua/plugins"
  printf 'return {}\n' >"$SOURCE/private_dot_config/nvim/lua/plugins/lsp.lua"
  git -C "$SOURCE" add .
  git -C "$SOURCE" -c user.name=Fixture -c user.email=fixture@example.test commit -qm 'test: change Treesitter'
  export NVIM_TREESITTER_RUNTIME="$BATS_TEST_TMPDIR/treesitter"
  mkdir -p "$NVIM_TREESITTER_RUNTIME/lua/nvim-treesitter"
  : >"$NVIM_TREESITTER_RUNTIME/lua/nvim-treesitter/init.lua"
  git -C "$NVIM_TREESITTER_RUNTIME" init -q
  git -C "$NVIM_TREESITTER_RUNTIME" add .
  git -C "$NVIM_TREESITTER_RUNTIME" -c user.name=Fixture -c user.email=fixture@example.test commit -qm 'test: seed plugin'
  sed -i '1s/16/18/' "$CANONICAL_FIXTURE_TAP"
  cat >>"$CANONICAL_FIXTURE_TAP" <<'TAP'
ok 17 Treesitter の設定を読み込み、標準 API で選択を拡大・縮小できる
ok 18 固定版 Treesitter の実 API でも設定と選択が動く
TAP
}

@test "Treesitter 変更時は実 plugin のテストを skip した canonical 結果を拒否する" {
  change_treesitter
  sed -i '$s/$/ # skip 未指定/' "$CANONICAL_FIXTURE_TAP"

  run_canonical

  assert_failure
  assert_output --partial '必須fixtureが欠落・重複・失敗・skipしています: 固定版 Treesitter'
}

@test "Treesitter 変更時は実 plugin の検証成功と runtime の指紋を記録する" {
  change_treesitter

  run_canonical

  assert_success
  local attempt
  attempt=$(find "$SOURCE/tmp" -maxdepth 1 -type d -name 'canonical-run.*' -print -quit)
  jq -e '.tap.required | index("固定版 Treesitter の実 API でも設定と選択が動く") != null' "$attempt/result.json"
  jq -e '.runtime.treesitter_module.sha256 | length == 64' "$attempt/before.json"
}

@test "Treesitter 変更時は plugin 未指定で全 suite を開始しない" {
  change_treesitter
  unset NVIM_TREESITTER_RUNTIME

  run_canonical

  assert_failure
  assert_output --partial NVIM_TREESITTER_RUNTIME
  [ ! -s "$TEST_LOG" ]
}

@test "Treesitter checkout の変更と ignore で隠れた追加ファイルを検証開始前に拒否する" {
  change_treesitter
  local pristine="$NVIM_TREESITTER_RUNTIME" mode
  for mode in staged unstaged untracked info-ignored config-ignored; do
    export NVIM_TREESITTER_RUNTIME="$BATS_TEST_TMPDIR/$mode"
    git clone -q "$pristine" "$NVIM_TREESITTER_RUNTIME"
    if [[ "$mode" == untracked || "$mode" == *-ignored ]]; then
      printf 'return {}\n' >"$NVIM_TREESITTER_RUNTIME/untracked.lua"
      if [[ "$mode" == info-ignored ]]; then
        printf 'untracked.lua\n' >"$NVIM_TREESITTER_RUNTIME/.git/info/exclude"
      elif [[ "$mode" == config-ignored ]]; then
        printf 'untracked.lua\n' >"$BATS_TEST_TMPDIR/global-ignore"
        git -C "$NVIM_TREESITTER_RUNTIME" config core.excludesFile "$BATS_TEST_TMPDIR/global-ignore"
      fi
    else
      printf '%s\n' '-- changed' >>"$NVIM_TREESITTER_RUNTIME/lua/nvim-treesitter/init.lua"
      [[ "$mode" != staged ]] || git -C "$NVIM_TREESITTER_RUNTIME" add .
    fi
    if [[ "$mode" == *-ignored ]]; then
      run git -C "$NVIM_TREESITTER_RUNTIME" status --porcelain --untracked-files=all
      assert_success
      [ -z "$output" ]
    fi

    run_canonical

    assert_failure
    assert_output --partial 'checkout は clean である必要があります'
    [ ! -s "$TEST_LOG" ]
  done
}

@test "Treesitter checkout の Git 状態を確認できなければ検証を開始しない" {
  change_treesitter
  export NVIM_TREESITTER_RUNTIME="$BATS_TEST_TMPDIR/not-a-checkout"
  mkdir -p "$NVIM_TREESITTER_RUNTIME/lua/nvim-treesitter"
  : >"$NVIM_TREESITTER_RUNTIME/lua/nvim-treesitter/init.lua"

  run_canonical

  assert_failure
  [ ! -s "$TEST_LOG" ]
}

@test "Treesitter の実 module が検証中に変われば canonical を拒否する" {
  change_treesitter
  export CANONICAL_FIXTURE_MODE=treesitter-change

  run_canonical

  assert_failure
  assert_output --partial runtimeの前後記録が不一致
}

@test "Bash 対象変更時は未準備の Bash 3.2 で canonical を開始しない" {
  printf '\n# runtime gate fixture\n' >>"$SOURCE/tests/codex-repo-state.bats"
  git -C "$SOURCE" add .
  git -C "$SOURCE" -c user.name=Fixture -c user.email=fixture@example.test commit -qm 'test: change runtime gate input'
  unset TEST_COMPAT_BASH

  run_canonical

  assert_failure
  assert_output --partial TEST_COMPAT_BASH
  [ ! -s "$TEST_LOG" ]
}

@test "canonical検証のhelpは全suiteを開始しない" {
  run env PATH="$TEST_BIN_DIR:$PATH" python3 "$SOURCE/scripts/verify-canonical.py" --help
  assert_success
  [ ! -s "$TEST_LOG" ]
}

@test "canonical進捗は部分TAPを未完了として集計し記録を変更しない" {
  local attempt="$SOURCE/tmp/canonical-run.progress" runner="$SOURCE/tmp/test-run.progress"
  mkdir -p "$attempt" "$runner"
  printf '%s\n' "$runner" >"$attempt/runner-path"
  printf '%s\n' "$attempt/runner-path" >"$runner/canonical-receipt"
  printf '1..4\nok 1 completed\nok 2 optional # SKIP opt-in\nnot ok 3 failed\n' >"$runner/tap.log"
  local before
  before=$(find "$SOURCE/tmp" -type f -exec sha256sum {} + | sort)

  run env PATH="$TEST_BIN_DIR:$PATH" python3 "$SOURCE/scripts/verify-canonical.py" --status "$attempt"
  assert_success
  run jq -e '.state == "incomplete" and .exit_code == null and .plan == 4 and .pass == 1 and .skip == 1 and .fail == 1' <<<"$output"
  assert_success
  [ ! -s "$TEST_LOG" ]
  [ "$before" = "$(find "$SOURCE/tmp" -type f -exec sha256sum {} + | sort)" ]
  printf 'ok 4 completed\n' >>"$runner/tap.log"
  run env PATH="$TEST_BIN_DIR:$PATH" python3 "$SOURCE/scripts/verify-canonical.py" --status "$attempt"
  assert_success
  run jq -e '.state == "incomplete" and .exit_code == null and .pass == 2' <<<"$output"
  assert_success
}

@test "canonical進捗は照合済みの完了記録だけを成功として表示する" {
  run_canonical
  assert_success
  local attempt
  attempt=$(find "$SOURCE/tmp" -maxdepth 1 -type d -name 'canonical-run.*' -print -quit)

  run env PATH="$TEST_BIN_DIR:$PATH" python3 "$SOURCE/scripts/verify-canonical.py" --status "$attempt"
  assert_success
  run jq -e '.state == "passed" and .exit_code == 0 and .plan == 16 and .pass == 15 and .skip == 1 and .fail == 0' <<<"$output"
  assert_success
  [ "$(grep -c '^lefthook run test$' "$TEST_LOG")" -eq 1 ]
}

@test "canonical進捗はrunner開始前を未完了として表示する" {
  local attempt="$SOURCE/tmp/canonical-run.preparing"
  mkdir -p "$attempt"
  run env PATH="$TEST_BIN_DIR:$PATH" python3 "$SOURCE/scripts/verify-canonical.py" --status "$attempt"
  assert_success
  run jq -e '.state == "incomplete" and .exit_code == null and .plan == null and .pass == 0 and .skip == 0 and .fail == 0' <<<"$output"
  assert_success
  [ ! -s "$TEST_LOG" ]
}

@test "canonical進捗は成功記録があっても別実行のrunner参照を拒否する" {
  run_canonical
  assert_success
  local attempt runner
  attempt=$(find "$SOURCE/tmp" -maxdepth 1 -type d -name 'canonical-run.*' -print -quit)
  runner=$(cat "$attempt/runner-path")
  printf '/different/runner-path\n' >"$runner/canonical-receipt"
  run env PATH="$TEST_BIN_DIR:$PATH" python3 "$SOURCE/scripts/verify-canonical.py" --status "$attempt"
  assert_failure
  assert_output --partial '異なる実行のrunnerログ'
}

@test "canonical進捗は最終照合の失敗を終了コードとともに表示する" {
  export CANONICAL_FIXTURE_MODE=exit-mismatch
  run_canonical
  assert_failure
  local attempt
  attempt=$(find "$SOURCE/tmp" -maxdepth 1 -type d -name 'canonical-run.*' -print -quit)
  run env PATH="$TEST_BIN_DIR:$PATH" python3 "$SOURCE/scripts/verify-canonical.py" --status "$attempt"
  [ "$status" -eq 2 ]
  run jq -e '.state == "failed" and .exit_code == 2 and .fail == 0' <<<"$output"
  assert_success
  [ "$(grep -c '^lefthook run test$' "$TEST_LOG")" -eq 1 ]
}

@test "canonical進捗は失敗記録に残る別実行のrunner参照も拒否する" {
  export CANONICAL_FIXTURE_MODE=exit-mismatch
  run_canonical
  assert_failure
  local attempt runner
  attempt=$(find "$SOURCE/tmp" -maxdepth 1 -type d -name 'canonical-run.*' -print -quit)
  runner=$(cat "$attempt/runner-path")
  printf '/different/runner-path\n' >"$runner/canonical-receipt"
  run env PATH="$TEST_BIN_DIR:$PATH" python3 "$SOURCE/scripts/verify-canonical.py" --status "$attempt"
  assert_failure
  assert_output --partial '異なる実行のrunnerログ'
}

@test "canonical進捗は欠落や不整合のあるTAP集計で成功を表示しない" {
  run_canonical
  assert_success
  local attempt
  attempt=$(find "$SOURCE/tmp" -maxdepth 1 -type d -name 'canonical-run.*' -print -quit)
  cp "$attempt/result.json" "$attempt/original-result"
  local tap
  for tap in '{}' 'null' \
    '{"plan":1,"pass":true,"skip":0,"fail":0}' \
    '{"plan":1,"pass":-1,"skip":2,"fail":0}' \
    '{"plan":1,"pass":2,"skip":0,"fail":0}' \
    '{"plan":1,"pass":0,"skip":0,"fail":1}'; do
    python3 -I - "$attempt" "$tap" <<'PY'
import json,sys
from pathlib import Path
attempt=Path(sys.argv[1])
result=json.loads((attempt/'original-result').read_text())
result['tap']=json.loads(sys.argv[2])
(attempt/'result.json').write_text(json.dumps(result))
PY
    run env PATH="$TEST_BIN_DIR:$PATH" python3 "$SOURCE/scripts/verify-canonical.py" --status "$attempt"
    assert_failure
    assert_output --partial '進捗記録を読めません'
  done
}

@test "canonical進捗は不正な結果記録と別の実行のrunner参照を拒否する" {
  local attempt="$SOURCE/tmp/canonical-run.invalid" runner="$SOURCE/tmp/test-run.invalid" record
  mkdir -p "$attempt" "$runner"
  for record in '{' '{"exit_code":null}' '{"exit_code":true}' '{"exit_code":-1}' '{"exit_code":256}'; do
    printf '%s\n' "$record" >"$attempt/result.json"
    run env PATH="$TEST_BIN_DIR:$PATH" python3 "$SOURCE/scripts/verify-canonical.py" --status "$attempt"
    assert_failure
    assert_output --partial '進捗記録を読めません'
  done
  mv "$attempt/result.json" "$attempt/saved-result"
  ln -s saved-result "$attempt/result.json"
  run env PATH="$TEST_BIN_DIR:$PATH" python3 "$SOURCE/scripts/verify-canonical.py" --status "$attempt"
  assert_failure
  assert_output --partial 'symlink'
  mv "$attempt/result.json" "$attempt/saved-link"
  printf '%s\n' "$runner" >"$attempt/runner-path"
  printf '/different/runner-path\n' >"$runner/canonical-receipt"
  run env PATH="$TEST_BIN_DIR:$PATH" python3 "$SOURCE/scripts/verify-canonical.py" --status "$attempt"
  assert_failure
  assert_output --partial '異なる実行のrunnerログ'
  [ ! -s "$TEST_LOG" ]
}

@test "canonical検証は一度の全suiteの証拠を結び付け必須fixtureと既定skipを区別する" {
  run_canonical

  assert_success
  [ "$(grep -c '^lefthook run test$' "$TEST_LOG")" -eq 1 ]
  python3 -I - "$SOURCE" <<'PY'
import json, sys
from pathlib import Path

source = Path(sys.argv[1])
attempts = list((source / "tmp").glob("canonical-run.*"))
assert len(attempts) == 1
attempt = attempts[0]
result = json.loads((attempt / "result.json").read_text())
assert result["command_exit"] == result["exit_code"] == 0
assert result["tap"]["plan"] == 16
assert result["tap"]["pass"] == 15
assert result["tap"]["skip"] == 1
assert result["tap"]["fail"] == 0
assert len(result["tap"]["required"]) == 15
assert result["elapsed_seconds"] >= 0
assert result["errors"] == []
before = json.loads((attempt / "before.json").read_text())
after = json.loads((attempt / "after.json").read_text())
assert before == after
assert before["source"]["files"]["tracked-link"]["kind"] == "symlink"
runner = Path((attempt / "runner-path").read_text().removesuffix("\n"))
assert (runner / "tap.log").is_file()
assert (runner / "canonical-receipt").read_text() == str(attempt / "runner-path") + "\n"
assert "python3:" in result["runner_environment"]
PY
}

@test "canonical検証はrunnerの実行runtime記録が欠けた成功を拒否する" {
  export CANONICAL_FIXTURE_MODE=empty-runtime

  run_canonical

  assert_failure 1
  assert_output --partial "実行runtime"
}

@test "canonical検証は異なる失敗終了コードを証拠の不一致として記録する" {
  export CANONICAL_FIXTURE_MODE=exit-mismatch

  run_canonical

  assert_failure 2
  assert_output --partial "終了コードが不一致"
  python3 -I - "$SOURCE" <<'PY'
import json, sys
from pathlib import Path
attempt = next((Path(sys.argv[1]) / "tmp").glob("canonical-run.*"))
result = json.loads((attempt / "result.json").read_text())
assert result["runner_exit"] == 1 and result["command_exit"] == 2
assert result["exit_code"] == 2
assert result["errors"]
PY
}

@test "canonical検証は名前で必須fixtureの欠落・重複・skipを拒否する" {
  local original mode
  original=$(cat "$CANONICAL_FIXTURE_TAP")
  for mode in missing duplicate skip; do
    printf '%s\n' "$original" >"$CANONICAL_FIXTURE_TAP"
    python3 -I - "$CANONICAL_FIXTURE_TAP" "$mode" <<'PY'
import sys
from pathlib import Path

path, mode = Path(sys.argv[1]), sys.argv[2]
lines = path.read_text().splitlines()
if mode == "missing":
    lines[1] = "ok 1 unrelated fixture"
elif mode == "duplicate":
    lines[2] = "ok 2 materialized quiet Design Hook reports an immediate-tier finding on the edit"
else:
    lines[1] += " # skip 未準備"
path.write_text("\n".join(lines) + "\n")
PY
    run_canonical
    assert_failure 1
    assert_output --partial "必須fixture"
  done
  [ "$(grep -c '^lefthook run test$' "$TEST_LOG")" -eq 3 ]
}

@test "canonical検証はsourceの変更を検出して成功したBatsの証拠も保持する" {
  export CANONICAL_FIXTURE_MODE=source-change
  run_canonical
  assert_failure 1
  assert_output --partial "source/HEAD"
  python3 -I - "$SOURCE" <<'PY'
import json, sys
from pathlib import Path
attempt = next((Path(sys.argv[1]) / "tmp").glob("canonical-run.*"))
result = json.loads((attempt / "result.json").read_text())
assert result["command_exit"] == 0 and result["exit_code"] == 1
assert result["tap"]["pass"] == 15
assert (attempt / "before.json").read_bytes() != (attempt / "after.json").read_bytes()
assert json.loads((attempt / "after.json").read_text())["source"]["head_mismatches"] == ["tracked-file"]
PY
}

@test "canonical検証は内容が同じでも実行中のHEAD変更を拒否する" {
  export CANONICAL_FIXTURE_MODE=head-change
  run_canonical
  assert_failure 1
  assert_output --partial "source/HEAD"
}

@test "canonical検証はsource外にあるruntimeの変更も検出する" {
  export CANONICAL_FIXTURE_MODE=runtime-change
  run_canonical
  assert_failure 1
  assert_output --partial "runtimeの前後"
}

@test "canonical検証はdirtyなsourceと未準備runtimeでBatsを開始しない" {
  printf 'dirty\n' >"$SOURCE/tracked-file"
  run_canonical
  assert_failure 1
  assert_output --partial "clean"
  [ ! -s "$TEST_LOG" ]
  printf 'initial\n' >"$SOURCE/tracked-file"
  unset IMPECCABLE_BIN
  run_canonical
  assert_failure 1
  assert_output --partial "IMPECCABLE_BIN"
  [ ! -s "$TEST_LOG" ]
}

@test "canonical検証はGitの省略flagで隠れた内容・mode・symlink変更を実行前に拒否する" {
  local flag change name
  for flag in --assume-unchanged --skip-worktree; do
    for change in content mode symlink; do
      name=tracked-file
      if [[ "$change" == symlink ]]; then name=tracked-link; fi
      git -C "$SOURCE" update-index "$flag" -- "$name"
      case "$change" in
      content) printf 'hidden change\n' >"$SOURCE/$name" ;;
      mode) chmod u+x "$SOURCE/$name" ;;
      symlink) ln -sfn changed-target "$SOURCE/$name" ;;
      esac
      [ -z "$(git -C "$SOURCE" status --porcelain=v1)" ]

      run_canonical

      assert_failure 1
      assert_output --partial "HEADと不一致"
      [ ! -s "$TEST_LOG" ]
      git -C "$SOURCE" update-index "--no-${flag#--}" -- "$name"
      git -C "$SOURCE" restore --source=HEAD --worktree -- "$name"
    done
  done
}

@test "canonical検証はGitの省略flagが付いてもHEADと一致するsourceを受け入れる" {
  local flag
  for flag in --assume-unchanged --skip-worktree; do
    git -C "$SOURCE" update-index "$flag" -- tracked-file tracked-link

    run_canonical

    assert_success
    git -C "$SOURCE" update-index "--no-${flag#--}" -- tracked-file tracked-link
  done
  [ "$(grep -c '^lefthook run test$' "$TEST_LOG")" -eq 2 ]
}

@test "canonical検証はprimary checkoutでBatsを開始しない" {
  run env PATH="$TEST_BIN_DIR:$PATH" python3 "$BATS_TEST_TMPDIR/base/scripts/verify-canonical.py"
  assert_failure 1
  assert_output --partial "linked task worktree"
  [ ! -s "$TEST_LOG" ]
}

@test "canonical検証は異なる実行のログ参照と受渡し欠落を拒否する" {
  local mode
  for mode in foreign-receipt missing-receipt; do
    export CANONICAL_FIXTURE_MODE="$mode"
    run_canonical
    assert_failure 1
  done
  [ "$(grep -c '^lefthook run test$' "$TEST_LOG")" -eq 2 ]
}

@test "canonical検証は中断を子へ伝え元ログと非0の結果を保存する" {
  export CANONICAL_SIGNAL_READY="$BATS_TEST_TMPDIR/command.pid"
  export CANONICAL_SIGNAL_HANDLED="$BATS_TEST_TMPDIR/command-stopped"
  cat >"$TEST_BIN_DIR/lefthook" <<'SH'
#!/bin/bash
trap 'touch "$CANONICAL_SIGNAL_HANDLED"; exit 0' TERM
printf '%s\n' "$$" > "$CANONICAL_SIGNAL_READY"
printf 'command-started\n'
while :; do sleep 0.05; done
SH
  run env PATH="$TEST_BIN_DIR:$PATH" python3 -I - "$SOURCE" <<'PY'
import json, os, signal, subprocess, sys, time
from pathlib import Path

source = Path(sys.argv[1])
ready = Path(os.environ["CANONICAL_SIGNAL_READY"])
handled = Path(os.environ["CANONICAL_SIGNAL_HANDLED"])
with (source.parent / "interrupted-output.log").open("wb") as output:
    entry = subprocess.Popen([sys.executable, str(source / "scripts/verify-canonical.py")],
        stdout=output, stderr=subprocess.STDOUT, start_new_session=True)
    forwarded = False
    try:
        deadline = time.monotonic() + 5
        while not ready.exists() and entry.poll() is None and time.monotonic() < deadline:
            time.sleep(0.01)
        assert ready.is_file(), "中断fixtureが開始しませんでした"
        entry.send_signal(signal.SIGTERM)
        status = entry.wait(timeout=5)
        forwarded = handled.is_file()
    finally:
        if entry.poll() is None:
            entry.kill()
            entry.wait()
        if ready.exists() and not handled.exists():
            try:
                os.kill(int(ready.read_text()), signal.SIGTERM)
            except ProcessLookupError:
                pass
    assert status == 143, status
    assert forwarded, "中断が子へ伝わりませんでした"
attempt = next((source / "tmp").glob("canonical-run.*"))
result = json.loads((attempt / "result.json").read_text())
assert result["command_exit"] == 0 and result["exit_code"] == 143
assert result["signal"] == 15
assert result["tap"] is None and result["errors"]
assert "command-started" in (attempt / "command.log").read_text()
PY
  assert_success
}

@test "canonical検証は今回のattempt pathを既存形式のreceiptへ公開し子へ制御値を渡さない" {
  local receipt="$BATS_TEST_TMPDIR/handoff/canonical-path"
  mkdir "$BATS_TEST_TMPDIR/handoff"
  run env PATH="$TEST_BIN_DIR:$PATH" DOTFILES_CANONICAL_PATH_RECEIPT="$receipt" DOTFILES_CANONICAL_SOURCE_TEST_COUNT=16 \
    python3 "$SOURCE/scripts/verify-canonical.py"
  assert_success
  local attempt
  attempt=$(find "$SOURCE/tmp" -maxdepth 1 -type d -name 'canonical-run.*' -print -quit)
  [ -f "$receipt" ] && [ ! -L "$receipt" ]
  [ "$(cat "$receipt")" = "$attempt" ]
  [ "$(wc -l <"$receipt")" -eq 1 ]
  [ "$(find "$BATS_TEST_TMPDIR/handoff" -type f | wc -l)" -eq 1 ]
  [ "$(cat "$LEFTHOOK_ENV_LOG")" = "unset unset" ]
  [ "$(grep -c '^lefthook run test$' "$TEST_LOG")" -eq 1 ]
}

@test "canonical検証はsource件数とTAP計画の不一致を記録して拒否し全suiteは一度だけ実行する" {
  mkdir "$BATS_TEST_TMPDIR/handoff"
  run env PATH="$TEST_BIN_DIR:$PATH" DOTFILES_CANONICAL_PATH_RECEIPT="$BATS_TEST_TMPDIR/handoff/canonical-path" \
    DOTFILES_CANONICAL_SOURCE_TEST_COUNT=15 python3 "$SOURCE/scripts/verify-canonical.py"
  assert_failure 1
  assert_output --partial "件数"
  python3 -I - "$SOURCE" <<'PY'
import json, sys
from pathlib import Path
attempt = next((Path(sys.argv[1]) / "tmp").glob("canonical-run.*"))
result = json.loads((attempt / "result.json").read_text())
assert result["command_exit"] == 0 and result["exit_code"] == 1
assert result["tap"]["plan"] == 16 and result["tap"]["pass"] == 15
assert any("件数" in error for error in result["errors"])
PY
  [ "$(grep -c '^lefthook run test$' "$TEST_LOG")" -eq 1 ]
}

@test "canonical検証は不正な制御値の組やreceiptの上書きをBats開始前に拒否する" {
  local value receipt="$BATS_TEST_TMPDIR/receipt-existing" target="$BATS_TEST_TMPDIR/receipt-target"
  for value in abc 0 -1 ''; do
    run env PATH="$TEST_BIN_DIR:$PATH" DOTFILES_CANONICAL_PATH_RECEIPT="$BATS_TEST_TMPDIR/fresh" \
      DOTFILES_CANONICAL_SOURCE_TEST_COUNT="$value" python3 "$SOURCE/scripts/verify-canonical.py"
    assert_failure 1
  done
  [ ! -e "$BATS_TEST_TMPDIR/fresh" ]
  run env PATH="$TEST_BIN_DIR:$PATH" DOTFILES_CANONICAL_SOURCE_TEST_COUNT=16 python3 "$SOURCE/scripts/verify-canonical.py"
  assert_failure 1
  run env PATH="$TEST_BIN_DIR:$PATH" DOTFILES_CANONICAL_PATH_RECEIPT="$BATS_TEST_TMPDIR/fresh" python3 "$SOURCE/scripts/verify-canonical.py"
  assert_failure 1
  [ ! -e "$BATS_TEST_TMPDIR/fresh" ]
  printf 'earlier\n' >"$receipt"
  run env PATH="$TEST_BIN_DIR:$PATH" DOTFILES_CANONICAL_PATH_RECEIPT="$receipt" DOTFILES_CANONICAL_SOURCE_TEST_COUNT=16 \
    python3 "$SOURCE/scripts/verify-canonical.py"
  assert_failure 1
  [ "$(cat "$receipt")" = earlier ]
  rm "$receipt"
  printf 'earlier\n' >"$target"
  ln -s "$target" "$receipt"
  run env PATH="$TEST_BIN_DIR:$PATH" DOTFILES_CANONICAL_PATH_RECEIPT="$receipt" DOTFILES_CANONICAL_SOURCE_TEST_COUNT=16 \
    python3 "$SOURCE/scripts/verify-canonical.py"
  assert_failure 1
  [ "$(cat "$target")" = earlier ]
  run env PATH="$TEST_BIN_DIR:$PATH" DOTFILES_CANONICAL_PATH_RECEIPT=relative DOTFILES_CANONICAL_SOURCE_TEST_COUNT=16 \
    python3 "$SOURCE/scripts/verify-canonical.py"
  assert_failure 1
  [ ! -s "$TEST_LOG" ]
}

@test "canonical検証は制御値がなくても新しいBats件数測定を追加しない" {
  run_canonical
  assert_success
  [ ! -e "$BATS_ARGS_LOG" ] || ! grep -q -- '--count' "$BATS_ARGS_LOG"
}

@test "canonical進捗は制御値があっても受渡しやsuiteを開始しない" {
  local attempt="$SOURCE/tmp/canonical-run.status" receipt="$BATS_TEST_TMPDIR/status-receipt"
  mkdir -p "$attempt"
  run env PATH="$TEST_BIN_DIR:$PATH" DOTFILES_CANONICAL_PATH_RECEIPT="$receipt" DOTFILES_CANONICAL_SOURCE_TEST_COUNT=abc \
    python3 "$SOURCE/scripts/verify-canonical.py" --status "$attempt"
  assert_success
  [ ! -e "$receipt" ]
  [ ! -s "$TEST_LOG" ]
}
