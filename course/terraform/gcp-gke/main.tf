terraform {
  required_version = ">= 1.9.0, < 2.0.0"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 7.0"
    }
    external = {
      source  = "hashicorp/external"
      version = "~> 2.3"
    }
  }
}

provider "google" {
  project = local.project_id
  region  = var.region
}

data "external" "gcloud_project" {
  count = var.project_id == null ? 1 : 0

  program = [
    "bash",
    "-c",
    <<-EOT
      p="$${GOOGLE_CLOUD_PROJECT:-$(gcloud config get-value project 2>/dev/null)}"
      case "$p" in
        ""|"(unset)") echo "no project in GOOGLE_CLOUD_PROJECT or gcloud config" >&2; exit 1 ;;
      esac
      printf '{"project":"%s"}' "$p"
    EOT
  ]
}

locals {
  project_id = coalesce(var.project_id, try(data.external.gcloud_project[0].result.project, null))
}

data "google_project" "current" {}

resource "google_compute_network" "lab" {
  name                    = "${var.cluster_name}-network"
  auto_create_subnetworks = false
  routing_mode            = "REGIONAL"
}

resource "google_compute_subnetwork" "lab" {
  name                     = "${var.cluster_name}-subnet"
  region                   = var.region
  network                  = google_compute_network.lab.id
  ip_cidr_range            = "10.30.0.0/20"
  private_ip_google_access = true

  secondary_ip_range {
    range_name    = "pods"
    ip_cidr_range = "10.31.0.0/16"
  }

  secondary_ip_range {
    range_name    = "services"
    ip_cidr_range = "10.32.0.0/20"
  }
}

resource "google_service_account" "nodes" {
  account_id   = "${var.cluster_name}-nodes"
  display_name = "GKE networking lab nodes"
}

resource "google_project_iam_member" "nodes" {
  project = data.google_project.current.project_id
  role    = "roles/container.defaultNodeServiceAccount"
  member  = "serviceAccount:${google_service_account.nodes.email}"
}

resource "google_container_cluster" "lab" {
  name                     = var.cluster_name
  location                 = var.zone
  network                  = google_compute_network.lab.id
  subnetwork               = google_compute_subnetwork.lab.id
  networking_mode          = "VPC_NATIVE"
  initial_node_count       = 1
  remove_default_node_pool = true
  deletion_protection      = false

  release_channel {
    channel = "REGULAR"
  }

  ip_allocation_policy {
    cluster_secondary_range_name  = "pods"
    services_secondary_range_name = "services"
  }

  addons_config {
    http_load_balancing {
      disabled = false
    }
  }

  master_authorized_networks_config {
    dynamic "cidr_blocks" {
      for_each = var.cluster_api_allowed_cidrs
      content {
        cidr_block   = cidr_blocks.value
        display_name = "lab-operator"
      }
    }
  }
}

resource "google_container_node_pool" "affinity" {
  count      = var.affinity_pool_nodes > 0 ? 1 : 0
  name       = "${var.cluster_name}-affinity-pool"
  location   = var.zone
  cluster    = google_container_cluster.lab.name
  node_count = var.affinity_pool_nodes

  node_config {
    machine_type    = var.affinity_pool_machine_type
    disk_size_gb    = var.disk_size_gb
    service_account = google_service_account.nodes.email
    oauth_scopes    = ["https://www.googleapis.com/auth/cloud-platform"]
    labels = {
      workload = "affinity"
    }
  }

  management {
    auto_repair  = true
    auto_upgrade = true
  }

  depends_on = [google_project_iam_member.nodes]
}

resource "google_container_node_pool" "lab" {
  name               = "${var.cluster_name}-pool"
  location           = var.zone
  cluster            = google_container_cluster.lab.name
  initial_node_count = var.min_nodes

  autoscaling {
    min_node_count = var.min_nodes
    max_node_count = var.max_nodes
  }

  node_config {
    machine_type    = var.machine_type
    disk_size_gb    = var.disk_size_gb
    service_account = google_service_account.nodes.email
    oauth_scopes    = ["https://www.googleapis.com/auth/cloud-platform"]
  }

  management {
    auto_repair  = true
    auto_upgrade = true
  }

  depends_on = [google_project_iam_member.nodes]
}
