# Kubernetes on AWS Academy with kOps and Terraform

This lab creates a self-managed kOps cluster with one `t3.large` control plane and three `t3.medium` workers in `us-east-1a`. It uses Calico, public subnets and a public API load balancer. This is not a production or highly available design. Compare it with the [EKS lab](../aws-academy-eks-managed-cluster/README.md).

> **Security warning:** By default, the Kubernetes API and SSH are reachable from `0.0.0.0/0`, the entire internet. Set `TF_VAR_admin_cidr` to your public IPv4 address with `/32` (or another restricted IPv4 CIDR) before applying, whenever possible. Authentication and keys are still required; open network access substantially increases exposure.

> **Cleanup warning:** An earlier Academy test could not complete kOps deletion because an explicit IAM denial blocked discovery of an unrelated role. The guarded cleanup below is an alternative, not a guarantee of Academy permissions or complete discovery. An instructor must review its inventory and establish an authorized cleanup path before deploying.

## Prerequisites and costs

Use an instructor-approved AWS Academy lab with active credentials, Terraform >= 1.5, AWS CLI, kOps CLI and kubectl. The lab must provide `LabRole`, `LabInstanceProfile` and the `vockey` key pair; its downloaded private key is needed for SSH. Check its time and budget limits, AWS permissions, quotas, connectivity and allowed regions. Terraform automatically reads your account ID and the existing public key, and generates unique cluster, bucket and worker-profile names. It does not modify `LabRole` or `LabInstanceProfile`.

Resources incur costs, including EC2, volumes, networking, the load balancer and S3. Billing can be delayed; budgets do not automatically stop spending. Allow time for cleanup. The kOps provider embeds kOps 1.36.2 and requests Kubernetes 1.36.3. Terraform's kOps plan does not itemize every AWS resource: the updater invokes kOps to create the infrastructure.

Both Terraform roots use local state and must remain together. Terraform state, kOps state, kubeconfig and plans can contain sensitive material: keep them private and never commit or share them. Do not run simultaneous applies against the same state. Retain the state and credentials until cleanup is verified.

