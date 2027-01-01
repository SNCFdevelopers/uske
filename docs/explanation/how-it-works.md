# How uske works

What uske knows, how rebuilds and repairs flow, where decisions live, and where the name comes from. Moved from the README.

## What it knows

`uske` is not generic glue. Its step subcommands never run `regis` or `knock`: the workflow runs
each in its own image, by its command line, and `uske` reads the files they write. Only
`uske screen`, which runs a whole screening outside the cluster, runs them itself, by their command
lines too, and reads nothing else from them than their files and exit codes. It knows **Harbor** by its
API (`census`: enumerate the registry, subtract what the journals record as placed, count the bypass) and
**Dependency-Track** (`dt-*`: send the SBOMs `knock` signed, retire what left the registry).

A policy's track names its playbook: `admission-track: derogation` is judged with
`<playbooks>/derogation.yaml`. `uske` knows no track, so a repository adds one by adding its file; a
track without its file is never evaluated (`uske/unknown-track`). Of a playbook, `uske` reads only
three things: which tiers accept (`accepts: true`), the `id` of the others (`remediation-required`
or `rejected`), and the rules tagged `curable`. Before anything is judged, it refuses a playbooks
directory where a playbook has no accepting tier, or another tier without such an `id` ([`uske/playbooks.py`](../../uske/playbooks.py)).

`regis` concludes, and `uske` follows: an image is placed on its verdict only if the report says
`conclusion: accepted`. On `refused`, the `id` of the tier reached says whether a remediation is
worth trying. Anything else is `inconclusive`. This needs `regis` 0.48.0 and `knock` 0.24.0 or
later; `knock` checks the same conclusion before it signs.

Policies and playbooks are not in the image: a screening checks out the repository that holds them.

## Rebuilds and repairs

`knock` applies two lists of a policy. `transform:` is applied to every rebuild. A rebuild whose
transform only adds to the image (internal CAs, package mirrors, timezone) is placed directly: it
is not judged again. `remediate:` (`upgradePackages`) is applied only to an operation `uske`
orders remediated, and the repaired image is judged before it is placed. That needs a `knock` with
remediation orders (`remediate:` and `--applied-out`); an older one refuses the plan.

Each approved operation, and each held image `uske` approves, hands `knock` the regis report its
digest was judged on (`evidence.report`, a JSON copied from the results under `evidence/` beside
the approved file). `knock` signs that report on what it admits, with the verdict (a SLSA VSA), and
admits nothing without it. `uske` keeps the JSON of every report it cites, under the same name: the
sha256 of that JSON. The report handed over is the one the digest's last judgment cites, never an
earlier one. A source whose report is gone, or whose last line cites none, is withheld and recorded `inconclusive` (`uske/report-missing`): the
next screening judges it again.

`uske` checks each JSON against its name when it reads it back. One that does not match was altered
after the judgment: it is never handed over, and the source is withheld and judged again the same
way, under `uske/report-altered`. The operators are told at once. A held image whose report is
altered or gone is not promoted, and both it and its source are judged again. This check does not
stop someone who writes a false report under its own hash and the journal line that cites it: `uske`
does not check who wrote a line.

