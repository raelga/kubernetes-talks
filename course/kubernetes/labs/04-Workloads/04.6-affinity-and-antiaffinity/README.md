# Scheduling: affinity, anti-affinity, taints and tolerations

By default the scheduler places a Pod on any node with enough resources. That is
fine for a uniform cluster, but real clusters are heterogeneous: some nodes have
GPUs, some are spot instances, some sit in a different availability zone, and
some are reserved for a single platform component.

Scheduling rules let you express those constraints instead of hoping the
scheduler guesses.

| Mechanism | Direction | Strength | Typical reason |
|---|---|---|---|
| Node selector | Attract to labelled nodes | Hard | Simple targeting |
| Node affinity | Attract to labelled nodes | Hard or soft | Hardware, zones, pools |
| Pod affinity | Attract to other Pods | Hard or soft | Locality, latency, cost |
| Pod anti-affinity | Repel from other Pods | Hard or soft | Fault isolation |
| Taint / toleration | Repel from a node | Hard or soft hint | Dedicated infrastructure |
| Topology spread | Balance across domains | Hard or soft | Even distribution |

> Scheduling is not a security boundary. Labels and taints are metadata written
> by whoever manages nodes; they do not authenticate workloads, isolate network
> traffic or protect data. Use RBAC, admission control, NetworkPolicy and
> sandboxing for security.

## Prerequisites

Most exercises need more than one schedulable node. A three-worker Kind cluster
is enough, and it matches the zone examples:

```sh
kind create cluster --name scheduling-lab --config - <<'EOF'
kind: Cluster
apiVersion: kind.x-k8s.io/v1alpha4
nodes:
  - role: control-plane
  - role: worker
  - role: worker
  - role: worker
EOF
kubectl config use-context kind-scheduling-lab
kubectl get nodes -o wide
```

The control-plane node carries `node-role.kubernetes.io/control-plane:NoSchedule`,
so workloads land only on the three workers. On EKS or GKE, use the worker
node group and skip the Kind-specific steps. Every command below assumes the
lab directory:

```sh
cd course/kubernetes/labs/04-Workloads/04.6-affinity-and-antiaffinity
kubectl create namespace scheduling-lab
kubectl config set-context --current --namespace=scheduling-lab
```

Pick one worker for the dedicated-pool exercises and export its name:

```sh
export LAB_WORKER=$(kubectl get nodes -l '!node-role.kubernetes.io/control-plane' \
  -o jsonpath='{.items[0].metadata.name}')
echo "$LAB_WORKER"
```

## How the scheduler decides

The scheduler runs in two phases:

1. **Filtering** removes nodes that cannot run the Pod: not enough CPU or
   memory, port conflicts, volume zone mismatch, `nodeSelector` mismatch,
   required node affinity, required pod affinity/anti-affinity, taints without a
   toleration, and unsatisfiable topology spread constraints. Surviving nodes
   are *feasible*.
2. **Scoring** ranks the feasible nodes: image locality, least-allocated,
   balanced allocation, soft affinity weights and topology spread preferences.
   The highest score wins; ties are broken randomly.

A hard rule that rejects every node leaves the Pod `Pending` with a
`FailedScheduling` event. A soft rule only changes the ranking, so the Pod still
runs somewhere.

## Part 1 — Node selector and node affinity

**Why:** clusters stop being uniform the moment you add a GPU pool, an ARM
pool, or nodes reserved for a database. Node-level rules let a workload request
the hardware or the pool it needs.

### Node selector

`01-node-selector.yaml` uses `nodeSelector: workload=affinity`. It is the
simplest hard filter and has no preferred mode.

```sh
kubectl label node "$LAB_WORKER" workload=affinity
kubectl apply -f 01-node-selector.yaml
kubectl get pods -l app=hostname-node-selector -o wide
```

Both Pods land on `$LAB_WORKER`. Remove the label and force a new scheduling
decision — existing Pods are not evicted:

```sh
kubectl label node "$LAB_WORKER" workload-
kubectl rollout restart deployment/hostname-node-selector
kubectl get pods -l app=hostname-node-selector
kubectl describe pod -l app=hostname-node-selector | grep -A3 Events
```

Expected event:

