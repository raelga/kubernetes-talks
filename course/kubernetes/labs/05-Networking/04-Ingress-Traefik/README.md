# Path-based routing with Traefik

Traefik routes traffic with its own CRDs (`IngressRoute`, `Middleware`) instead of Ingress annotations. This lab routes `/blanca`, `/lia`, `/liam`, `/neu` and `/gatet` to five Deployments and strips each prefix with a `replacePathRegex` middleware.

## Install Traefik

```sh
helm repo add traefik https://traefik.github.io/charts
helm repo update
helm upgrade --install traefik traefik/traefik \
  --namespace traefik --create-namespace \
  --wait --timeout=10m
kubectl -n traefik get service traefik -w
```

The chart installs the Traefik CRDs and, with its default `service.spec.type: LoadBalancer`, publishes an `*.elb.amazonaws.com` hostname on EKS. If the Service stays `<pending>` (cloud permissions or quota), keep it internal with `--set service.spec.type=ClusterIP` and use `kubectl -n traefik port-forward service/traefik 8080:80`.

## Deploy the cats

```sh
kubectl apply -f 01-cats.yaml
for cat in blanca lia liam neu gatet; do
  kubectl rollout status deployment/cat-$cat --timeout=180s
done
kubectl apply -f 02-middlewares.yaml
kubectl apply -f 03-ingressroute.yaml
kubectl get ingressroute,middleware
```

`02-middlewares.yaml` defines one `replacePathRegex` per cat. `03-ingressroute.yaml` matches each prefix and attaches the matching middleware:

```yaml
routes:
  - match: PathPrefix(`/blanca`)
    kind: Rule
    services:
      - name: cat-blanca
        port: 80
    middlewares:
      - name: strip-blanca
```

## Test the routing

```sh
LB=$(kubectl -n traefik get service traefik -o jsonpath='{.status.loadBalancer.ingress[0].hostname}')
for cat in blanca lia liam neu gatet; do
  printf '%s: ' "$cat"
  curl -s -o /dev/null -w '%{http_code}\n' "http://${LB}/${cat}"
done
```

```text
blanca: 200
lia: 200
liam: 200
neu: 200
gatet: 200
```

The load-balancer hostname can appear before it accepts traffic; retry until the first request succeeds.

Unknown paths return `404` from Traefik. Compare this with the ingress-nginx lab: same result, different controller and configuration model (CRDs and `Middleware` instead of annotations).

## Cleanup

```sh
kubectl delete -f 03-ingressroute.yaml -f 02-middlewares.yaml -f 01-cats.yaml
helm uninstall traefik -n traefik
kubectl delete namespace traefik
```

The Traefik CRDs are cluster-scoped and remain after the release; delete them only if the cluster will not run Traefik again.
