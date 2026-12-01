# Kubernetes on AWS Academy with kOps

Compare a self-managed Kubernetes control plane with the managed control plane in the [EKS lab](../aws-academy-eks-managed-cluster/README.md). kOps provisions EC2 instances and the other AWS resources required by the cluster; it is not EKS. This exercise requests one control-plane instance and three workers in one availability zone. It is not highly available or production-ready.

> **Academy test, 2026-12-01:** kOps 1.37.0 created one `t3.large` control plane and three `t3.medium` workers; all were Ready and a three-replica nginx Deployment ran across the three workers. This was a smoke test, not a load test. In the previous test, `kops delete cluster` failed because the Academy identity was explicitly denied `iam:GetRole` on an unrelated role during discovery; cleanup required manual AWS resource deletion. **Do not run this as a student exercise until an instructor has verified a complete, authorized cleanup path for the assigned account.** Permissions and limits vary between labs.

## Prerequisites and costs

- Instructor-approved AWS Academy lab with active temporary credentials, sufficient remaining time and budget; AWS CLI, kOps, kubectl and an SSH public key on the machine used for the lab. Keep credentials, private keys, kubeconfig and state out of Git.
- The lab requests one `t3.large` control plane and three `t3.medium` workers in `us-east-1a`, plus EC2 disks, networking, an API load balancer and S3. All can incur charges. `t3.medium` (2 vCPU, 4 GiB) is a conservative lower-cost starting point, not a verified minimum; smaller instances exist but have less memory for system Pods and workloads. T3 CPU credits and other services can add cost. Check EC2 quotas, permissions and the lab's actual resource limits first. AWS billing can be delayed; budgets do not automatically stop spending.
- Internet access from the browser running kubectl, and an IPv4 address or authorized CIDR from which you connect. A VPN or changing public IP may require an updated CIDR.
- The commands below create a **new dedicated bucket** and cluster. Do not point them at an existing state store or someone else's cluster. The bucket name must be globally unique.

## 1. Check the target and prepare the state store

```sh
export AWS_REGION=us-east-1
aws sts get-caller-identity
aws configure get region
aws iam get-instance-profile --instance-profile-name LabInstanceProfile \
  --query 'InstanceProfile.[Arn,Roles[].RoleName]' --output json
```

Confirm the account and Academy role, and that the profile contains `LabRole`. Set `CLUSTER_NAME` and a unique bucket name; replace the example values before continuing. `ADMIN_CIDR` must be your actual authorized public IPv4 CIDR, e.g. your current public IP followed by `/32` — do not use `0.0.0.0/0` for convenience.

```sh
export CLUSTER_NAME=academy-example.k8s.local
export BUCKET=replace-with-your-unique-kops-state-bucket
export ADMIN_CIDR=replace-with-your-public-ip/32
export KOPS_STATE_STORE="s3://${BUCKET}"
export KOPS_CLUSTER_NAME="$CLUSTER_NAME"
export CONTROL_PROFILE_ARN="$(aws iam get-instance-profile --instance-profile-name LabInstanceProfile --query 'InstanceProfile.Arn' --output text)"
export NODE_PROFILE_NAME=replace-with-your-unique-node-profile
```

Verify the values and ensure the bucket name is yours to create. The following creates a bucket in **us-east-1**; stop if creation fails, rather than using an existing bucket. Enable versioning as recommended by kOps:

```sh
aws s3api create-bucket --bucket "$BUCKET" --region "$AWS_REGION"
aws s3api put-bucket-versioning --bucket "$BUCKET" --versioning-configuration Status=Enabled
```

The state store contains sensitive cluster material. Keep it private; do not make it public or commit its contents. Record the bucket name and cluster name so you can clean up even if your shell closes.

## 2. Generate and review the cluster

Use an existing **public** SSH key and verify its path before continuing. `--dry-run` generates the cluster and instance-group specifications locally; it does not deploy EC2 resources. Review the generated YAML before storing it in the dedicated state bucket.

```sh
export SSH_PUBLIC_KEY="$HOME/.ssh/id_ed25519.pub"
test -r "$SSH_PUBLIC_KEY"
workdir="$(mktemp -d)"
chmod 700 "$workdir"
kops create cluster --name "$CLUSTER_NAME" --state "$KOPS_STATE_STORE" \
  --cloud aws --zones us-east-1a --dns none \
  --control-plane-size t3.large --node-size t3.medium --node-count 3 --node-volume-size 20 \
  --admin-access "$ADMIN_CIDR" --ssh-access "$ADMIN_CIDR" \
  --ssh-public-key "$SSH_PUBLIC_KEY" --dry-run -o yaml > "$workdir/cluster.yaml"
```

The 20 GiB worker disk avoids the explicit Academy volume denial encountered
with kOps' default 128 GiB worker disk in the test account. Other lab limits
may differ.

