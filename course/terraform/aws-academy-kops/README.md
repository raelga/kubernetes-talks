# Kubernetes on AWS Academy with kOps and Terraform

This lab creates a self-managed kOps cluster with one `t3.large` control plane and three `t3.medium` workers in `us-east-1a`. It uses Calico, public subnets and a public API load balancer. This is not a production or highly available design. Compare it with the [EKS lab](../aws-academy-eks-managed-cluster/README.md).

> **Security warning:** By default, the Kubernetes API and SSH are reachable from `0.0.0.0/0`, the entire internet. Set `TF_VAR_admin_cidr` to your public IPv4 address with `/32` (or another restricted IPv4 CIDR) before applying, whenever possible. Authentication and keys are still required; open network access substantially increases exposure.

> **Cleanup warning:** An earlier Academy test could not complete kOps deletion because an explicit IAM denial blocked discovery of an unrelated role. Terraform's kOps provider uses kOps for deletion, so the same denial can block cleanup. The CloudFormation bucket workaround and cleanup need account-specific validation. Do not run until an instructor has established an authorized complete cleanup path.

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

## Cleanup — instructor-controlled

Delete any workloads and Services that provision external resources first. Reconfirm account, region, cluster and state store. Review and destroy the cluster root before bootstrap:

```sh
aws sts get-caller-identity
terraform -chdir=cluster plan -destroy
terraform -chdir=cluster destroy
```

Deletion can fail on the known IAM denial. Do not assume a successful command proves every kOps resource is gone. Check only resources belonging to this cluster, including instances, autoscaling groups, launch templates, load balancers, disks, security groups, subnets, gateways and VPC. If deletion fails or resources remain, preserve states and bucket and escalate to an instructor with sufficient permissions. Never remove unrelated resources or IAM roles.

Only after verifying all cluster resources are gone and no instance uses the worker profile, empty every object version and delete marker in the dedicated versioned bucket using the S3 console. Review and destroy bootstrap:

```sh
terraform -chdir=bootstrap plan -destroy
terraform -chdir=bootstrap destroy
```

Confirm the bucket, CloudFormation stack and dedicated worker profile are gone, and `LabRole` and `LabInstanceProfile` remain untouched. Recheck costs. Securely dispose of the isolated kubeconfig and retain or dispose of local state as required by the lab. If destruction fails, retain state and escalate.
