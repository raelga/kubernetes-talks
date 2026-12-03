variable "subscription_id" {
  description = "Azure subscription ID. Leave null to use the provider default from ARM_SUBSCRIPTION_ID or the authenticated Azure CLI context."
  type        = string
  default     = null

  validation {
    condition     = var.subscription_id == null || can(regex("^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$", var.subscription_id))
    error_message = "Provide a subscription UUID or leave the variable unset."
  }
}

variable "location" {
  description = "Azure region for AKS."
  type        = string
  default     = "westeurope"
}

variable "cluster_name" {
  description = "AKS cluster name."
  type        = string
  default     = "clouds-aks"
}

variable "kubernetes_version" {
  description = "Kubernetes version; keep aligned with the other lab providers."
  type        = string

  default = "1.36.4"
}
variable "cluster_api_allowed_cidrs" {
  description = "CIDRs allowed to reach the public AKS API. This demo allows any IPv4; Kubernetes authentication is still required."
  type        = list(string)
  default     = ["0.0.0.0/0"]

  validation {
    condition     = length(var.cluster_api_allowed_cidrs) > 0 && alltrue([for cidr in var.cluster_api_allowed_cidrs : can(cidrhost(cidr, 0))])
    error_message = "Provide at least one valid CIDR."
  }
}
