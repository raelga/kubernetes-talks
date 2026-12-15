# Blue/green deployment for one service

Version 2 starts alongside version 1. After it is verified, one Service
selector switches traffic between the two deployments. The selector update is
atomic, but endpoint and dataplane updates take time to propagate: requests may
temporarily reach the previous version or time out.

Both Deployments run at full size during the transition, so this strategy needs
capacity for two versions. Rollback is the same selector change in reverse, and
it only changes routing: data written or migrated by green stays.

## Deploy the blue version

Run the commands from this directory:

```sh
kubectl apply -f app-v1.yaml -f service-v1.yaml
kubectl rollout status deployment/my-app-v1
```

On EKS:

```sh
kubectl get service my-app -w
APP_URL="http://$(kubectl get service my-app \
  -o jsonpath='{.status.loadBalancer.ingress[0].hostname}')"
curl "$APP_URL"
```

On Kind, keep a port-forward running in another terminal:

```sh
kubectl port-forward service/my-app 8080:80
```

Then use:

```sh
APP_URL=http://localhost:8080
curl "$APP_URL"
```

The response reports `Version: v1.0.0`.

## Deploy and verify the green version

```sh
kubectl apply -f app-v2.yaml -f service-internal-v2.yaml
kubectl rollout status deployment/my-app-v2
kubectl port-forward service/my-app-internal 8081:80
```

In another terminal, verify green directly:

```sh
curl http://localhost:8081
```

The response reports `Version: v2.0.0`, while `$APP_URL` still reports v1.

## Cut over and rollback

Switch the public Service to green:

```sh
kubectl patch service my-app \
  -p '{"spec":{"selector":{"version":"v2.0.0"}}}'
```

Allow the endpoint changes to propagate before verifying traffic; retry transient
failures during the switch.

On Kind, stop the `service/my-app` port-forward with Ctrl+C and start it again
after the Service endpoints have switched. A port-forward targets a selected
Pod, so an existing connection does not follow Service selector changes.
Then verify:

```sh
curl "$APP_URL"
```

Rollback is the inverse selector change:

```sh
kubectl patch service my-app \
  -p '{"spec":{"selector":{"version":"v1.0.0"}}}'
```

## What can go wrong

- Switching before green is Ready sends traffic to Pods that cannot answer.
- Forgetting to scale down blue leaves double capacity running and paying for it.
- A schema migration that only works with green breaks blue during rollback.
- A Service selector typo matches no Pods: the Service has zero endpoints and
  every request fails.
- Port-forwards do not follow selector changes; use the Service name from inside
  the cluster to observe the cutover.

Allow the endpoint changes to propagate before checking the rollback.

On Kind, restart the `service/my-app` port-forward again before checking:

```sh
curl "$APP_URL"
```

After a successful cutover, point the Service to v2 again and remove v1:

```sh
kubectl patch service my-app \
  -p '{"spec":{"selector":{"version":"v2.0.0"}}}'
kubectl delete deployment my-app-v1
```

## Cleanup

```sh
kubectl delete -f service-internal-v2.yaml --ignore-not-found
kubectl delete -f app-v2.yaml --ignore-not-found
kubectl delete service my-app --ignore-not-found
kubectl delete deployment my-app-v1 --ignore-not-found
```
