# Kubernetes Dashboard

Patch a remote, multi-document manifest and add local objects on top of it. The
Dashboard is retired, but its deployment YAML is a good example: one URL
contains a Namespace, ServiceAccounts, Secrets, RBAC, two Deployments and two
Services.

The point of the exercise is Kustomize, not the Dashboard itself:
`kubernetes/dashboard` is archived, and Kubernetes SIG UI points new
installations at Headlamp. The pinned `v2.7.0` manifest still deploys and keeps
the exercise reproducible.

## What the kustomization does

```yaml
resources:
  - https://raw.githubusercontent.com/kubernetes/dashboard/v2.7.0/aio/deploy/recommended.yaml
  - cluster-admin-dashboard-rbac.yaml
```

- The URL is fetched on every build.
- `cluster-admin-dashboard-rbac.yaml` is a local file: a ServiceAccount, a
  ClusterRoleBinding to `cluster-admin` and a long-lived token Secret. The
  Dashboard needs it because the upstream manifest ships a ServiceAccount with
  read-only access to a couple of resources.
- The patch turns the ClusterIP Service into a LoadBalancer.

## Why a JSON 6902 patch

```yaml
patches:
  - target:
      kind: Service
      name: kubernetes-dashboard
      namespace: kubernetes-dashboard
    patch: |-
      - op: replace
        path: /spec/type
        value: LoadBalancer
```

The upstream objects declare `namespace: kubernetes-dashboard`. A strategic
merge patch that omits the namespace does not match them:

```text
error: no resource matches strategic merge patch
"Service.v1.[noGrp]/kubernetes-dashboard.[noNs]"
```

An explicit `target` selects the object by namespace, kind and name, which is
unambiguous and does not require copying labels from the remote file. `op:
replace` sets the field precisely; use `add` for a field that may be missing.

## Render before applying

```bash
kubectl kustomize .
```

Check that `Service/kubernetes-dashboard` is now `type: LoadBalancer` and that
the rest of the manifest is untouched.

## Apply

```bash
kubectl apply -k .
kubectl rollout status -n kubernetes-dashboard deployment/kubernetes-dashboard
kubectl get service -n kubernetes-dashboard kubernetes-dashboard
```

On Kind the Service stays `<pending>`: there is no cloud load balancer. Use a
port-forward instead:

```bash
kubectl port-forward -n kubernetes-dashboard service/kubernetes-dashboard 8443:443
```

Open <https://localhost:8443/> and accept the self-signed certificate.

## Log in

```bash
kubectl -n kubernetes-dashboard get secret cluster-admin-dashboard-token \
  -o jsonpath='{.data.token}' | base64 -d; echo
```

Paste the token in the login page. The session now has `cluster-admin`, which is
the reason this file carries a warning.

## Cleanup

```bash
kubectl delete -k . --ignore-not-found
```

The Namespace comes from the remote manifest, and it is listed before the objects
inside it. Deleting the Namespace cascades, so the later objects are already gone
when kustomize reaches them and plain `delete -k` stops with
`secrets "cluster-admin-dashboard-token" not found`. `--ignore-not-found` keeps
the command going and ends with a clean exit.
