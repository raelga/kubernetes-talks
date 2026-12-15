# A/B testing

A/B testing sends different users to different versions to compare outcomes. It
looks like canary but answers a different question:

- **Canary:** "is v2 safe to roll out?" — operational risk reduction.
- **A/B:** "does variant B perform better than variant A?" — product or
  behavioural experimentation.

Canary traffic is a percentage of requests; A/B traffic is a **cohort**: a group
of users identified by a header, a cookie, a hostname, a path or an account ID.
The cohort must stay in the same variant across requests, otherwise the
comparison is meaningless.

| Mechanism | How the cohort is chosen | Controller |
|---|---|---|
| Host or path based routing | URL used by the client | Any Ingress or Gateway (GKE Ingress in [gke/](gke/)) |
| Header or cookie | `X-Version`, session cookie | Istio, Traefik, Gateway API filters ([istio/](istio/)) |

## Prerequisites

Pick one variant:

- **GKE Ingress** ([gke/](gke/)): two hosts, one per version. Requires a GKE
  cluster with the HTTP load balancing add-on; Kind cannot provision it.
- **Istio** ([istio/](istio/)): header or cookie routing. Works on Kind with the
  shared Istio installation.

Both variants use the same application image as the other strategy labs.

## What to observe

1. Both versions serve traffic at the same time.
2. A request routed to v1 stays on v1 when it carries the same cohort marker.
3. Changing the marker changes the variant.
4. Removing the rule returns all traffic to v1 without touching the Deployments.

## Failure scenarios

- Routing by a header the client never sends: everything lands on the default.
- Routing by a cookie without sticky configuration: users see both variants and
  the experiment is invalid.
- No metrics per variant: you can split traffic but cannot compare outcomes.
- Unequal cohorts: a 50/50 split by requests is not 50/50 by users.

## Production considerations

- Define the metric and the sample size before starting; stopping early on a
  fluke invalidates the result.
- Keep the variant difference isolated and measurable; avoid shipping ten
  changes at once.
- Respect privacy and consent when assigning users to cohorts.
- A/B routing is not a security boundary: clients can spoof headers unless the
  controller strips or signs them.

## Cleanup

Each variant has its own cleanup instructions. Delete the routing rules first,
then the Deployments, Services and any shared controller you installed only for
this lab.