For Linux, install the matching [official kOps release](https://kops.sigs.k8s.io/getting_started/install/) (the provider embeds 1.36.2):

```sh
case "$(uname -m)" in
  x86_64) KOPS_ARCH=amd64 ;;
  aarch64|arm64) KOPS_ARCH=arm64 ;;
  *) echo "Unsupported architecture" >&2; exit 1 ;;
esac
curl -fL -o kops "https://github.com/kubernetes/kops/releases/download/v1.36.2/kops-linux-${KOPS_ARCH}"
chmod +x kops
sudo install -m 0755 kops /usr/local/bin/kops
```

On macOS, install kOps with [Homebrew](https://brew.sh/):

```sh
brew install kops
kops version
```

Homebrew may install a newer version than the provider's embedded kOps 1.36.2.

Optionally restrict API and SSH to your current public IPv4 address before deploying:

```sh
PUBLIC_IPV4="$(curl -4fsS https://checkip.amazonaws.com)" && export TF_VAR_admin_cidr="${PUBLIC_IPV4}/32"
```

If your address or VPN changes, update the CIDR and apply again. Without this optional setting, the default is open to the internet.

## Deploy

Log in to the assigned Academy account and make its temporary credentials available to the AWS CLI and Terraform. Confirm the account and region before deploying:

```sh
export AWS_REGION=us-east-1 AWS_DEFAULT_REGION=us-east-1
aws sts get-caller-identity
# Optionally set TF_VAR_admin_cidr as described above.
```

### 1. Bootstrap

Bootstrap creates the dedicated worker instance profile and the versioned, private kOps state bucket. The bucket is managed through CloudFormation to avoid an S3 read denied by the observed Academy policy. Review the plan before applying:

```sh
terraform -chdir=bootstrap init
terraform -chdir=bootstrap plan
terraform -chdir=bootstrap apply
```

### 2. Cluster

The cluster stack reads the bootstrap outputs from its local Terraform state. It is separate because kOps needs the bucket and instance profile to exist before it can configure and create the cluster. Keep both state files together, and destroy the cluster before the bootstrap resources.

```sh
terraform -chdir=cluster init
terraform -chdir=cluster plan
terraform -chdir=cluster apply
```

Review the plan. The updater creates the cluster and validates it; allow at least 15 minutes. A failed apply can leave billable resources: retain both states and investigate the exact error.

The provider cannot reliably read back the initial SSH key and also returns generated defaults and CA material as configuration changes. The cluster resource ignores those fields, including the two etcd-manager blocks, to avoid repeated updates and removal of generated values. Changes to the `vockey` key or ignored fields are therefore not applied automatically; plan a new cluster or use an instructor-approved rotation procedure.

## Inspect

```sh
export KOPS_STATE_STORE="$(terraform -chdir=bootstrap output -raw state_store)"
export CLUSTER_NAME="$(terraform -chdir=bootstrap output -raw cluster_name)"
export KUBECONFIG="$(mktemp)"
kops export kubeconfig "$CLUSTER_NAME" --admin=1h
kops validate cluster "$CLUSTER_NAME" --wait 15m
kubectl get nodes -o wide
kubectl get pods -A
```

Use the isolated kubeconfig rather than overwriting your default context. Changes must be made in Terraform, reviewed and applied; do not run kOps updates in parallel.

## Cleanup

Cleanup permanently destroys the cluster and application data, including PVC and etcd volumes. Back up anything needed first. Costs can continue during a partial cleanup and billing can lag. Do not run applies or Kubernetes controllers concurrently with cleanup.

The normal `terraform -chdir=cluster destroy` invokes kOps resource discovery from the `kops_cluster` delete handler. In the pinned provider's kOps 1.36.2, discovery lists all IAM roles and calls `GetRole` on each before checking its ownership tags. An Academy explicit `AccessDenied` on even an unrelated role can therefore abort deletion. The updater's `apply.lifecycle_overrides` do not control this delete path; unregistering the cluster or removing it from Terraform state would leave cloud resources behind and is not cleanup. A self-service Terraform destroy is not established for that policy: the Academy administrator must provide a permitted cleanup path or the instructor must arrange one before deployment.

`cleanup.py` instead reads both the bootstrap Terraform outputs and the active AWS identity, requires an exact account match, and fixes the region to `us-east-1`. It inventories the exact cluster's owned tags and VPC, including randomly named classic and v2 Kubernetes Service load balancers; it does not depend on a working Kubernetes API. Foreign or ambiguously owned VPC dependencies stop it. It never deletes `LabRole`, `LabInstanceProfile`, or `vockey`.

Use Python 3, AWS CLI and initialized Terraform roots with their original local states and authorized credentials. The caller needs permission to list and delete the relevant cluster resources; missing permissions cause an error, not success. Academy policies may deny these actions. Do not work around a denial by widening scope or deleting shared roles.

From this directory, review the **read-only default** inventory first:

```sh
python3 cleanup.py
```

**The destructive path has not yet been tested end-to-end. Do not rely on it until it has been validated in your Academy account.** After checking the account, cluster, region, inventory, backups and authorization, the intended destructive run is:

```sh
python3 cleanup.py --execute
```

Type the exact displayed cluster name to authorize deletion. Before the first deletion, the script rejects unsupported tagged resource types, NAT gateways, conflicting ownership, unverified network interfaces, unexpectedly tagged `vockey`, associated cluster-tagged elastic IPs, and volumes attached outside the cluster. Untagged managed ELB interfaces must match an owned load balancer's identity, VPC, subnet and security groups; they are not deleted directly. It repeats inventory after confirmation. A later API failure, timeout or resource change can still leave a partial cleanup; do not assume completion. The tagging API and service inventories cannot prove discovery of every resource.

The script deliberately preserves tagged launch templates, key pairs, elastic IPs and SQS queues: tags do not establish exclusive use. It also preserves the exact cluster-named kOps EventBridge rules `InstanceStateChange`, `ASGLifecycle`, `InstanceScheduledChange` and `SpotInterruption` and their targets. Such resources do not by themselves prevent deletion of independently verified cluster resources, but the script reports partial cleanup and exits with an error if they remain. It also preserves the DHCP options set, both Terraform states, the kOps state bucket and all its object versions, the bootstrap stack and worker profile. Other unsupported resources block deletion and require independent investigation. Independently verify all cluster resources, including untagged resources and these preserved resources, then reconcile them and the states through an authorized cleanup procedure. Do not remove state while any dependent resources remain.

Finally verify the cluster resources, dedicated worker profile, CloudFormation stack, DHCP options and bucket are gone, and the shared role and profile remain. Recheck costs, including after a delay. Securely dispose of the isolated kubeconfig and retain or dispose of local state as required by the lab. Stop and escalate on ambiguity.

## Experimental: kOps Terraform target

This is a **separate, experimental** self-service workflow, not a replacement for the provider workflow above. Do not run both workflows against the same bootstrap or cluster, and do not run applies or cleanup concurrently. It uses the same Academy prerequisites, costs and security warnings described above. An instructor must establish an authorized cleanup path before deployment; Academy permissions vary and neither deployment nor complete cleanup is guaranteed.

A live Academy experiment with kOps CLI 1.37.0, Kubernetes 1.36.3 and Ubuntu image `ubuntu-noble-24.04-amd64-server-20261120` validated one control plane and three `t3.medium` workers, an EBS CSI-backed PVC and an externally reachable classic Service load balancer. The first cleanup attempt hit a race when the Service security group disappeared during deletion; after correcting that race, retrying the retained cleanup journal and state completed teardown. Direct AWS checks confirmed removal of the tested infrastructure and preservation of the shared Academy resources. This is one account and workload, not a guarantee of other permissions, resource configurations or uninterrupted cleanup. Treat failures as potentially billable partial deployments, retain all state and escalate rather than assuming cleanup succeeded.

A separate live test simulated an unavailable Kubernetes readiness endpoint on a cluster with one control plane, three workers, an attached EBS CSI PVC and a classic Service load balancer. AWS-only recovery recorded their identities and, after retries, completed generated Terraform and bootstrap destruction. The first attempt exposed an empty AWS CLI response bug that was fixed; a later attempt stopped on a transient node network interface that disappeared before retry. Direct AWS checks found no remaining tested VPC, active instances, PVC or etcd volumes, load balancers, target groups, security groups, DHCP options, worker profile, stack or bucket, and confirmed the shared Academy resources remained. This test does not establish uninterrupted cleanup or cover all possible resource types and Academy policies.

The workflow bootstraps the dedicated versioned state bucket and worker instance profile, then uses kOps to generate a separate Terraform configuration. It applies the internet gateway first, the API load balancer second, regenerates the configuration to discover node bootstrap information, and applies the remaining resources. Generated configuration, local Terraform state and backups, kOps state, plans and kubeconfig are sensitive; keep them private, never commit them, and preserve them and valid credentials until cleanup is independently verified.

Before deploying, confirm the active AWS account and region against the assigned Academy lab, and review the cluster name, bucket and profile in the bootstrap outputs. The dedicated worker profile uses the existing `LabRole`; the shared `LabRole`, `LabInstanceProfile` and `vockey` are not cluster-owned and must not be deleted. Confirm ownership of resources before any manual action.

From this directory, install Python 3, AWS CLI, Terraform >= 1.5, **kOps CLI 1.37.0** and kubectl. The provider installation example above pins kOps 1.36.2 and is not the version required for this target workflow; obtain 1.37.0 from the [official releases](https://github.com/kubernetes/kops/releases/tag/v1.37.0) and check `kops version`. Make the assigned Academy temporary credentials available, and confirm the account ID with `aws sts get-caller-identity`. The lab must provide `vockey`, `LabRole` and `LabInstanceProfile`. Choose an IPv4 CIDR that restricts API and SSH access to your public address or approved network. Replace the example account ID and CIDR below with the verified values:

```sh
export AWS_REGION=us-east-1 AWS_DEFAULT_REGION=us-east-1
aws sts get-caller-identity
python3 target.py create --account-id 123456789012 --admin-cidr 203.0.113.10/32
python3 target.py apply --account-id 123456789012
```

`create` bootstraps and registers the cluster specification; it asks you to type the displayed account ID. `apply` performs the staged generation and Terraform applies and asks for the displayed cluster name. After exporting the isolated kubeconfig, it runs kOps validation with a 15-minute wait; a validation failure retains state for investigation. If retrying `create`, use the same `--admin-cidr`. The workflow keeps its bootstrap, generated configuration and Terraform state, cluster specification, metadata and kubeconfig under the private `.target/` directory. Do not mix it with the provider's `bootstrap/` and `cluster/` states, delete it during a retry, or commit it. The kubeconfig is isolated and does not change your default kubeconfig:

```sh
export KUBECONFIG="$PWD/.target/kubeconfig"
kubectl get nodes -o wide
kubectl get pods -A
```

Deploy only approved workloads and back up PVC data before cleanup. Stop workload changes, then use the destroy command below so its cleanup can inventory Services and their associated resources before deleting them. Independently check that Service load balancers and persistent volumes are actually removed; PVC deletion can permanently destroy data.

After confirming the account, ownership, backups and authorization, run the intended cleanup and type the exact displayed cluster name when prompted:

```sh
python3 target.py destroy --account-id 123456789012
```

For an applied cluster, the command normally cleans Kubernetes workloads before generated Terraform destroy. If the API or kubeconfig export is unavailable, it instead inventories AWS and records the recovery scope in `.target/cleanup-journal.json` before changing anything. It verifies the account, cluster-tagged VPC, Terraform-managed dependencies, ASGs and instances, and workload identities; scales verified node ASGs to zero and waits for termination; re-inventories; then deletes verified Service load balancers, target groups, security groups and detached PVC volumes. It retains managed ELB interface identities while AWS releases them. A retry resumes from the journal; keep the entire private `.target/` directory, including generated configuration and Terraform state.

AWS-only recovery destroys identified workload volumes regardless of Kubernetes PV reclaim policy, which cannot be inspected when the API is unavailable. **Back up PVC data first.** Stop all external workload changes and controllers before cleanup. Missing or conflicting ownership tags, orphaned resources without recorded identities, unexpected VPC dependencies, missing permissions or Terraform state needed to prove ownership stop recovery rather than authorize broader deletion. Newly discovered load balancers need a Service identity tag, or for classic ELBs a Kubernetes-generated name and matching Service-specific security-group identity; workload volumes need complete PVC identity tags. Resources lacking those proofs need instructor investigation. An interrupted apply before a VPC exists is handled only when the scoped AWS inventory shows no residual tagged infrastructure; otherwise it stops. An interrupted AWS creation that Terraform did not record can also require investigation. This recovery path has not been live-tested; the healthy-cluster experiment above does not validate it.

Recovery requires the original PVC identities recorded in the cleanup journal.
An older AWS-only journal that contains volume IDs without those identities
stops rather than deleting the volumes; retain the journal and investigate.

After workload cleanup the command destroys the generated Terraform infrastructure, checks the recorded cluster scope directly in AWS, empties the verified dedicated bucket including versions and delete markers, and finally destroys bootstrap. The post-destroy check covers recorded and identifiable resource types, not every possible AWS resource. A create-only destroy requires `.target/generated` to be absent and checks AWS without using Kubernetes. Only after the cluster is gone may the dedicated bucket be emptied and bootstrap destroyed. Never empty a bucket or destroy a profile until its identity, account and exclusive ownership are confirmed. If permissions, ownership, discovery or deletion are uncertain, stop and ask the instructor; do not broaden deletion scope or remove Terraform state to bypass a failure.

After any error or interruption, inspect the error and remaining resources, keep the generated files and states, restore valid credentials if needed, and retry the appropriate workflow step only after resolving the cause. A retry is not proof of complete cleanup. Independently check cluster resources, dynamically provisioned load balancers, security groups and volumes, the dedicated profile, CloudFormation stack and all bucket versions; verify the shared resources remain, then recheck costs after billing catches up.
