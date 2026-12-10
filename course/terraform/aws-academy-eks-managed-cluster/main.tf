provider "aws" {
  region = "us-east-1"
}

terraform {
  required_providers {
    aws = {
      version = "~> 5.0"
    }
  }
}

data "aws_caller_identity" "current" {}

data "aws_region" "current" {}

module "vpc" {
  source = "./modules/vpc"
  name   = "eks"
}

data "aws_iam_role" "lab_role" {
  name = "LabRole"
}

data "aws_iam_role" "eks_ng_role" {
  #name = "AWSServiceRoleForAmazonEKSNodegroup"
  name = "LabRole"
}


data "aws_key_pair" "lab" {
  key_name           = "vockey"
  include_public_key = true
}

module "eks" {
  source = "terraform-aws-modules/eks/aws"
  #  version = "20.2.1"
  version = "19.1.0"

  cluster_name    = "lab-eks"
  cluster_version = "1.36"

  # IAM

  create_iam_role = false
  iam_role_arn    = data.aws_iam_role.lab_role.arn
  enable_irsa     = false
  #enable_cluster_creator_admin_permissions = true

  # Encryption

  # Networking

  cluster_endpoint_public_access = true

  node_security_group_additional_rules = {
    ingress_nodes_all = {
      description = "Kubernetes pod traffic between cluster nodes"
      protocol    = "-1"
      from_port   = 0
      to_port     = 0
      type        = "ingress"
      self        = true
    }
    ingress_cluster_istio_webhook = {
      description                   = "Cluster API to Istio webhook"
      protocol                      = "tcp"
      from_port                     = 15017
      to_port                       = 15017
      type                          = "ingress"
      source_cluster_security_group = true
    }
  }

  vpc_id = module.vpc.vpc_id

  subnet_ids = [
    module.vpc.public_subnet_a,
    module.vpc.public_subnet_b,
    module.vpc.public_subnet_c
  ]

  control_plane_subnet_ids = [
    module.vpc.private_subnet_a,
    module.vpc.private_subnet_b,
    module.vpc.private_subnet_c
  ]

  # Addons

  cluster_addons = {
    coredns = {
      most_recent = true
    }
    kube-proxy = {
      most_recent = true
    }
    vpc-cni = {
      most_recent = true
    }
    aws-ebs-csi-driver = {
      most_recent = true
    }
  }

  # EKS Managed Node Group(s)
  eks_managed_node_group_defaults = {
    instance_types = ["t3.medium", "t3.large"]
  }

  eks_managed_node_groups = merge(
    {
      lab = {
        min_size     = 3
        max_size     = 6
        desired_size = 3

        instance_types = ["t3.large"]

        ec2_ssh_key = data.aws_key_pair.lab.arn

        create_iam_role = false
        iam_role_arn    = data.aws_iam_role.eks_ng_role.arn
      }
    },
    var.affinity_pool_nodes > 0 ? {
      affinity = {
        name         = "lab-eks-affinity"
        min_size     = var.affinity_pool_nodes
        max_size     = var.affinity_pool_nodes
        desired_size = var.affinity_pool_nodes

        instance_types = ["t3.small"]
        labels         = { workload = "affinity" }

        create_iam_role = false
        iam_role_arn    = data.aws_iam_role.eks_ng_role.arn
      }
    } : {}
  )

  tags = {
    Environment = "lab"
    Terraform   = "true"
  }
}

output "aws-eks-kubeconfig-cmd" {
  value = format("%s --name %s --region %s",
    "aws eks update-kubeconfig",
    module.eks.cluster_name,
    data.aws_region.current.id
  )
}

output "affinity_pool_label" {
  description = "Label selector for the optional scheduling pool."
  value       = var.affinity_pool_nodes > 0 ? "workload=affinity" : null
}
