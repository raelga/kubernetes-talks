# Grafana Operator

Grafana Operator is a **domain-specific operator**. It extends the API with
Grafana custom resources and continuously reconciles Grafana instances,
datasources and dashboards. Managing several CRDs does not make it a
"meta-operator"; that term is not standardised in Kubernetes.

What it manages:

| CRD | Purpose |
|---|---|
| `Grafana` | A Grafana instance |
| `GrafanaDatasource` | Datasources reconciled into instances |
| `GrafanaDashboard` | Dashboards reconciled from JSON |

This lab requires the Prometheus release from the previous lab in the
`monitoring` namespace.

## Install the operator

```sh
helm upgrade --install grafana-operator \
  oci://ghcr.io/grafana-operator/helm-charts/grafana-operator \
  --namespace monitoring --create-namespace --version v5.26.0 \
  --wait --timeout=10m
```

Review the installed custom resources:

```sh
kubectl describe crd grafanas.grafana.integreatly.org
kubectl describe crd grafanadatasources.grafana.integreatly.org
kubectl describe crd grafanadashboards.grafana.integreatly.org
```

## Deploy Grafana

```sh
kubectl apply -f 00-grafana --namespace monitoring
kubectl wait -n monitoring --for=condition=Available \
  deployment/grafana-deployment --timeout=300s
```

On EKS, wait for the external hostname:

```sh
kubectl get service grafana-service -n monitoring -w
```

On Kind, use a port-forward:

```sh
kubectl port-forward -n monitoring service/grafana-service 3000:80
```

Log in with username `admin` and password `admin`. The Kubernetes API dashboard
and Prometheus datasource are reconciled automatically by the operator.

```sh
kubectl get grafanas,grafanadatasources,grafanadashboards -n monitoring
```

## Observe reconciliation

Deleting a managed object does not remove it permanently: the operator recreates
it. That is the difference between `kubectl apply` (one-time) and a controller
(continuous).

```sh
kubectl delete grafanadashboard -n monitoring --all
kubectl get grafanadashboards -n monitoring -w
```

The dashboard reappears within seconds. Check the conditions on the parent
object:

```sh
kubectl get grafana -n monitoring -o yaml | sed -n '/status:/,$p'
```

## When to use an operator

Use an operator when a component has operational knowledge that plain manifests
cannot express: certificate renewal, database failover, backup schedules,
dashboard provisioning. Do not use an operator just to template YAML; Helm or
Kustomize are simpler and fail more predictably.

## Cleanup

```sh
kubectl delete -f 00-grafana --namespace monitoring
helm uninstall grafana-operator --namespace monitoring
kubectl delete crd grafanas.grafana.integreatly.org \
  grafanadatasources.grafana.integreatly.org \
  grafanadashboards.grafana.integreatly.org --ignore-not-found
```
