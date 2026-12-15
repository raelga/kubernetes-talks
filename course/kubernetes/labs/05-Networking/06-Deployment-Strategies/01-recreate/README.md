# Recreate deployment

Version 1 is stopped before version 2 starts. The strategy uses no surge
capacity, but the Service has no ready endpoints during the replacement.

![Kubernetes recreate deployment](grafana-recreate.png)

## Why use it

Recreate is the simplest and cheapest strategy: one version at a time, no
overlap, no double capacity. It is a reasonable choice for batch tools, internal
services with a maintenance window, or applications that cannot run two versions
simultaneously (exclusive locks, singleton migrations, incompatible schemas).

The cost is a hard outage: from the moment the old Pods terminate until the new
ones pass readiness, the Service has no endpoints. The blast radius is the whole
service, and rollback means another full restart.


## Deploy version 1

Run the commands from this directory:

```sh
kubectl apply -f app-v1.yaml
kubectl rollout status deployment/my-app
```

On EKS, wait for the load-balancer hostname and set the URL:

```sh
kubectl get service my-app -w
APP_URL="http://$(kubectl get service my-app \
  -o jsonpath='{.status.loadBalancer.ingress[0].hostname}')"
curl "$APP_URL"
```

On Kind, keep this port-forward running in another terminal:

```sh
kubectl port-forward service/my-app 8080:80
```

Then set the URL and test it:

```sh
APP_URL=http://localhost:8080
curl "$APP_URL"
```

The response reports `Version: v1.0.0`.

## Replace it with version 2

### Observe the outage through a stable path

A port-forward targets one Pod, so it dies with that Pod and is not a reliable
way to measure downtime. Send requests from inside the cluster to the Service
name instead: the Service IP and DNS entry stay stable across the rollout.

In a second terminal:

```sh
kubectl run recreate-client --rm -i --restart=Never \
  --image=curlimages/curl:8.17.0 -- \
  sh -c 'ok=0; fail=0; for i in $(seq 1 90); do
    if curl -s --max-time 2 http://my-app >/dev/null; then ok=$((ok+1)); else fail=$((fail+1)); fi
    sleep 0.5
  done; echo "ok=$ok fail=$fail"'
```

Apply version 2 while it runs:

```sh
kubectl apply -f app-v2.yaml
kubectl rollout status deployment/my-app
```

On Kind, restart the port-forward after the rollout: the old forward targets a
v1 Pod that has been terminated. Then run:

```sh
curl "$APP_URL"
```

The response now reports `Version: v2.0.0`.

The client reports a non-zero `fail` count: those are the requests that arrived
while no Pod was ready. On a fast local cluster the window is short (a few
seconds); on a real cluster it lasts as long as image pull and startup take.
Increase the probe interval to catch it more easily.

## Failure scenarios and limits

- New image fails to start: the Service stays without endpoints until the
  Deployment is fixed or rolled back; this strategy has no old version to fall
  back to automatically.
- `terminationGracePeriodSeconds` delays the shutdown, extending the outage.
- Pods terminate and start sequentially by default (`maxUnavailable: 1`,
  `maxSurge: 0` for Recreate), so the gap includes termination plus startup.
- `kubectl rollout undo` restores the previous template but cannot undo
  migrations or side effects the short-lived v2 already caused.

## Cleanup

```sh
kubectl delete -f app-v2.yaml --ignore-not-found
kubectl delete service my-app --ignore-not-found
```
