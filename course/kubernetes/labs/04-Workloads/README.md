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

1. **Setup:** Follow [Kind basic cluster creation](../00-Kind/README.md#basic-cluster-creation),
   then confirm the cluster and node:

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

## Scheduling

These exercises need more than one schedulable node. Each lab contains the
manifests, expected output, failure scenarios and cleanup:

| Lab | What it teaches |
|---|---|
| [04.6-affinity-and-antiaffinity](04.6-affinity-and-antiaffinity/) | Node selectors and node affinity, pod affinity and anti-affinity across nodes and zones, taints and tolerations, dedicated pools, and why scheduling is not a security boundary. |
| [04.7-cross-deployment-affinity](04.7-cross-deployment-affinity/) | Pod affinity between two Deployments, pending Pods before the dependency exists, and the difference between scheduling and Service routing. |
| [04.9-topology-spread-constraints](04.9-topology-spread-constraints/) | `maxSkew`, hard and soft spreading, zone placement, `minDomains`, and why strict anti-affinity does not scale. |

The labs also work on EKS and GKE: create the optional `workload=affinity` pool
with `terraform apply -var affinity_pool_nodes=2` in the corresponding Terraform
lab, or label an existing worker.

## Labs

| Lab | Topic | Description |
|-----|-------|-------------|
| [04.1-replicaset](04.1-replicaset/) | ReplicaSet | Keep a fixed number of Pod replicas running. Labels, selectors, and selector overlap. |
| [04.2-deployment](04.2-deployment/) | Deployment | Declarative rollouts on top of ReplicaSets: rolling updates, history, and rollback. |
| [04.3-statefulset](04.3-statefulset/) | StatefulSet | Stable network identity and per-Pod persistent storage for stateful apps (MySQL). |
| [04.4-daemonset](04.4-daemonset/) | DaemonSet | Run exactly one Pod copy on every node. Node-level agents and the Downward API. |
| [04.5-jobs](04.5-jobs/) | Jobs & CronJobs | Run Pods to completion and on a schedule. `completions`, `generateName`, cron syntax. |
| [04.6-affinity-and-antiaffinity](04.6-affinity-and-antiaffinity/) | Scheduling | Node selectors, affinity and anti-affinity, taints and tolerations, dedicated pools. |
| [04.7-cross-deployment-affinity](04.7-cross-deployment-affinity/) | Scheduling | Affinity between two Deployments, pending Pods, scheduling versus Service routing. |
| [04.8-application-bundles](04.8-application-bundles/) | Packaging | Helm, Operators, Kustomize, and the difference between packaging and reconciliation. *(Requires extra tooling.)* |
| [04.9-topology-spread-constraints](04.9-topology-spread-constraints/) | Scheduling | `maxSkew`, hard and soft spreading, zones, `minDomains`. |

## Workload controller cheat sheet

| Controller | Guarantees | Typical use case |
|------------|-----------|------------------|
| **ReplicaSet** | N identical replicas | Building block (managed by Deployments) |
| **Deployment** | N replicas + rollouts/rollback | Stateless apps |
| **StatefulSet** | Stable identity + ordered + per-Pod storage | Databases, clustered apps |
| **DaemonSet** | One Pod per node | Log/metric agents, CNI, storage daemons |
| **Job** | Run to completion | Batch tasks |
| **CronJob** | Scheduled Jobs | Recurring tasks |
