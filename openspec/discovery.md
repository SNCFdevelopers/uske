# Discovery: uske

> Status: complete
> Created: 2026-09-20 · Last revised: 2026-09-20

> Release plan produced by the discovery skill. Resume or revise it by running the skill again.
> To build: run `/opsx:propose` and ask it for the next unchecked story below.
> One story = one OpenSpec change (proposal ≈ 200 words). One at a time.

## Sources

- 2026-09-20: No PRD. Inputs: the repository's `README.md`, a reading of the code (`uske/`,
  `deploy/`), and three rounds of questions conducted in the `onboarding` change
  (office-hours, then discovery). Answers received on 2026-09-20.

## Scope

`uske` plays a tool that judges an image and a tool that places it together: on a schedule,
for each active policy, it conducts a **screening** and records each decision. It judges
nothing and places nothing.

**Out of scope**: becoming generic glue for other judges or other placers;
any graphical interface.

**Premises held**

- `uske` stays non-generic glue: it knows its two neighbours by their command line.
- The first real user is the author, on a single registry.

**Premise rejected**: "the harm is first that a decision cannot be disputed after
the fact". Answer received: the harm is first **the lack of automation**; today home-made
scripts and integration pipelines, written by each team, mix judging and placing.
Disputability comes next.

## Quality goals

Ordered: in a conflict, the higher rank wins.

1. **Safety**: when in doubt, place nothing. A missing, unreadable or inconclusive verdict
   counts as a refusal to place. *Gives up* freshness: a sound image can wait one more
   screening.
2. **Disputability**: every decision is recorded, never rewritten, and can be found weeks
   later with its rule and reason. *Gives up* a compact journal and any in-place
   correction of a wrong line: we append, we do not cross out.
3. **Operability**: a failed screening can be diagnosed and replayed without damage, by a
   single person. *Gives up* execution speed: the steps stay separate, readable
   and replayable rather than merged.
4. **Thinness**: `uske` neither judges nor places, and does not grow. *Gives up* the convenience of a
   tool that would do everything. Last in rank: when safety requires `uske` to check
   something itself, it grows.

## Personas

### Platform owner (primary)

- **Who**: runs the image registry; they are the one called when an image is missing or
  a doubtful image got through.
- **Goal**: images come in on their own, under declared rules, without them spending
  their days on it.
- **Pain today**: home-made scripts per team, where judging and placing are mixed; nothing
  is scheduled uniformly, nothing can be disputed after the fact.
- **Success looks like**: a screening runs on a schedule without them; nothing doubtful
  comes in; a three-week-old refusal is found and explained in a minute.

### Application team (secondary)

- **Who**: waits for an image in the registry to deliver.
- **Goal**: know why its image did not arrive, and what to do.
- **Pain today**: a refusal is silence; the right person has to be found to explain it.
- **Success looks like**: the reason for the refusal and the rule applied reach it without
  archaeology.

### Security / compliance auditor (secondary)

- **Who**: must prove what was admitted, refused, and under which rule.
- **Goal**: read a journal that is authoritative.
- **Pain today**: no uniform trace; the evidence is rebuilt by hand.
- **Success looks like**: for an image and a date, the journal gives the decision, the
  ruleset and the reason, and it is established that no line was rewritten.

## Journey Map

The platform owner's journey:

```
 Declare ──► Schedule ──► Judge ──► Place ───► Set aside ──► Record ────► Find a ───► Measure
 policy      screening    what's    what's     what's        the          refusal     bypass
                          due       admitted   refused       decision
    │           │           │         │          │            │             │             │
 supported   partial    supported  partial      gap       supported        gap        supported
```

1. **Declare a policy**: policies live in a separate repository, checked out at each
   screening (`uske/policies.py`, `uske list`): supported
2. **Schedule the screening**: the manifests exist (`deploy/base/`), nothing is deployed
   anywhere but the local bench (`deploy/kind/`): partial
3. **Judge what is due**: `prepare`, `pending`, `resolve`, `classify` (`uske/gate.py`,
   `uske/outcomes.py`, `uske/playbooks.py`): supported
4. **Place what is admitted**: `approve` removes the refused operations from the plan; two outcomes
   out of four act: `direct-placement`, and `transformation-required` when the placer
   rebuilds, its output being judged in a transit before it is promoted (`uske/gate.py`):
   supported on the bench, not yet deployed
5. **Set aside what is refused**: the `quarantine` outcome is recorded and does nothing:
   gap
6. **Record the decision**: one line per decision, appended, never rewritten
   (`uske/results.py`, `uske record`): supported
7. **Find and explain a refusal**: no subcommand reads the journal for a
   human; the file has to be opened: gap
8. **Measure the bypass**: `census` (`uske/census.py`): supported

## MoSCoW

### Must

- A scheduled screening that runs for real: automation is what the platform owner lacks
  first (step 2).
- Find and explain a refusal: without it neither the application team nor the auditor has
  anything (step 7).
- The quarantine outcome acts: a refusal that sets nothing aside is not a refusal; safety
  is the rank 1 goal (step 5).

### Should

- The "transformation required" outcome acts: step 4, the second of the three silent outcomes.
- The "inconclusive" outcome acts: replay rather than leave pending; serves operability.

### Could

