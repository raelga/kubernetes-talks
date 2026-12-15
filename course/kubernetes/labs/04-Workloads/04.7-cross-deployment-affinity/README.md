# Cross-Deployment pod affinity

![Two frontend Pods scheduled next to the cache Pods](diagram.svg)

The previous lab attracted replicas of the **same** Deployment. Real affinity
usually happens between **different** applications: a frontend that wants to sit
next to its cache, or a worker that wants to run in the same zone as its queue.

This exercise uses two Deployments:

- `cache.yaml`: Redis, two replicas, labelled `app: cache`.
- `frontend.yaml`: two replicas with a **required** pod affinity on `app: cache`
  with `topologyKey: kubernetes.io/hostname`.
- `service.yaml`: a ClusterIP Service for the cache, used to discuss the
  difference between scheduling and networking.

The frontend is only a placement demonstration. It sleeps and never connects to
Redis.

## Prerequisites

Three schedulable nodes (the Kind cluster from the
[previous lab](../04.6-affinity-and-antiaffinity/README.md#prerequisites)), and
a namespace:

```sh
kubectl create namespace cross-affinity
kubectl config set-context --current --namespace=cross-affinity
```

## 1. Deploy the frontend first

```sh
kubectl apply -f frontend.yaml
kubectl get pods -l app=frontend
```

Both Pods stay `Pending`:

```text
NAME                        READY   STATUS    RESTARTS   AGE
frontend-7d9c8f7b5d-2xqkz   0/1     Pending   0          12s
frontend-7d9c8f7b5d-9m4vp   0/1     Pending   0          12s
```

## 2. Read the scheduling event

```sh
kubectl describe pod -l app=frontend | grep -A4 Events
```

```text
Warning  FailedScheduling  18s  default-scheduler
0/4 nodes are available: 1 node(s) had untolerated taint
{node-role.kubernetes.io/control-plane: }, 3 node(s) didn't match pod affinity
rules.
```

The message is literal: affinity rules are filters, and no node passed them.

## 3. Deploy the cache

```sh
kubectl apply -f cache.yaml -f service.yaml
kubectl rollout status deployment/cache
kubectl get pods -l app=cache -o wide
```

The pending frontend Pods are retried automatically when cluster state changes.
If they are not scheduled within a few seconds, nudge them:

```sh
kubectl rollout restart deployment/frontend
kubectl rollout status deployment/frontend
```

## 4. Verify co-location

```sh
kubectl get pods -l 'app in (frontend,cache)' \
  -o custom-columns=APP:.metadata.labels.app,NODE:.spec.nodeName --no-headers \
  | sort -k2
```

Every frontend Pod shares a node with at least one cache Pod. With two cache
replicas on two different workers, the frontends can distribute across those two
nodes; affinity requires *a* match in the domain, not a specific Pod.

## 5. Label selectors are independent of ownership

The rule matches `app: cache` Pods whatever created them. Prove it by creating a
standalone Pod with that label on a third worker, then deleting and recreating
the frontends:

```sh
kubectl run cache-standalone --image=redis:7.2-alpine --labels=app=cache \
  --overrides='{"spec":{"nodeName":"'"$(kubectl get nodes -l '!node-role.kubernetes.io/control-plane' -o jsonpath='{.items[2].metadata.name}')"'"}}'
kubectl rollout restart deployment/frontend
kubectl get pods -l 'app in (frontend,cache,cache-standalone)' \
  -o custom-columns=APP:.metadata.labels.app,NODE:.spec.nodeName --no-headers | sort -k2
kubectl delete pod cache-standalone
```

Affinity is about labels on Pods, not about Deployments, ReplicaSets or owners.

## 6. Namespaces and topology domains

By default the selector only matches Pods in the **same namespace**. To match
another namespace, add it explicitly:

```yaml
labelSelector:
  matchLabels:
    app: cache
namespaces:
  - shared-cache
```

`topologyKey` defines the domain: `kubernetes.io/hostname` means "same node";
`topology.kubernetes.io/zone` means "same zone". The key must exist as a node
label, otherwise the rule cannot be evaluated.

## 7. Affinity is evaluated at scheduling time

Affinity does not continuously relocate running Pods. Move the cache away and
the frontends stay where they are:

```sh
kubectl cordon "$(kubectl get pod -l app=cache -o jsonpath='{.items[0].spec.nodeName}')"
kubectl delete pod "$(kubectl get pod -l app=cache -o jsonpath='{.items[0].metadata.name}')"
kubectl get pods -l 'app in (frontend,cache)' -o wide
kubectl uncordon "$(kubectl get nodes -l '!node-role.kubernetes.io/control-plane' -o jsonpath='{.items[0].metadata.name}')"
```

The recreated cache Pod moves; the frontends do not. `IgnoredDuringExecution` in
the rule name states exactly that.

## 8. Change the topology key

Edit `frontend.yaml` and switch `topologyKey` to
`topology.kubernetes.io/zone`. The rule becomes "run in a zone that has a cache
Pod" — a much weaker requirement, and one that needs zone labels. On Kind,
label the workers first:

```sh
WORKERS=($(kubectl get nodes -l '!node-role.kubernetes.io/control-plane' \
  -o jsonpath='{.items[*].metadata.name}'))
kubectl label node "${WORKERS[0]}" topology.kubernetes.io/zone=zone-a
kubectl label node "${WORKERS[1]}" topology.kubernetes.io/zone=zone-b
kubectl label node "${WORKERS[2]}" topology.kubernetes.io/zone=zone-a
kubectl apply -f frontend.yaml
kubectl get pods -l app=frontend \
  -o custom-columns=NODE:.spec.nodeName --no-headers | sort | uniq -c
```

Synthetic zones illustrate the scheduler; they do not create real failure
domains.

## Scheduling is not networking

Affinity decides **where a Pod runs**. A Service decides **where traffic goes**,
and by default it load-balances across every ready endpoint in the cluster, on
any node.

- A frontend co-located with the cache still reaches the Service through its
  ClusterIP; kube-proxy may forward the connection to a cache Pod on another
  node.
- Setting `internalTrafficPolicy: Local` restricts Service endpoints to the
  node of the client. A co-located frontend then talks only to local cache Pods.
- If no cache Pod exists on that node, a `Local` Service has **no endpoints** for
  that client: connections fail. That is why `Local` is used with affinity (or
  DaemonSets), not as a generic optimisation.
- Pod affinity does not guarantee that any traffic reaches the backend at all;
  the application still needs the Service DNS name or IP.

Try it:

```sh
kubectl patch service cache -p '{"spec":{"internalTrafficPolicy":"Local"}}'
kubectl run client --image=busybox:1.37.0 --restart=Never -it --rm -- \
  sh -c 'nslookup cache; nc -zvw2 cache 6379 || echo "no local endpoint"'
```

Run the client on different nodes (`--overrides` with `nodeName`) and compare.

## Failure scenarios

- Frontend before cache: `Pending`, `didn't match pod affinity rules`.
- Required affinity plus zero cache Pods: the frontend never schedules.
- `topologyKey` without a matching node label: no feasible domain, `Pending`.
- Cache in another namespace without `namespaces`: no match, `Pending`.
- Deleting all cache Pods after the frontend runs: frontends keep running
  (ignored during execution), but new replicas cannot schedule.
- `Local` Service with no local endpoint: connection refused, not load
  balancing to a remote node.

## Production considerations

- Prefer required affinity for correctness (data locality, licensing) and soft
  affinity for optimisation; required rules shrink the feasible node set.
- Co-locating cache and client saves cross-node traffic but couples their
  lifecycle capacity: the client cannot scale beyond the nodes that host cache
  Pods.
- Zone affinity reduces cross-zone cost but increases the blast radius of a zone
  failure. Pair it with zone spreading for the client tier.
- Keep selectors narrow. A broad selector such as `app: cache` may match unrelated
  Pods in the same namespace.
- Affinity is not a security control: any Pod can carry the label.

## Cleanup

```sh
kubectl delete -f frontend.yaml -f cache.yaml -f service.yaml
kubectl label node -l '!node-role.kubernetes.io/control-plane' \
  topology.kubernetes.io/zone- topology.kubernetes.io/zone-
kubectl delete namespace cross-affinity
```
