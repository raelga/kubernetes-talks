# Helm charts and operators

This lab installs Prometheus and ingress-nginx with Helm, deploys Guestbook, and
uses cert-manager to issue a self-signed certificate. Run the commands from this
directory.

Two ideas are demonstrated side by side:

- **Helm** renders and records a release. It runs at install and upgrade time.
- **cert-manager** is an operator: after installation it keeps reconciling
  certificates, Secrets and renewals without further commands.

> **ingress-nginx is retired upstream (March 2026).** There will be no more
> releases, bug fixes or security patches. It stays in this lab as the historical
> baseline for Ingress. For new deployments use Gateway API or a maintained
> controller; see
> [Gateway API with Traefik](../../../05-Networking/04-Ingress-Traefik/gateway/README.md).

## Prometheus

```sh
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm repo update
helm pull prometheus-community/prometheus --untar
```

Inspect what the chart would install before applying it:

```sh
helm template prometheus prometheus/ --namespace monitoring | head -40
```

Prometheus uses persistent volumes. Kind provides the default `standard`
StorageClass. On the AWS Academy EKS stack, mark the existing `gp2` class as
default first:

```sh
kubectl annotate storageclass gp2 \
  storageclass.kubernetes.io/is-default-class=true --overwrite
```

Install Prometheus:

```sh
helm upgrade --install prometheus prometheus-community/prometheus \
  --create-namespace --namespace monitoring --wait --timeout=10m
```

The chart is installed without a version pin to keep the lab current. In a
reproducible environment, pin the chart version and record it.

## ingress-nginx

```sh
helm repo add ingress-nginx https://kubernetes.github.io/ingress-nginx
helm repo update
```

On EKS, expose the controller through an AWS load balancer:

```sh
helm upgrade --install ingress-nginx ingress-nginx/ingress-nginx \
  --namespace ingress-nginx --create-namespace --version 4.15.1 \
  --wait --timeout=10m
kubectl get service ingress-nginx-controller -n ingress-nginx -w
```

On Kind, keep the controller internal and use a port-forward:

```sh
helm upgrade --install ingress-nginx ingress-nginx/ingress-nginx \
  --namespace ingress-nginx --create-namespace --version 4.15.1 \
  --set controller.service.type=ClusterIP --wait --timeout=10m
kubectl port-forward -n ingress-nginx service/ingress-nginx-controller 8080:80
```

Pin `4.15.1` because it is the last chart line before retirement; do not treat
it as a maintained component.

## Guestbook

The upstream all-in-one manifest keeps the images and service names correct, so
deploy it from the Kubernetes examples repository instead of copying it here:

```sh
kubectl apply -f https://raw.githubusercontent.com/kubernetes/examples/refs/heads/master/web/guestbook/all-in-one/guestbook-all-in-one.yaml
kubectl rollout status deployment/redis-leader
kubectl rollout status deployment/redis-follower
kubectl rollout status deployment/frontend
kubectl get service frontend redis-leader redis-follower
```

It creates the `frontend` service on port 80 plus the `redis-leader` and
`redis-follower` backends. The ingress examples route to `frontend` directly;
no extra NodePort service is needed because ingress-nginx reaches ClusterIP
services inside the cluster.

The follower image is x86-64 only. On an arm64 laptop those two Pods crash under
emulation; the frontend still serves traffic because it only writes to the
leader. Apply the arm64 patch described in the
[Kustomize guestbook lab](../02-kustomize/guestbook/README.md#apple-silicon-note)
if you need working followers on Apple Silicon.

```sh
kubectl apply -f guestbook-http-ingress.yaml
```

On EKS, get the ingress controller hostname and send the configured Host header:

```sh
INGRESS_HOST=$(kubectl get service ingress-nginx-controller -n ingress-nginx \
  -o jsonpath='{.status.loadBalancer.ingress[0].hostname}')
curl "http://${INGRESS_HOST}/" -H 'Host: plain.eks-lab.rael.io'
```

On Kind, keep the port-forward running and use:

```sh
curl http://localhost:8080/ -H 'Host: plain.eks-lab.rael.io'
```

## cert-manager and self-signed TLS

cert-manager is an operator: a CRD (`Certificate`), a custom resource (your
request) and a controller that creates the Secret, renews it and reports status.

```sh
helm repo add jetstack https://charts.jetstack.io
helm repo update
helm upgrade --install cert-manager jetstack/cert-manager \
  --namespace cert-manager --create-namespace --version v1.21.3 \
  --set crds.enabled=true --wait --timeout=10m
```

`v1.21.3` supports current Kubernetes releases. Older pins such as `v1.12.0`
predate several API removals and fail on recent clusters.

```sh
kubectl apply -f selfsigned-clusterissuer.yaml
kubectl wait --timeout=60s --for=condition=Ready clusterissuer/selfsigned
kubectl wait --timeout=60s -n cert-manager \
  --for=condition=Ready certificate/rael-ca
kubectl wait --timeout=60s --for=condition=Ready clusterissuer/rael-ca

kubectl apply -f guestbook-selfsigned-ingress.yaml
kubectl wait --timeout=180s --for=condition=Ready \
  certificate/ssl.eks-lab.rael.io-cert
```

### Observe reconciliation

```sh
kubectl get certificate -n default
kubectl describe certificate ssl.eks-lab.rael.io-cert
kubectl get secret ssl.eks-lab.rael.io-cert -o yaml | head
```

`describe` shows the conditions (`Ready=True`), the issuer, the renewal window
and the events. Delete the Secret and watch the controller recreate it:

```sh
kubectl delete secret ssl.eks-lab.rael.io-cert
kubectl get secret ssl.eks-lab.rael.io-cert -w
```

That is the difference between Helm and an operator: nothing was re-applied
manually, and no release revision changed. The controller observed a difference
and corrected it.

On EKS:

```sh
curl --insecure "https://${INGRESS_HOST}/" -H 'Host: ssl.eks-lab.rael.io'
```

On Kind, forward HTTPS in another terminal and then connect locally:

```sh
kubectl port-forward -n ingress-nginx service/ingress-nginx-controller 8443:443
curl --insecure https://localhost:8443/ -H 'Host: ssl.eks-lab.rael.io'
```

## Production certificates

`letsencrypt-production-clusterissuer.yaml` and
`guestbook-letsencrypt-production-ingress.yaml` are optional. Before applying
them, replace the email and hostnames with values you control and point their
public DNS records at the ingress controller. Do not request production
certificates for placeholder domains.

## Additional hello application

```sh
helm repo add cloudecho https://cloudecho.github.io/charts/
helm repo update
helm upgrade --install hello cloudecho/hello --version 0.1.2
kubectl apply -f hello+guestbook-selfsigned-ingress.yaml
```

## Cleanup

```sh
kubectl delete -f hello+guestbook-selfsigned-ingress.yaml --ignore-not-found
helm uninstall hello --ignore-not-found
kubectl delete -f guestbook-selfsigned-ingress.yaml --ignore-not-found
kubectl delete -f guestbook --ignore-not-found
kubectl delete -f selfsigned-clusterissuer.yaml --ignore-not-found
kubectl delete clusterissuer rael-ca --ignore-not-found
helm uninstall cert-manager -n cert-manager
kubectl delete crd -l app.kubernetes.io/instance=cert-manager --ignore-not-found
helm uninstall ingress-nginx -n ingress-nginx
helm uninstall prometheus -n monitoring
kubectl delete namespace cert-manager ingress-nginx monitoring --ignore-not-found
```