```text
0/4 nodes are available: 1 node(s) had untolerated taint(s), 3 node(s)
didn't match Pod's node affinity/selector.
```

Restore the label before continuing:

```sh
kubectl label node "$LAB_WORKER" workload=affinity
kubectl rollout restart deployment/hostname-node-selector
```

### Required node affinity

`02-node-affinity.yaml` expresses the same rule with `matchExpressions`, which
supports `In`, `NotIn`, `Exists`, `DoesNotExist`, `Gt` and `Lt`.

```sh
kubectl apply -f 02-node-affinity.yaml
kubectl rollout status deployment/hostname-node-affinity
kubectl get pods -l app=hostname-node-affinity -o wide
```

### Preferred node affinity

`03-preferred-node-affinity.yaml` uses
`preferredDuringSchedulingIgnoredDuringExecution` with `weight: 100`. The
scheduler prefers matching nodes but places the Pod elsewhere when they are not
feasible.

Run it in three states and compare:

```sh
# A. Matching node available
kubectl apply -f 03-preferred-node-affinity.yaml
kubectl get pods -l app=hostname-preferred-node-affinity -o wide

# B. No matching node: remove the label from the pool
kubectl label node "$LAB_WORKER" workload-
kubectl rollout restart deployment/hostname-preferred-node-affinity
kubectl get pods -l app=hostname-preferred-node-affinity -o wide
```

In state B the Pods still run, on any worker with capacity. With the required
rule of `02-node-affinity.yaml` the same change would leave them `Pending`.

Do not expect an exact placement: with three replicas and two preferred nodes,
all three can still share a single node. Preferred affinity does not spread
workloads; that is the job of topology spread constraints
([04.9](../04.9-topology-spread-constraints/README.md)).

```sh
kubectl label node "$LAB_WORKER" workload=affinity
kubectl delete -f 01-node-selector.yaml -f 02-node-affinity.yaml -f 03-preferred-node-affinity.yaml
```

**Production examples:** GPU pools (`nvidia.com/gpu.present=true`), ARM
(`kubernetes.io/arch=arm64`), spot (`karpenter.sh/capacity-type=spot`), or
node pools dedicated to ingress controllers.

## Part 2 — Pod affinity

**Why:** two services that talk constantly benefit from running on the same
node or in the same zone: lower latency, no cross-zone traffic charges. A cache
next to its client is cheaper than a cache two zones away.

`04-pod-affinity.yaml` uses a soft rule with `topologyKey: kubernetes.io/hostname`.
The Pods attract each other, so they coalesce on one node when capacity allows.

```sh
kubectl apply -f 04-pod-affinity.yaml
kubectl rollout status deployment/hostname-affinity
kubectl get pods -l app=hostname-affinity -o wide
```

With no matching Pod yet, the first Pod lands wherever the scheduler decides;
the following ones follow it. The rule matches **Pod labels**, not owners, so it
also works across Deployments — see
[04.7-cross-deployment-affinity](../04.7-cross-deployment-affinity/README.md).

**Production examples:** application next to a local cache, a log sidecar
pattern that prefers the same node as its collector, or latency-sensitive
services pinned to the same zone (`topologyKey: topology.kubernetes.io/zone`).

## Part 3 — Pod anti-affinity

**Why:** if all replicas share a node or a zone, one failure takes the whole
service down. Anti-affinity expresses failure domains.

`05-pod-antiaffinity.yaml` is the soft hostname version: three replicas spread
across workers when possible.

```sh
kubectl apply -f 05-pod-antiaffinity.yaml
kubectl rollout status deployment/hostname-anti-affinity
kubectl get pods -l app=hostname-anti-affinity \
  -o custom-columns=NODE:.spec.nodeName --no-headers | sort | uniq -c
```

`06-zone-antiaffinity.yaml` does the same at zone level. It only has meaning on
clusters whose nodes carry `topology.kubernetes.io/zone` (EKS, GKE, AKS). On
Kind, simulate two zones:

