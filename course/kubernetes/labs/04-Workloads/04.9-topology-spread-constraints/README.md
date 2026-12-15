# Topology spread constraints

![Nine replicas spread evenly across three nodes](diagram.svg)

Pod anti-affinity answers "never place two replicas together". That is a useful
but blunt rule: if you have three nodes and nine replicas, strict anti-affinity
runs three Pods and leaves six `Pending`. The constraint cannot express "spread
them as evenly as possible, two or three per node".

Topology spread constraints express exactly that: a maximum difference
(`maxSkew`) between topology domains, enforced or preferred, without a hard
one-Pod-per-domain limit.

| Constraint | Guarantees | Scales past domain count |
|---|---|---|
| Pod anti-affinity (required) | At most one matching Pod per domain | No |
| Topology spread, `DoNotSchedule` | Skew ≤ maxSkew | Yes |
| Topology spread, `ScheduleAnyway` | Best effort | Yes, always schedules |

## How `maxSkew` works

The scheduler counts matching Pods per eligible domain, finds the global
minimum, and only allows a Pod into domains whose count is below
`minimum + maxSkew`. `maxSkew: 1` therefore keeps all eligible domains within
one replica of each other.

Two details matter:

- Only **eligible** domains count: nodes that pass node affinity, taints and
  resource filters. A node that cannot host the Pod does not distort the skew.
- The rule is evaluated when a Pod is scheduled. It is not a continuous
  rebalancer: deleting a Pod does not move the others, and a skewed cluster
  stays skewed until new Pods are scheduled.

## Prerequisites

Three schedulable workers. The control-plane node is tainted and is not counted:

```sh
kind create cluster --name spread-lab --config - <<'EOF'
kind: Cluster
apiVersion: kind.x-k8s.io/v1alpha4
nodes:
  - role: control-plane
  - role: worker
  - role: worker
  - role: worker
EOF
kubectl config use-context kind-spread-lab
kubectl get nodes -L kubernetes.io/hostname,topology.kubernetes.io/zone
```

Create a namespace and work from this directory:

```sh
cd course/kubernetes/labs/04-Workloads/04.9-topology-spread-constraints
kubectl create namespace spread-lab
kubectl config set-context --current --namespace=spread-lab
```

Each scenario uses a different `app` label, so they can coexist. Delete a
scenario before moving on if your laptop is small.

Useful verification commands:

```sh
kubectl get pods -l app=APP -o wide

kubectl get pods -l app=APP \
  -o custom-columns=NODE:.spec.nodeName --no-headers | sort | uniq -c
```

## Scenario A — no constraints

```sh
kubectl apply -f 01-baseline.yaml
kubectl rollout status deployment/spread-baseline
kubectl get pods -l app=spread-baseline \
  -o custom-columns=NODE:.spec.nodeName --no-headers | sort | uniq -c
```

The default scheduler already balances by resource usage, so a typical result is
`3 3 3`. Do not read it as a guarantee: with different resource requests, other
workloads or scoring ties, `4 4 1` or `5 2 2` are possible. Nothing enforces the
distribution.

```sh
kubectl delete -f 01-baseline.yaml
```

## Scenario B — required pod anti-affinity

```sh
kubectl apply -f 02-required-antiaffinity.yaml
kubectl get pods -l app=strict-spread
```

```text
NAME                            READY   STATUS    RESTARTS   AGE
strict-spread-6b7f8c9d4-2qk8z   1/1     Running   0          20s
strict-spread-6b7f8c9d4-7x4lp   1/1     Running   0          20s
strict-spread-6b7f8c9d4-b9n2m   1/1     Running   0          20s
strict-spread-6b7f8c9d4-c5t6v   0/1     Pending   0          20s
... six more Pending
```

Exactly three Pods run, one per worker; the other six are `Pending` with
`didn't satisfy existing pods anti-affinity rules`. Strict anti-affinity caps
the replica count at the number of eligible domains.

```sh
kubectl delete -f 02-required-antiaffinity.yaml
```

## Scenario C — required topology spread

```sh
kubectl apply -f 03-hostname-spread.yaml
kubectl rollout status deployment/topology-spread
kubectl get pods -l app=topology-spread \
  -o custom-columns=NODE:.spec.nodeName --no-headers | sort | uniq -c
```

