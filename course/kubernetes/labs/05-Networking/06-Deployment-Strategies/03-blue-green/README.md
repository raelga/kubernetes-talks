# Blue/green deployment

> Version B is released alongside version A, then traffic is switched to
> version B. Also known as red/black deployment.

![kubernetes blue-green deployment](grafana-blue-green.png)

## Why use it

Blue/green separates **deploying** from **releasing**. You create the green
environment, test it while blue keeps serving, and only then switch traffic. If
green is wrong, the switch is reversed in seconds because blue is still running.

This is the strategy to choose when a bad version is expensive and capacity is
available: a cutover is faster and more predictable than a rolling update, and
there is no window where both versions handle the same user.

## What it costs

- **Capacity:** blue and green run at the same time, so you need roughly double
  the resources during the cutover.
- **State:** both versions share the database. Schemas must be compatible with
  both until blue is removed.
- **Switching:** the switch is a Service selector, an Ingress rule or a
  load-balancer target group. Propagation is not instant: endpoints, kube-proxy
  and the data plane update at different speeds, so some requests may still reach
  blue, or briefly fail.
- **Rollback:** returning traffic to blue is fast, but it only reverts routing.
  Migrations, messages and external side effects stay. A long-lived green
  environment also drifts if it is not redeployed from the same source.

## Variants

- [Single service](single-service/): one Service selector switches between two
  Deployments. Minimal moving parts.
- [Multiple services with Ingress](multiple-services/): each version has its own
  Service and the Ingress routes by host, so the switch is a routing change.

Both variants are plain Kubernetes; no controller is required. The Ingress
variant needs an Ingress controller, and the examples use ingress-nginx, which is
retired upstream. The mechanics are the same with a maintained controller or
Gateway API.

## Failure scenarios

- Green cannot start: traffic never switches; blue keeps serving. This is the
  healthy failure mode.
- Switch before green is Ready: users get errors while green starts.
- Both Services select the same Pods by mistake: traffic splits unevenly and the
  cutover appears partial.
- Schema changed in a non-backward-compatible way: blue breaks while green runs.
- Rollback after processing messages: reverting traffic does not un-process them.
