# GKE lab for networking and deployment strategies

This directory creates **new, isolated** infrastructure with its own local Terraform state for practicing Services, blue/green, canary, A/B and Istio. It does not use the project or state from `clouds/infra/gcp`. Each student uses their own project and credentials. Terraform does not install applications, Istio or monitoring.

## Before you start

- Your own Google Cloud project with billing enabled, quota for GKE, Compute Engine, external IPs and load balancers, and permissions to enable APIs and manage GKE, networking, service accounts and project IAM. The operator also needs the `iam.serviceAccounts.actAs` permission on the node service account. Ask your administrator for appropriate permissions if the project is restricted; do not store service account keys in Git.
- Terraform >= 1.9 and < 2.0, Google Cloud CLI (`gcloud`), `kubectl` and the `gke-gcloud-auth-plugin` component. Consult the Google Cloud CLI installation instructions for your system; on macOS, `brew install --cask google-cloud-sdk` plus `brew install terraform kubectl` works. On Windows, install and run everything **inside WSL** (`wsl --install -d Ubuntu`), using the Linux packages and `export`; do not mix Windows `gcloud`/`kubectl` with a WSL Terraform state or kubeconfig.
- The Kubernetes Engine, Compute Engine, IAM, Cloud Resource Manager and Service Usage APIs must be enabled in the project. The standalone command in Create the lab covers this and may require additional permissions; Terraform does not disable these APIs when the lab is destroyed.
- The cluster API is public and `cluster_api_allowed_cidrs` defaults to `0.0.0.0/0`, so any IPv4 can reach it; Kubernetes authentication and RBAC are still required. Set your public egress IPv4 as a `/32` CIDR to restrict it, and update the CIDR with Terraform if you change networks or VPNs. This restriction does **not** protect public Services or Ingresses created in the exercises.

### Costs and scope

The Standard cluster is **zonal**: by default it uses `europe-west1-b`, in the `europe-west1` region (Belgium), not an automatically selected or necessarily nearest region. Change **both** variables if you choose another location; check availability, quotas and prices there. The Regular channel selects a currently available GKE version and permits automatic upgrades; it does not pin a version that may become obsolete. Check Istio and exercise version compatibility before installing them.

By default there are 3 to 4 `e2-medium` nodes in the main pool (use `machine_type = "e2-standard-4"` for Istio or monitoring). An optional second pool of `e2-small` nodes labeled `workload=affinity` is created only when `affinity_pool_nodes` is greater than 0 (default 0). Each node has a 50 GiB boot disk. Capacity may not be sufficient for all replicas, Istio sidecars and monitoring at once; adjust `machine_type`, `min_nodes`, `max_nodes` and `affinity_pool_nodes` according to quota and requirements. The autoscaler can add nodes and increase costs. Changing `machine_type` or `disk_size_gb` replaces the node pool and recreates its nodes. This is not a high-availability or production configuration; the endpoint and nodes have public connectivity.

GKE, machines, disks, IPs, load balancers, persistent storage, logs, metrics and traffic can incur charges while they exist, including resources created by Kubernetes. Check actual prices and costs for your region and project, configure budgets and alerts, and review billing: reporting may be delayed and a budget **does not stop** spending. Destroy the lab when finished. Do not assume free credits will cover everything.

## Create the lab

From this directory, select the project once and authenticate both the CLI and Application Default Credentials (ADC); these are separate credentials. Follow Google's interactive flow and verify that both identities have access to the project:

```bash
gcloud config set project "my-project-id"
gcloud auth login
gcloud auth application-default login
```

Terraform resolves the project automatically: the `project_id` variable, then `GOOGLE_CLOUD_PROJECT`, then the active `gcloud config` project. Override it with `-var project_id=...` or the environment variable when needed; it fails with `no project value set` only if none of the three exists.

Enable the required APIs only if the project does not already have them; this step needs Service Usage permissions and is unnecessary in a project prepared by the instructor:

```bash
gcloud services enable container.googleapis.com compute.googleapis.com iam.googleapis.com cloudresourcemanager.googleapis.com serviceusage.googleapis.com
```

