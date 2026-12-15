# Ramped deployment

Version 2 gradually replaces version 1 with a rolling update. This example keeps
all nine replicas available with `maxUnavailable: 0` and adds at most two surge
replicas.

![Kubernetes ramped deployment](grafana-ramped.png)

## Why use it

A rolling update replaces Pods in batches, so the Service keeps endpoints
available throughout. It needs no second environment and no traffic switch: the
Deployment controller and the Service do the work.

The trade-off is that two versions serve traffic at the same time. Requests can
reach v1 or v2 during the rollout, so the API and the data model must be
compatible in both directions.

## How the rollout is controlled

| Field | Meaning |
|---|---|
| `maxSurge` | Extra Pods allowed above the desired count during the update |
| `maxUnavailable` | Pods allowed to be unavailable, relative to the desired count |
| `minReadySeconds` | A new Pod must stay Ready this long before it counts as available |
| `progressDeadlineSeconds` | Time without progress before the rollout is reported as failed |
| `terminationGracePeriodSeconds` | Time between SIGTERM and SIGKILL for old Pods |

Rules that matter in practice:

- Readiness probes decide when a new Pod receives traffic. Without one, traffic
  reaches the container as soon as it starts.
- Old Pods keep serving until new Pods are available, so `maxUnavailable: 0`
  preserves capacity but requires room for the surge.
- Terminating Pods still consume resources until their grace period ends. During
  the overlap the node can need more capacity than `replicas + maxSurge`.
- `progressDeadlineSeconds` reports a stalled rollout in the Deployment
  conditions; it does **not** roll back automatically. An operator or CI system
  must decide to undo.
- `kubectl rollout pause` freezes progress, which is useful to inspect a partial
  rollout before continuing.


## Deploy version 1

Run the commands from this directory:

```sh
kubectl apply -f app-v1.yaml
kubectl rollout status deployment/my-app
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

## Roll out version 2

Apply the update and pause it after the first surge Pods appear:

```sh
kubectl apply -f app-v2.yaml
kubectl rollout pause deployment/my-app
kubectl get pods -L version
```

Both versions should be visible. Resume and wait for completion:

```sh
kubectl rollout resume deployment/my-app
kubectl rollout status deployment/my-app
```

On Kind, restart the port-forward after the rollout: it targets one v1 Pod,
which is replaced during the update. Then verify:

```sh
curl "$APP_URL"
```

The response reports `Version: v2.0.0`.

Rollback remains available through the Deployment history:

```sh
kubectl rollout undo deployment/my-app
kubectl rollout status deployment/my-app
```

Rollback is another rolling update in the opposite direction, not a time
machine: it restores the Pod template but does not reverse migrations, messages
or external side effects.

## Observe a stalled rollout

Deploy an image that cannot be pulled and watch the Deployment condition:

```sh
kubectl set image deployment/my-app my-app=raelga/k8s-deployment-strategies:does-not-exist
kubectl rollout status deployment/my-app
kubectl get deployment my-app -o jsonpath='{.status.conditions}'
```

The rollout stops instead of replacing healthy Pods with broken ones: old Pods
keep serving. After `progressDeadlineSeconds`, the condition reports
`Progressing=False` with reason `ProgressDeadlineExceeded`. Roll back to recover:

```sh
kubectl rollout undo deployment/my-app
```

## Cleanup

```sh
kubectl delete -f app-v2.yaml --ignore-not-found
kubectl delete service my-app --ignore-not-found
```