```sh
WORKERS=($(kubectl get nodes -l '!node-role.kubernetes.io/control-plane' \
  -o jsonpath='{.items[*].metadata.name}'))
kubectl label node "${WORKERS[0]}" topology.kubernetes.io/zone=zone-a
kubectl label node "${WORKERS[1]}" topology.kubernetes.io/zone=zone-b
kubectl label node "${WORKERS[2]}" topology.kubernetes.io/zone=zone-a
kubectl apply -f 06-zone-antiaffinity.yaml
kubectl get pods -l app=hostname-zone-antiaffinity \
  -o custom-columns=NODE:.spec.nodeName --no-headers | sort | uniq -c
```

Synthetic zone labels demonstrate scheduler behaviour only; they do not provide
real fault isolation.

`11-required-pod-antiaffinity.yaml` makes the hostname rule mandatory. With
four replicas and three eligible workers, exactly three Pods run and one stays
`Pending`:

```sh
kubectl apply -f 11-required-pod-antiaffinity.yaml
kubectl get pods -l app=hostname-required-antiaffinity -o wide
kubectl describe pod -l app=hostname-required-antiaffinity | grep -A3 Events
```

This is the scaling limitation of strict anti-affinity: the maximum number of
replicas equals the number of eligible topology domains. Topology spread
constraints solve the same problem with `maxSkew` instead of a hard one-Pod-per-
domain rule.

```sh
kubectl delete -f 04-pod-affinity.yaml -f 05-pod-antiaffinity.yaml \
  -f 06-zone-antiaffinity.yaml -f 11-required-pod-antiaffinity.yaml
```

**Production examples:** replicate a stateless API across zones, keep database
replicas in separate racks, or prevent two heavyweight jobs from sharing a node.

## Part 4 — Taints and tolerations

**Why:** node affinity depends on every workload being configured correctly. A
taint works from the node side: it repels every Pod that does not explicitly
opt in. That is how you reserve infrastructure without trusting application
manifests.

- A **taint** is set on a node: `key=value:effect`.
- A **toleration** is set on a Pod and only *permits*; it does not attract.
- `NoSchedule` blocks new Pods; running Pods stay.
- `PreferNoSchedule` is a soft hint: the scheduler avoids the node but uses it
  if there is no better option.
- `NoExecute` evicts running Pods that do not tolerate it.

Common taints added by Kubernetes itself:
`node.kubernetes.io/not-ready:NoExecute`, `node.kubernetes.io/unreachable:NoExecute`,
`node.kubernetes.io/memory-pressure:NoSchedule`,
`node.kubernetes.io/disk-pressure:NoSchedule`,
`node.kubernetes.io/pid-pressure:NoSchedule`,
`node.kubernetes.io/unschedulable:NoSchedule`,
`node-role.kubernetes.io/control-plane:NoSchedule`.

### NoSchedule, Equal

```sh
kubectl label node "$LAB_WORKER" workload=lab-taint --overwrite
kubectl taint node "$LAB_WORKER" area=vip:NoSchedule --overwrite
kubectl apply -f 07-toleration-noschedule.yaml
kubectl get pods -l app=toleration-noschedule -o wide
```

The Pods run on the tainted worker because they tolerate `area=vip:NoSchedule`
and the `nodeSelector` requires that node.

Remove the toleration to see the taint from the other side: the same Pods stay
`Pending`, because the selector points at a node they cannot enter. The
`13-untolerated-noschedule.yaml` manifest is that case prepared in advance:

```sh
kubectl apply -f 13-untolerated-noschedule.yaml
kubectl get pods -l app=toleration-untolerated
kubectl describe pod -l app=toleration-untolerated | grep -A3 Events
kubectl delete -f 13-untolerated-noschedule.yaml
```

### PreferNoSchedule and the Exists operator

`Exists` matches any taint with that key, regardless of value. Remove the
previous taint first, otherwise the `NoSchedule` taint still blocks the Pods.

```sh
kubectl taint node "$LAB_WORKER" area=vip:NoSchedule-
kubectl taint node "$LAB_WORKER" area=lab:PreferNoSchedule
kubectl apply -f 08-toleration-exists.yaml
kubectl get pods -l app=toleration-exists -o wide
```

The hint is weak: if the tainted node is the only one with capacity, a Pod with
the toleration uses it. Without the toleration the scheduler tries elsewhere
first but can still use the node rather than leave the Pod `Pending`.

