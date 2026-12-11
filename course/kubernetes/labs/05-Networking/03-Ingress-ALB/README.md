# Path-based Ingress with the AWS Load Balancer Controller

EKS does not include an Ingress controller. The AWS Load Balancer Controller creates an Application Load Balancer (ALB) from an Ingress. This lab routes `/blanca`, `/lia`, `/liam`, `/neu` and `/gatet` to five Deployments and rewrites each prefix to `/`.

## Install the controller

```sh
helm repo add eks https://aws.github.io/eks-charts
helm repo update
helm upgrade --install aws-load-balancer-controller eks/aws-load-balancer-controller \
  -n kube-system \
  --set clusterName=CLUSTER_NAME --set region=AWS_REGION --set vpcId=VPC_ID
```

The controller needs IAM permissions: normally an IRSA role with `AWSLoadBalancerControllerIAMPolicy`. In AWS Academy, `iam:CreateRole` is often denied; the controller can run with the node role instead (no service-account annotation) when that role can manage ELB and EC2 resources.

The public subnets need `kubernetes.io/role/elb=1` and `kubernetes.io/cluster/CLUSTER_NAME=shared`. Tag them once:

```sh
CLUSTER_NAME=lab-eks
VPC_ID=$(aws eks describe-cluster --name "$CLUSTER_NAME" --query 'cluster.resourcesVpcConfig.vpcId' --output text)
PUBLIC=$(aws ec2 describe-subnets --filters "Name=vpc-id,Values=$VPC_ID" "Name=map-public-ip-on-launch,Values=true" --query 'Subnets[].SubnetId' --output text)
PRIVATE=$(aws ec2 describe-subnets --filters "Name=vpc-id,Values=$VPC_ID" "Name=map-public-ip-on-launch,Values=false" --query 'Subnets[].SubnetId' --output text)
aws ec2 create-tags --resources $PUBLIC --tags Key=kubernetes.io/role/elb,Value=1 Key=kubernetes.io/cluster/$CLUSTER_NAME,Value=shared
aws ec2 create-tags --resources $PRIVATE --tags Key=kubernetes.io/role/internal-elb,Value=1 Key=kubernetes.io/cluster/$CLUSTER_NAME,Value=shared
```

## Deploy the cats

```sh
kubectl apply -f 01-cats.yaml
kubectl apply -f 02-ingress-alb.yaml
for cat in blanca lia liam neu gatet; do
  kubectl rollout status deployment/cat-$cat --timeout=180s
done
kubectl get ingress cats-alb -w
```

`02-ingress-alb.yaml` applies one `url-rewrite` transform per Service. ALB accepts **exactly one** rewrite per transform; the single regex `^/blanca/?` with `replace: /` covers both `/blanca` and `/blanca/...`.

## Test the routing

```sh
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

Unknown paths return `404`. The ALB is billed while it exists.

## Cleanup

```sh
kubectl delete -f 02-ingress-alb.yaml -f 01-cats.yaml
helm uninstall aws-load-balancer-controller -n kube-system
```

Confirm in the AWS console that the ALB, target groups and listener rules are gone.
