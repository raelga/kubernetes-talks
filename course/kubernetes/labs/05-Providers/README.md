# Kubernetes providers lab

Compare the managed Kubernetes offerings from AWS, Azure and GCP, and contrast
them with self-managed clusters. The current course deploys the clusters with
Terraform; the provider guides in `aws`, `gcp` and `azure` are historical and may use
deprecated commands.

## Maintained labs

| Platform | Lab | Status |
|---|---|---|
| AWS EKS | [EKS managed cluster with Terraform](../../../terraform/aws-academy-eks-managed-cluster/README.md) | Maintained |
| AWS self-managed | [kOps with Terraform](../../../terraform/aws-academy-kops/README.md) | Maintained |
| GCP GKE | [GKE with Terraform](../../../terraform/gcp-gke/README.md) | Maintained |
| Azure AKS | Provider guide in `azure` | Legacy; AKS is shown as a prepared demonstration |
| Any platform | [Kubernetes from scratch](../06-from-scratch/README.md) | Maintained |

Each Terraform lab owns its own state and cleanup. Review the plan and the
billing section of each README before applying, and destroy the infrastructure
when the lab ends.

## Slides

The multi-cloud architecture deck, *One Application, Four Clouds*, lives at the
repository root. It is not a managed-provider feature comparison.

- Live: https://talks.godoc.org/github.com/raelga/kubernetes-talks/clouds/kubernetes-clouds.slide
- Plain text: [kubernetes-clouds.slide](../../../../clouds/kubernetes-clouds.slide)

## Workloads

Workload and networking exercises live in the main lab tree, not here:

- [04-Workloads](../04-Workloads/README.md)
- [05-Networking](../05-Networking/README.md)
