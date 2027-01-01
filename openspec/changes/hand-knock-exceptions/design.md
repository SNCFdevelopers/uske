## Context

`approve` keeps an operation when its source's last decision is `direct-placement`, or orders its
remediation. Any other state is withheld, `placed-by-exception` included. Then `attach_evidence`
withholds an operation whose last judgment has no report, and records its source `inconclusive`.

## Goals / Non-Goals

**Goals:** a merged line places the image at the next screening; the exception holds for one
digest; nothing else gets easier to place.

**Non-Goals:** an exception on a held image; an exception that expires; importing lines on its own
in the GitHub workflow, where a person still runs `uske import`.

## Decisions

- **The state is read first.** `_decide` tests `placed-by-exception` before the line's reason. A
  person often copies the reason of the refusal, and `uske/transformation-refused` would otherwise
  turn the exception back into a sound source, placed as admitted.
- **An exception skips the evidence step.** Its line cites no report, so `attach_evidence` would
  withhold it and record the source `inconclusive`: the next screening would judge the image again,
  and the exception would be lost. A probe on the current code showed exactly that.
- **The date is the one the author wrote**, `ts_origin`, not the import's `ts`. A `date` key inside
  `arbitration` stays free text.
- **`arbitration` uses `by` and `reason`**, the keys the journals already hold. uske maps them to
  knock's `by` and `why` in one place.
- **The line is checked twice.** `import` refuses it with a message. `approve` withholds an
  incomplete one (`exception-incomplete`), since a line can reach the bucket without `import`.
- **An additive rebuild is placed under its source's exception**, as it inherits its source's
  verdict. **A `staged` operation is withheld** (`exception-staged`), with a warning: knock builds
  another image there, with its own digest, and the person decided on the source only.
- **A tag marked `remediated` takes the source as it is.** The person chose that digest; no
  remediation is ordered on it.
- **The placement line keeps the state** `placed-by-exception` and adds `placed`. `decisions` stops
  marking it `no arbitration`: the decision line above it names the person.
- **Every tag of the policy that resolves to the digest is placed**: a decision is per digest. A
  new upstream digest has no line, so it is judged.

Rejected: a separate exceptions file, since the journal line is already reviewed and merged; and
placing without the mark, since knock would sign the image as admitted.

## Risks / Trade-offs

- [One incomplete line stops the whole screening] → this is already the rule for any unreadable
  line: none judges without the closures.
- [A wrong digest in the line does nothing, silently] → the guide says to copy the source digest
  from the issue or from `uske decisions`.
- [An exception is not revoked on the image] → a later `abandoned` line stops new placements. The
  placed image stays.

## Migration Plan

None: nothing is deployed.

## Open Questions

None on uske's side. The shape below is the one SNCFdevelopers/knock#421 is building, not merged
yet: part 2 starts from its published schema.

- `exception: {by, why, at}` on the operation, all three required; `at` carries a time zone.
- knock refuses the whole plan when a key is missing, or when `evidence` or `remediate` sits next to
  `exception`. uske must therefore never send an incomplete one.
- The operation comes back `imported` or `updated`, with `writtenDigest`.