- A scheduled census, with its recorded summary: the auditor will read it, but `census` can already
  be run by hand.
- A dispute circuit: the application team disputes, a person decides, the decision
  is appended to the journal.

### Won't (this release)

- Generic glue for other judges or placers: premise held, `uske` knows its neighbours.
- Graphical interface: the journal and the command line are enough for three personas who
  read text.

## Stories

Ordered list. One story = one OpenSpec change (proposal ≈ 200 words).
Each story is a thin vertical slice: end to end and demonstrable.

- [ ] 1. `premier-screening-deploye`: a screening runs on a schedule, outside the local bench
  - **Persona served**: platform owner
  - **Journey segment**: 2 (schedule), crossing 3, 4, 6
  - **MoSCoW**: Must
  - **Why this story / why now**: walking skeleton; the first harm is the lack of
    automation, and nothing is deployed anywhere.
  - **Depends on**: nothing
  - **Scope**: in: a deployment overlay for a real target; one policy, one
    registry; direct placement only; the result line written and read back after the first
    run. out: the three other outcomes; several registries.
  - **Relevant code**: `deploy/base/`, `deploy/kind/` (overlay model), `uske/cli.py`,
    `Dockerfile`
  - **Added**: 2026-09-20
  - **Change**: _not yet proposed_

- [ ] 2. `retrouver-un-refus`: for an image, read its decisions, their rule and their reason
  - **Persona served**: application team, auditor
  - **Journey segment**: 7
  - **MoSCoW**: Must
  - **Why this story / why now**: the journal exists and nobody can read it without opening
    the file; disputability is the rank 2 goal.
  - **Depends on**: nothing (clearer after story 1)
  - **Scope**: in: a read subcommand; filter by reference or digest; output
    readable by a human, with date, state, ruleset, reason, report. out: disputing;
    changing the journal.
  - **Relevant code**: `uske/results.py` (`read`, `last_states`, `ResultLine`), `uske/cli.py`
  - **Added**: 2026-09-20
  - **Change**: `decisions` (subcommand `uske decisions`)

- [ ] 3. `issue-quarantaine`: a refused image is set aside, and it is recorded
  - **Persona served**: platform owner, auditor
  - **Journey segment**: 5
  - **MoSCoW**: Must
  - **Why this story / why now**: safety, rank 1; today the outcome is recorded with no effect.
  - **Depends on**: story 1
  - **Scope**: in: what "setting aside" means for an image never placed and
    for an image already placed; the action; its journal line. out: lifting the
    quarantine; disputes.
  - **Relevant code**: `uske/outcomes.py` (`Outcome.QUARANTINE`, `classify`), `uske/gate.py`
    (`approve`), `deploy/base/workflowtemplate.yaml`
  - **Learned from story 4**: a `quarantine` line with reason `uske/rebuild-refused`
    is not a quarantine pronounced by the judge. It closes a source whose
    rebuild was refused, and a copy of that same source may be in service. Setting
    aside must read the reason, not only the state.
  - **Added**: 2026-09-20
  - **Change**: _not yet proposed_

- [x] 4. `issue-transformation`: an image to transform follows its path instead of waiting
  - **Persona served**: platform owner
  - **Journey segment**: 4
  - **MoSCoW**: Should
  - **Why this story / why now**: the second silent outcome; after quarantine, it is the most
    frequent of the non-placements.
  - **Depends on**: story 1
  - **Scope**: in: route the outcome to the rebuild the placer can do;
    record it. out: defining new transformations.
  - **Relevant code**: `uske/outcomes.py` (`Outcome.TRANSFORMATION_REQUIRED`), `uske/gate.py`
  - **Added**: 2026-09-20
  - **Change**: `issue-transformation`: proved on the local bench on 2026-10-10; the manifests
    wait for the first real screening of story 1

- [ ] 5. `issue-non-concluante`: an inconclusive verdict is replayed, placing nothing in the meantime
  - **Persona served**: platform owner
  - **Journey segment**: 3, 4
  - **MoSCoW**: Should
  - **Why this story / why now**: safety (place nothing) and operability (replay without damage).
  - **Depends on**: story 1
  - **Scope**: in: the image stays due at the next screening; a bound on replays; a
    journal line at each attempt. out: alerting someone.
  - **Relevant code**: `uske/outcomes.py` (`Outcome.INCONCLUSIVE`), `uske/results.py`
    (`pending`)
  - **Added**: 2026-09-20
  - **Change**: _not yet proposed_

## Open Questions

- Story 1 is close to the size limit. Candidate cut line: (a) the deployment overlay
  for the real target, (b) the first run and its read-back. To be decided at the proposal.
- What is the "real target" of story 1? None is named so far.
- What does "setting aside" mean for an image already placed by an earlier screening?
- Backlog line in `openspec/config.yaml` (so that `/opsx:propose` reads this file
  on its own): not set, for lack of a requested confirmation; the five-round bound of the framing
  ruled it out.
- Research of existing tools and a second office-hours opinion: not conducted, for the same reason.

## Change Log

- 2026-09-20: Initial plan, conducted in the `onboarding` change. Premise "disputability
  first" rejected in favour of "automation first"; quality goals ordered
  Safety > Disputability > Operability > Thinness; auditor added to the personas; quarantine
  moved up to Must.