No `terraform.tfvars` is required: every input has a default and the project comes from `GOOGLE_CLOUD_PROJECT`. Override any input with `-var`, for example `-var 'cluster_api_allowed_cidrs=["<your-public-ip>/32"]'` to restrict the API. A `terraform.tfvars` file also works; it is gitignored. Without a project value the plan fails with `project: required field is not set`; the outputs show the resolved value.

The cluster, network, subnet and service account names must be available in your project; change `cluster_name` to avoid collisions. The subnet range is `10.30.0.0/20`, the pod range is `10.31.0.0/16` and the Service range is `10.32.0.0/20`; check that they do not overlap connected networks. A dedicated service account is created for the nodes with the GKE node role; no downloaded keys are used. The infrastructure and its state belong exclusively to this directory.

```bash
terraform init
terraform plan
terraform apply
```

Run one Terraform command at a time: a running `apply` holds the state lock and other invocations fail with `resource temporarily unavailable`. Use the same working directory for apply and destroy, and confirm the plan targets the project returned by `terraform output project_id`.

Review the plan and accept only if the project, zone and resources are correct. Creation takes several minutes. Retain `.terraform.lock.hcl` for reproducibility and protect the local state: it may contain sensitive information. Do not delete or share `terraform.tfstate` while resources exist; do not copy it from another lab.

## If the node pool stays in CREATING

Cluster and node-pool creation normally takes 5–10 minutes. If it is still creating after 15–20 minutes, the operation is retrying a failed node:

```bash
gcloud container operations list --zone europe-west1-b \
  --filter='operationType=CREATE_NODE_POOL' --format='table(name,status)'
gcloud container operations describe OPERATION_ID --zone europe-west1-b
gcloud container clusters describe networking-lab --zone europe-west1-b \
  --format='value(status,statusMessage)'
```

If the operation says `RUNNING` but `statusMessage` and `detail` are empty, GKE is retrying an underlying Compute Engine failure without surfacing it. Check the compute operations, cluster conditions and recent errors:

```bash
gcloud container operations describe OPERATION_ID --zone europe-west1-b \
  --format=json | jq '{status, statusMessage, detail, progress}'
gcloud container clusters describe networking-lab --zone europe-west1-b \
  --format='value(status,statusMessage,conditions)'
gcloud compute operations list --zones europe-west1-b --limit=10 \
  --format='table(name,operationType,status,statusMessage)'
gcloud logging read \
  'protoPayload.serviceName="container.googleapis.com"
   AND protoPayload.methodName:"CreateNodePool"
   AND severity>=ERROR' \
  --freshness=1h --limit=5 \
  --format='table(timestamp,protoPayload.status.message)'
```

Read the operation `statusMessage`; the common causes are:

- `QUOTA_EXCEEDED`: not enough vCPU or IPs in the region. Three `e2-medium` nodes need 6 vCPU (12 with `e2-standard-4`); the optional pool adds 2 vCPU per `e2-small`. Check `gcloud compute regions describe europe-west1 --flatten='quotas[]' --format='table(quotas.metric,quotas.limit,quotas.usage)'` and look at `CPUS` and `E2_CPUS`.
- `ZONE_RESOURCE_POOL_EXHAUSTED`: no capacity for that machine type in the zone. Retry later or ask the instructor before changing region, zone or machine type.
- `PERMISSION_DENIED`: the node service account lacks `roles/container.defaultNodeServiceAccount` or IAM has not propagated yet.
- Exhausted pod or Service ranges in the subnet; the defaults (`/16` and `/20`) are large, but check if you changed them.

Do not start a second `apply` while one is running: it holds the state lock (`resource temporarily unavailable`). Cancel with `Ctrl+C`, fix the reported cause, keep the state and retry. Do not reduce the node count or machine type just for this lab without instructor approval, and do not delete resources created by other students.

## Terraform finished but there are no nodes

Check where you are looking before changing anything:

