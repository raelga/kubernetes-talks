terraform {
  required_version = ">= 1.5.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
    kops = {
      source  = "terraform-kops/kops"
      version = "= 1.36.2"
    }
  }
}

data "terraform_remote_state" "bootstrap" {
  backend = "local"
  config = {
    path = "${path.module}/../bootstrap/terraform.tfstate"
  }
}

provider "aws" {
  region              = "us-east-1"
  allowed_account_ids = [data.terraform_remote_state.bootstrap.outputs.account_id]
}

data "aws_key_pair" "lab" {
  key_name           = "vockey"
  include_public_key = true
}
variable "admin_cidr" {
  type        = string
  description = "Public IPv4 CIDR for API and SSH. The default permits access from the entire internet."
  default     = "0.0.0.0/0"
  validation {
    condition     = can(cidrnetmask(var.admin_cidr))
    error_message = "Provide a valid IPv4 CIDR."
  }
}


provider "kops" {
  state_store = data.terraform_remote_state.bootstrap.outputs.state_store
  aws {
    region = "us-east-1"
  }
}

resource "kops_cluster" "academy" {
  name               = data.terraform_remote_state.bootstrap.outputs.cluster_name
  kubernetes_version = "1.36.3"
  admin_ssh_key      = data.aws_key_pair.lab.public_key
  ssh_access         = [var.admin_cidr]

  # The provider reads generated kOps defaults and CA material back as user
  # configuration and cannot read the SSH key back, causing perpetual updates.
  lifecycle {
    ignore_changes = [
      admin_ssh_key,
      authorization,
      delete,
      secrets,
      etcd_cluster[0].manager,
      etcd_cluster[1].manager,
    ]
  }

  config_store {
    base = "${data.terraform_remote_state.bootstrap.outputs.state_store}/${data.terraform_remote_state.bootstrap.outputs.cluster_name}"
  }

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
      type  = "Public"
      class = "Network"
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
  role         = "ControlPlane"
  machine_type = "t3.large"
  min_size     = 1
  max_size     = 1
  subnets      = ["us-east-1a"]
  root_volume {
    size = 20
  }
  iam {
    profile = data.terraform_remote_state.bootstrap.outputs.control_profile_arn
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
    profile = data.terraform_remote_state.bootstrap.outputs.worker_profile_arn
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
