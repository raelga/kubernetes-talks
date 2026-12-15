# Patch a remote manifest with Kustomize

The upstream [guestbook all-in-one manifest](https://github.com/kubernetes/examples/blob/master/web/guestbook/all-in-one/guestbook-all-in-one.yaml)
is a single YAML with three Deployments and three Services. We do not copy it
into this repository. Kustomize fetches it during the build and applies our
patch on top:

```text
remote manifest (frontend, redis-leader, redis-follower)
        +
patch-frontend-loadbalancer.yaml (Service/frontend type=LoadBalancer)
        =
rendered objects you can review before applying
```

## Render first

```sh
kubectl kustomize .
```

Look for the `frontend` Service: upstream sets no `type`, so it defaults to
`ClusterIP`; the rendered output adds `type: LoadBalancer`. Everything else is
the upstream content, unchanged.

`kustomize build .` produces the same output; `kubectl kustomize` avoids a
separate installation.

## Apply

```sh
kubectl apply -k .
kubectl rollout status deployment/redis-leader
kubectl rollout status deployment/redis-follower
kubectl rollout status deployment/frontend
kubectl get service frontend
```

On EKS or GKE, `frontend` gets an external address:

```sh
kubectl get service frontend -w
curl "http://$(kubectl get service frontend -o jsonpath='{.status.loadBalancer.ingress[0].hostname}{.status.loadBalancer.ingress[0].ip}')/"
```

On Kind there is no cloud provider, so the Service stays `<pending>` with an
external IP. Reach it through a port-forward instead; the patch still shows how
a one-line overlay changes a remote manifest:

```sh
kubectl port-forward service/frontend 8080:80
curl http://localhost:8080/
```

## Apple Silicon note

The upstream `redis-follower` image (`gb-redis-follower`) is built for x86-64
only. On an arm64 laptop it starts under emulation and the container crashes
with a segmentation fault, so the follower Pods restart forever while the
leader and the frontend stay healthy.

Replace that one container image with a multi-architecture Redis when you work
on arm64. Add a second patch to the same kustomization:

```yaml
# patch-follower-arm64.yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: redis-follower
spec:
  template:
    spec:
      containers:
        - name: follower
          image: redis:8.2-alpine
          args: ["redis-server", "--replicaof", "redis-leader", "6379"]
```

```yaml
patches:
  - path: patch-frontend-loadbalancer.yaml
  - path: patch-follower-arm64.yaml
```

This is the same mechanism as the Service patch, now targeting a Deployment:
`kubectl kustomize .` shows both changes before you apply anything. On x86
machines and on regional EKS or GKE node pools you do not need it.

## Why patch instead of copying

- The upstream file keeps tracking fixes to images, probes and labels.
- The overlay records only the local decision (`type: LoadBalancer`), so diffs
  stay small and reviewable.
- The same overlay can add more patches later: replicas, resources, an Ingress,
  or a namespace, without forking the manifest.

Patches match objects by `apiVersion`, `kind`, `name` and, when needed,
`namespace`. Keep those stable in the upstream manifest, or the patch silently
applies to nothing. `kubectl kustomize .` is the check: if the expected change is
not in the output, the patch did not match.

## Cleanup

```sh
kubectl delete -k .
```

Deleting with `-k` uses the same rendered objects, so the remote file is fetched
again. If the upstream manifest changed in between, review the output before
deleting.
