# Introduction and Goals

> State of this document on 2026-10-17: all twelve sections are written, at the **LEAN** level —
> tables rather than diagrams, and nothing the code does not do yet. A section is revised when a
> change moves what it describes.

## Requirements Overview

`uske` runs together a tool that **judges** a container image — the *judge*, `regis` — and a
tool that **places** it in a registry — the *placer*, `knock`. On a schedule, it runs a
*screening* on each active policy of a repository and records each decision. It judges nothing and
places nothing: its workflow has the judge and the placer run, each at its own step, and its
subcommands read what they leave, decide what goes on, and write it down.

### Essential Features

- List the active policies, kept in a separate repository that is checked out at each screening.
- Have the placer write its plan: each import, update or rebuild it is about to perform, with the
  digest of the source.
- Have each digest that still awaits a decision judged, with the playbook that the policy's track
  calls for.
- Classify each verdict into one of four outcomes: direct placement, transformation required,
  quarantine, inconclusive.
- Return the plan to the placer, minus the withheld operations — refused or inconclusive; the
  placer applies only that. A
  source judged *transformation required* only on rules that its track declares repairable stays
  in the plan, with a remediation order.
- Have the placer hold what it builds in a transit, have it judged by its own digest, and return
  to the placer for promotion only what comes out as direct placement.
- Append one line per outcome to a journal. Lines are appended, never rewritten.
- Run a census of the registry: what is in it, minus what was admitted, gives the bypass.
- Send the inventories signed by the placer to the vulnerability tracker, and remove from it what
  has left the registry.

### Business Context

Today, images enter a registry through in-house scripts and CI pipelines, written team by team:
judging and placing are mixed together, nothing is scheduled in a uniform way, and nothing can be
contested after the fact. **The first problem is the lack of automation; contestability comes
second.** `uske` serves the person who runs the registry — images enter on their own, according to
declared rules — and then the people who are subject to a decision or verify one: the team whose
image is refused, and the auditor who must prove what was admitted.

**Out of scope**: becoming generic glue for other judges or other placers; any graphical
interface.

### References

- [`openspec/discovery.md`](../../../openspec/discovery.md) — personas, a journey annotated against
  the code, priorities, stories. This document takes its scope and goals from there, and copies
  nothing beyond them.
- [`README.md`](../../../README.md) — what a screening does, step by step.

## Quality Goals

> Four goals, **ordered**: when they conflict, the higher rank wins. Each one states what it gives
> up — a goal that costs nothing is not a goal. Every architecture decision serves them, in this
> order. Source and order: `openspec/discovery.md`, answers received on 2026-09-20.

| Rank | Goal | Verifiable scenario | Gives up |
|:----:|------|---------------------|----------|
| 1 | **Safety** `#safe` — when in doubt, place nothing | A missing, unreadable or inconclusive verdict places nothing, as a refusal does — but it refuses nothing either: the outcome is `inconclusive`, and the next screening judges the image again. In a screening where the judge does not answer, **zero** operations are returned to the placer for the affected digests. | Freshness: a sound image can wait one more screening. |
| 2 | **Contestability** `#secure` (non-repudiation) — every decision is recorded, never rewritten, and can be found again | A refusal that is three weeks old is found and explained **in one minute** — date, state, playbook, reason; and the history of the journal shows **no** modified or deleted line. | A compact journal, and any in-place correction of a wrong line: you append, you do not cross out. |
| 3 | **Operability** `#operable` — a failed screening can be diagnosed and replayed without damage | **One** person replays an interrupted screening at any step; the replay places nothing twice and loses no result line. | Execution speed: the steps stay separate, readable and replayable rather than merged. |
| 4 | **Thinness** `#flexible` — `uske` neither judges nor places, and does not grow | `uske` contains **no** judging rule and **no** placing action: removing the judge or the placer leaves it with nothing to decide. | The convenience of a tool that would do everything. Last in rank: when safety requires `uske` to check something itself, it grows. |

The measurable scenarios are in *Quality Requirements* (`QS-01` to `QS-07`).

## Stakeholders

| Role/Name | Contact | Expectations |
|-----------|---------|--------------|
| **Platform owner** — runs the registry; main persona | persona; with no real person in the role, the maintainer answers | A screening runs on schedule without them, nothing doubtful gets in, and they understand the sequence of steps well enough to replay a failed screening on their own. |
| **Application team** — waits for an image to ship | persona; the maintainer answers | To know why its image did not arrive: the reason for the refusal and the rule applied, without digging. |
| **Security / compliance auditor** | persona; the maintainer answers | A journal that is authoritative: for an image and a date, the decision, the playbook and the reason; and proof that no line was rewritten. |
| **Author and maintainer** | repository `SNCFdevelopers/uske` | To know where to put code and what may depend on what; to find why a decision was made. First real user, on a single registry. |
| **Agents that write the changes** | the repository's agent context | To read the goals and the decisions in one place, without deducing them from the code. |

**These five roles are the stakeholders of the system, not the readership of this document.**
Three of them are personas: no real person holds them today, and the maintainer answers in their
place. The readership of the documentation is set to `public` by
[`SDR-0019`](../../adr/SDR-0019-documentation-publique.md): the document is read outside the
organisation, and the domain terms — `screening`, `track`, `bypass`, `judge`, `placer` — are
defined in *Glossary*.

**Approval of the quality goals**: the maintainer, who set their order on 2026-09-20.

---

**About arc42**

arc42, the template for documentation of software and system
architecture.

Template Version 9.0-EN. (based upon AsciiDoc version), July 2025

Created, maintained and © by Dr. Peter Hruschka, Dr. Gernot Starke and
contributors. See <https://arc42.org>.
