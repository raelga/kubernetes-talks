# Scheduling: Affinity, Anti-Affinity, Taints & Tolerations

By default the Kubernetes scheduler places Pods on any node with enough resources. These features give you fine-grained control over **where** Pods land:

- **Node selectors / node affinity** — attract Pods to specific nodes.
- **Pod affinity** — co-locate Pods near each other.
- **Pod anti-affinity** — spread Pods apart (for high availability).
- **Taints & tolerations** — repel Pods from nodes unless they explicitly tolerate it.

> A multi-node cluster makes these labs meaningful. See the [top-level README](../README.md) for a 3-node Kind config.

## Part 1 — Node selector

`01-node-selector.yaml` uses `nodeSelector: workload: affinity`, so its Pod only lands on nodes carrying that label.

On GKE, create the labeled pool first (the same `-var` is required when destroying):

```sh
cd course/terraform/gcp-gke
terraform apply -var affinity_pool_nodes=2
```

It creates two `e2-small` nodes with `workload=affinity`. On Kind or another cluster, label a worker manually:

```sh
kubectl label node WORKER_NODE workload=affinity
kubectl get nodes -l workload=affinity -L workload
```

Without a labeled node the Pod stays `Pending`, which is the failure mode this exercise demonstrates:

```sh
kubectl apply -f 01-node-selector.yaml
kubectl get pods -l app=hostname-node-selector
kubectl describe pod -l app=hostname-node-selector | grep -A2 Events
```

```
  Warning  FailedScheduling  5s  default-scheduler  0/3 nodes are available: 3 node(s) didn't match Pod's node affinity/selector.
```

With the label present, the Pod schedules onto that pool:

```sh
kubectl get pods -l app=hostname-node-selector -o=custom-columns=NODE:.spec.nodeName,NAME:.metadata.name
```

Remove the label (`kubectl label node WORKER_NODE workload-`) to watch the Pod stay `Pending` again when it is rescheduled.

### Node affinity

`02-node-affinity.yaml` expresses the same target with node affinity instead of `nodeSelector`:

```yaml
nodeAffinity:
  requiredDuringSchedulingIgnoredDuringExecution:
    nodeSelectorTerms:
      - matchExpressions:
          - key: workload
            operator: In
            values: ["affinity"]
```

Apply it and check where the Pods land:

```sh
kubectl apply -f 02-node-affinity.yaml
kubectl get pods -l app=hostname-node-affinity -o wide
```

The Pods run only on nodes labeled `workload=affinity`; without such a node they stay `Pending`. `matchExpressions` supports `In`, `NotIn`, `Exists` and `DoesNotExist`, and `preferredDuringSchedulingIgnoredDuringExecution` makes the rule soft. Delete the Deployment when finished:

```sh
kubectl delete -f 02-node-affinity.yaml
```

### Preferred node affinity

`03-preferred-node-affinity.yaml` uses `preferredDuringSchedulingIgnoredDuringExecution` instead of a required rule:

```yaml
nodeAffinity:
  preferredDuringSchedulingIgnoredDuringExecution:
    - weight: 100
      preference:
        matchExpressions:
          - key: workload
            operator: In
            values: ["affinity"]
```

The scheduler tries to place the Pods on `workload=affinity` nodes, but they run anywhere if those nodes cannot fit them:

```sh
kubectl apply -f 03-preferred-node-affinity.yaml
kubectl get nodes -L workload
kubectl get pods -l app=hostname-preferred-node-affinity -o wide
```

With three replicas and two affinity nodes, at least one Pod lands on another node; none stays `Pending`. Compare it with the required rule above, which would keep the Pod `Pending` instead of relaxing the placement.

```sh
kubectl delete -f 03-preferred-node-affinity.yaml
```

## Part 2 — Pod affinity and anti-affinity

`04-pod-affinity.yaml` uses **podAffinity** (3 replicas that prefer to sit together) and `05-pod-antiaffinity.yaml` uses **podAntiAffinity** (3 replicas that prefer to spread). Both use `preferredDuringScheduling…` so they are soft preferences, not hard requirements.

```sh
kubectl apply -f 04-pod-affinity.yaml -f 05-pod-antiaffinity.yaml
kubectl rollout status deployment/hostname-affinity
kubectl rollout status deployment/hostname-anti-affinity
```

