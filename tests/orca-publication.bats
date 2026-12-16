#!/usr/bin/env bats

load 'test_helper'

@test 'Orca publication candidate and local passkey flow are verifiable without hardware keys' {
  run uv run --script "$BATS_TEST_DIRNAME/helpers/orca-publication.py"
  assert_success
  assert_output --partial 'Ran 7 tests'
  assert_output --partial 'OK'
}