Expected on three workers:

```text
      3 kind-spread-lab-worker
      3 kind-spread-lab-worker2
      3 kind-spread-lab-worker3
```

Scale to ten and watch the skew stay within one:

```sh
kubectl scale deployment/topology-spread --replicas=10
kubectl get pods -l app=topology-spread \
  -o custom-columns=NODE:.spec.nodeName --no-headers | sort | uniq -c
```

```text
      4 kind-spread-lab-worker
      3 kind-spread-lab-worker2
      3 kind-spread-lab-worker3
```

The node with four Pods is whichever the scheduler picked; only the counts are
predictable. The tenth Pod was admitted because every domain was at the global
minimum of three before scheduling.

The manifest sets `nodeTaintsPolicy: Honor`. With the default `Ignore`, a node
with an untolerated taint still counts as an empty domain. On a Kind cluster the
tainted control-plane node then becomes a zero-Pod domain and blocks the rollout
after one Pod per worker. `Honor` excludes it.

Remove a worker from the eligible set and observe the difference:

```sh
WORKER=$(kubectl get nodes -l '!node-role.kubernetes.io/control-plane' \
  -o jsonpath='{.items[0].metadata.name}')
kubectl cordon "$WORKER"
kubectl delete pod -l app=topology-spread --field-selector spec.nodeName="$WORKER"
kubectl get pods -l app=topology-spread -o wide
```

Pods on the cordoned node are not evicted by cordoning; deleting them forces
rescheduling. With two eligible domains and `maxSkew: 1`, the ten replicas
converge toward `5 5`; the replacement Pods wait until the counts allow them.

```sh
kubectl uncordon "$WORKER"
kubectl scale deployment/topology-spread --replicas=9
kubectl delete -f 03-hostname-spread.yaml
```

### What the fields mean

- `maxSkew`: maximum allowed difference between domains. Must be at least 1.
- `topologyKey`: node label that defines a domain (`kubernetes.io/hostname`,
  `topology.kubernetes.io/zone`, a rack label, a custom pool label).
- `labelSelector`: which Pods are counted. It must match the Pod template labels,
  otherwise the Deployment's own Pods are invisible to the constraint.
- `whenUnsatisfiable`: `DoNotSchedule` (filter) or `ScheduleAnyway` (score).
- `minDomains` (optional): minimum number of eligible domains before the skew is
  enforced. With fewer domains, the scheduler behaves as if the missing domains
  were empty, which prevents concentrating all replicas in one surviving zone.

## Scenario D — soft spread

```sh
kubectl label node "$WORKER" spread=preferred
kubectl apply -f 04-preferred-spread.yaml
kubectl rollout status deployment/soft-spread
kubectl get pods -l app=soft-spread \
  -o custom-columns=NODE:.spec.nodeName --no-headers | sort | uniq -c
```

The `nodeSelector` restricts every Pod to one worker, so the result is
`9 <worker>` even though the skew is nine. `ScheduleAnyway` never blocks a Pod;
it only influences scoring. That is the trade-off: availability of scheduling
over balance.

Remove the artificial conflict to see the preference at work:

```sh
kubectl delete -f 04-preferred-spread.yaml
kubectl label node "$WORKER" spread-
# temporarily edit 04-preferred-spread.yaml and remove the nodeSelector
kubectl apply -f 04-preferred-spread.yaml
kubectl get pods -l app=soft-spread \
  -o custom-columns=NODE:.spec.nodeName --no-headers | sort | uniq -c
```

With no hard requirement the result is usually balanced, but it is a scoring
outcome, not a contract.

```sh
kubectl delete -f 04-preferred-spread.yaml
```

## Scenario E — zones

Managed clusters label nodes with `topology.kubernetes.io/zone`. On Kind there
are no zones; simulate three:

```sh
WORKERS=($(kubectl get nodes -l '!node-role.kubernetes.io/control-plane' \
  -o jsonpath='{.items[*].metadata.name}'))
kubectl label node "${WORKERS[0]}" topology.kubernetes.io/zone=zone-a
kubectl label node "${WORKERS[1]}" topology.kubernetes.io/zone=zone-b
kubectl label node "${WORKERS[2]}" topology.kubernetes.io/zone=zone-c
kubectl get nodes -L topology.kubernetes.io/zone,kubernetes.io/hostname
```

