# Provider labs

The provider deployment guides in this directory are historical. Current
Kubernetes labs live in the main tree, and the maintained cluster labs are
Terraform stacks.

## Provider guides

- [AWS](01-providers/aws/README.md) — EKS, eksctl and kOps (historical commands).
- [GCP](01-providers/gcp/README.md) — GKE with gcloud (historical commands).
- [Azure](01-providers/azure/README.md) — AKS with az CLI (historical commands).

Maintained Terraform alternatives:

- [EKS managed cluster](../../../../terraform/aws-academy-eks-managed-cluster/README.md)
- [kOps](../../../../terraform/aws-academy-kops/README.md)
- [GKE](../../../../terraform/gcp-gke/README.md)
- [Kubernetes from scratch](../../06-from-scratch/README.md)

## Workloads

Workload and networking exercises are not duplicated here. Use:

- [Pods](../../01-Pods/README.md), [ReplicaSets and Deployments](../../02-ReplicaSets/README.md)
- [Storage](../../03-Storage/README.md)
- [Workloads](../../04-Workloads/README.md): StatefulSets, DaemonSets, Jobs, affinity and application bundles
- [Networking](../../05-Networking/README.md): Services, Ingress, Gateway and deployment strategies
