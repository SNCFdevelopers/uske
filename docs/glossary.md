# Glossary

The terms of `uske`, in its documentation, its messages and its code: the
domain terms first, then the identifiers and acronyms a reader meets in
[the architecture document](architecture/README.md). Each definition gives
the French term the people who decide use. This is the glossary of
[ADR-0028](adr/ontrack-engineering/ADR-0028-writing.md): Vale's
`GlossaryEnglish` style is generated from it by
`npx --no-install ontrack-engineering-glossary docs/glossary.md`.

| english | avoid english | definition |
| --- | --- | --- |
| judge | | The tool that says whether an image can enter: `regis`. It returns a verdict; it places nothing. French: Juge. |
| placer | | The tool that brings images into the registry, by copy or by rebuild, and attests what it did: `knock`. It judges nothing. French: Placeur. |
| policy | | A file in the policy repository: a source to bring into the registry, its destination and its track (the `admission-track` label). The placer reads it to write its plan. French: Politique. |
| track | regime | The level of requirement of a policy. It names the playbook with which the judge evaluates it: `<playbooks>/<track>.yaml`. French: Régime. |
| playbook | | The rules that the judge applies, and the tiers they lead to. French: Jeu de règles, *playbook*. |
| digest | | The identifier of an image by its content. A verdict applies to a digest, not to a tag. French: Empreinte, *digest*. |
| verdict | | What the judge says of an image, by digest, against one playbook: the tier reached, the conclusion and the result of each rule. `uske` reduces it to an outcome. French: Verdict. |
| judged report | | The report the judge wrote for one judgment of a digest, kept beside the journal under the sha256 of its JSON. A journal line cites it, and the placer signs it on what it admits. French: Rapport jugé. |
| outcome | | What `uske` makes of a verdict for an image: direct placement, remediation required, rejected or inconclusive. French: Issue. |
| state | | The `state` key of a journal line. A state written by `uske` is an outcome (`direct-placement`, `remediation-required`, `rejected`, `inconclusive`); a person may also write a line by hand with a state of their own, `placed-by-exception` or `abandoned`, which records an arbitration. A reopening is also written by hand, but under the `inconclusive` state (reason `uske/reopened`). A placement line repeats its source's state and adds the `placed` key. French: État, `state`. |
| tier | | The name that the playbook gives to its verdict. A tier marked `accepts: true` lets the image in. French: Tier. |
| conclusion | | What the judge's report concludes from the tier reached: `accepted`, `refused` or `inconclusive`. Only `accepted` places an image on its verdict. French: Conclusion. |
| rejected | quarantine | The outcome of an image refused until something reopens it: a person (`uske/reopened`), a changed playbook or track, or, after `uske/transformation-refused`, a transform version not refused yet. An arbitrated refusal, written by hand, is reopened by a person only. Nothing is placed, and nothing is kept aside: what holds an image is the transit. French: Rejetée. |
| admission | | The entry of an image that was judged, accepted, placed and signed. A copy, or a rebuild whose transform only adds to the image (internal CAs, package mirrors, timezone), inherits its source's verdict. An image whose transform alters behavior, or that was remediated, is judged by its own digest in transit. The placer signs; `uske` only hands it accepted images. An image placed without an accepted verdict is *placed*, not *admitted*. French: Admission. |
| refusal | | A decision that places nothing: rejected, or remediation required that `uske` does not remediate. An inconclusive outcome places nothing too, but is not a refusal: nothing is decided. French: Refus. |
| inconclusive | | The outcome when nothing could be decided: the evaluation did not complete, or the source must be judged again (`uske/no-transit`, `uske/reopened`). Nothing is placed, as for a refusal, but nothing is decided: the image is not refused, and the next screening judges it again. French: Non concluant, `inconclusive`. |
| remediation | | A rebuild ordered by `uske` for a source judged *remediation required* whose failed critical rules are all tagged `curable` in its track's playbook. The remediated image is held in transit and judged before it is placed. French: Réparation, *remediation*. |
| transit | | A repository path on the destination registry's host (for example `harbor.example/transit`; in Harbor, a project), where the placer holds a remediated image until it has its own verdict. The workflow names it by its `transit` parameter, an entry of `KNOCK_REGISTRIES`. Consumers must not be able to pull from it. French: Transit. |
| second gate | | The judging of an image held in transit, by its own digest. French: Seconde porte. |
| bypass | | What is in the registry without having gone through `uske`. There are two kinds: an image without the placer's stamp, and an image the placer stamped although its policy's journal records neither a placement nor an exception (*unrecorded*). French: Contournement. |
| screening | | One run of `uske` on a policy: the placer's plan, the judge's verdicts, then the placement of what is accepted. French: Screening. |
| journal | | The results of a policy, append-only: one line per decision, each a CloudEvent (ADR 0033). In the cluster, a series of immutable segments under an S3 prefix; elsewhere, one file. French: Journal. |
| instance | installation name | The URI that names one installation of `uske` (`USKE_INSTANCE`). It starts the `source` of every journal line, so two installations never mix their events. French: Instance. |
| sink | | A URL that `uske notify` posts journal events to: an adapter listens behind it. French: Destinataire. |
| adapter | | A program that receives journal events and carries them to a team's tool, such as `uske adapt github` for GitHub issues. `uske` knows nothing of the target. French: Adaptateur. |
| delivery cursor | | Per policy and sink, the id of the last event the sink accepted, kept under `cursors/` next to the journals. French: Curseur de livraison. |
| rebuild | | An image rebuilt by the placer from its source, instead of a copy. French: Reconstruction. |
| direct placement | | The outcome of an image accepted as is: the placer copies it. French: Placement direct. |
| remediation required | transformation required | The outcome of an image that could enter only after a rebuild (`remediation-required` in the journal). It says what the image needs, not what was done: `uske` acts on it with a remediation only when every failed critical rule is repairable for the track; otherwise the image is not placed. French: Réparation requise. |
| census | | The count of what is in the registry, which measures the two kinds of bypass, each apart. A stamped image that is older than its policy's journal, or whose journal is absent or unreadable, is *undetermined*: reported, and not counted as a bypass. French: Recensement. |
| derogation | | A track with lighter requirements, chosen in the policy before the judging. The image is judged against that track's playbook, so one that passes is admitted like any other. French: Dérogation. |
| renewal | | A new analysis of an image already placed, by its placed digest, before its verdict is older than readers tolerate, or because a replay could not conclude. Not a replay, which judges the kept report again and keeps its date. French: Renouvellement. |
| exception | derogation by hand | The placement of one image by a person despite its verdict, recorded under the `placed-by-exception` state with its arbitration. The image is *placed*, not *admitted*. French: Exception. |
| arbitration | | The person and the rationale behind a decision taken by hand: placement by exception, abandonment, reopening. French: Arbitrage. |
| `D-nn` | | A decision of the workspace's reference dossier, not of this repository. Cited in the code (`D-23`, `D-30`). |
| `IF-nn` | | An interface of *Context and Scope*. An `IF-nn` cited in the code comes from the reference dossier, and is not the same. |
| `SDR-nnnn` | | An ADR of this repository, numbered by the former `surdesrails` method, frozen under `docs/adr/local/`; the gaps are explained in *Architecture Decisions*. |
| `QS-nn`, `RISK-nn`, `DEBT-nn` | | A quality scenario, a risk, a debt of this document. Stable. |
| ADR | | *Architecture Decision Record*, in Nygard's format (ontrack-engineering ADR-0001); the older SDRs use MADR. |
| JSON Lines | | One JSON object per line: the format of the journal. |
| SBOM, CycloneDX | | The inventory of an image's components; CycloneDX is its format, which the placer signs and the vulnerability tracker receives. |
| `ReadWriteOnce` | | A Kubernetes volume that only one node mounts at a time. |
