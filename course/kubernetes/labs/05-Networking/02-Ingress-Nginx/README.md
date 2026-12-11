# Ingress with ingress-nginx

A Service exposes one application. An Ingress publishes several applications
under the same HTTP address and routes requests by path or host.

The Ingress is only a description. A controller reads it and configures a real
reverse proxy. Here we use ingress-nginx.

The cats application only serves `/`. The Ingress rewrites `/blanca` to `/`, so
each cat can answer normally.

## Install the controller

```sh
helm repo add ingress-nginx https://kubernetes.github.io/ingress-nginx
helm repo update
helm upgrade --install ingress-nginx ingress-nginx/ingress-nginx \
  --namespace ingress-nginx --create-namespace \
  --set controller.service.type=LoadBalancer --wait
kubectl -n ingress-nginx get service ingress-nginx-controller
```

The Service gets an AWS load-balancer hostname. If it is still pending, wait a
moment and check again.

## Deploy the cats

```sh
kubectl apply -f 01-cats.yaml -f 02-ingress-nginx.yaml
kubectl get ingress cats
```

## Try the routes

```sh
LB=$(kubectl -n ingress-nginx get service ingress-nginx-controller \
  -o jsonpath='{.status.loadBalancer.ingress[0].hostname}')

for cat in blanca lia liam neu gatet; do
  curl -s -o /dev/null -w "${cat}: %{http_code}\n" "http://${LB}/${cat}"
done
```

All five paths return `200`. A path that is not in the Ingress returns `404`.

If the load balancer is not answering yet, give it a moment and repeat the
requests.

## What to remember

- The Ingress holds routing rules; the controller does the work.
- `path` and `pathType` decide which requests match.
- `rewrite-target` changes the path before it reaches the application.

## Cleanup

```sh
kubectl delete -f 02-ingress-nginx.yaml -f 01-cats.yaml
helm uninstall ingress-nginx -n ingress-nginx
kubectl delete namespace ingress-nginx
```
