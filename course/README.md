# Infrastructure labs

Standalone labs for containers, Kubernetes and cloud infrastructure.

## Explore

- [Infrastructure](infra/README.md): Terraform state, a basic EC2 instance, staged WordPress/MySQL behind an ALB and Azure/GCP comparison.
- [Terraform: Create an S3 State Backend](infra/labs/aws/00-terraform-state/README.md): plan, apply and inspect one S3 bucket, then migrate its state from local to S3. Reuse this bucket for the EC2 and WordPress labs.
- [Terraform infrastructure examples](terraform/): existing environment and cluster configurations, including the [GKE class lab](terraform/gcp-gke/README.md) used by the networking and scheduling exercises.
- [Containers](containers/README.md).
- [Kubernetes](kubernetes/README.md).

Lab documentation should be concise and reusable: prerequisites, execution, verification, troubleshooting and cleanup. Keep dates, teacher assignments, schedules and edition-specific requirements in the planning repository, not lab READMEs or guides. Keep technical constraints and operational safety waits where they are needed to run the lab.