### NoExecute and tolerationSeconds

`NoExecute` evicts running Pods. `tolerationSeconds` allows a Pod to stay for a
limited time after the taint appears, which is how drains can finish cleanly.

```sh
kubectl delete -f 07-toleration-noschedule.yaml -f 08-toleration-exists.yaml
kubectl apply -f 09-toleration-noexecute.yaml
kubectl get pods -l app=toleration-noexecute -o wide
kubectl taint node "$LAB_WORKER" area=vip:NoExecute --overwrite
kubectl get pods -l app=toleration-noexecute -w
```

Pods without a toleration disappear almost immediately. These survive about 30
seconds and are then evicted. The Deployment recreates them; whether they stay
`Pending` depends on the remaining nodes. Eviction and pending are different
things: Pods go `Pending` only when no node is eligible.

### Dedicated pool: taint plus selector

`10-dedicated-pool.yaml` combines a toleration with a required node selector.
The taint repels everyone else, the toleration lets this workload in, and the
selector ensures it uses the pool instead of drifting elsewhere.

```sh
kubectl apply -f 10-dedicated-pool.yaml
kubectl get pods -l app=dedicated-pool -o wide
```

A Pod with only the toleration could run anywhere; a Pod with only the selector
would be rejected by the taint. Both together define ownership of the pool.

**Production examples:** dedicated GPU nodes, licensed software pools, ingress
controllers isolated from application workloads, or spot nodes reserved for
batch jobs.

### Cleanup

```sh
kubectl delete deployment -l 'app in (toleration-noschedule,toleration-untolerated,toleration-exists,toleration-noexecute,dedicated-pool)'
kubectl taint node "$LAB_WORKER" area=vip:NoExecute- area=lab:PreferNoSchedule- area=vip:NoSchedule- || true
kubectl label node "$LAB_WORKER" workload-
```

Never taint shared infrastructure. Always select a lab worker explicitly and
remove the taint afterwards; a forgotten `NoExecute` can evict other workloads.

## Part 5 — Excluding a pool

`12-node-affinity-avoid-pool.yaml` uses `operator: NotIn` to keep a workload
away from the affinity pool without taints. Removing a label does not evict
running Pods: rules are evaluated at scheduling time, and
`IgnoredDuringExecution` makes that explicit. Delete and recreate the Pods to
observe the new placement.

```sh
kubectl apply -f 12-node-affinity-avoid-pool.yaml
kubectl rollout restart deployment/hostname-avoid-affinity-pool
kubectl get pods -l app=hostname-avoid-affinity-pool -o wide
kubectl delete -f 12-node-affinity-avoid-pool.yaml
```

## Failure scenarios to reproduce

- Required node affinity or `nodeSelector` with no matching node: `Pending`
  with `didn't match Pod's node affinity/selector`.
- Required pod anti-affinity with more replicas than eligible nodes: `Pending`
  with `didn't satisfy existing pods anti-affinity rules`.
- Taint without toleration: `Pending` with `had untolerated taint`.
- NoExecute taint on a node running Pods without toleration: eviction, then
  rescheduling elsewhere if capacity exists.
- Spreading constraints that conflict with capacity: `Pending` until a domain
  has room.

## Production considerations

- Keep hard rules for correctness (hardware, licensing) and soft rules for
  optimisation.
- Every hard rule reduces the feasible node set; combined hard rules can make a
  Deployment unschedulable during an outage or a scale-up.
- DaemonSets tolerate most built-in taints automatically; custom taints need an
  explicit toleration.
- Cluster autoscalers understand node affinity but not arbitrary taints: a
  pending Pod with an unusual toleration may never trigger scale-up.
- Anti-affinity across zones increases network latency and cross-zone traffic
  cost; balance availability against cost.
- Verify with `kubectl describe pod`, `FailedScheduling` events and
  `kubectl get pods -o wide`.

## Cleanup

```sh
kubectl delete -f . --ignore-not-found
kubectl label node "$LAB_WORKER" workload- topology.kubernetes.io/zone- || true
kubectl taint node "$LAB_WORKER" area=vip:NoExecute- area=lab:PreferNoSchedule- area=vip:NoSchedule- || true
kubectl delete namespace scheduling-lab
```