Review `"$workdir/cluster.yaml"`, including the Kubernetes version, instance sizes, network and API access. `--dns none` avoids requiring a Route 53 hosted zone. Create the kOps specifications in the bucket, **without** `--yes`:

```sh
kops create -f "$workdir/cluster.yaml" --state "$KOPS_STATE_STORE"
kops get ig --name "$CLUSTER_NAME" --state "$KOPS_STATE_STORE"
```

## 3. Configure distinct instance profiles

kOps 1.37 rejects the same instance profile for control-plane and worker roles. In the verified account, we created a **new, dedicated** worker profile and attached the existing `LabRole`; this requires Academy permissions to create and delete the profile and to pass the role. Do not modify the existing `LabRole` or `LabInstanceProfile`. Choose a unique profile name and stop if creation fails:

```sh
aws iam create-instance-profile --instance-profile-name "$NODE_PROFILE_NAME"
aws iam add-role-to-instance-profile --instance-profile-name "$NODE_PROFILE_NAME" --role-name LabRole
export NODE_PROFILE_ARN="$(aws iam get-instance-profile --instance-profile-name "$NODE_PROFILE_NAME" --query 'InstanceProfile.Arn' --output text)"
printf 'Control plane: %s\nWorker: %s\n' "$CONTROL_PROFILE_ARN" "$NODE_PROFILE_ARN"
```

Edit each group using `kops edit ig --name "$CLUSTER_NAME" GROUP_NAME`. Under each group's `spec`, set `iam.profile` to the corresponding exact ARN: `CONTROL_PROFILE_ARN` for the control-plane group and `NODE_PROFILE_ARN` for the worker group. For example:

```yaml
iam:
  profile: arn:aws:iam::ACCOUNT_ID:instance-profile/PROFILE_NAME
```

The ARN shown is a pattern, not a value to paste unchanged. Verify every group before applying:

```sh
kops get ig --name "$CLUSTER_NAME" -o yaml
```

kOps must not attempt to manage Academy IAM roles or profiles. Use these lifecycle overrides on **every** `kops update cluster` command, as documented in [Use existing AWS instance profiles](https://kops.sigs.k8s.io/iam_roles/#use-existing-aws-instance-profiles):

```sh
export KOPS_IAM_OVERRIDES='IAMRole=ExistsAndWarnIfChanges,IAMRolePolicy=ExistsAndWarnIfChanges,IAMInstanceProfile=ExistsAndWarnIfChanges,IAMInstanceProfileRole=ExistsAndWarnIfChanges'
export KUBECONFIG="$workdir/kubeconfig"
kops update cluster "$CLUSTER_NAME" --lifecycle-overrides "$KOPS_IAM_OVERRIDES"
```

Review the preview: stop if it would create, modify or delete existing IAM resources, or if it reports missing permissions. Once the instructor has reviewed the target and expected cost, apply:

```sh
kops update cluster "$CLUSTER_NAME" --lifecycle-overrides "$KOPS_IAM_OVERRIDES" --yes
kops export kubeconfig "$CLUSTER_NAME" --admin=1h
kops validate cluster "$CLUSTER_NAME" --wait 15m
```

If validation fails, inspect the reported instance groups, EC2 instances, networking and permissions. Do not assume retries resolve authorization failures. Keep the bucket and cluster name until cleanup is complete, including after a partial failure.

## 4. Inspect the cluster

The kubeconfig was isolated before deployment so the existing default context is not overwritten:

```sh
export KUBECONFIG="$workdir/kubeconfig"
kops export kubeconfig "$CLUSTER_NAME" --admin=1h
kubectl get nodes -o wide
kubectl get pods -A
```

Identify the control plane and worker, then compare their ownership and operational responsibilities with EKS. The API endpoint is reachable only from the allowed CIDR, subject to the Academy network and permissions.

## 5. Cleanup

Remove any Services or workloads that created external AWS resources first. Then delete **only this cluster** using the same account, region, cluster name and state store:

```sh
aws sts get-caller-identity
kops delete cluster "$CLUSTER_NAME" --state "$KOPS_STATE_STORE" --yes
```

Verify the cluster instances, load balancer, disks and networking are gone in the Academy console. Do not delete `LabRole` or `LabInstanceProfile`. A failed or partial deployment may still have resources: inspect and clean up only resources belonging to this cluster before removing its state.

After confirming no cluster instances use the dedicated worker profile, detach
`LabRole` from **that profile only** and delete the profile you created:

```sh
aws iam remove-role-from-instance-profile --instance-profile-name "$NODE_PROFILE_NAME" --role-name LabRole
aws iam delete-instance-profile --instance-profile-name "$NODE_PROFILE_NAME"
```

Once cleanup is verified, delete the dedicated state bucket and **all object versions and delete markers** using the S3 console, then delete the empty bucket. Versioning means `aws s3 rm --recursive` alone does not remove every version. Do not delete a shared or pre-existing bucket. Verify costs and leave the lab according to its instructions.
