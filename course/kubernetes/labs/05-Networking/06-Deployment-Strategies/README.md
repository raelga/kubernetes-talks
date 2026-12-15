# Deployment strategies

Replacing a running application is a risk decision. Every strategy trades
availability, capacity and complexity differently.

| Strategy | Idea | Downtime | Extra capacity | Rollback |
|---|---|---|---|---|
| [Recreate](01-recreate/) | Stop v1, then start v2 | Yes | None | Redeploy v1 |
| [Ramped](02-ramped/) | Replace replicas gradually | No | `maxSurge` | `kubectl rollout undo` |
| [Blue/green](03-blue-green/) | Run both, switch traffic | No | 100 % | Switch selector back |
| [Canary](04-canary/) | Send a small share to v2 first | No | Canary replicas | Remove v2 endpoints |
| [A/B testing](05-ab-testing/) | Route by request attribute | No | Full second version | Revert routing rule |
| [Shadow](06-shadow/) | Mirror traffic to v2, ignore reply | No | Full second version | Stop mirroring |

## Concepts worth separating

**Deployment versus release.** A Deployment object rolling out a new Pod
template is not the same as releasing a feature. Pods can be updated while the
feature stays dark behind a flag, and a feature can be released without changing
any Pod. Deployment strategy controls Pod replacement; release strategy controls
user exposure.

**Availability versus risk.** Recreate maximises capacity efficiency and
accepts downtime. Ramped keeps serving while it replaces Pods. Blue/green and
canary buy safety with extra capacity. The right choice depends on the
service-level objective, not on fashion.

**Blast radius.** How much breaks if the new version is wrong? Recreate breaks
everything at once. Ramped breaks a growing fraction. Canary limits it to a
percentage. Shadow limits it to shared side effects. A/B limits it to a cohort.

**Capacity.** Rolling updates need headroom for `maxSurge`; blue/green needs a
full second copy; canary needs at least one extra Pod. On a constrained cluster
the strategy you want may not fit.

**Backward compatibility.** During a rollout, old and new Pods serve traffic at
the same time. APIs, message formats and database schemas must tolerate both
versions. This is the most common cause of "the rollout was fine but the system
broke".

**Database migrations.** Schema changes must be expand/contract: add columns and
dual-write first, migrate data, switch reads, then remove old columns in a later
release. A Deployment rollback does not roll back a migration that already ran.

**Rollback limits.** `kubectl rollout undo` restores a Pod template. It does not
undo migrations, external API calls, queue messages, cached data, DNS changes or
files written to object storage. Blue/green selector rollback is fast but still
only switches traffic.

**Progressive delivery.** Automated promotion replaces the manual "watch it for
a while" step: define service-level indicators (error rate, latency,
saturation), let a controller compare the canary against the baseline and
promote or abort. Tools such as Argo Rollouts or Flagger implement this on top of
these same primitives.

## Ingress controllers

The Ingress examples use ingress-nginx, which is **retired upstream (March
2026)**: no more releases, bug fixes or security patches. They remain because
they are the historical baseline and because most clusters still run one. For new
work, use Gateway API or a maintained controller. A Gateway API example with
Traefik is in
[Gateway API with Traefik](../04-Ingress-Traefik/gateway/README.md).

## Before you start

```sh
kubectl config current-context
kubectl get nodes
```

The native scenarios (recreate, ramped, native canary) need only Kubernetes.
Blue/green with a Service needs only Kubernetes too; the Ingress variants need a
controller, and shadow needs Istio. Install shared components once and keep them
while working through the scenarios.

Every scenario has its own namespace or label selector and its own cleanup.
Delete what you created before moving on, especially LoadBalancer Services.

## Monitoring (optional)

`00-monitoring` installs Prometheus and Grafana to watch traffic during a
rollout. It is optional; the labs work without it, and the diagrams in each
scenario show what the dashboards look like.

## How to use these labs

Read the idea, run the commands, watch both the Pods and the responses, and read
the failure scenarios. Then clean up and move to the next strategy. The point is
not to memorise commands but to recognise which trade-off each strategy makes.
