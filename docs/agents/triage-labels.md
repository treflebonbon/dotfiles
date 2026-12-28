# Triage Labels

The skills speak in terms of five canonical triage roles. This file maps those roles to the actual label strings used in this repo's issue tracker.

| Label in mattpocock/skills | Label in our tracker | Meaning |
| --- | --- | --- |
| `needs-triage` | `needs-triage` | Maintainer needs to evaluate this issue |
| `needs-info` | `needs-info` | Waiting on reporter for more information |
| `ready-for-agent` | `ready-for-agent` | Fully specified, ready for an AFK agent |
| `ready-for-human` | `ready-for-human` | Requires human implementation |
| `wontfix` | `wontfix` | Will not be actioned |

When a skill mentions a role (e.g. "apply the AFK-ready triage label"), use the corresponding label string from this table.

`ready-for-agent` の付与前に、[最低条件と規約の照合](../../runtime/skill-harness.md) に従い、6項目の Contract を確認し、受入条件・判断済みのトレードオフに出てくる環境変数・資源名・パスを既存の規約と照合する。矛盾があれば規約の変更または例外を Issue に明記するか、`needs-info` に戻す。

All five labels exist on the GitHub repo (`gh label list`); no renaming was needed.
