# Ingress with GKE

On GKE, an Ingress becomes a Google Cloud HTTP(S) load balancer. There is no
proxy Pod to install: the cluster reconciles the load balancer for you.

GKE Ingress does not rewrite paths. To route one host per cat, each rule sends
`/` to the right Service.

## Deploy

```sh
kubectl apply -f 01-cats.yaml
kubectl apply -f 02-ingress-gke.yaml
kubectl get ingress cats-gke
```

Wait until the Ingress has an `ADDRESS`.

## Try the hosts

```sh
IP=$(kubectl get ingress cats-gke -o jsonpath='{.status.loadBalancer.ingress[0].ip}')

for cat in blanca lia liam neu gatet; do
  curl -s -o /dev/null -w "${cat}: %{http_code}\n" \
    -H "Host: ${cat}.cats.example.com" "http://${IP}/"
done
```

All five hosts return `200`. An unknown host returns `404`.

The load balancer can take a moment to start answering; repeat the requests if
the first ones fail.

## What to remember

- GKE builds the load balancer outside the cluster.
- Use the `kubernetes.io/ingress.class: "gce"` annotation; GKE does not read
  `spec.ingressClassName`.
- Host-based rules avoid the need for path rewrites.

## Cleanup

```sh
kubectl delete -f 02-ingress-gke.yaml -f 01-cats.yaml
```
