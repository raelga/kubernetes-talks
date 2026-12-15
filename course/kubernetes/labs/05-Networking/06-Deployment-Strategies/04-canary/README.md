# Canary deployment

> Version B is released to a subset of users, then proceeds to a full rollout.

![kubernetes canary deployment](grafana-canary.png)

## Why use it

A canary limits the blast radius of a bad release: only a small share of traffic
reaches the new version, while the baseline keeps serving the rest. If the canary
degrades (errors, latency, saturation), you remove it without touching the
majority of users.

This is the strategy for teams that deploy frequently and cannot afford a full
outage during a bad release, but cannot afford a duplicate environment either.

## Two ways to split traffic

| Method | How the split works | Accuracy |
|---|---|---|
| Replica weighting (native) | The Service selects both versions; endpoint counts set the expected share | Approximate, per connection |
| Request weighting (Ingress or service mesh) | The proxy sends a percentage of requests or connections to the canary | Configurable, per rule |

Replica weighting is free but blunt: kube-proxy balances **connections**, not
requests. HTTP keep-alive, gRPC streams and long-lived connections can send far
more or far fewer requests to the canary than the replica ratio suggests. Use
enough short connections, or measure per-request with a proxy.

Ingress annotations and Istio `VirtualService` weights act at request level and
can be adjusted without scaling Deployments.

## Variants

- [Native](native/): 10 v1 replicas and 1 v2 replica behind one Service.
- [ingress-nginx](nginx-ingress/): header or weight annotations split traffic
  precisely. ingress-nginx is retired upstream; the mechanics apply to any
  maintained controller.
- [Istio](istio/): `VirtualService` weights and per-request routing.

## Verification

Measure from **inside** the cluster, against the Service name:

```sh
kubectl run canary-client --rm -i --restart=Never \
  --image=curlimages/curl:8.17.0 -- \
  sh -c 'for i in $(seq 1 100); do curl -s http://my-app; done' \
  | grep -o 'Version: v[0-9.]*' | sort | uniq -c
```

A port-forward to the Service targets a single Pod, so it cannot show a split:
it always returns the same version.

## Promotion, abort and automation

Manual promotion: scale the canary up, verify, then scale the baseline to zero.
Abort: scale the canary to zero; the baseline never stopped serving.

Automated progressive delivery closes the loop with service-level indicators:
a controller (Argo Rollouts, Flagger) sends a small share, compares error rate
and latency against the baseline for a defined window, and promotes or aborts
without a human. The primitives are the same ones in these labs; the controller
only automates the decision.

## Failure scenarios

- Canary has no readiness probe: it enters the Service before it can answer.
- Persistent connections: the observed share differs wildly from the replica
  ratio.
- Canary and baseline both write to the same database with incompatible schemas.
- No per-version metrics: you can split traffic but cannot decide whether to
  promote.
- Canary left running indefinitely: permanent double capacity and a permanent
  untested split.

## Production considerations

- Define success criteria before starting: error rate, p95 latency, saturation.
- Keep the canary share small at first (1-5 %) and grow with evidence.
- Include the canary in dashboards and alerts with its own label.
- Ensure backward-compatible APIs and schemas; a canary shares state with the
  baseline.
- Automate cleanup: a forgotten canary Deployment is a silent cost.
