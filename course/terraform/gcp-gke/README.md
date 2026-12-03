# GKE lab for networking and deployment strategies

This directory creates **new, isolated** infrastructure with its own local Terraform state for practicing Services, blue/green, canary, A/B and Istio. It does not use the project or state from `clouds/infra/gcp`. Each student uses their own project and credentials. Terraform does not install applications, Istio or monitoring.

## Before you start

- Your own Google Cloud project with billing enabled, quota for GKE, Compute Engine, external IPs and load balancers, and permissions to enable APIs and manage GKE, networking, service accounts and project IAM. The operator also needs the `iam.serviceAccounts.actAs` permission on the node service account. Ask your administrator for appropriate permissions if the project is restricted; do not store service account keys in Git.
- Terraform >= 1.9 and < 2.0, Google Cloud CLI (`gcloud`), `kubectl` and the `gke-gcloud-auth-plugin` component. Consult the Google Cloud CLI installation instructions for your system; on macOS, `brew install --cask google-cloud-sdk` plus `brew install terraform kubectl` works. On Windows, install and run everything **inside WSL** (`wsl --install -d Ubuntu`), using the Linux packages and `export`; do not mix Windows `gcloud`/`kubectl` with a WSL Terraform state or kubeconfig.
- Enable the Kubernetes Engine, Compute Engine, IAM, Cloud Resource Manager and Service Usage APIs in the project (for example, after exporting `GOOGLE_CLOUD_PROJECT`, using `gcloud services enable container.googleapis.com compute.googleapis.com iam.googleapis.com cloudresourcemanager.googleapis.com serviceusage.googleapis.com --project "$GOOGLE_CLOUD_PROJECT"`). This may require additional permissions. Terraform does not disable these APIs when the lab is destroyed.
- The cluster API is public and `cluster_api_allowed_cidrs` defaults to `0.0.0.0/0`, so any IPv4 can reach it; Kubernetes authentication and RBAC are still required. Set your public egress IPv4 as a `/32` CIDR to restrict it, and update the CIDR with Terraform if you change networks or VPNs. This restriction does **not** protect public Services or Ingresses created in the exercises.

### Costs and scope

The Standard cluster is **zonal**: by default it uses `europe-west1-b`, in the `europe-west1` region (Belgium), not an automatically selected or necessarily nearest region. Change **both** variables if you choose another location; check availability, quotas and prices there. The Regular channel selects a currently available GKE version and permits automatic upgrades; it does not pin a version that may become obsolete. Check Istio and exercise version compatibility before installing them.

By default there are 2 to 3 `e2-standard-4` nodes, each with a 50 GiB boot disk. Capacity may not be sufficient for all replicas, Istio sidecars and monitoring at once; adjust `machine_type`, `min_nodes` and `max_nodes` according to quota and requirements. The autoscaler can add nodes and increase costs. This is not a high-availability or production configuration; the endpoint and nodes have public connectivity.

GKE, machines, disks, IPs, load balancers, persistent storage, logs, metrics and traffic can incur charges while they exist, including resources created by Kubernetes. Check actual prices and costs for your region and project, configure budgets and alerts, and review billing: reporting may be delayed and a budget **does not stop** spending. Destroy the lab when finished. Do not assume free credits will cover everything.

## Create the lab

From this directory, set your actual project and authenticate both the CLI and Application Default Credentials (ADC); these are separate credentials. The Google provider does not read the `gcloud config` project, so export `GOOGLE_CLOUD_PROJECT` (or pass `project_id` in `terraform.tfvars`). Follow Google's interactive flow and verify that both identities have access to the project:

```bash
export GOOGLE_CLOUD_PROJECT="my-project-id"   # required unless project_id is set in terraform.tfvars
gcloud config set project "$GOOGLE_CLOUD_PROJECT"   # gcloud ignores GOOGLE_CLOUD_PROJECT
gcloud auth login
gcloud auth application-default login
gcloud services enable container.googleapis.com compute.googleapis.com iam.googleapis.com cloudresourcemanager.googleapis.com serviceusage.googleapis.com --project "$GOOGLE_CLOUD_PROJECT"
```

Create `terraform.tfvars` locally, replacing the project with yours. Do not commit this file to Git:

```hcl
project_id = "my-project-id"
region     = "europe-west1"
zone       = "europe-west1-b"
# cluster_api_allowed_cidrs defaults to ["0.0.0.0/0"]; use ["<your-public-ip>/32"] to restrict the API.
# Optional: cluster_name, cluster_api_allowed_cidrs, machine_type, min_nodes, max_nodes, disk_size_gb
```

`project_id` is optional. When it is omitted or `null`, the Google provider uses `GOOGLE_CLOUD_PROJECT`; it does **not** read the `gcloud config` project. Without the variable, `terraform plan` fails with `project: required field is not set`. The outputs show the resolved value.

The cluster, network, subnet and service account names must be available in your project; change `cluster_name` to avoid collisions. The subnet range is `10.30.0.0/20`, the pod range is `10.31.0.0/16` and the Service range is `10.32.0.0/20`; check that they do not overlap connected networks. A dedicated service account is created for the nodes with the GKE node role; no downloaded keys are used. The infrastructure and its state belong exclusively to this directory.

```bash
terraform init
terraform plan
terraform apply
```

Review the plan and accept only if the project, zone and resources are correct. Creation takes several minutes. Retain `.terraform.lock.hcl` for reproducibility and protect the local state: it may contain sensitive information. Do not delete or share `terraform.tfstate` while resources exist; do not copy it from another lab.

## Isolated kubectl access

The following independent `KUBECONFIG` avoids modifying your usual context. Use an absolute path and keep it in this terminal throughout the exercises and cleanup. `get-credentials` uses the active `gcloud` identity, which must have access to the cluster; the ADC authentication used by Terraform is independent.

```bash
export KUBECONFIG="$PWD/kubeconfig"
gcloud container clusters get-credentials "$(terraform output -raw cluster_name)" \
  --location "$(terraform output -raw zone)" \
  --project "$(terraform output -raw project_id)"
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
