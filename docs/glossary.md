# Glossary

> The audience is `public` ([`SDR-0019`](adr/SDR-0019-documentation-publique.md)): this glossary
> defines the domain terms, then the identifiers and acronyms that a reader meets in the architecture document ([`architecture/arc42/`](architecture/arc42/)).
> The block names are defined in the *Building Block View* table ([section 5](architecture/arc42/05-building-block-view.md)).

| Term | French | Definition |
|------|--------|------------|
| judge | Juge | The tool that says whether an image can enter: `regis`. It returns a verdict; it places nothing. |
| placer | Placeur | The tool that brings images into the registry, by copy or by rebuild, and attests what it did: `knock`. It judges nothing. |
| policy | Politique | A file in the policy repository: a source to bring into the registry, its destination and its track (the `admission-track` label). The placer reads it to write its plan. |
| track | Régime | The level of requirement of a policy. It names the playbook with which the judge evaluates it: `<playbooks>/<track>.yaml`. |
| playbook | Jeu de règles, *playbook* | The rules that the judge applies, and the tiers they lead to. |
| digest | Empreinte, *digest* | The identifier of an image by its content. A verdict applies to a digest, not to a tag. |
| outcome | Issue | What `uske` makes of a verdict for an image: direct placement, transformation required, quarantine or inconclusive. |
| state | État, `state` | The `state` key of a journal line. A state written by `uske` is an outcome (`direct-placement`, `remediation-required`, `quarantine`, `inconclusive`; `transformation-required`, its former name, is read as `remediation-required`); a person may also write a line by hand with a state of their own, `placed-by-exception` or `abandoned`, which records an arbitration. A reopening is also written by hand, but under the `inconclusive` state (reason `uske/reopened`). A placement line repeats its source's state and adds the `placed` key. |
| tier | Tier | The name that the playbook gives to its verdict; `uske` reduces it to an outcome. |
| quarantine | Quarantaine | The outcome of a refused image: nothing is placed. |
| refusal | Refus | A decision that places nothing: quarantine, or transformation required that `uske` does not remediate. An inconclusive outcome places nothing too, but is not a refusal: nothing is decided. |
| inconclusive | Non concluant, `inconclusive` | The outcome when nothing could be decided: the evaluation did not complete, or the source must be judged again (`uske/no-transit`, `uske/reopened`). Nothing is placed, as for a refusal, but nothing is decided: the image is not refused, and the next screening judges it again. |
| remediation | Réparation, *remediation* | A rebuild ordered by `uske` for a source judged *transformation required* whose failed critical rules are all tagged `curable` in its track's playbook. The remediated image is held in transit and judged before it is placed. |
| transit | Transit | A repository path on the destination registry's host (for example `harbor.example/transit`; in Harbor, a project), where the placer holds a remediated image until it has its own verdict. The workflow names it by its `transit` parameter, an entry of `KNOCK_REGISTRIES`. Consumers must not be able to pull from it. |
| second gate | Seconde porte | The judging of an image held in transit, by its own digest. |
| bypass | Contournement | What is in the registry without having gone through `uske`: the census counts it. |
| screening | Screening | One run of `uske` on a policy: the placer's plan, the judge's verdicts, then the placement of what is accepted. |
| journal | Journal | The results of a policy, append-only: one line per decision. In the cluster, a series of immutable segments under an S3 prefix; elsewhere, one file. |
| rebuild | Reconstruction | An image rebuilt by the placer from its source, instead of a copy. |
| direct placement | Placement direct | The outcome of an image accepted as is: the placer copies it. |
| transformation required | Transformation requise | The outcome of an image that could enter only after a rebuild. It is the judge's verdict, not an action: `uske` acts on it with a remediation only when every failed critical rule is repairable for the track; otherwise the image is not placed. |
| census | Recensement | The count of what is in the registry, which measures the bypass. |
| arbitration | Arbitrage | The person and the rationale behind a decision taken by hand: placement by exception, abandonment, reopening. |
| `D-nn` | — | A decision of the workspace's reference dossier, not of this repository. Cited in the code (`D-23`, `D-30`). |
| `IF-nn` | — | An interface of *Context and Scope*. An `IF-nn` cited in the code comes from the reference dossier, and is not the same. |
| `SDR-nnnn` | — | An ADR of this repository, numbered by the `surdesrails` method; the gaps are explained in *Architecture Decisions*. |
| `QS-nn`, `RISK-nn`, `DEBT-nn` | — | A quality scenario, a risk, a debt of this document. Stable. |
| ADR, MADR | — | *Architecture Decision Record*; MADR is its format, imposed by the method. |
| JSON Lines | — | One JSON object per line: the format of the journal. |
| SBOM, CycloneDX | — | The inventory of an image's components; CycloneDX is its format, which the placer signs and the vulnerability tracker receives. |
| `ReadWriteOnce` | — | A Kubernetes volume that only one node mounts at a time. |
