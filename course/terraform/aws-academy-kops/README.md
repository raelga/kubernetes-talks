# Kubernetes on AWS Academy with kOps and Terraform

Compare a self-managed Kubernetes control plane with the managed control plane in the [EKS lab](../aws-academy-eks-managed-cluster/README.md). This exercise declares a dedicated S3 state bucket and worker instance profile with the AWS Terraform provider, and a real kOps cluster, two instance groups and an updater with the community [Terraform kOps provider](https://registry.terraform.io/providers/terraform-kops/kops/1.36.2/docs). It requests one `t3.large` control plane and three `t3.medium` workers in `us-east-1a`; it is not EKS, highly available or production-ready.

> **Cleanup warning:** an earlier kOps 1.37 direct-mode Academy test created a working cluster, but `kops delete cluster` failed because the Academy identity was explicitly denied `iam:GetRole` on an unrelated role during discovery. The kOps Terraform provider also uses kOps for cloud resource deletion; Terraform does **not** eliminate that denial. This Terraform configuration and its cleanup have not been tested in the Academy account. Do not run it as a student exercise until an instructor has established an authorized complete cleanup path. Never point it at the existing test cluster or its state bucket.

## Prerequisites and cost

- An instructor-approved Academy account with temporary credentials, enough time and budget, Terraform >= 1.5, AWS CLI, kOps CLI compatible with the cluster and kubectl. The pinned kOps provider 1.36.2 embeds kOps 1.36.2; its behavior and Kubernetes 1.36.3 must be validated in the assigned account. The previous working test used kOps 1.37, not this provider.
- Permissions to create and delete the dedicated bucket, versioning and public access block, create and delete an instance profile, attach/pass `LabRole`, and create and delete kOps' EC2, network, load balancer, volume and other resources. The existing `LabInstanceProfile` must contain `LabRole`. Do not modify the existing profile or role. Confirm limits, including volume size and quotas, in your lab.
- Access to the internet, an existing SSH public key, and a restricted authorized public IPv4 CIDR for the API and SSH. An IP or VPN change requires updating the CIDR and applying the change.
- EC2, disks, networking, the API load balancer and S3 can incur costs. Billing can be delayed; budgets do not automatically stop spending. Allow time for cleanup before credentials expire.

Both Terraform roots use **local state**. Terraform state, kOps state, kubeconfig and plans can contain sensitive material: keep them private, retain them until cleanup is complete, and never commit or share them. The bucket is versioned and blocks public access. Use separate dedicated names and state directories for each cluster; do not import or reuse another cluster or bucket. Do not run simultaneous applies against the same state.

## 1. Verify and bootstrap

Run from this directory. Check the actual account and role, and confirm the profile contains `LabRole`:

```sh
export AWS_REGION=us-east-1
export AWS_DEFAULT_REGION=us-east-1
aws sts get-caller-identity
aws iam get-instance-profile --instance-profile-name LabInstanceProfile \
  --query 'InstanceProfile.[Arn,Roles[].RoleName]' --output json
```

Set the expected account ID to the account you just verified; the AWS provider checks it. Replace every example, use a globally unique bucket and worker profile name, and choose a new cluster name ending in `.k8s.local`. Set the public key path and a real restricted CIDR such as your public address with `/32`.

```sh
export TF_VAR_account_id=replace-with-account-id
export TF_VAR_bucket_name=replace-with-unique-new-bucket
export TF_VAR_node_profile_name=replace-with-unique-new-profile
export TF_VAR_cluster_name=replace-with-unique-name.k8s.local
export TF_VAR_admin_cidr=replace-with-authorized-public-ip/32
export TF_VAR_ssh_public_key_path="$HOME/.ssh/id_ed25519.pub"
test -r "$TF_VAR_ssh_public_key_path"
terraform -chdir=bootstrap init
terraform -chdir=bootstrap plan
terraform -chdir=bootstrap apply
```

Review the plan before applying: it must create only the dedicated bucket, its settings and the dedicated profile attached to `LabRole`. The bucket is deliberately not force-emptied. If creation fails, stop; do not substitute an existing bucket. Retain the bootstrap state, account, names and credentials needed for recovery.

## 2. Declare and apply the cluster

Pass the bootstrap outputs to the independent cluster root:

```sh
export TF_VAR_state_store="$(terraform -chdir=bootstrap output -raw state_store)"
export TF_VAR_control_profile_arn="$(terraform -chdir=bootstrap output -raw control_profile_arn)"
export TF_VAR_worker_profile_arn="$(terraform -chdir=bootstrap output -raw worker_profile_arn)"
terraform -chdir=cluster init
terraform -chdir=cluster plan
terraform -chdir=cluster apply
```

Review all variables and the plan before applying. The cluster uses Calico, public subnets, DNS-free `.k8s.local` discovery, a public API load balancer restricted to the specified CIDR, and 20 GiB root volumes. Each group uses a distinct existing instance profile; the updater passes IAM lifecycle overrides so kOps does not manage Academy roles or profiles. kOps applies cloud resources and validates the cluster; allow at least 15 minutes. Terraform's plan shows kOps resources, **not an itemized AWS infrastructure plan**: the provider's updater invokes kOps directly and the individual EC2/network resources are not Terraform AWS resources. Permissions, provider compatibility and the lifecycle overrides require instructor validation; stop on errors rather than assuming a retry is safe.

For changes, edit the Terraform configuration, review a new plan and apply. The updater tracks cluster and instance-group revisions and can perform rolling updates. Do not run `kops update --yes` alongside Terraform or edit the kOps specifications independently: Terraform owns the desired state. A failed apply may already have created billable resources; preserve both states and investigate the exact failure.

## 3. Inspect

Use an isolated kubeconfig so the default context is not overwritten. The kOps CLI needs the same state store and cluster name:

```sh
export KOPS_STATE_STORE="$TF_VAR_state_store"
export KUBECONFIG="$(mktemp)"
kops export kubeconfig "$TF_VAR_cluster_name" --admin=1h
kops validate cluster "$TF_VAR_cluster_name" --wait 15m
kubectl get nodes -o wide
kubectl get pods -A
```

Identify the control plane and workers and compare the operational responsibilities with EKS. The API should only be reachable from the authorized CIDR, subject to Academy network policy. Keep the temporary kubeconfig private and delete it after use.

## 4. Cleanup — instructor-controlled

First delete workloads and Services that provision external resources and wait for their cloud resources to disappear. Reconfirm account, region, cluster name and state store; never target another cluster. Plan and destroy the cluster root **before** its bootstrap resources:

```sh
aws sts get-caller-identity
terraform -chdir=cluster plan -destroy
terraform -chdir=cluster destroy
```

The provider delegates deletion to kOps. The known unrelated-role IAM denial can cause partial or failed deletion. Do **not** assume a successful Terraform command proves every dynamically created resource is gone, and do not delete the bucket or profile on failure. Preserve both Terraform states and the kOps bucket; inspect the error and inventory only resources belonging to this exact cluster (instances/ASGs, launch templates, load balancers, disks including etcd volumes, security groups, subnets, routes, gateways and VPC). An instructor with sufficient permissions must resolve the denial or perform scoped manual cleanup, then reconcile Terraform state only after verifying the actual resources. Do not remove unrelated IAM roles or profiles. If cleanup cannot be authorized, escalate to the Academy administrator while credentials and state remain available.

Only after verifying all cluster and workload resources are gone and no instance uses the worker profile, empty **every object version and delete marker** from the dedicated bucket, including kOps secrets, using the S3 console; ordinary recursive deletion does not remove all versions. Then review and destroy the bootstrap root:

```sh
terraform -chdir=bootstrap plan -destroy
terraform -chdir=bootstrap destroy
```

Confirm the dedicated bucket and worker profile are gone, while `LabRole` and `LabInstanceProfile` remain untouched. Recheck account costs. Clean up the isolated kubeconfig and retain or securely dispose of local state as required by the lab. If either destroy fails, preserve state and escalate rather than discarding evidence.
