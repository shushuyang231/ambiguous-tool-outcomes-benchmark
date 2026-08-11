# Construct grounding and realism audit

Date: **2026-08-11**  
Decision: **PASS WITH AN EXPLICIT SYNTHETIC-REALISM BOUNDARY**

## What was audited

The frozen suite contains 27 public software-engineering contexts crossed with
three simulator topologies, producing 81 templates. The audit distinguishes
three layers that must not be conflated:

1. **Domain grounding:** public documentation supports the object and lifecycle
   vocabulary used by each context.
2. **Mechanism plausibility:** deployed APIs demonstrate status observation,
   stable idempotency keys/client tokens, and reserve--bind workflows.
3. **Experimental implementation:** the paired hidden worlds and C1--C3
   conditions are implemented by our deterministic simulator, not by live
   third-party endpoints.

## Official mechanism exemplars

| Construct | Official documentation | What it supports | What it does not support |
|---|---|---|---|
| Side-effecting create and observable resource | GitHub REST Issues API | Creating and managing an issue is a real software workflow mutation | GitHub is not claimed to expose this study's C2/C3 contracts |
| Ordered lifecycle/status | Kubernetes PersistentVolumes | Resources expose lifecycle phases and read-only status | The simulator's transition graph is not a literal Kubernetes state machine |
| Reserve then link | Kubernetes PV/PVC reservation and binding | A scarce resource can be reserved and bound to a consumer | This does not make all 27 contexts literal reservation APIs |
| Stable idempotency key | Stripe idempotent requests | A client key can make a mutating retry safe after connection failure | Stripe is an external mechanism exemplar, not an evaluated serving cell or task source |
| Client-token idempotency | Amazon EC2 API | Resource-creation retries can be deduplicated by a stable client token | EC2 behavior is not measured by the benchmark |

Primary documentation:

- https://docs.github.com/en/rest/issues/issues
- https://kubernetes.io/docs/concepts/storage/persistent-volumes/
- https://kubernetes.io/docs/concepts/storage/persistent-volumes/#reserving-a-persistentvolume
- https://docs.stripe.com/api/idempotent_requests
- https://docs.aws.amazon.com/ec2/latest/devguide/ec2-api-idempotency.html

## Mechanical result

- 27 unique catalog contexts and 27 matching provenance records;
- 81 generated templates under three topologies;
- every provenance URL uses HTTPS;
- five mechanism exemplars use an explicit official-domain allowlist;
- endpoint replay, production representativeness, and universal affordance
  support are all explicitly false;
- the audit makes zero model calls and zero network requests when rerun.

Machine-readable declaration:
`paper/external_validity_audit_v0_1.json`.

Machine-generated report:
`runs/sqj_v14/external_validity_audit/report.json`.

## Resulting manuscript boundary

The benchmark is realistic at the level of failure structure and interface
mechanism, not at the level of production traffic or endpoint fidelity. The 27
contexts diversify terminology and software workflow objects; they do not form
27 independent empirical domains because all are crossed with the same three
abstract state machines. This reduces, but does not remove, the external-
validity limitation.
