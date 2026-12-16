#!/usr/bin/env bats

setup() {
  PROJECT_ROOT="$(cd "$BATS_TEST_DIRNAME/.." && pwd)"
}

@test 'Orca publication requests require an exact standalone prompt' {
  run python3 -I "$PROJECT_ROOT/tests/helpers/orca-publication-prepare.py"
  [ "$status" -eq 0 ]
}
