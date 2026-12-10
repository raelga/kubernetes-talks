variable "affinity_node_group_nodes" {
  description = "Nodes in the optional workload=affinity node group; 0 (default) does not create it."
  type        = number
  default     = 0

  validation {
    condition     = var.affinity_node_group_nodes >= 0 && floor(var.affinity_node_group_nodes) == var.affinity_node_group_nodes && var.affinity_node_group_nodes <= 3
    error_message = "affinity_node_group_nodes must be a whole number between 0 and 3."
  }
}