```bash
terraform output project_id                  # project Terraform used
gcloud config get-value project              # project kubectl/gcloud use
gcloud container clusters describe networking-lab --zone europe-west1-b \
  --format='value(status,currentNodeCount)'
gcloud container node-pools list --cluster networking-lab --zone europe-west1-b
```

- `currentNodeCount` greater than 0 means the nodes exist; if `kubectl get nodes` is empty, refresh credentials (next section) or you are looking at a different project. `project_id` and the gcloud project must match.
- The cluster has `remove_default_node_pool = true`: between cluster creation and the node pool finishing it legitimately has 0 nodes. Wait for `terraform apply` to finish; do not run `kubectl` against a half-created cluster.
- Only `terraform plan` was run, or the apply failed before the node-pool resource. Re-run `terraform apply` and read its output.
- The optional `workload=affinity` pool is not created by default: it needs `-var affinity_pool_nodes=2` in both `plan` and `apply`.
- A pool listed as `RUNNING` can still take a couple of minutes to register Nodes as `Ready`.

## Node pool creation fails

If `terraform apply` errors on `google_container_node_pool`, keep the error text and check the GKE operation; the API message names the cause:

```bash
gcloud container operations list --zone europe-west1-b \
  --filter='operationType=CREATE_NODE_POOL' --format='table(name,status,statusMessage)'
gcloud container node-pools list --cluster networking-lab --zone europe-west1-b
```

Common errors and what to do:

- `QUOTA_EXCEEDED` / `ZONE_RESOURCE_POOL_EXHAUSTED`: the region or zone cannot fit the pool. Do not shrink the lab on your own; report it to the instructor.
- `PERMISSION_DENIED`: the node service account is missing `roles/container.defaultNodeServiceAccount` or the identity lacks `iam.serviceAccounts.actAs`. IAM changes can take a few minutes to propagate; re-run `terraform apply` (it is idempotent) after waiting.
- `ALREADY_EXISTS`: a node pool with that name survived an interrupted apply. Inspect it with `gcloud container node-pools list`; only delete the lab's own leftover after instructor approval, then re-apply. Never delete the Terraform state or use `terraform taint` to work around it.
- `container.googleapis.com` disabled: enable the APIs (see Create the lab) and re-apply.
- Concurrent runs: another `apply`/`plan` holds the state lock; wait or stop it before retrying.

After fixing the cause, run `terraform apply` again. It keeps the already-created network, cluster and service account and retries only the missing pool.

## Isolated kubectl access

The following independent `KUBECONFIG` avoids modifying your usual context. Use an absolute path and keep it in this terminal throughout the exercises and cleanup. `get-credentials` uses the active `gcloud` identity and the project from `gcloud config set project`, which must have access to the cluster; the ADC authentication used by Terraform is independent.

```bash
export KUBECONFIG="$PWD/kubeconfig"
gcloud container clusters get-credentials "$(terraform output -raw cluster_name)" \
  --location "$(terraform output -raw zone)"
kubectl get nodes
kubectl get storageclass
```

If access fails, check the plugin, identity and permissions, and that your current public IP is authorized. Nodes should be `Ready` before continuing.

## Exercises and optional monitoring

Apply the networking exercise manifests separately. On GKE, a `LoadBalancer` Service usually publishes an **IP** in `status.loadBalancer.ingress`, not a hostname: inspect `kubectl get svc -A`. The Ingress-based A/B exercise requires the GKE HTTP controller, NodePort backends, load balancer/IP quota, and working firewall rules and health checks; provisioning can take several minutes. Inspect `kubectl get ingress -A`: test its IP using the `Host` header configured in the manifest, without assuming that the example name has DNS. Exercises documented for EKS or Kind need this adaptation. Istio must be installed separately; canary with HPA requires a working metrics API. Check available capacity before increasing replicas.

Measured on a two-node `e2-standard-4` lab cluster (one run, not a guarantee):

