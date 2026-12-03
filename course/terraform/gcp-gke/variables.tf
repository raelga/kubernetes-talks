variable "project_id" {
  description = "Billing-enabled Google Cloud project ID owned by the student. Leave null to use GOOGLE_CLOUD_PROJECT or the active gcloud config project."
  type        = string
  default     = null

  validation {
    condition     = var.project_id == null || length(trimspace(var.project_id)) > 0
    error_message = "Provide a Google Cloud project ID or leave the variable unset."
  }
}

variable "region" {
  description = "Region for the lab VPC subnet and zonal cluster."
  type        = string
  default     = "europe-west1"
}

variable "zone" {
  description = "GKE zone within region."
  type        = string
  default     = "europe-west1-b"

  validation {
    condition     = startswith(var.zone, "${var.region}-")
    error_message = "The zone must be in the selected region."
  }
}

variable "cluster_name" {
  description = "Unique lab cluster name; also prefixes the network and node service account."
  type        = string
  default     = "networking-lab"

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{1,22}[a-z0-9]$", var.cluster_name))
    error_message = "Use 3–24 lowercase letters, digits or hyphens, starting with a letter and ending with a letter or digit."
  }
}

variable "cluster_api_allowed_cidrs" {
  description = "IPv4 CIDRs allowed to reach the public Kubernetes API. Defaults to any IPv4; Kubernetes authentication is still required. Set your public IP as /32 to restrict it."
  type        = list(string)
  default     = ["0.0.0.0/0"]

  validation {
    condition     = length(var.cluster_api_allowed_cidrs) > 0 && alltrue([for cidr in var.cluster_api_allowed_cidrs : can(cidrnetmask(cidr))])
    error_message = "Provide at least one valid IPv4 CIDR."
  }
}

variable "machine_type" {
  description = "Machine type for each node; adjust for workloads and regional availability."
  type        = string
  default     = "e2-standard-4"
}

variable "min_nodes" {
  description = "Minimum and initial number of nodes in the single zone."
  type        = number
  default     = 3

  validation {
    condition     = var.min_nodes >= 1 && floor(var.min_nodes) == var.min_nodes && var.min_nodes <= var.max_nodes
    error_message = "min_nodes must be a positive whole number no greater than max_nodes."
  }
}

variable "max_nodes" {
  description = "Maximum autoscaled node count in the single zone."
  type        = number
  default     = 4

  validation {
    condition     = var.max_nodes >= 1 && floor(var.max_nodes) == var.max_nodes
    error_message = "max_nodes must be a positive whole number."
  }
}

variable "disk_size_gb" {
  description = "Boot disk size per node in GiB."
  type        = number
  default     = 50

  validation {
    condition     = var.disk_size_gb >= 10 && floor(var.disk_size_gb) == var.disk_size_gb
    error_message = "disk_size_gb must be a whole number of at least 10 GiB."
  }
}

variable "affinity_pool_label" {
  description = "Label applied to the optional second node pool, as key=value. Empty (default) does not create the pool; use workload=affinity for the scheduling lab."
  type        = string
  default     = ""

  validation {
    condition     = var.affinity_pool_label == "" || can(regex("^[a-z0-9]([-a-z0-9.]*[a-z0-9])?=[a-z0-9]([-a-z0-9.]*[a-z0-9])?$", var.affinity_pool_label))
    error_message = "Use an empty string or a key=value label such as workload=affinity."
  }
}

variable "affinity_pool_nodes" {
  description = "Nodes in the labeled affinity pool when it is enabled."
  type        = number
  default     = 2

  validation {
    condition     = var.affinity_pool_nodes >= 1 && floor(var.affinity_pool_nodes) == var.affinity_pool_nodes && var.affinity_pool_nodes <= 4
    error_message = "affinity_pool_nodes must be a whole number between 1 and 4."
  }
}

variable "affinity_pool_machine_type" {
  description = "Machine type for the labeled affinity pool."
  type        = string
  default     = "e2-medium"
}