A source whose last decision is `placed-by-exception` needs no report: a person decided, not a
judge. Its operation carries `exception` instead of `evidence`, with the person, the rationale and
the date from the journal line. `knock` places the image and signs those three, but neither the
image nor a verdict ([the steps](../how-to/operate.md#place-an-image-by-exception)).

An image goes through the transit, held and judged before it is placed, for one of two reasons:
`uske` orders it repaired, or its transform **alters behavior** (`setUser`, `removePackages`).
`knock` says which operations are in the second case: its plan marks them `staged: true` and gives
each rebuild its `transformVersion`. `uske` trusts the mark and never reads the policy's steps.
Without a transit, a `staged` operation is withheld and its source recorded `inconclusive`
(`uske/no-transit`); the rest of the plan is placed. A transformed image that is judged and
refused does not close its source: the transform is at fault, not the source. The journal gets a
`rejected` line on the source, reason `uske/transformation-refused`, with the refused
`transform_version`, and the operation is withheld until a plan carries another transform version,
or the playbook changes:
fix the import's `transform:`, and the next screening builds and judges the image again. An image
that is both repaired and transformed is a repair: its refusal says `uske/remediation-refused`.
This needs `knock` 0.18.0 or later, which brings `setUser` and `removePackages` and writes `staged`
and `transformVersion`; without the keys, nothing is held for this reason.

`uske` orders a remediation when the source's verdict is the tier `remediation-required`, at
least one of its failed rules is tagged `curable` in its track's playbook (in the reference
repository, `standard` tags `cve-critical-os-fixable`, the critical vulnerabilities of `deb` and
`apk` packages that have a fix), and every failed **critical** rule is. A failed rule
that is not critical does not stop the order. The order carries
the screening's epoch (its start, UTC). A refusal on a critical rule that is not `curable` is not
ordered.

An overlay must provide:

- the workflow parameter `transit`, a name of `KNOCK_REGISTRIES` (default `transit`). It is passed
  to `knock` only when the plan carries an order or a `staged` operation. Without it, an operation
  to repair, or to hold, is withheld
  and its source recorded `inconclusive` (`uske/no-transit`), to be judged again; copies and
  rebuilds that are not held are still placed;
- that entry **on the destination's host**, as a path prefix (`harbor.example/transit`). `regis`
  authenticates to one host, and `knock` opens one session per host: one `knock` identity writes
  to both the destination and the transit, and `regis` reads the transit;
- a transit **consumers cannot pull from**. `knock` only refuses a transit that is also a
  destination; closing it is the registry's job, and nothing here deletes from it;
- `BUILDKIT_HOST` for `knock`, and `KNOCK_TRANSFORM_PACKAGE_MIRRORS` if a policy rewrites package
  sources. A mirror is a host, without a path: `knock` keeps the path of each source.
  The bench's `buildkitd` listens in clear on the cluster network, which is fine for a throwaway
  cluster only: elsewhere, restrict who can reach it (mTLS, a NetworkPolicy).

A source is repaired once per plan: if `knock` replans a repaired tag because its transform
changed, the order is renewed and the new image is judged; the source is not judged again.

A repair is also renewed on the tag it repaired. When `knock`'s plan marks an operation
`remediated: true` (the destination tag it replaces carries a repair), `uske` orders a remediation
again, even when the new source is sound: placed as is, the next upstream patch would silently
undo the repair. Without a
transit, the operation is withheld and its source recorded `inconclusive` (`uske/no-transit`). A
refused or closed source stays withheld. `uske` never reads the destination to guess: it trusts
the mark. That needs `knock` 0.16.0 or later, which writes `remediated` in its plan; an older
one does not write the key, and nothing is renewed. A
repaired image that is judged and refused closes its source: the
journal gets a `rejected` line on the source digest, reason `uske/remediation-refused` (older
lines say `uske/rebuild-refused`), and that source is not ordered again under that playbook. An order on an import
that declares no `remediate:` closes the source too (`uske/remediation-undeclared`).
This holds for a renewed repair too: when the tag carries a repair, a new source that `regis`
judged sound is still ordered repaired, and if the repaired image is refused, the source is
closed with `rejected` and `uske/remediation-refused`, though its own verdict was sound. The
journal keeps both lines: the source's `direct-placement` verdict, then the closing one. A held image
left without a verdict is retried, three times at most.

The journal keeps both verdicts and the link: the source's line, the held image's line (with its
`source` and the order's `epoch`), and a placement line on the source naming the digest `knock`
wrote (`placed`): at `--apply-plan` for a copy or a rebuild placed directly, after `knock promote`
for a held image.

A decision holds for the playbook it was taken under: the journal line keeps its fingerprint
(`ruleset`, the sha256 of the file). When `knock` plans an image `uske` decided under another
playbook, because the file changed or the policy changed track, the screening judges it again
under the current one. The new decision is written even when the state is the same, so the next
screening does not judge the image again. Any edit of the file counts, a comment included.

Closing lines follow the same rule. After `uske/remediation-refused`,
`uske/remediation-undeclared` or `uske/transformation-refused`, a changed playbook has the source
judged from the start: repaired or transformed again if it still calls for it, and closed again if
the new image is refused. A decision a person took (`placed-by-exception`, `abandoned`, an
arbitrated `rejected`) is never reopened this way.

## Images already placed

`knock` plans nothing for an image already placed, so `uske` finds it in the journal. At the end of
each policy's screening, it takes the placed images last decided under another playbook. It replays
the current one on the report it kept (`regis evaluate`): no image is analyzed again, and the
decision keeps the date of its findings (`analyzed_at`).

`knock sign-verdicts` then signs the new verdict on the placed digest: `PASSED` for
`direct-placement`, `FAILED` for any other conclusive state. It signs with a key that cannot admit:
whoever steals that key alone cannot let an image in
([the steps](../how-to/operate.md#sign-the-re-judgments),
[what it does not protect against](https://github.com/SNCFdevelopers/knock/blob/main/docs/explanation/threat-model.md#what-the-separate-re-judgment-key-protects-against)). The image stays where it is, and
`knock verify --require verdict` refuses it on a `FAILED`. A copy, or a rebuild that only adds to
its source, follows its source's judgment; an image held in the transit has its own.

| The replay | The verdict on the image |
| --- | --- |
| is accepted | `PASSED`, under the new playbook |
| fails a critical rule, whatever else is unfinished | `FAILED` |
| leaves a critical rule unfinished, and fails none | the former one stays; the operators are told |
| has no report to read (`uske/report-missing`), or an altered one (`uske/report-altered`) | the former one stays; the operators are told |

The third case comes from a rule that reads an analyzer the kept report does not have. At
admission, one unfinished critical rule is enough to wait, since nothing is placed yet. On a placed
image, waiting would leave a `PASSED` standing against a certain failure.

A verdict is due when the last conclusive judgment rests on another report than the last one signed.
That is read from the journal, so a signature that failed is due again at the next screening. A
second screening with no change judges nothing and signs nothing. An image a person decided on is
left alone. One that `knock` no longer finds is recorded as removed, and never asked for again.

## Verdicts that age

A replay keeps the date of the findings, and a verdict carries that date: replaying a playbook
makes no verdict younger. Its reader refuses one older than it tolerates. So `uske` has the placed
images analyzed again, apart from the screenings, which would otherwise wait for these analyses.

Each pass takes the images whose analysis is older than an age the operator sets, and those a
replay could not conclude on, whatever their age. Those that have waited longest go first, up to a
limit for the whole fleet: images admitted on the same day do not all come back on the same day.
An analysis that fails goes to the back of the queue, and holds up no other image.

The judge analyzes the placed image, by its digest. Its decision is recorded on that digest, with
the source's digest under `source`. From its first conclusive analysis on, a copy is thus judged
for itself, and no longer follows its source's judgment. `knock` signs the verdict, `PASSED` or
`FAILED`, with the new date.

An analysis that does not conclude signs nothing. It is recorded, the former verdict stays, and a
later pass tries again. Unlike a replay, it does not turn a partly failed report into a `FAILED`:
here, a better report can still be had. An image that left the registry does not conclude either:
`uske` has `knock` sign the verdict it already had, and `knock` answers either that nothing changed,
or that the image is gone, which is recorded.

The age, the limit and the room to leave are in
[Renew the verdicts](../how-to/operate.md#renew-the-verdicts).

## Reopen a source

To reopen a source under the same playbook, someone writes one line, dated when they write it:

```json
{"ts": "2026-10-10T16:13:29Z", "ref": "<source ref>", "digest": "<source digest>", "state": "inconclusive", "ruleset": "none", "reason": "uske/reopened"}
```

The next screening judges it again. In the cluster, that line does not go straight into the
journal: it sits in `<policy>.journal.jsonl`, next to the policy in the policies repository, and
enters it through an approved merge request (D-29), like the policy itself. The next screening's
first step, `import`, pours it into the journal, dated when it imports it; the written date stays
in `ts_origin`. Re-dating keeps the journal forward-only: a line older than the last one for its
digest would be refused. [Close or reopen an image by hand](../how-to/operate.md#close-or-reopen-an-image-by-hand)
gives the steps.

The journal itself is a series of immutable segments under an S3 prefix, in a versioned bucket:
each write adds one segment, nothing is rewritten, and an overwrite or a deletion by anyone other
than `uske` shows in the bucket's version history. Each child writes its own policy's journal
directly, so a decision is in the journal before the placement it allows. A line that another run
wrote on a digest after this screening started, or one written straight to the bucket, wins over
this screening's verdicts on that digest. The child checks it when it records its verdicts, before
any placement of that digest: it does not place the image, and fails, naming the line that won,
rather than overrule it silently. A placement line is never refused: it records what `knock`
already did.

A closure merged in the policies repository while a screening runs is not one of those lines. The
screening judges from the commit it checked out, and the closure enters the journal only at the
next screening's `import`, under that screening's `run`. Until then, the running screening may
place the image. Outside the cluster, `uske screen` has no import: a line appended by hand to the
journal file wins over the lines of a `uske screen` run (which passes its run and its start) written
after it. A step run by hand without `--run` does not apply that rule.

## Decisions

Everything new is written in English: documentation, decisions, change proposals, commits
([ADR-0002](../adr/ontrack-engineering/ADR-0002-localization.md)). The older decisions (`SDR-nnnn`)
and discovery are in French, and stay as they are.

- [`docs/architecture/`](../architecture/README.md): the quality goals, the architecture,
  the decision log and the glossary, in one place. Start here.
- [`docs/adr/`](../adr/): the architecture decisions, one per file, each with its verdict and
  where each value comes from: the ontrack-engineering conventions as ruled for `uske`, and the
  decisions of its own.
- [`openspec/discovery.md`](../../openspec/discovery.md): the personas, the ordered quality goals,
  and the stories to come. In French.

## The name

After [Uské Orchestra](https://nazlorecords.bandcamp.com/album/le-temple-de-la-partie-manquante),
whose *Le temple de la partie manquante* assembles ten years of other people's sounds into one piece.
`regis` and `knock` existed; what was missing is what plays them together.
