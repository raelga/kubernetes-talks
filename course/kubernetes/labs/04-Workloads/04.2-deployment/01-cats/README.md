# Deployment

A **Deployment** manages ReplicaSets and provides declarative updates for Pods. Instead of editing Pods directly, you describe the desired state and the Deployment controller changes the actual state at a controlled rate. It adds the features a bare ReplicaSet lacks:

- **Rolling updates** — replace Pods gradually, subject to availability and application behavior.
- **Rollback** — revert the Pod template to a previous revision if something breaks.
- **Revision history** — track changes to the Pod template.

The `01-cats.yaml` manifest defines a Deployment of **5 replicas** with a `RollingUpdate` strategy (`maxSurge: 2`, `maxUnavailable: 1`).

## Deploy the application

```sh
kubectl apply -f 01-cats.yaml -f 02-service.yaml
```

```
deployment.apps/cats created
service/cats created
```

Watch the rollout finish:

```sh
kubectl rollout status deployment/cats
```

```
Waiting for deployment "cats" rollout to finish: 0 of 5 updated replicas are available...
deployment "cats" successfully rolled out
```

A Deployment creates a ReplicaSet, which in turn creates the Pods. Note the ReplicaSet name includes a hash of the Pod template:

```sh
kubectl get deployment,rs -l app=cats
```

```
NAME                   READY   UP-TO-DATE   AVAILABLE   AGE
deployment.apps/cats   5/5     5            5           16s

NAME                              DESIRED   CURRENT   READY   AGE
replicaset.apps/cats-64645d55c7   5         5         5       16s
```

## Access the application

The `NodePort` Service uses port 30080. With the [Kind configuration](../../../00-Kind/README.md), open <http://localhost:8080>.

Other labs use the same NodePort; delete their Services before starting this example.

```sh
curl -s -o /dev/null -w "%{http_code}\n" http://localhost:8080/
```

```text
200
```

Open <http://localhost:8080> to see the cat.

### AWS LoadBalancer

On an AWS cluster with a configured cloud controller and sufficient permissions,
create a second Service to provision a public load balancer. This can incur AWS
charges and expose the application to the internet:

```sh
kubectl apply -f 02.1-service-loadbalancer.yaml
kubectl get service cats-loadbalancer -w
```

Once `EXTERNAL-IP` shows a hostname, open it in a browser or run:

```sh
HOST="$(kubectl get service cats-loadbalancer -o jsonpath='{.status.loadBalancer.ingress[0].hostname}')"
curl "http://${HOST}/"
```

Provisioning can take several minutes. If the hostname remains pending, inspect
`kubectl describe service cats-loadbalancer` for controller or permission errors.
Delete this Service when finished to release the load balancer:

```sh
kubectl delete -f 02.1-service-loadbalancer.yaml
```

Confirm the load balancer is deleted in AWS before destroying the cluster.

## Rolling update

Updating the image rolls out a new ReplicaSet while scaling down the old one. In a second terminal, watch the Pods:

```sh
kubectl get pods -l app=cats -w
```

Apply the `lia` version (`raelga/cats:lia`):

```sh
kubectl apply -f 03-lia.yaml
```

```
deployment.apps/cats configured
```

```sh
kubectl rollout status deployment/cats
```

```
Waiting for deployment "cats" rollout to finish: 2 out of 5 new replicas have been updated...
Waiting for deployment "cats" rollout to finish: 1 old replicas are pending termination...
deployment "cats" successfully rolled out
```

With `maxSurge: 2` / `maxUnavailable: 1`, the controller targets at most 2 extra non-terminating Pods and allows up to 1 unavailable replica during the rollout. This is not a guarantee against unrelated failures or application-level downtime.

Refresh the page after the rollout to see the new cat. New connections are routed to ready Service endpoints.

## Revision history & rollback

A change to the Deployment's Pod template creates a revision; scaling alone does not:

```sh
kubectl rollout history deployment/cats
```

```
REVISION  CHANGE-CAUSE
1         <none>
2         <none>
```

Roll back to the previous revision (back to `blanca`):

```sh
kubectl rollout undo deployment/cats
kubectl rollout status deployment/cats
```

```
deployment.apps/cats rolled back
deployment "cats" successfully rolled out
```

Confirm the image reverted:

```sh
kubectl get deployment cats -o jsonpath='{.spec.template.spec.containers[0].image}{"\n"}'
```

```
raelga/cats:blanca
```

## A rollout that cannot finish

Start with the healthy Deployment above, then apply the manifest with a nonexistent image:

```sh
kubectl apply -f 05-broken.yaml
kubectl rollout status deployment/cats --timeout=60s
kubectl get replicasets
kubectl get pods -l app=cats
kubectl describe pods -l app=cats
```

The new Pods cannot pull the image and eventually report `ImagePullBackOff`.
The rollout cannot complete; old Pods remain available subject to the
`maxUnavailable: 1` setting. This demonstrates an image-pull failure, not a
failed readiness probe.

Restore the previous revision:

```sh
kubectl rollout undo deployment/cats
kubectl rollout status deployment/cats
```

To populate the `CHANGE-CAUSE` column, set a `kubernetes.io/change-cause` annotation, e.g.
`kubectl annotate deployment/cats kubernetes.io/change-cause="deploy lia" --overwrite`.

### Cleanup

```sh
kubectl delete -f 01-cats.yaml -f 02-service.yaml
```
