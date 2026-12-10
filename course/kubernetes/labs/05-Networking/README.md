# Networking and deployment strategies

Follow the existing exercises in order to explore Pod networking, Services and
traffic routing. Run commands from each linked exercise's directory and check
its cluster and cleanup instructions before starting.

1. [Pod network sharing](../01-Pods/01.3-Multi/README.md#network-sharing): observe containers sharing a Pod's network namespace.
2. [Access cluster services](../00-Kind/README.md#access-cluster-services): compare ClusterIP, NodePort, LoadBalancer and Ingress access on Kind.
3. [Service routing with ReplicaSets](../02-ReplicaSets/README.md#6---http-service-routing): observe requests routed across versions and the effect of scaling.
4. [Service readiness and liveness](../01-Pods/01.4-lifecycle/README.md#service-with-readiness-and-liveness-probes): observe how readiness affects traffic to Pods.
5. [DNS in Kubernetes](01-dns/): resolve Services by FQDN, short name and search domains, and compare a ClusterIP with a headless Service.
6. [Ingress with ingress-nginx](02-ingress-nginx/): route one URL path per cat and strip the prefix with an annotation.
7. [Ingress with the AWS Load Balancer Controller](03-ingress-alb/): the same paths through an ALB and URL rewrite transforms.
8. [Routing with Traefik](04-ingress-traefik/): the same paths with IngressRoute and replacePathRegex Middleware.
9. [Deployment strategies](05-deployment-strategies/): start with recreate and ramped rollouts, then explore blue/green, canary, A/B testing and shadow traffic. Some scenarios require an Ingress controller, Istio or GKE; see each guide for prerequisites. The class GKE cluster is created with the [Terraform GKE lab](../../../terraform/gcp-gke/README.md).

The strategy directory includes the shared example application and optional
monitoring installation. These are existing exercises, not a separate set of
Service or Ingress labs.
