# Grafana Operator

Grafana Operator is a **domain-specific operator**. It extends the API with
Grafana custom resources and continuously reconciles Grafana instances,
datasources and dashboards. Managing several CRDs does not make it a
"meta-operator"; that term is not standardised in Kubernetes.

What this lab uses:

| CRD | Purpose |
|---|---|
| `Grafana` | A Grafana instance, its Deployment, Service and admin credentials |
| `GrafanaDatasource` | A datasource reconciled into one or more instances |
| `GrafanaDashboard` | A dashboard, loaded from inline JSON or a URL |

The installed chart also ships CRDs for alerts, folders, contact points and
service accounts. You do not need them for this exercise.

## Install the operator

The chart lives in the Grafana Helm repository. Chart version and application
version differ: the chart is `5.26.0`, the operator image is `v5.26.0`. Passing
`v5.26.0` as `--version` fails with `not found`, and the old
`ghcr.io/grafana-operator/...` registry stopped publishing after `v5.5.2`.

```sh
helm repo add grafana https://grafana.github.io/helm-charts --force-update
helm repo update grafana

helm upgrade --install grafana-operator grafana/grafana-operator \
  --namespace monitoring --create-namespace --version 5.26.0 \
  --wait --timeout=10m
```

The same chart is published as an OCI artifact, if you prefer not to add a
repository:

```sh
helm upgrade --install grafana-operator \
  oci://ghcr.io/grafana/helm-charts/grafana-operator \
  --namespace monitoring --create-namespace --version 5.26.0 \
  --wait --timeout=10m
```

Check what the operator installed:

```sh
kubectl -n monitoring get deploy,svc
kubectl get crd | grep grafana
```

## Deploy Grafana

```sh
kubectl apply -n monitoring -f 00-grafana/grafana.yaml \
  -f 00-grafana/k8s-api-dashboard.yaml
```

That creates the `Grafana` instance `dev`, its admin Secret, a Prometheus
datasource and the Kubernetes API dashboard. `00-grafana/second.yaml` is a second
instance, applied later in this lab to show one operator managing several
Grafanas. The admin credentials in `grafana.yaml` are `admin`/`admin`; change them
before using a real cluster.

The operator names the generated objects after the `Grafana` resource: instance
`dev` produces `dev-deployment` and `dev-service`. There is no fixed
`grafana-deployment` name.

Wait for the custom resource first, then for the generated Deployment. The
Deployment does not exist until the operator has reconciled the `Grafana` once, so
waiting on it directly fails with `NotFound`.

```sh
kubectl -n monitoring wait --for=condition=GrafanaReady grafana/dev --timeout=300s
kubectl -n monitoring wait --for=condition=Available \
  deployment/dev-deployment --timeout=300s
kubectl -n monitoring get grafanas,grafanadatasources,grafanadashboards
```

Expected:

```text
NAME                            VERSION   STATUS     AGE
grafana.grafana.integreatly.org/dev   13.2.4    complete   2m

NAME                                        STATUS     AGE
grafanadatasource.../prometheus                       2m
grafanadashboard.../k8s-apiserver                     2m
```

```sh
kubectl -n monitoring get grafana dev \
  -o jsonpath='{range .status.conditions[*]}{.type}={.status}/{.reason}{"\n"}{end}'
# GrafanaReady=True/GrafanaReady
```

On Kind, reach it with a port-forward. The generated Service exposes Grafana on
port `3000`:

```sh
kubectl -n monitoring port-forward service/dev-service 3000:3000
```

Open <http://localhost:3000> and log in as `admin`/`admin`. The same credentials
live in the generated Secret:

```sh
kubectl -n monitoring get secret credentials \
  -o jsonpath='{.data.admin-user}{"\n"}{.data.admin-password}{"\n"}' | while read v; do
  echo "$v" | base64 -d; echo
done
```

On EKS or GKE, ask for a load balancer instead of forwarding a port:

```sh
kubectl -n monitoring get service dev-service -w
```

The datasource points at `http://prometheus-server`, which is the Service created
by the Prometheus lab. The `GrafanaDatasource` reaches `ApplySuccessful` even if
Prometheus is absent; Grafana simply shows the datasource as unreachable when you
query it. Install the Prometheus lab first if you want working graphs.

