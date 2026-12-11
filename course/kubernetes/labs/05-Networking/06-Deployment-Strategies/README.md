# Deployment strategies

There is more than one way to replace a running application. The right choice
depends on how much risk and extra capacity you can accept.

| Strategy | Idea |
|---|---|
| [Recreate](01-recreate/) | Stop the old version, then start the new one. Simple, with downtime. |
| [Ramped](02-ramped/) | Replace replicas gradually with a rolling update. |
| [Blue/green](03-blue-green/) | Run both versions and switch traffic when the new one is ready. |
| [Canary](04-canary/) | Send a small part of the traffic to the new version first. |
| [A/B testing](05-ab-testing/) | Choose the version based on a request attribute. |
| [Shadow](06-shadow/) | Send a copy of the traffic to the new version and ignore its answer. |

Start with recreate and ramped: they use only Kubernetes. The other scenarios
use an Ingress controller, Istio, or both.

## Before you start

Check which cluster you are using:

```sh
kubectl config current-context
kubectl get nodes
```

Some scenarios install shared components such as ingress-nginx or Istio. Install
them once and leave them in place while you work through the other scenarios.

## Monitoring (optional)

The `00-monitoring` directory installs Prometheus and Grafana if you want to see
the traffic while a rollout happens. It is optional; the labs work without it.

## How to use these labs

Open one scenario, read its idea, run the commands, and watch what happens to
the Pods and to the responses. Clean up the scenario before moving to the next
one.
