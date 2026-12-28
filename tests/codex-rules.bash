render_codex_rules() {
  local home="${1:-$BATS_TEST_TMPDIR/rules-home}"
  mkdir -p "$home"
  env HOME="$home" chezmoi --source "$BATS_TEST_TMPDIR" --destination "$home" execute-template \
    <"$PROJECT_ROOT/private_dot_config/codex/rules/default.rules.tmpl"
}
