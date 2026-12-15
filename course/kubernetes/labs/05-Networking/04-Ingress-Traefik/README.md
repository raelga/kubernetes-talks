# Ingress with Traefik

Traefik can use the standard Ingress resource, but it also has its own objects:
`IngressRoute` for routing and `Middleware` for transformations.

This lab repeats the cats example with Traefik. The result is the same as with
ingress-nginx, but the configuration model is different.

## Install Traefik

```sh
helm repo add traefik https://traefik.github.io/charts
helm repo update
helm upgrade --install traefik traefik/traefik \
  --namespace traefik --create-namespace --wait
kubectl -n traefik get service traefik
```

The chart installs the CRDs and creates a load-balancer Service.

## Deploy the cats and the routes

```sh
kubectl apply -f 01-cats.yaml
kubectl apply -f 02-middlewares.yaml -f 03-ingressroute.yaml
kubectl get ingressroute,middleware
```

Each route matches a prefix and uses a middleware to replace that prefix with
`/` before forwarding the request.

## Try the routes

```sh
LB=$(kubectl -n traefik get service traefik \
  -o jsonpath='{.status.loadBalancer.ingress[0].hostname}')

for cat in blanca lia liam neu gatet; do
  curl -s -o /dev/null -w "${cat}: %{http_code}\n" "http://${LB}/${cat}"
done
```

Five `200`s and a `404` for anything else.

## What to remember

- `IngressRoute` describes routing in Traefik's own format.
- `Middleware` transforms requests, here with `replacePathRegex`.
- The controller watches these objects and reloads its configuration.

## Gateway API variant

Traefik also implements Gateway API. The [gateway](gateway/) example serves the
same cats with a standard `Gateway` and `HTTPRoute` instead of `IngressRoute`.
Use it to compare controller-specific objects with the portable API, and as a
migration path: ingress-nginx is retired upstream, and new routing features are
developed in Gateway API.

## Cleanup

```sh
kubectl delete -f 03-ingressroute.yaml -f 02-middlewares.yaml -f 01-cats.yaml
helm uninstall traefik -n traefik
kubectl delete namespace traefik
```
