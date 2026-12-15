# Gateway API with Traefik

Gateway API is the successor to Ingress. Instead of one resource with
controller-specific annotations, it splits the problem into roles:

| Resource | Owner | Purpose |
|---|---|---|
| `GatewayClass` | Infrastructure | Which controller implements gateways |
| `Gateway` | Cluster operator | Listener, ports, TLS, allowed namespaces |
| `HTTPRoute` | Application team | Hosts, paths, filters and backends |

Traefik implements Gateway API. This lab serves the same five cats through an
`HTTPRoute` instead of an `IngressRoute`, which makes it a useful comparison with
the Ingress example in the parent directory.

## Prerequisites

A cluster and Helm. Install the Gateway API CRDs once per cluster:

```sh
kubectl apply -f https://github.com/kubernetes-sigs/gateway-api/releases/download/v1.6.0/standard-install.yaml
kubectl get crd gateways.gateway.networking.k8s.io
```

Install Traefik with the Gateway provider enabled and without its default
Gateway, so this lab creates its own:

```sh
helm repo add traefik https://traefik.github.io/charts
helm repo update
helm upgrade --install traefik traefik/traefik \
  --namespace traefik --create-namespace \
  --set providers.kubernetesGateway.enabled=true \
  --set gateway.enabled=false \
  --set ports.web.port=80 \
  --wait
kubectl get gatewayclass
```

`gatewayclass/traefik` should be accepted.

`ports.web.port=80` maps a Traefik entry point to port 80, which is what the
Gateway listener requests. Without it the listener is rejected with
`no matching entryPoint for port 80`. If you prefer the chart default, change the
listener to port 8000 instead.

## Deploy the application, Gateway and route

```sh
kubectl apply -f ../01-cats.yaml
kubectl apply -f 01-gateway.yaml -f 02-httproute.yaml
kubectl get gateway,httproute
kubectl wait --for=condition=Accepted gateway/cats --timeout=120s
```

The Gateway declares one HTTP listener. The HTTPRoute attaches to it and sends
each path prefix to its own Service, rewriting `/blanca` to `/` before
forwarding.

## Test the routes

```sh
LB=$(kubectl -n traefik get service traefik \
  -o jsonpath='{.status.loadBalancer.ingress[0].hostname}')

for cat in blanca lia liam neu gatet; do
  curl -s -o /dev/null -w "${cat}: %{http_code}\n" "http://${LB}/${cat}"
done
```

Five `200`s; any other path returns `404`.

On Kind, or when the load balancer stays pending, use a port-forward:

```sh
kubectl -n traefik port-forward service/traefik 8080:80
# in another terminal
curl -s -o /dev/null -w '%{http_code}\n' http://localhost:8080/blanca
```

## Why this matters

- Routing rules are standard resources, so the same `HTTPRoute` works with
  another Gateway API implementation.
- `Gateway` and `HTTPRoute` can be owned by different teams; RBAC follows the
  role split.
- Filters such as `URLRewrite`, header modification and traffic splitting are
  part of the API instead of controller annotations.
- Ingress still works, but ingress-nginx is retired upstream and new features
  land in Gateway API.

## Failure scenarios

- CRDs not installed: the API rejects `Gateway` and `HTTPRoute` as unknown kinds.
- `gatewayClassName` mismatch: the Gateway is not accepted and routes never
  attach.
- Listener port without a matching entry point: `Gateway` reports
  `ListenersNotValid` with `no matching entryPoint for port 80`.
- `parentRefs` name or namespace wrong: the HTTPRoute is not attached to the
  Gateway.
- `allowedRoutes` restricted to another namespace: a route in this namespace is
  rejected.
- Backend name or port wrong: requests return `500` or `503`, not `404`.

## Cleanup

```sh
kubectl delete -f 02-httproute.yaml -f 01-gateway.yaml
kubectl delete -f ../01-cats.yaml
helm uninstall traefik -n traefik
kubectl delete namespace traefik
kubectl delete -f https://github.com/kubernetes-sigs/gateway-api/releases/download/v1.6.0/standard-install.yaml
```

Remove the Gateway API CRDs only if no other workload in the cluster uses them.