Look at the distribution:

```sh
kubectl get pod -o=custom-columns=NODE:.spec.nodeName,NAME:.metadata.name --sort-by=.spec.nodeName | grep affinity
```

```
labs-test-worker    hostname-anti-affinity-6b9fb6b989-69l4w
labs-test-worker    hostname-anti-affinity-6b9fb6b989-pfk8m
labs-test-worker2   hostname-affinity-5c679c5877-5hfcf
labs-test-worker2   hostname-affinity-5c679c5877-k8gtw
labs-test-worker2   hostname-affinity-5c679c5877-vdw4t
labs-test-worker2   hostname-anti-affinity-6b9fb6b989-2sgtq
```

The three **affinity** Pods all landed on the same node (co-located), while the **anti-affinity** Pods were spread across the available nodes (2 + 1, since there are only 2 schedulable workers for 3 replicas).

### More scheduling examples

The manifests include comments explaining each rule. Two additional examples:

`07-required-pod-antiaffinity.yaml` uses `requiredDuringSchedulingIgnoredDuringExecution`: no two replicas may share a node, so with fewer nodes than replicas one Pod stays `Pending`. Compare it with the soft rule in `05-pod-antiaffinity.yaml`.

```sh
kubectl apply -f 07-required-pod-antiaffinity.yaml
kubectl get pods -l app=hostname-required-antiaffinity -o wide
```

`08-node-affinity-avoid-pool.yaml` uses `operator: NotIn` to run everywhere except the `workload=affinity` pool, the inverse of the required affinity example:

```sh
kubectl apply -f 08-node-affinity-avoid-pool.yaml
kubectl get pods -l app=hostname-avoid-affinity-pool -o wide
```

```sh
kubectl delete -f 07-required-pod-antiaffinity.yaml -f 08-node-affinity-avoid-pool.yaml
```

## Part 3 — Taints and tolerations

A **taint** marks a node as repelling Pods; a **toleration** lets a Pod ignore that taint. The `NoExecute` effect even **evicts** running Pods that don't tolerate it.

Use the labeled pool created in Part 1 (`-var affinity_pool_nodes=2` or a manually labeled worker). Taint the whole pool:

```sh
kubectl get nodes -l workload=affinity
kubectl taint nodes -l workload=affinity area=vip:NoExecute
```

```
node/gke-networking-lab-networking-lab-affinity-pool-xxxx-yyyy tainted
node/gke-networking-lab-networking-lab-affinity-pool-xxxx-zzzz tainted
```

The Pods that were running there are evicted and rescheduled (or go `Pending` if the other nodes are full):

```sh
kubectl get pods -o wide -l app=hostname-affinity
```

```
NAME                                 READY   STATUS    NODE
hostname-affinity-5c679c5877-855qg   0/1     Pending   <none>
hostname-affinity-5c679c5877-cnbl6   0/1     Pending   <none>
hostname-affinity-5c679c5877-hxq4x   0/1     Pending   <none>
```

Now deploy `06-toleration.yaml`, whose Pods **tolerate** `area=vip:NoExecute` — they are allowed back onto the tainted node:

```sh
kubectl apply -f 06-toleration.yaml
kubectl get pods -l app=hostname-tolerations -o=custom-columns=NODE:.spec.nodeName,NAME:.metadata.name
```

```
NODE                NAME
labs-test-worker2   hostname-tolerations-596699cb6-2zn9s
labs-test-worker2   hostname-tolerations-596699cb6-rl7dn
labs-test-worker    hostname-tolerations-596699cb6-8d9ht
```

The toleration Pods can schedule onto `labs-test-worker2` even though it is tainted.

### Cleanup

```sh
kubectl delete -f .
kubectl taint nodes -l workload=affinity area=vip:NoExecute-
```

## Scheduling rules at a glance

| Method | Direction | Strength | Use case |
|--------|-----------|----------|----------|
| Node selector | Attract to node | Hard | Simple node targeting |
| Node affinity | Attract to node | Hard or soft | Expressive node rules |
| Pod affinity | Attract to pods | Hard or soft | Co-location |
| Pod anti-affinity | Repel from pods | Hard or soft | High availability |
| Taint / toleration | Repel from node | Hard | Dedicated / specialised nodes |
