# Kustomize

Kustomize composes plain YAML: it takes existing manifests, layers patches on
top and renders a single output. There are no templates and no placeholders to
learn, so what you review is close to what the cluster receives.

Four examples, in this order:

- [environments](environments/README.md): one application with `base` and
  `dev`, `stage` and `prod` overlays. Start here to see how Kustomize reuses a
  base and changes replicas, resources and configuration per environment.
- [dashboard](dashboard/README.md): patch a remote manifest with a JSON 6902
  patch and an explicit target, and add local RBAC on top of it.
- [guestbook](guestbook/README.md): patch a manifest hosted on the internet.
  Kustomize fetches the upstream guestbook and turns its `frontend` Service into
  a LoadBalancer, without copying the file into the repository.
- [Argo CD](argocd/): overlays that install Argo CD and expose it with a
  LoadBalancer service or with NGINX Ingress.

## Remote resources

`resources` accepts a URL, not just a local path:

```yaml
resources:
  - https://raw.githubusercontent.com/kubernetes/examples/refs/heads/master/web/guestbook/all-in-one/guestbook-all-in-one.yaml
```

The file is downloaded on every build, so `kubectl kustomize .` shows exactly
what will be applied. This is useful to adopt upstream YAML with a small local
delta, and risky when the remote file changes without notice: pin a commit or
tag instead of a branch when the result must be reproducible.

## Argo CD with Kustomize

The overlays install Argo CD in the `argocd` namespace. Choose one exposure method; applying another overlay updates the same installation.

## LoadBalancer service

```sh
kubectl apply -k argocd/service
kubectl rollout status -n argocd deployment/argocd-server --timeout=300s
```

On EKS, wait for the external hostname:

```sh
kubectl get service argocd-server -n argocd -w
```

Open `https://<EXTERNAL-HOSTNAME>/` and accept the self-signed certificate.

On Kind, use a port-forward instead:

```sh
kubectl port-forward -n argocd service/argocd-server 8080:443
```

Open <https://localhost:8080/> and accept the self-signed certificate.

## NGINX Ingress

This overlay requires ingress-nginx, cert-manager, a ready `letsencrypt-production` ClusterIssuer, and DNS records for the hosts in `argocd/ingress/ingress.yaml`. Change those hosts to domains you control before applying it.

```sh
kubectl apply -k argocd/ingress
kubectl get ingress -n argocd
```

## Initial login

```sh
kubectl get secret argocd-initial-admin-secret -n argocd \
  -o jsonpath='{.data.password}' | base64 -d; echo
```

The username is `admin`.

## Cleanup

Delete the overlay that is currently applied:

```sh
kubectl delete -k argocd/service
# or: kubectl delete -k argocd/ingress
```
