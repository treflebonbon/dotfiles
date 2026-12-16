#!/usr/bin/env bats

load 'test_helper'

@test 'Orca publication candidate and local passkey flow are verifiable without hardware keys' {
  run uv run --script "$BATS_TEST_DIRNAME/helpers/orca-publication.py"
  assert_success
  assert_output --partial 'Ran 13 tests'
  assert_output --partial 'OK'
}

@test 'Orca confirmation and peer programs compile on Windows without opening a key' {
  if [[ "$(uname -r)" != *microsoft* ]]; then
    skip 'Windows build requires WSL2'
  fi
  run uv run --script "$BATS_TEST_DIRNAME/helpers/orca-publication-windows-build.py"
  assert_success
  assert_output --partial 'WINDOWS_CLIENT_BUILD_OK'
}
