# RBAC: read-only ServiceAccount

Demonstrate how a Pod authenticates with a ServiceAccount and how a Role and
RoleBinding grant it access to the Kubernetes API.

Run the steps in order and watch the Pod logs; before the RoleBinding exists,
the API rejects the request with `403 Forbidden`.

```sh
kubectl apply -f serviceaccount.yaml
kubectl apply -f pod.yaml
kubectl logs -f service-account-pod
```

The Pod queries its own object every 10 seconds using the mounted token. In
another terminal, grant read access to Pods:

```sh
kubectl apply -f role.yaml
kubectl apply -f rolebinding.yaml
```

The next requests return the Pod as JSON. Check permissions explicitly:

```sh
kubectl auth can-i get pods --as=system:serviceaccount:default:service-account-pod-read
kubectl auth can-i delete pods --as=system:serviceaccount:default:service-account-pod-read
```

Expected: `yes` for `get`, `no` for `delete`.

Remove the RoleBinding to see the requests fail again, then clean up:

```sh
kubectl delete -f rolebinding.yaml
kubectl delete -f pod.yaml -f role.yaml -f serviceaccount.yaml
```
