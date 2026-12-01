terraform {
  required_version = ">= 1.5.0"
  required_providers {
    kops = {
      source  = "terraform-kops/kops"
      version = "= 1.36.2"
    }
  }
}

variable "state_store" {
  type        = string
  description = "The dedicated bootstrap bucket as an s3:// URL."
}

variable "cluster_name" {
  type        = string
  description = "Unique new kOps cluster name ending in .k8s.local."
}

variable "admin_cidr" {
  type        = string
  description = "Authorized public IPv4 CIDR for Kubernetes API and SSH access."
  validation {
    condition     = can(cidrnetmask(var.admin_cidr)) && var.admin_cidr != "0.0.0.0/0"
    error_message = "Provide a restricted IPv4 CIDR, not 0.0.0.0/0."
  }
}

variable "ssh_public_key_path" {
  type        = string
  description = "Path to an existing SSH public key."
}

variable "control_profile_arn" {
  type        = string
  description = "Existing LabInstanceProfile ARN from bootstrap."
}

variable "worker_profile_arn" {
  type        = string
  description = "Dedicated worker profile ARN from bootstrap."
}

provider "kops" {
  state_store = var.state_store
  aws {
    region = "us-east-1"
  }
}

resource "kops_cluster" "academy" {
  name               = var.cluster_name
  kubernetes_version = "1.36.3"
  admin_ssh_key      = file(var.ssh_public_key_path)
  ssh_access         = [var.admin_cidr]

  cloud_provider {
    aws {}
  }

  networking {
    network_cidr = "172.20.0.0/16"
    calico {}
    topology {
      dns = "None"
    }
    subnet {
      name = "us-east-1a"
      zone = "us-east-1a"
      type = "Public"
      cidr = "172.20.32.0/19"
    }
  }

  api {
    access = [var.admin_cidr]
    load_balancer {
      type = "Public"
    }
  }

  etcd_cluster {
    name = "main"
    member {
      name           = "a"
      instance_group = "control-plane"
    }
  }
  etcd_cluster {
    name = "events"
    member {
      name           = "a"
      instance_group = "control-plane"
    }
  }
}

resource "kops_instance_group" "control" {
  cluster_name = kops_cluster.academy.name
  name         = "control-plane"
  role         = "Master"
  machine_type = "t3.large"
  min_size     = 1
  max_size     = 1
  subnets      = ["us-east-1a"]
  root_volume {
    size = 20
  }
  iam {
    profile = var.control_profile_arn
  }
}

resource "kops_instance_group" "workers" {
  cluster_name = kops_cluster.academy.name
  name         = "nodes"
  role         = "Node"
  machine_type = "t3.medium"
  min_size     = 3
  max_size     = 3
  subnets      = ["us-east-1a"]
  root_volume {
    size = 20
  }
  iam {
    profile = var.worker_profile_arn
  }
}

resource "kops_cluster_updater" "academy" {
  cluster_name = kops_cluster.academy.name
  keepers = {
    cluster = kops_cluster.academy.revision
    control = kops_instance_group.control.revision
    workers = kops_instance_group.workers.revision
  }
  apply {
    lifecycle_overrides = {
      IAMRole                = "ExistsAndWarnIfChanges"
      IAMRolePolicy          = "ExistsAndWarnIfChanges"
      IAMInstanceProfile     = "ExistsAndWarnIfChanges"
      IAMInstanceProfileRole = "ExistsAndWarnIfChanges"
    }
  }
  validate {
    timeout = "15m"
  }
}
