# Architecture Constraints

> What a developer cannot undo alone. The test applied to each line: *does getting out of it
> require an organisational decision?* If a change is enough to break free of it, it is not a
> constraint but a decision — and it belongs in *Architecture Decisions*.

| Constraint | Kind | What it imposes | How to get out of it |
|------------|------|-----------------|----------------------|
| **The `ontrack-engineering` track** — installed with `ontrack` as development dependencies of the repository | organisational | The format of decisions (Nygard, [ADR-0001](../../adr/ontrack-engineering/ADR-0001-record-architecture-decisions.md)), the conventions every repository adopting it must rule on, and the check that rejects a half-ruled decision. It replaced the `surdesrails` method on 2026-12-12. | Remove the dependencies and rule each question by hand. That is not a change: it means giving up the track. |
| **An `accepted` ADR is frozen** — [ADR-0001](../../adr/ontrack-engineering/ADR-0001-record-architecture-decisions.md) | organisational | The body of a decided decision is not corrected. Everything that follows from one — English everywhere, the programming language, the branching model, the coverage threshold — cannot be reopened by a change. | A new ADR that names the old one in its `supersedes:`. The old one stays in the directory. |
| **`regis` and `knock` are third-party repositories** | technical | `uske` knows them only by their command line and their exit code; it shares neither code nor data model with them. Their release cycles are not its own. | Nothing here: this is the separation that the **Thinness** goal serves, and giving it up would empty `uske` of its purpose. |

**The method is a constraint, not a decision, and that explains the shape of *Architecture
Decisions*.** The eleven ADRs inherited from the method were not chosen: they were laid down, with
their numbers and their questions. What this repository decides is the **answer** to each one —
not whether the question exists. A reader who took the decision log for a free deliberation would
misjudge what was actually decided here.

**The way out is named, and it is asymmetric.** A question that does not arise in this repository
gets the verdict `rejected` with its rationale, which silences it entirely; a single rule can be
waived by a local ADR that writes down its rationale. But some keys accept only one value, and
those cannot be waived — they are rejected as a whole.
