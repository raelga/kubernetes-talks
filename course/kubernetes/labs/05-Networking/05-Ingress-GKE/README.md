# Ingress with GKE

GKE creates an external HTTP(S) load balancer from an Ingress. This exercise
routes one host per cat and keeps `/` as the backend path.

## Deploy

```sh
kubectl apply -f 01-cats.yaml
kubectl apply -f 02-ingress-gke.yaml
kubectl get ingress cats-gke -w
```

## Test

Wait for the `ADDRESS` and request each host:

```sh
IP=$(kubectl get ingress cats-gke -o jsonpath='{.status.loadBalancer.ingress[0].ip}')
for cat in blanca lia liam neu gatet; do
  printf '%s: ' "$cat"
  curl -s -H "Host: ${cat}.cats.example.com" "http://${IP}/" | head -1
done
```

## Cleanup

```sh
kubectl delete -f 02-ingress-gke.yaml -f 01-cats.yaml
```
