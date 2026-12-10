# Path-based Ingress with the cats application

One Ingress routes different URL paths to different Deployments. This lab deploys one cat per Deployment (three replicas each) and sends `/blanca`, `/lia`, `/liam`, `/neu` and `/gatet` to the matching Service.

## Prerequisites

An Ingress controller. On EKS, let ingress-nginx create a Classic ELB:

```sh
helm repo add ingress-nginx https://kubernetes.github.io/ingress-nginx
helm repo update
helm upgrade --install ingress-nginx ingress-nginx/ingress-nginx \
  --namespace ingress-nginx --create-namespace \
  --set controller.service.type=LoadBalancer --wait --timeout=10m
kubectl -n ingress-nginx get service ingress-nginx-controller -w
```

The service publishes an `*.elb.amazonaws.com` hostname. The ELB is billed while it exists; `helm uninstall` removes it. On Kind there is no load-balancer implementation, so keep the controller internal and use `port-forward`:

```sh
helm upgrade --install ingress-nginx ingress-nginx/ingress-nginx \
  --namespace ingress-nginx --create-namespace \
  --set controller.service.type=ClusterIP --wait --timeout=10m
```

## Deploy the cats

```sh
kubectl apply -f 01-cats.yaml
kubectl apply -f 02-ingress-nginx.yaml
kubectl rollout status deployment/cat-blanca --timeout=180s
kubectl rollout status deployment/cat-lia --timeout=180s
kubectl rollout status deployment/cat-liam --timeout=180s
kubectl rollout status deployment/cat-neu --timeout=180s
kubectl rollout status deployment/cat-gatet --timeout=180s
kubectl get ingress cats
```

`01-cats.yaml` creates five Deployments (`cat-<name>`, 3 replicas) and five ClusterIP Services. `02-ingress-nginx.yaml` uses the `nginx.ingress.kubernetes.io/rewrite-target: /` annotation: the controller strips the path prefix before forwarding, so each cat application keeps serving `/`.

## Test the routing

The Ingress has no `host` rule, so any HTTP host works; requests can go directly to the load balancer.

With the EKS load balancer:

```sh
LB=$(kubectl -n ingress-nginx get service ingress-nginx-controller \
  -o jsonpath='{.status.loadBalancer.ingress[0].hostname}')
for cat in blanca lia liam neu gatet; do
  printf '%s: ' "$cat"
  curl -s -o /dev/null -w '%{http_code}\n' "http://${LB}/${cat}"
done
```

On Kind, run `kubectl -n ingress-nginx port-forward service/ingress-nginx-controller 8080:80` in one terminal and use `http://localhost:8080/${cat}` in another.

```text
blanca: 200
lia: 200
liam: 200
neu: 200
gatet: 200
```

Each path returns a different cat page because it reaches a different Deployment. Inspect the rules and the backend endpoints:

```sh
kubectl describe ingress cats
kubectl get endpoints cat-blanca cat-lia cat-liam cat-neu cat-gatet
```

A request to an unlisted path is handled by the controller's default backend and returns `404`.

## How the routing works

| Request | Path rule | Service | Deployment |
|---|---|---|---|
| `GET /blanca` | `/blanca` | `cat-blanca` | `cat-blanca` (3 Pods) |
| `GET /lia` | `/lia` | `cat-lia` | `cat-lia` (3 Pods) |
| `GET /liam` | `/liam` | `cat-liam` | `cat-liam` (3 Pods) |
| `GET /neu` | `/neu` | `cat-neu` | `cat-neu` (3 Pods) |
| `GET /gatet` | `/gatet` | `cat-gatet` | `cat-gatet` (3 Pods) |

The Ingress only routes HTTP traffic; it does not replace the Services or the Deployments.

## Optional: AWS Load Balancer Controller (ALB)

EKS does not include an Ingress controller. Instead of ingress-nginx, you can install the AWS Load Balancer Controller so an Ingress creates an ALB:

```sh
helm repo add eks https://aws.github.io/eks-charts
helm repo update
helm upgrade --install aws-load-balancer-controller eks/aws-load-balancer-controller \
  -n kube-system \
  --set clusterName=lab-eks --set region=us-east-1 --set vpcId=VPC_ID
```

The controller needs IAM permissions: normally an IRSA role with `AWSLoadBalancerControllerIAMPolicy`. In AWS Academy, `iam:CreateRole` is often denied; the controller can run with the node role instead (no service-account annotation), provided that role can manage ELB/EC2 resources.

The controller can route by path like nginx, but ALB does not strip prefixes by default. `03-ingress-alb.yaml` adds one `url-rewrite` transform per Service:

```sh
kubectl apply -f 03-ingress-alb.yaml
ALB=$(kubectl get ingress cats-alb -o jsonpath='{.status.loadBalancer.ingress[0].hostname}')
for cat in blanca lia liam neu gatet; do
  printf '%s: ' "$cat"
  curl -s -o /dev/null -w '%{http_code}\n' "http://${ALB}/${cat}"
done
```

```text
blanca: 200
lia: 200
liam: 200
neu: 200
gatet: 200
```

ALB requires **exactly one** rewrite per transform. A single regex `^/blanca/?` with `replace: /` removes the prefix for both `/blanca` and `/blanca/...`. The Ingress needs the public subnets tagged with `kubernetes.io/role/elb=1` and `kubernetes.io/cluster/lab-eks=shared`, or an explicit `alb.ingress.kubernetes.io/subnets` annotation.

Remove the ALB Ingress and the controller when finished; the ALB is billed while it exists.

## Cleanup

```sh
kubectl delete -f 02-ingress-nginx.yaml -f 03-ingress-alb.yaml -f 01-cats.yaml
helm uninstall ingress-nginx -n ingress-nginx
kubectl delete namespace ingress-nginx
```

On a cloud cluster, check that the controller did not leave a load balancer behind.