```sh
kubectl apply -f 05-zone-spread.yaml
kubectl rollout status deployment/zone-spread
kubectl get pods -l app=zone-spread \
  -o custom-columns=NODE:.spec.nodeName --no-headers | sort | uniq -c
```

Expected: three Pods per worker, one worker per zone. If you label only two
zones, nine replicas under `maxSkew: 1` settle at `5 4`; the exact counts depend
on eligibility.

Synthetic zone labels demonstrate scheduler behaviour only. They do not create
real failure domains, and a real zone outage would still affect every node that
shares the label.

```sh
kubectl delete -f 05-zone-spread.yaml
```

## Scenario F — combined constraints and `minDomains`

`06-combined-constraints.yaml` is optional and demonstrates:

- a hard zone constraint plus a soft hostname constraint;
- `minDomains: 2`, which keeps Pods `Pending` when fewer than two eligible zones
  exist, instead of packing everything into the single remaining zone;
- `nodeAffinityPolicy: Honor` and `nodeTaintsPolicy: Honor`, which exclude
  nodes rejected by affinity or taints from the domain count;
- `matchLabelKeys: [pod-template-hash]`, which scopes the count to the current
  ReplicaSet so an old and a new rollout do not count against each other.

```sh
kubectl apply -f 06-combined-constraints.yaml
kubectl get pods -l app=advanced-spread
```

Then simulate losing zones: remove the zone label from two workers, leaving one
eligible zone, and delete a Pod so the controller creates a replacement:

```sh
kubectl label node "${WORKERS[1]}" topology.kubernetes.io/zone-
kubectl label node "${WORKERS[2]}" topology.kubernetes.io/zone-
kubectl delete pod -l app=advanced-spread --field-selector spec.nodeName="${WORKERS[0]}"
kubectl get pods -l app=advanced-spread -o wide
kubectl describe pod -l app=advanced-spread | grep -A3 Events
```

Fewer than `minDomains` eligible zones: the replacement stays `Pending` with
`didn't match pod topology spread constraints` (and `missing required label` for
the nodes without a zone) until a second zone is eligible again. Existing Pods
keep running; this is not an eviction mechanism.

Field availability varies by Kubernetes version. Check before applying:

```sh
kubectl explain deployment.spec.template.spec.topologySpreadConstraints
```

```sh
kubectl delete -f 06-combined-constraints.yaml
```

## Failure scenarios

- Nine replicas, strict anti-affinity, three nodes: three run, six `Pending`.
- `labelSelector` that does not match the Pod template: the constraint counts
  zero Pods and has no effect.
- `topologyKey` with no node label: exactly one eligible domain, so `maxSkew`
  cannot be satisfied and hard constraints leave the Pod `Pending`.
- `maxSkew` smaller than the number of replicas per domain already running:
  new Pods wait until the distribution can improve.
- `minDomains` higher than the number of eligible zones during an outage: new
  Pods stay `Pending` by design.
- Cordoning or tainting a worker does not evict existing Pods; only new
  scheduling decisions and recreated Pods are affected.

## Production considerations

- Spread across zones for availability, and across nodes to limit the blast
  radius of a node failure. Two constraints are allowed and common.
- Pair hard zone spread with `minDomains` to avoid collapsing into one zone
  during an outage.
- Soft hostname spread is often enough for large Deployments; hard spreading
  wastes capacity at low replica counts.
- Topology spread counts only matching Pods. With several Deployments per tier,
  use a shared label (for example `app.kubernetes.io/part-of`) or separate
  constraints.
- Understand the interaction with the autoscaler: pending Pods waiting for a
  new domain do not always trigger scale-up.
- Topology spread is not a security control and does not affect network paths.

## Cleanup

```sh
kubectl delete -f . --ignore-not-found
kubectl label node -l '!node-role.kubernetes.io/control-plane' \
  topology.kubernetes.io/zone- spread- || true
kubectl delete namespace spread-lab
```
