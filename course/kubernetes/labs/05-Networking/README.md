# Networking

How Kubernetes connects Pods, resolves Service names, and publishes applications
to the outside world.

Work through the labs in order. Each one introduces one idea, shows it with a
small application, and ends with cleanup.

1. [DNS](01-DNS/): how Pods find Services by name.
2. [Ingress with ingress-nginx](02-Ingress-Nginx/): route HTTP paths to Services.
3. [Ingress with the AWS Load Balancer Controller](03-Ingress-ALB/): the same idea using an ALB.
4. [Ingress with Traefik](04-Ingress-Traefik/): routing with Traefik CRDs.
5. [Ingress with GKE](05-Ingress-GKE/): host routing with a Google Cloud load balancer.
6. [Deployment strategies](06-Deployment-Strategies/): recreate, ramped, blue/green, canary, A/B and shadow.

Before starting a lab, check its prerequisites and make sure `kubectl` points to
the cluster you want to use:

```sh
kubectl config current-context
kubectl get nodes
```
