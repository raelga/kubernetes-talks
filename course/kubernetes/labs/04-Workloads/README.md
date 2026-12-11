# Workloads

Pods and ReplicaSets are the building blocks, but you rarely create them directly. Kubernetes provides higher-level **workload controllers** that manage Pods for you — handling rollouts, scaling, scheduling, and batch execution.

## Prerequisites

- A running Kubernetes cluster (e.g., [Kind](../00-Kind/README.md))
- `kubectl` configured to communicate with the cluster
- Some labs (DaemonSet, affinity/anti-affinity) are more illustrative on a **multi-node** cluster:
  Use the [Kind lab configuration](../00-Kind/README.md#basic-cluster-creation), which also maps NodePorts 30080 and 30081 to localhost ports 8080 and 8081.

## Suggested path

Use a local Kind cluster. The linked exercises contain the manifests and detailed
commands; run their commands from each exercise directory. Stop watches and
port-forwards with `Ctrl+C`.

Isolate the exercises in a new namespace first. The ReplicaSet and Deployment
examples share the broad `app=cats` selector, so a clean namespace keeps their
cleanup from touching other workloads:

```sh
ORIGINAL_NAMESPACE=$(kubectl config view --minify -o jsonpath='{..namespace}')
kubectl create namespace workloads-lab &&
  kubectl config set-context --current --namespace=workloads-lab
```

If the namespace already exists, choose another name and use it in the commands
below.

| Time | Guided path and expected result |
|------|---------------------------------|
| 15 min | **Setup:** Follow [Kind basic cluster creation](../00-Kind/README.md#basic-cluster-creation), then `kubectl cluster-info --context kind-kind` and `kubectl get nodes`. Confirm the node is Ready and the active context is the intended local cluster (`kubectl config current-context`). Docker, Kind and kubectl should already be installed. |
| 25 min | **ReplicaSets:** In [create](../02-ReplicaSets/README.md#1---create-a-replicaset) and [scaling](../02-ReplicaSets/README.md#2---scaling-replicasets), apply `101_simple-rs.yaml`, inspect `kubectl get rs cats-gatet` and scale to 2 and back to 1. Delete one of its Pods and observe a replacement. Explain desired versus current replicas. Delete `rs/cats-gatet` before the probes exercise so selectors do not overlap. Skip the later scaling examples. |
| 25 min | **Probes:** Follow [readiness](../02-ReplicaSets/README.md#readiness-probe) through the working and failing examples, then [failing liveness](../02-ReplicaSets/README.md#liveness-probe-only-failing). The latter manifest requests 12 Pods; after applying it, optionally run `kubectl scale rs/cats-neu --replicas=2` in another terminal to reduce local resource use. Compare a Running but not Ready Pod with a restarting container; use `kubectl describe pod <pod-name>` for events. ReplicaSet template changes affect new Pods only. Finish with the [cleanup](../02-ReplicaSets/README.md#clean-up-1). |
| 10 min | **Break.** |
| 45 min | **Deployment:** Complete [cats](04.2-deployment/01-cats/README.md): apply the Deployment and Service, inspect Deployment → ReplicaSet → Pods, access the app through its NodePort, roll out `03-lia.yaml`, inspect rollout history and undo. Expect the original image after rollback. Use the exercise cleanup. |
| 30 min | **Configuration:** Follow [ConfigMaps](../03-Storage/03.1-ConfigMaps/README.md) through creating the two ConfigMaps and Pod and inspecting the environment and mounted files. Then follow [Secrets from a manifest](../03-Storage/03.2-Secrets/README.md#creating-secrets-from-a-manifest) and the Pod inspection using both `01-secret.yaml` and `03-secret-string.yaml`. Compare configuration and sensitive data: base64 is not encryption; use only the synthetic lab values. Clean up the objects actually created in each exercise. |
| 15 min | **Jobs and CronJobs:** Guided demonstration of [Job with multiple completions](04.5-jobs/README.md#job-with-multiple-completions) and [CronJob](04.5-jobs/README.md#cronjob). Apply `job-5.yaml` and `cronjob.yaml`, inspect `kubectl get jobs` and `kubectl get cronjob hello`; observe a completed Pod and a scheduled Job if time permits. A Job finishes; a CronJob schedules Jobs. Delete the CronJob and Jobs as shown in the exercise. |
| 15 min | **Recap:** Explain reconciliation, readiness versus liveness, Deployment rollback, configuration versus secrets, and Job versus CronJob. Confirm the lab resources were cleaned up; restore the namespace and delete the lab namespace using the commands below. Delete the Kind cluster only if it is no longer needed. |

   ```sh
   kubectl cluster-info --context kind-kind
   kubectl get nodes
   ```

2. **ReplicaSets:** In [create](../02-ReplicaSets/README.md#1---create-a-replicaset)
   and [scaling](../02-ReplicaSets/README.md#2---scaling-replicasets), apply
   `101_simple-rs.yaml`, inspect the ReplicaSet and scale it. Delete one of its
   Pods and watch Kubernetes replace it. Notice the difference between desired
   and current replicas. Delete `rs/cats-gatet` before the probes exercise so the
   selectors do not overlap.

3. **Probes:** Follow [readiness](../02-ReplicaSets/README.md#readiness-probe) and
   [failing liveness](../02-ReplicaSets/README.md#liveness-probe-only-failing).
   The liveness manifest requests many Pods; scale it down to 2 replicas if your
   machine is small:

   ```sh
   kubectl scale rs/cats-neu --replicas=2
   ```

   Compare a Running but not Ready Pod with a restarting container, and use
   `kubectl describe pod` to read the events. Remember that ReplicaSet template
   changes only affect new Pods. Finish with the exercise cleanup.

4. **Deployment:** Complete [cats](04.2-deployment/01-cats/README.md). Apply the
   Deployment and Service, follow Deployment → ReplicaSet → Pods, access the app
   through its NodePort, roll out `03-lia.yaml`, inspect the rollout history and
   undo it. Confirm that the original image is back.

5. **Configuration:** Follow [ConfigMaps](../03-Storage/03.1-ConfigMaps/README.md)
   and [Secrets](../03-Storage/03.2-Secrets/README.md#creating-secrets-from-a-manifest).
   Inspect the environment variables and mounted files. Compare configuration
   with sensitive data: base64 is not encryption, and these values are only for
   the lab. Clean up the objects you create.

6. **Jobs and CronJobs:** Follow [Job with multiple completions](04.5-jobs/README.md#job-with-multiple-completions)
   and [CronJob](04.5-jobs/README.md#cronjob). Apply `job-5.yaml` and
   `cronjob.yaml`, then inspect the results:

   ```sh
   kubectl get jobs
   kubectl get cronjob hello
   ```

   A Job runs to completion; a CronJob creates Jobs on a schedule.

Before moving on, make sure you can explain reconciliation, readiness versus
liveness, Deployment rollback, configuration versus secrets, and Job versus
CronJob. Then clean up the lab resources and restore your namespace.

Restore the original namespace before deleting the isolated one (substitute your chosen namespace if different):

```sh
kubectl config set-context --current --namespace="${ORIGINAL_NAMESPACE:-default}"
kubectl delete namespace workloads-lab
```

### Optional extensions

After the guided path, explore [selectors and Pod adoption](../02-ReplicaSets/README.md#3---selectors-and-pods), [manual rolling updates](../02-ReplicaSets/README.md#5---manual-rolling-update), [ConfigMap live updates](../03-Storage/03.1-ConfigMaps/README.md#update-the-configmap-live-reload), the StatefulSet, DaemonSet and scheduling labs below, or the [recreate](../05-Networking/06-Deployment-Strategies/01-recreate/) and [ramped](../05-Networking/06-Deployment-Strategies/02-ramped/) release strategies. These are not required for the session.

## Scheduling: affinity, anti-affinity, taints and tolerations

These exercises need multiple nodes. The manifests and expected outputs are in [04.6-affinity-and-antiaffinity](04.6-affinity-and-antiaffinity/).

Enable the labeled pool first (the same `-var` is required when destroying).

On GKE:

```sh
cd course/terraform/gcp-gke
terraform apply -var affinity_pool_nodes=2
```

That creates two `e2-small` nodes. On EKS (AWS Academy lab):

```sh
cd course/terraform/aws-academy-eks-managed-cluster
terraform apply -var affinity_pool_nodes=2
```

That creates two `t3.small` nodes. Both are labeled `workload=affinity`. On Kind or another cluster, label a worker instead:

```sh
kubectl label node WORKER_NODE workload=affinity
kubectl get nodes -l workload=affinity -L workload
```

**Node selector** — `01-node-selector.yaml` targets `workload=affinity`. Apply it and confirm the Pod lands on a labeled node; remove the label to watch it stay `Pending`:

```sh
kubectl apply -f 04.6-affinity-and-antiaffinity/01-node-selector.yaml
kubectl get pods -l app=hostname-node-selector -o wide
```

**Pod affinity and anti-affinity** — the two Deployments use soft (`preferred`) rules to co-locate or spread three replicas:

```sh
kubectl apply -f 04.6-affinity-and-antiaffinity/04-pod-affinity.yaml \
  -f 04.6-affinity-and-antiaffinity/05-pod-antiaffinity.yaml
kubectl get pods -o=custom-columns=NODE:.spec.nodeName,NAME:.metadata.name --sort-by=.spec.nodeName
```

**Taints and tolerations** — taint the labeled pool, then apply the Deployment that tolerates it:

```sh
kubectl taint nodes -l workload=affinity area=vip:NoExecute
kubectl apply -f 04.6-affinity-and-antiaffinity/06-toleration.yaml
kubectl get pods -l app=hostname-tolerations -o wide
```

Untaint before cleanup or destroy:

```sh
kubectl taint nodes -l workload=affinity area=vip:NoExecute-
kubectl delete -f 04.6-affinity-and-antiaffinity/
```

Destroy the extra pool with `terraform destroy -var affinity_pool_nodes=2` from the GKE lab directory, or keep it for the next exercise.

## Labs

| Lab | Topic | Description |
|-----|-------|-------------|
| [04.1-replicaset](04.1-replicaset/) | ReplicaSet | Keep a fixed number of Pod replicas running. Labels, selectors, and selector overlap. |
| [04.2-deployment](04.2-deployment/) | Deployment | Declarative rollouts on top of ReplicaSets: rolling updates, history, and rollback. |
| [04.3-statefulset](04.3-statefulset/) | StatefulSet | Stable network identity and per-Pod persistent storage for stateful apps (MySQL). |
| [04.4-daemonset](04.4-daemonset/) | DaemonSet | Run exactly one Pod copy on every node. Node-level agents and the Downward API. |
| [04.5-jobs](04.5-jobs/) | Jobs & CronJobs | Run Pods to completion and on a schedule. `completions`, `generateName`, cron syntax. |
| [04.6-affinity-and-antiaffinity](04.6-affinity-and-antiaffinity/) | Scheduling | Control where Pods land: node selectors, pod affinity/anti-affinity, taints & tolerations. |
| [04.8-application-bundles](04.8-application-bundles/) | Packaging | Bundle apps with Helm, Operators, and Kustomize. *(Requires extra tooling.)* |

## Workload controller cheat sheet

| Controller | Guarantees | Typical use case |
|------------|-----------|------------------|
| **ReplicaSet** | N identical replicas | Building block (managed by Deployments) |
| **Deployment** | N replicas + rollouts/rollback | Stateless apps |
| **StatefulSet** | Stable identity + ordered + per-Pod storage | Databases, clustered apps |
| **DaemonSet** | One Pod per node | Log/metric agents, CNI, storage daemons |
| **Job** | Run to completion | Batch tasks |
| **CronJob** | Scheduled Jobs | Recurring tasks |
