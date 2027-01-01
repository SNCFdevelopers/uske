# Refuse an image without proof in a cluster

`uske` decides and `knock` signs, but neither stops a Pod: the cluster must read the proofs. Here it
does, with Kyverno 1.20 or later and the policy `knock` publishes.

## Apply the policy

1. Install Kyverno. If your registry has a private certificate authority, give it to Kyverno
   (`global.caCertificates.data` in its Helm chart).
2. Copy `knock`'s
   [policy](https://github.com/SNCFdevelopers/knock/blob/main/docs/examples/admission/require-fresh-knock-verdict.yaml),
   and set four things:

   | What | Value |
   | --- | --- |
   | `matchImageReferences` | The registry `knock` places into |
   | The `admission` attestor | The public half of the admission key |
   | The `orchestrator` attestor | The public half of [the re-judgment key](operate.md#sign-the-re-judgments) |
   | `720h` | The age you tolerate, above the one at which you [renew](operate.md#renew-the-verdicts) |

3. Set `validationActions: [Audit]` first, and read the reports. Switch to `[Deny]` when they name
   nothing you need.

**Trust the re-judgment key, for verdicts only.** The policy names it in the check of the verdict, and
never in the check of the admission. Otherwise its holder could admit an image alone.

**Does the cluster pull from a replica?** Its verdicts name the original registry, so the policy refuses
every image. Declare the replica in the `names` variable: the policy shows the expression to add.

## What the cluster answers

| Image | Answer | Message |
| --- | --- | --- |
| Admitted, last verdict `PASSED` | Starts | |
| Unsigned | Refused | `an image carries no signature of the admission key` |
| Placed by exception | Refused | The same: nobody admitted it |
| `PASSED`, no admission signature | Refused | The same: a verdict does not admit |
| Last verdict `FAILED` | Refused | `the last verdict signed on an image is not PASSED` |
| Admitted, then copied to another repository | Refused | `the last verdict signed on an image names another repository` |
| Verdict dated in the future | Refused | `the last verdict signed on an image is dated in the future` |
| Analyzed too long ago | Refused | `an image was analyzed more than 30 days ago` |

The answer is the same for an init container, and for the container `kubectl debug` adds.

## What it does not cover

- **Images from another registry.** They start without any check, even next to an admitted one.
  Restrict the registries with another policy.
- **A tag moved to another admitted image of the same repository.** Deploy by digest to rule it out.
- **Pods already running.** A `FAILED` only refuses the next one.
- **`kube-system` and Kyverno's own namespace**, which its Helm chart leaves out by default.
- **A re-judgment whose key the policy does not name.** With the admission key alone, an image
  judged `FAILED` still starts on its older `PASSED`, until that one is too old. Nothing warns you.

**When Kyverno does not answer, no new Pod starts** in the namespaces it covers, whatever its image:
run several replicas. Stopped cleanly (scaled to zero, or uninstalled), it removes its checks
instead, and everything starts. When the registry does not answer, only the Pods that use it are
refused.

## See it on the bench

```bash
mise run bench:up        # once
mise run bench:kyverno   # installs Kyverno, places its own images, checks every case above but the future date
```

It needs no screening. It exits 1 if a case changes
([`check.sh`](../../deploy/kind/kyverno/check.sh)). `mise run contracts` refreshes its copy of the
policy.
