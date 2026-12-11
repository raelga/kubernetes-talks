# Kubernetes providers lab

Compare the managed Kubernetes offerings from AWS, Azure and GCP, and contrast
them with self-managed clusters. The current course deploys the clusters with
Terraform; the provider guides in `labs/01-providers` are historical and may use
deprecated commands.

## Maintained labs

| Platform | Lab | Status |
|---|---|---|
| AWS EKS | [EKS managed cluster with Terraform](../../../terraform/aws-academy-eks-managed-cluster/README.md) | Maintained |
| AWS self-managed | [kOps with Terraform](../../../terraform/aws-academy-kops/README.md) | Maintained |
| GCP GKE | [GKE with Terraform](../../../terraform/gcp-gke/README.md) | Maintained |
| Azure AKS | Provider guide in `labs/01-providers/azure` | Legacy; AKS is shown as a prepared demonstration |
| Any platform | [Kubernetes from scratch](../06-from-scratch/README.md) | Maintained |

Each Terraform lab owns its own state and cleanup. Review the plan and the
billing section of each README before applying, and destroy the infrastructure
when the lab ends.

## Slides

Overview of the managed Kubernetes solutions from GCP, AWS and Azure:

- Live: https://talks.godoc.org/github.com/raelga/kubernetes-talks/clouds/kubernetes-clouds.slide
- Plain text: [kubernetes-clouds.slide](kubernetes-clouds.slide)

## Legacy workload examples

`labs/02-guestbook` to `labs/07-affinity-and-antiaffinity` predate the current
workload labs. See [labs/README.md](labs/README.md) for the mapping to their
maintained replacements.
