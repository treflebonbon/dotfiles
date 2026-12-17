#!/usr/bin/env bats

load 'test_helper'

@test 'Orca publication candidate and local passkey flow are verifiable without hardware keys' {
  run uv run --script "$BATS_TEST_DIRNAME/helpers/orca-publication.py"
  assert_success
  test_count="$(printf '%s\n' "$output" | sed -nE 's/^Ran ([0-9]+) tests? in .*/\1/p')"
  [[ "$test_count" =~ ^[0-9]+$ ]]
  (( test_count > 0 ))
  assert_output --partial 'OK'
}

@test 'Orca confirmation parses a synthetic candidate on Windows without opening a key' {
  if [[ "$(uname -r)" != *microsoft* ]]; then
    skip 'Windows build requires WSL2'
  fi
  run uv run --script "$BATS_TEST_DIRNAME/helpers/orca-publication-windows-build.py"
  assert_success
  assert_output --partial 'WINDOWS_API_REQUEST_BOUNDARY_OK'
  assert_output --partial 'WINDOWS_CANDIDATE_DISPLAY_OK'
  assert_output --partial 'WINDOWS_CANDIDATE_LOAD_FAILURE_STATE_OK'
  assert_output --partial 'WINDOWS_PREFLIGHT_GATE_OK'
  assert_output --partial 'WINDOWS_TEST_RECORD_CREATE_NEW_OK'
  assert_output --partial 'WINDOWS_REGISTRATION_DIAGNOSTICS_OK'
  assert_output --partial 'WINDOWS_TRIAL_PUBLIC_BLOB_FORMAT_OK'
  assert_output --partial 'WINDOWS_TRIAL_KEY_ATTRIBUTE_DIAGNOSTICS_OK'
  assert_output --partial 'WINDOWS_CLEANUP_SCRIPT_PARSE_OK'
  assert_output --partial 'WINDOWS_CLIENT_BUILD_OK'
}

@test 'Orca publication wrapper forwards script arguments to uv without an extra separator' {
  local test_home fake_bin
  test_home="$BATS_TEST_TMPDIR/orca-publication-home"
  fake_bin="$BATS_TEST_TMPDIR/orca-publication-bin"
  mkdir -p "$test_home/.local/share/orca-publication" "$test_home/.cache" "$fake_bin"
  cp "$BATS_TEST_DIRNAME/../private_dot_local/share/orca-publication/server.py" \
    "$BATS_TEST_DIRNAME/../private_dot_local/share/orca-publication/prepare.py" \
    "$test_home/.local/share/orca-publication/"
  if [[ -n "${UV_CACHE_DIR:-}" && -d "$UV_CACHE_DIR" ]]; then
    ln -s "$UV_CACHE_DIR" "$test_home/.cache/uv"
  fi
  cat > "$fake_bin/uname" <<'EOF'
#!/usr/bin/env bash
if [[ "${1:-}" == '-r' ]]; then
  printf '%s\n' '6.18.0-microsoft-standard-WSL2'
else
  exec /usr/bin/uname "$@"
fi
EOF
  chmod 700 "$fake_bin/uname"

  run env HOME="$test_home" PATH="$fake_bin:$PATH" LANG=C.UTF-8 WSL_INTEROP=guard-only \
    "$BATS_TEST_DIRNAME/../private_dot_local/bin/executable_orca-publication" \
    --serve invalid-candidate-id

  [ "$status" -eq 1 ]
  assert_output --partial '公開候補の識別子が不正です。'
  [[ "$output" != *'使用方法:'* ]]
  [ ! -e "$test_home/.local/share/orca-publication/publication.sqlite3" ]
}
