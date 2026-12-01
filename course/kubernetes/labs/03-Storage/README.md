# Storage

Kubernetes provides several mechanisms to manage configuration, sensitive data, and persistent storage for pods.

## Prerequisites

- A running Kubernetes cluster (e.g., [Kind](../00-Kind/README.md))
- `kubectl` configured to communicate with the cluster
- For the PVC exercises (03.3 and 03.5), a default StorageClass with a working dynamic provisioner, or suitable pre-provisioned PVs. Check `kubectl get storageclass` before starting; cloud provisioning may incur charges.

## Labs

| Lab | Topic | Description |
|-----|-------|-------------|
| [03.1-ConfigMaps](03.1-ConfigMaps/) | ConfigMaps | Inject configuration as environment variables or mounted files. Live updates without pod restart. |
| [03.2-Secrets](03.2-Secrets/) | Secrets | Store and inject sensitive data (passwords, tokens). Base64 encoding and volume mounting. |
| [03.3-Volumes](03.3-Volumes/) | Persistent Volumes | Data persistence across pod restarts using PersistentVolumeClaims. |
| [03.4-DownwardAPI](03.4-DownwardAPI/) | Downward API | Expose pod metadata (name, namespace, IP, labels, annotations) to containers. |
| [03.5-AllVolumes](03.5-AllVolumes/) | All volume types | Capstone: ConfigMap, Secret, PVC, emptyDir (disk + Memory), and DownwardAPI all in one pod. |
