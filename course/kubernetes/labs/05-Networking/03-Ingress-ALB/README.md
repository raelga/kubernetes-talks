# Ingress with the AWS Load Balancer Controller

EKS does not include an Ingress controller. The AWS Load Balancer Controller
reads Ingress objects and creates an Application Load Balancer, target groups
and listener rules for you.

The annotations in the Ingress describe the load balancer. Each cat has a URL
rewrite, because the application only serves `/`.

## Prepare the cluster

The controller needs permission to manage load balancers. In AWS Academy, the
node role is usually enough; on a normal account, use an IAM role for the
controller's service account.

The public and private subnets must be tagged so the controller can find them:

```sh
CLUSTER_NAME=lab-eks
VPC_ID=$(aws eks describe-cluster --name "$CLUSTER_NAME" \
  --query 'cluster.resourcesVpcConfig.vpcId' --output text)

PUBLIC=$(aws ec2 describe-subnets \
  --filters "Name=vpc-id,Values=$VPC_ID" "Name=map-public-ip-on-launch,Values=true" \
  --query 'Subnets[].SubnetId' --output text)
PRIVATE=$(aws ec2 describe-subnets \
  --filters "Name=vpc-id,Values=$VPC_ID" "Name=map-public-ip-on-launch,Values=false" \
  --query 'Subnets[].SubnetId' --output text)

aws ec2 create-tags --resources $PUBLIC \
  --tags Key=kubernetes.io/role/elb,Value=1 Key=kubernetes.io/cluster/$CLUSTER_NAME,Value=shared
aws ec2 create-tags --resources $PRIVATE \
  --tags Key=kubernetes.io/role/internal-elb,Value=1 Key=kubernetes.io/cluster/$CLUSTER_NAME,Value=shared
```

## Install the controller

```sh
helm repo add eks https://aws.github.io/eks-charts
helm repo update
helm upgrade --install aws-load-balancer-controller eks/aws-load-balancer-controller \
  -n kube-system \
  --set clusterName=lab-eks --set region=us-east-1 --set vpcId=$VPC_ID
```

## Deploy the cats

```sh
kubectl apply -f 01-cats.yaml -f 02-ingress-alb.yaml
kubectl get ingress cats-alb
```

Wait until the Ingress has an `ADDRESS`.

## Try the routes

```sh
ALB=$(kubectl get ingress cats-alb -o jsonpath='{.status.loadBalancer.ingress[0].hostname}')

for cat in blanca lia liam neu gatet; do
  curl -s -o /dev/null -w "${cat}: %{http_code}\n" "http://${ALB}/${cat}"
done
```

All five return `200`; an unknown path returns `404`.

## What to remember

- The controller translates Ingress and annotations into AWS resources.
- `alb.ingress.kubernetes.io/*` annotations configure the ALB.
- URL rewrites let a path-based Ingress talk to an application that serves `/`.

## Cleanup

```sh
kubectl delete -f 02-ingress-alb.yaml -f 01-cats.yaml
helm uninstall aws-load-balancer-controller -n kube-system
```

Check that the ALB and its target groups are gone.
