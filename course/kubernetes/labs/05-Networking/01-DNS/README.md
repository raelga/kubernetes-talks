# DNS in Kubernetes

Kubernetes gives every Service a DNS name. That is how one application finds
another without hardcoding IP addresses.

Names are scoped by namespace. A Pod's resolver also tries a list of search
domains, which explains why sometimes a short name works and sometimes it does
not.

## Deploy two applications with the same name

The manifests create two namespaces, `dns-a` and `dns-b`. Each one has a `cats`
Deployment and Service, plus a client Pod with DNS tools in `dns-a`.

```sh
kubectl apply -f 01-apps.yaml
kubectl -n dns-a rollout status deployment/cats
kubectl -n dns-b rollout status deployment/cats
```

## Look at the resolver

```sh
kubectl -n dns-a exec client -- cat /etc/resolv.conf
```

You will see the cluster DNS server, a list of search domains, and an `ndots`
setting. Search domains are suffixes the resolver adds to short names.

## Find the same Service in two namespaces

```sh
kubectl -n dns-a exec client -- dig +short cats.dns-a.svc.cluster.local
kubectl -n dns-a exec client -- dig +short cats.dns-b.svc.cluster.local
```

Both Services are called `cats`, but the namespace is part of the name. They
resolve to different IPs.

A short name uses the search list:

```sh
kubectl -n dns-a exec client -- dig +search cats +short
kubectl -n dns-a exec client -- nslookup cats
```

`dig cats` without `+search` asks for the absolute name `cats.` and fails:

```sh
kubectl -n dns-a exec client -- dig cats
```

## Headless Services

A headless Service has no ClusterIP. DNS returns the Pod IPs directly, which is
useful for clients that need to see every replica.

```sh
kubectl apply -f 02-headless.yaml
kubectl -n dns-a scale deployment/cats --replicas=2
kubectl -n dns-a rollout status deployment/cats
kubectl -n dns-a exec client -- dig +short cats-headless.dns-a.svc.cluster.local
```

## ExternalName Services

An `ExternalName` Service is a DNS alias to a name outside the cluster.

```sh
kubectl apply -f 03-externalname.yaml
kubectl -n dns-a exec client -- dig +short example-external.dns-a.svc.cluster.local
```

It changes DNS only. It does not proxy traffic, balance connections or terminate
TLS.

## Cleanup

```sh
kubectl -n dns-a scale deployment/cats --replicas=1
kubectl delete -f 02-headless.yaml -f 03-externalname.yaml --ignore-not-found
kubectl delete -f 01-apps.yaml
```
