# Provider labs

The provider deployment guides and the workload examples in this directory are
kept for reference. Current exercises live in the main lab tree.

## Provider guides

- [AWS](01-providers/aws/README.md) — EKS, eksctl and kOps (historical commands).
- [GCP](01-providers/gcp/README.md) — GKE with gcloud (historical commands).
- [Azure](01-providers/azure/README.md) — AKS with az CLI (historical commands).

Maintained Terraform alternatives:

- [EKS managed cluster](../../../../terraform/aws-academy-eks-managed-cluster/README.md)
- [kOps](../../../../terraform/aws-academy-kops/README.md)
- [GKE](../../../../terraform/gcp-gke/README.md)
- [Kubernetes from scratch](../../06-from-scratch/README.md)

## Workload examples

| Legacy lab | Current lab |
|---|---|
| [02-guestbook](02-guestbook/README.md) | [Deployment](../../04-Workloads/04.2-deployment/README.md) |
| [03-deployment-strategies](03-deployment-strategies/README.md) | [Deployment strategies](../../05-Networking/05-deployment-strategies/README.md) |
| [04-statefulset](04-statefulset/README.md) | [StatefulSet](../../04-Workloads/04.3-statefulset/README.md) |
| [05-daemonset](05-daemonset/README.md) | [DaemonSet](../../04-Workloads/04.4-daemonset/README.md) |
| [06-jobs](06-jobs/README.md) | [Jobs and CronJobs](../../04-Workloads/04.5-jobs/README.md) |
| [07-affinity-and-antiaffinity](07-affinity-and-antiaffinity/README.md) | [Affinity and anti-affinity](../../04-Workloads/04.6-affinity-and-antiaffinity/README.md) |
