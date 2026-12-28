# Issue tracker: GitHub

Issues and specs for this repo live as GitHub issues. Use the `gh` CLI for all operations.

## Conventions

- **Create an issue**: `gh issue create --title "..." --body "..."`. For multiline bodies, use `--body-file <path>` or a heredoc with a quoted delimiter (`--body-file - <<'EOF'`).
- **Report a test failure**: Include the `not ok` line and only the diagnostics needed to identify the cause. Remove secrets, credentials, and private data. If you cannot safely quote the output, summarize the symptoms. A log path alone is insufficient because `tmp/` disappears with the worktree.
- **Read an issue**: `gh issue view <number> --json title,body,labels,comments`. Without a TTY, `--comments` prints only the comments (nothing at all when there are none), so the title and body are lost.
- **Read an issue (machine-readable)**: `gh issue view <number> --json comments,labels --jq '...'` to extract specific fields for further processing.
- **List issues**: `gh issue list --state open --json number,title,body,labels,comments --jq '[.[] | {number, title, body, labels: [.labels[].name], comments: [.comments[].body]}]'` with appropriate `--label` and `--state` filters.
- **Comment on an issue**: `gh issue comment <number> --body "..."`
- **Apply / remove labels**: `gh issue edit <number> --add-label "..."` / `--remove-label "..."`
- **Make an issue a sub-issue of a parent**: Use `gh issue create --parent <parent> ...` or, after creation, `gh issue edit <parent> --add-sub-issue <child>`. If sub-issues are unavailable, put `Part of #<parent>` at the top of the child body.
- **Blocking**: Use `gh issue create --blocked-by <n>,<n> ...` or `gh issue edit <child> --add-blocked-by <blocker>`. If dependencies are unavailable, put `Blocked by: #<n>, #<n>` at the top of the child body.
- **Count open blockers**: Run `gh issue view <n> --json blockedBy --jq '{total: .blockedBy.totalCount, loaded: (.blockedBy.nodes | length), open: ([.blockedBy.nodes[] | select(.state == "OPEN")] | length)}'`. For blockers listed in the body, check each linked issue. Treat a ticket as unblocked only when all blockers have been retrieved (`loaded == total`) and none are open.
- **API fallback**: If an older CLI or another limitation requires `gh api`, show the target, command, and reason and obtain explicit approval for each read or write before running it.
- **Close**: post the explanation with `gh issue comment <number> --body "..."`, then `gh issue close <number>`. On an already-closed issue, `gh issue close --comment` drops the comment and still exits 0.

File issues only into the user's own repo. Never file into `mattpocock/skills` (where these skills come from). In a fork, `gh` can default to the upstream parent, so before the first `gh issue create` of a session, check the target with `gh repo view --json nameWithOwner`.

## Pull requests as a triage surface

**PRs as a request surface: no.** This is a personal dotfiles repo; external contribution PRs aren't expected, so `/triage` does not pull PRs into the issue queue.

## When a skill says "publish to the issue tracker"

Create a GitHub issue.

## When a skill says "fetch the relevant ticket"

Run `gh issue view <number> --json title,body,labels,comments`.

## Wayfinding operations

Used by `/wayfinder`. The map is a single issue with child issues as tickets.

- **Prepare labels**: Before any label lookup, verify that `gh repo view --json nameWithOwner` matches the requested issue repository. Use that same `--repo <owner/repo>` for label lookup, label creation and issue creation. For each required label (`wayfinder:map` or the relevant `wayfinder:<type>`), run `gh label list --repo <owner/repo> --search '<name>' --json name` and check for an exact name match. If results reach the limit (default 30), increase `--limit` until a match is found or all results are retrieved. Run `gh label create <name> --repo <owner/repo>` only after a successful search confirms the label is missing.
- **Map**: an issue labelled `wayfinder:map`, holding the Notes / Decisions-so-far / Fog body. `gh issue create --label wayfinder:map`.
- **Child ticket**: a sub-issue of the map (see **Make an issue a sub-issue of a parent**). Where sub-issues aren't enabled, add it to a task list in the map body and put `Part of #<map>` at the top of the child body. Labels: `wayfinder:<type>` (`research`/`prototype`/`grilling`/`task`). Once claimed, assign it to the driving dev.
- **Frontier query**: List the map's open children. Choose the first unassigned ticket in map order confirmed to be unblocked (see **Count open blockers**).
- **Claim**: When starting work on an existing ticket, make `gh issue edit <n> --add-assignee @me` the session's first write.
- **Resolve**: `gh issue comment <n> --body "<answer>"`, then `gh issue close <n>`, then append a context pointer to the map's Decisions-so-far.
