output "project_id" {
  description = "Project containing the lab cluster."
  value       = var.project_id
}

output "cluster_name" {
  description = "Name to use with gcloud container clusters get-credentials."
  value       = google_container_cluster.lab.name
}

output "region" {
  description = "Region containing the cluster and subnet."
  value       = var.region
}

output "zone" {
  description = "Zonal cluster location to use with gcloud."
  value       = google_container_cluster.lab.location
}