- GKE Ingress: the first load balancer took about 2 minutes to publish an IP. Adding a second host definition took about 3 minutes to reach the URL map, and traffic switched about 2 minutes after the Ingress update, with transient HTTP 502 responses during the cutover. Do not present the Ingress cutover as zero-downtime.
- A newly created `ClusterIP` Service refused connections for a few seconds until endpoints and kube-proxy synced. Retry instead of assuming a broken manifest.
- Native canary with 10 v1 and 1 v2 replicas returned roughly 10% v2 responses; blue/green selector switch was nearly instantaneous inside the cluster.

Workload exercises were also run on the same two-node cluster:

- Deployments (`cats` with 10 replicas and `guestbook` with its Redis Pods) rolled out, and the DaemonSet ran one Pod per node.
- The MySQL StatefulSet bound its `volumeClaimTemplate` PVC to the default `standard-rwo` class (`WaitForFirstConsumer`); the standalone PVC exercise bound when its Pod started. PVC deletion removed both Compute Engine disks.
- Jobs completed and the CronJob created successful Jobs. Legacy images (`ubuntu:trusty`, `redis:3.2`, `ibmcom/guestbook-redis-slave:v2`) pull on amd64.
- `01-cats/02-service.yaml` and the guestbook Service both pin `nodePort: 30080`, which conflicts cluster-wide. Run those exercises separately or change one port.
- The affinity and anti-affinity manifests use `preferredDuringScheduling`, so two nodes produce a 2+1 spread. A third node makes the demonstration clearer; strictly `required` anti-affinity would leave one Pod `Pending` on two nodes.
- The toleration exercise expects a taint: apply `kubectl taint node <node> area=vip:NoExecute`. A `NoExecute` taint evicts Pods that do not tolerate it, and the placeholder node-selector Deployment stays `Pending` until the selector is patched or the taint removed.

### Labeled affinity pool

The optional second pool carries the label `workload=affinity` and is meant for the scheduling lab. It is disabled by default: add `-var affinity_pool_nodes=2` to `plan`/`apply` (and to `destroy`).

```bash
kubectl get nodes -L workload
kubectl get nodes -l workload=affinity
```

Use it with a node selector, for example:

```yaml
nodeSelector:
  workload: affinity
```

For the toleration exercise, taint the labeled nodes and keep the matching toleration in the Deployment:

```bash
kubectl taint nodes -l workload=affinity dedicated=affinity:NoSchedule
```

Remember to remove the taint (`dedicated=affinity:NoSchedule-`) or destroy the cluster. `terraform output affinity_pool_label` prints the selector when the pool exists.

Monitoring is optional, consumes more resources and can create PVCs and load balancers. Check that there is a default StorageClass before installing it. **Do not expose Grafana publicly with example credentials**: some course manifests use `LoadBalancer` and `admin/admin`. Change the credentials and prefer an internal Service with `kubectl port-forward`, or properly restrict access before deployment.

## Mandatory cleanup

Before destroying, remove the Ingresses, `LoadBalancer` Services, applications, Istio and monitoring created during the exercises using their manifests or installation managers. Wait for load balancers and their IPs to disappear; Google Cloud operations are asynchronous. First inspect all namespaces:

```bash
kubectl get ingress,svc -A
kubectl get pvc -A
kubectl get pv
```

Also delete the lab PVCs **only after saving any data you want to keep**, and verify that their PVs and underlying disks have been deleted, or manage them explicitly if their policy is `Retain`. Deleting a PVC may permanently delete its data. Dynamic Kubernetes resources are not in the Terraform state, so `terraform destroy` alone does not guarantee their removal. Check the console for the same project and region for any remaining load balancers, IPs and disks; do not delete resources belonging to others.

Once deletion operations have finished:

```bash
terraform plan -destroy
terraform destroy
```

Review the plan and confirm destruction of this lab's cluster, nodes, network, subnet, service account and IAM grant. Check the project for any remaining billable lab resources, including those created outside Terraform. If something fails, retain the state and retry cleanup after correcting the problem. Once finished, you can delete the local `kubeconfig` and close the terminal or run `unset KUBECONFIG`. Billing may take time to reflect the changes.
