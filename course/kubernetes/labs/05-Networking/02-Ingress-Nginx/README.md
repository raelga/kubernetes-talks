# Path-based Ingress with ingress-nginx

One Ingress routes `/blanca`, `/lia`, `/liam`, `/neu` and `/gatet` to five Deployments of three replicas each. ingress-nginx strips the path prefix before forwarding, so every cat keeps serving `/`.

## Install ingress-nginx

On EKS, let the controller create a Classic ELB:

```sh
helm repo add ingress-nginx https://kubernetes.github.io/ingress-nginx
helm repo update
helm upgrade --install ingress-nginx ingress-nginx/ingress-nginx \
  --namespace ingress-nginx --create-namespace \
  --set controller.service.type=LoadBalancer --wait --timeout=10m
kubectl -n ingress-nginx get service ingress-nginx-controller -w
```

The Service publishes an `*.elb.amazonaws.com` hostname and is billed while it exists. On Kind, keep it internal and use `port-forward`:

```sh
helm upgrade --install ingress-nginx ingress-nginx/ingress-nginx \
  --namespace ingress-nginx --create-namespace \
  --set controller.service.type=ClusterIP --wait --timeout=10m
kubectl -n ingress-nginx port-forward service/ingress-nginx-controller 8080:80
```

## Deploy the cats

```sh
kubectl apply -f 01-cats.yaml
kubectl apply -f 02-ingress-nginx.yaml
for cat in blanca lia liam neu gatet; do
  kubectl rollout status deployment/cat-$cat --timeout=180s
done
kubectl get ingress cats
```

`02-ingress-nginx.yaml` uses `nginx.ingress.kubernetes.io/rewrite-target: /` and has no `host` rule, so any HTTP host works.

## Test the routing

With the EKS load balancer:

```sh
LB=$(kubectl -n ingress-nginx get service ingress-nginx-controller \
  -o jsonpath='{.status.loadBalancer.ingress[0].hostname}')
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

Unknown paths return `404`. On Kind, replace the URL with `http://localhost:8080/${cat}` while the port-forward runs.

| Request | Service | Deployment |
|---|---|---|
| `GET /blanca` | `cat-blanca` | `cat-blanca` (3 Pods) |
| `GET /lia` | `cat-lia` | `cat-lia` (3 Pods) |
| `GET /liam` | `cat-liam` | `cat-liam` (3 Pods) |
| `GET /neu` | `cat-neu` | `cat-neu` (3 Pods) |
| `GET /gatet` | `cat-gatet` | `cat-gatet` (3 Pods) |

## Cleanup

```sh
kubectl delete -f 02-ingress-nginx.yaml -f 01-cats.yaml
helm uninstall ingress-nginx -n ingress-nginx
kubectl delete namespace ingress-nginx
```

Check that the cloud controller did not leave a load balancer behind.