## Observe reconciliation

The operator's job is to make Grafana match the custom resources, not to keep the
custom resources themselves alive. Two different deletions, two different results:

### Deleting the dashboard inside Grafana is reverted

The CR still declares the dashboard, so the next reconcile recreates it. With the
port-forward running:

```sh
# UID of the dashboard created by the CR
DASH_UID=$(curl -s -u admin:admin 'http://localhost:3000/api/search?type=dash-db' \
  | python3 -c 'import sys,json; print(json.load(sys.stdin)[0]["uid"])')

curl -s -u admin:admin -X DELETE \
  "http://localhost:3000/api/dashboards/uid/${DASH_UID}"

# Watch it disappear and come back
curl -s -u admin:admin 'http://localhost:3000/api/search?type=dash-db'
```

It is back after one or two reconcile intervals; the wait depends on when the
operator's next pass happens, typically ten to thirty seconds. The evidence is in
the CR status:

```sh
kubectl -n monitoring get grafanadashboard k8s-apiserver \
  -o jsonpath='{range .status.conditions[*]}{.type}={.status}/{.reason}{"\n"}{end}'
# DashboardSynchronized=True/ApplySuccessful
```

### Deleting the custom resource is not reverted

```sh
kubectl -n monitoring delete grafanadashboard k8s-apiserver
kubectl -n monitoring get grafanadashboards
```

Nothing reappears, and the dashboard is removed from Grafana too. The CR is the
desired state: if you delete the desired state, the operator has nothing left to
enforce. A GitOps controller, not the operator, is what restores a deleted
manifest.

Restore it with `kubectl apply -n monitoring -f 00-grafana/k8s-api-dashboard.yaml`.

## Two instances, one operator

`00-grafana/second.yaml` declares a second `Grafana` named `second`. Both are
reconciled by the same operator process, each with its own Deployment, Service and
admin Secret. That is the point of a domain-specific controller: one binary, many
instances, no manual wiring.

```sh
kubectl apply -n monitoring -f 00-grafana/second.yaml
kubectl -n monitoring get grafana
kubectl -n monitoring get deploy
```

`second` may report `failed` for a few seconds while its Deployment starts, then
settles on:

```text
NAME     VERSION   STATUS     AGE
dev      13.2.4    complete   ...
second   13.2.4    complete   ...
```

Check the condition if you want the reason:

```sh
kubectl -n monitoring get grafana second \
  -o jsonpath='{range .status.conditions[*]}{.type}={.status}: {.message}{"\n"}{end}'
# GrafanaReady=True: Grafana reconcile completed
```

## When to use an operator

Use an operator when a component has operational knowledge that plain manifests
cannot express: certificate renewal, database failover, backup schedules,
dashboard provisioning. Do not use an operator just to template YAML; Helm or
Kustomize are simpler and fail more predictably.

## Cleanup

Remove the custom resources first, so the operator does not recreate parts of the
instance while it is being deleted:

```sh
kubectl delete -f 00-grafana --namespace monitoring --ignore-not-found
helm uninstall grafana-operator --namespace monitoring
kubectl delete crd \
  grafanas.grafana.integreatly.org \
  grafanadatasources.grafana.integreatly.org \
  grafanadashboards.grafana.integreatly.org \
  grafanaalertrulegroups.grafana.integreatly.org \
  grafanacontactpoints.grafana.integreatly.org \
  grafanafolders.grafana.integreatly.org \
  grafanalibrarypanels.grafana.integreatly.org \
  grafanamanifests.grafana.integreatly.org \
  grafanamutetimings.grafana.integreatly.org \
  grafananotificationpolicies.grafana.integreatly.org \
  grafananotificationpolicyroutes.grafana.integreatly.org \
  grafananotificationtemplates.grafana.integreatly.org \
  grafanaserviceaccounts.grafana.integreatly.org \
  grafanasilences.grafana.integreatly.org \
  --ignore-not-found
```

Deleting the CRDs also deletes their resources cluster-wide.
