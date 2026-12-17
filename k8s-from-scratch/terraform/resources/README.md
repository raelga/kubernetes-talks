# Terraform stacks

Two stacks with local state only, no remote backend. Apply the network first:
the EC2 stack reads the network outputs from `../aws-network/terraform.tfstate`.

| Order | Directory    | Creates                                                  |
|-------|--------------|----------------------------------------------------------|
| 1     | `aws-network/` | VPC, three subnets, internet gateway, default route table |
| 2     | `aws-ec2/`     | Spot instance and security group inside that network      |

```bash
cd aws-network && terraform init && terraform apply
cd ../aws-ec2 && terraform init && terraform apply
```

`aws-ec2` fails with `Unable to find remote state` until `aws-network` has been
applied. Destroy in reverse order, `aws-ec2` before `aws-network`.

Credentials come from the standard AWS provider chain (named profile through
`AWS_PROFILE`, environment variables or an instance role).
