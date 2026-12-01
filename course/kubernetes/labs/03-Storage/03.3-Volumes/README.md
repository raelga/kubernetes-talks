# Persistent Volumes

Pods are ephemeral — when a pod is deleted, its filesystem is lost. To persist data across pod restarts, Kubernetes provides **Persistent Volumes (PV)** and **Persistent Volume Claims (PVC)**.

- **PersistentVolume (PV)**: A piece of storage provisioned by an administrator or dynamically by a StorageClass.
- **PersistentVolumeClaim (PVC)**: A request for storage by a pod. The PVC binds to an available PV.
- **StorageClass**: Defines how to dynamically provision PVs (e.g., SSD, HDD, network storage).

The key concept: **PVCs outlive pods**. Deleting a pod does not delete the PVC or its data.

### How the pieces fit together

- A **pod volume** is a directory made available to containers through `volumeMounts`. Its source can be an `emptyDir`, a ConfigMap, a PVC, or another supported volume type; a pod volume is not itself a PersistentVolume.
- A **PersistentVolume (PV)** represents a cluster storage resource. A PV can be provisioned dynamically or prepared in advance by an administrator.
- A **PersistentVolumeClaim (PVC)** is a namespaced request for storage with a size and access mode. Kubernetes binds it to a suitable PV, and the pod refers to the claim rather than a particular disk. The claim lets pods use storage without knowing how it was provisioned, and can outlive a pod.
- A **StorageClass** describes how storage is provisioned and bound; it is not the storage or the data itself. A PVC can select a class, or use the cluster's default class when one exists.

With **dynamic provisioning**, a compatible StorageClass and provisioner create a PV for the claim. With **static provisioning**, an administrator creates a suitable PV first and Kubernetes binds the claim to it. Binding can happen immediately or wait until a pod is scheduled, depending on the StorageClass. A PVC is not required for every pod volume: `emptyDir`, for example, needs no claim but does not survive pod deletion.

This lab also uses an **emptyDir** volume, which is a temporary directory that exists for the lifetime of the pod (shared between containers, but lost when the pod is deleted).

## Create the PVC

```sh
kubectl apply -f 01-pvc.yaml
```

```
persistentvolumeclaim/volumen-pvc created
```

Check the PVC status:

```sh
kubectl get pvc volumen-pvc
```

```
NAME          STATUS    VOLUME   CAPACITY   ACCESS MODES   STORAGECLASS   AGE
volumen-pvc   Pending                                      standard       5s
```

With Kind's `standard` StorageClass, the PVC stays `Pending` until a pod uses it because its binding mode is `WaitForFirstConsumer`. Other StorageClasses may bind immediately. A PVC can also remain pending if no suitable PV or working provisioner is available; inspect `kubectl describe pvc volumen-pvc` and `kubectl get storageclass`.

## Create the pod

The pod mounts two volumes:
- `/data` — backed by the PVC (persistent)
- `/tmp-data` — backed by emptyDir (ephemeral)

```sh
kubectl apply -f 02-shell.yaml
```

```
pod/shell-volumes created
```

```sh
kubectl wait --for=condition=Ready pod/shell-volumes --timeout=60s
```

Check the PVC again — it should now be `Bound`:

```sh
kubectl get pvc volumen-pvc
```

```
NAME          STATUS   VOLUME                                     CAPACITY   ACCESS MODES   STORAGECLASS   AGE
volumen-pvc   Bound    pvc-xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx   3Gi        RWO            standard       30s
```

Trace the claim to its bound PV and inspect the StorageClass:

```sh
PV=$(kubectl get pvc volumen-pvc -o jsonpath='{.spec.volumeName}')
kubectl describe pvc volumen-pvc
kubectl describe pv "$PV"
kubectl get storageclass
```

Compare the PVC's requested size and access mode with the PV's capacity and access modes. The PVC also shows the selected StorageClass; the PV identifies its backing storage and reclaim policy. Names, provisioners and policies depend on the cluster. If a statically provisioned PV is used without a StorageClass, there may be no class to inspect.

## Write data to the persistent volume

```sh
kubectl exec shell-volumes -- sh -c 'echo "Hello from the first pod!" > /data/test.txt'
kubectl exec shell-volumes -- cat /data/test.txt
```

```
Hello from the first pod!
```

Also write data to the emptyDir volume for comparison:

```sh
kubectl exec shell-volumes -- sh -c 'echo "This will be lost" > /tmp-data/ephemeral.txt'
```

## Delete the pod

```sh
kubectl delete -f 02-shell.yaml
```

```
pod "shell-volumes" deleted
```

Check that the PVC still exists:

```sh
kubectl get pvc volumen-pvc
```

```
NAME          STATUS   VOLUME                                     CAPACITY   ACCESS MODES   STORAGECLASS   AGE
volumen-pvc   Bound    pvc-xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx   3Gi        RWO            standard       60s
```

The PVC is still `Bound` — the data persists even though the pod is gone.

## Recreate the pod and verify data persistence

```sh
kubectl apply -f 02-shell.yaml
kubectl wait --for=condition=Ready pod/shell-volumes --timeout=60s
```

Check the persistent volume — data is still there:

```sh
kubectl exec shell-volumes -- cat /data/test.txt
```

```
Hello from the first pod!
```

Check the emptyDir — data is gone (new pod, new emptyDir):

```sh
kubectl exec shell-volumes -- cat /tmp-data/ephemeral.txt
```

```
cat: can't open '/tmp-data/ephemeral.txt': No such file or directory
```

This demonstrates the key difference: **PVC data survives pod deletion**, while **emptyDir data does not**.

## emptyDir with Memory backing (tmpfs)

By default emptyDir uses the node's disk. Setting `medium: Memory` makes Kubernetes back it with a **tmpfs** (RAM-backed filesystem) instead. This means:

- Reads and writes never touch the node's disk — useful for sensitive scratch data or very fast I/O.
- The volume counts against the container's memory limit.
- A `sizeLimit` caps how much RAM the volume can consume.

```sh
kubectl apply -f 03-emptydir-memory.yaml
kubectl wait --for=condition=Ready pod/emptydir-memory --timeout=60s
```

Confirm it is mounted as tmpfs:

```sh
kubectl exec emptydir-memory -- mount | grep /cache
```

```
tmpfs on /cache type tmpfs (rw,relatime,size=32768k,inode64,noswap)
```

Check the 32 Mi size limit:

```sh
kubectl exec emptydir-memory -- df -h /cache
```

```
Filesystem      Size  Used Avail Use% Mounted on
tmpfs            32M  4.0K   32M   1% /cache
```

Write and read — it works like any other directory but is backed by RAM:

```sh
kubectl exec emptydir-memory -- bash -c 'echo "fast data" > /cache/item.txt && cat /cache/item.txt'
```

```
fast data
```

> ℹ️ For inter-container sharing via emptyDir, see the [Multi-container Pods lab](../../01-Pods/01.3-Multi/) which covers the sidecar pattern in detail.

### Cleanup

```sh
kubectl delete -f 02-shell.yaml
kubectl delete -f 01-pvc.yaml
kubectl delete -f 03-emptydir-memory.yaml
```
