# EKS cluster for AWS Academy Account

## Configure AWS credentials

https://awsacademy.instructure.com/courses/64811/modules/items/5739658

```
aws configure set region us-east-1 && nano ~/.aws/credentials
```

Check current user:

```
aws sts get-caller-identity
```

Should look something like:

```
{
    "UserId": "AROAW31NOTSECRET1S4E4:user12345=Rael_Garcia", # notsecret
    "Account": "41231231234",
    "Arn": "arn:aws:sts::41231231234:assumed-role/voclabs/user12345=Rael_Garcia"
}
```

### Ensure you are using your user credentials, and no the instance role `LabRole`.

## Deploy the cluster

The stack creates a VPC, an EKS 1.36 control plane and three `t3.large` worker nodes in `us-east-1`. It uses Academy's existing `LabRole` and `vockey`. Verify the assigned lab's permissions, region, quota, remaining time and budget first; costs accrue while resources exist. EKS version availability and instance capacity can change.

On one Academy account, a clean deployment on 2026-12-01 brought three nodes to Ready. Deployment labs and EBS-backed WordPress persistence worked with a temporary EBS CSI StorageClass; permissions and limits vary between Academy labs. Cross-node traffic to low-numbered pod ports initially failed: the stack now permits traffic between nodes in its own security group. No public load balancer was tested.

**State:** Do not reuse or overwrite another deployment's `terraform.tfstate`. Use a separate working directory and state for each cluster, and retain that state until cleanup is verified. The cluster name is `lab-eks`; verify that it does not already exist in the target account and region before applying.

```sh
aws sts get-caller-identity
aws eks list-clusters --region us-east-1
terraform init
terraform plan
terraform apply
```

## Configure Kubectl

```
aws eks update-kubeconfig --name lab-eks --region us-east-1
```

Expected output:

```

Added new context arn:aws:eks:us-east-1:471112639378:cluster/lab-eks to /Users/rael/.kube/config

```

```

kubectl cluster-info

```

```

alias k=kubectl

```

```
k cluster-info
```

## Optional scheduling node group

The default stack creates three `t3.large` workers. For the node selector, affinity and taint exercises, add a second node group labeled `workload=affinity`:

```sh
terraform apply -var affinity_node_group_nodes=2
kubectl get nodes -L workload
kubectl get nodes -l workload=affinity
```

It creates two `t3.small` nodes in `lab-eks-affinity`. The extra nodes are billed; pass the same variable when destroying:

```sh
terraform destroy -var affinity_node_group_nodes=2
```

Taint the whole group as in the scheduling lab:

```sh
kubectl taint nodes -l workload=affinity area=vip:NoExecute
kubectl taint nodes -l workload=affinity area=vip:NoExecute-
```

## Cleanup

Delete Services and other workloads that create external AWS resources before destroying the cluster. Run destroy from the same working directory and state used for apply:

```sh
terraform destroy
```

Confirm deletion in the target account and region, including the EKS cluster and any separately created load balancers or volumes. KMS keys can remain pending deletion according to AWS's deletion window.
