variable "project_id" {
  description = "Approved Google Cloud project ID; null uses the provider's environment configuration."
  type        = string
  default     = null
}

variable "region" {
  description = "Region for the subnet and Cloud SQL instance."
  type        = string
  default     = "us-west1"
}

variable "zone" {
  description = "VM zone within the chosen region."
  type        = string
  default     = "us-west1-b"
}

variable "allowed_source_cidr" {
  description = "IPv4 CIDR allowed to reach SSH and HTTP. Defaults to any IPv4; set your public IP as /32 to restrict it."
  type        = string
  default     = "0.0.0.0/0"

  validation {
    condition     = can(cidrhost(var.allowed_source_cidr, 0)) && can(cidrnetmask(var.allowed_source_cidr))
    error_message = "Use a valid IPv4 CIDR; prefer your public IP as /32."
  }
}
