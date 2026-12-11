# DNS in Kubernetes

Every Service gets a DNS name served by CoreDNS. A Pod's `/etc/resolv.conf` adds **search domains** and an `ndots` threshold, which explains why short names sometimes work and sometimes do not. This lab deploys the same Service name in two namespaces and queries it in different ways.

## Deploy

```sh
kubectl apply -f 01-apps.yaml
kubectl -n dns-a rollout status deployment/cats
kubectl -n dns-b rollout status deployment/cats
kubectl -n dns-a get pod client
```

The manifests create:

- two namespaces, `dns-a` and `dns-b`;
- a `cats` Deployment and Service in each namespace;
- a `client` Pod with `dig` and `nslookup` in `dns-a`.

## Inspect the resolver configuration

```sh
kubectl -n dns-a exec client -- cat /etc/resolv.conf
```

```text
search dns-a.svc.cluster.local svc.cluster.local cluster.local ec2.internal
nameserver 172.20.0.10
options ndots:5
```

- `nameserver` is the `kube-dns` Service, backed by CoreDNS.
- `search` lists the suffixes the resolver appends to short names.
- `ndots:5` means a name with fewer than five dots is tried with each search suffix before being queried as an absolute name.

## Service names are namespaced

Query the fully qualified name (FQDN) of the same Service in both namespaces:

```sh
kubectl -n dns-a exec client -- dig +short cats.dns-a.svc.cluster.local
kubectl -n dns-a exec client -- dig +short cats.dns-b.svc.cluster.local
```

```text
172.20.33.116
172.20.65.100
```

Both are called `cats`, but the namespace is part of the DNS name, so they resolve to different ClusterIPs.

## Short names and `dig`

From `dns-a`, a bare name fails with `dig`:

```sh
kubectl -n dns-a exec client -- dig cats
```

```text
;; ->>HEADER<<- opcode: QUERY, status: NXDOMAIN
;cats.                          IN      A
```

`dig` does **not** apply the `search` list unless asked; it queries `cats.` as an absolute name and CoreDNS forwards it upstream, where it does not exist.

Ask `dig` to use the search list, or use `nslookup`/`getent`, which honor `resolv.conf`:

```sh
kubectl -n dns-a exec client -- dig +search cats +short
kubectl -n dns-a exec client -- nslookup cats
kubectl -n dns-a exec client -- getent hosts cats
```

All three resolve to the `cats` Service in `dns-a`, because the first search domain is `dns-a.svc.cluster.local`.

## Search order and `ndots`

The resolver tries the search suffixes in order. A bare name stays inside the Pod's namespace:

```sh
kubectl -n dns-a exec client -- dig +search cats +short          # dns-a
```

Adding the namespace segment lets the `svc.cluster.local` suffix complete the name, so the same `cats` in another namespace also resolves:

```sh
kubectl -n dns-a exec client -- dig +search cats.dns-b +short    # dns-b
kubectl -n dns-a exec client -- dig +short cats.dns-b.svc.cluster.local
```

`dig +search cats.dns-b` expands the query as `cats.dns-b.dns-a.svc.cluster.local` first (fails) and then `cats.dns-b.svc.cluster.local` (succeeds). Without `+search`, `dig` ignores the search list:

```sh
kubectl -n dns-a exec client -- dig cats.dns-b                   # NXDOMAIN
```

`ndots:5` means any name with fewer than five dots (for example `cats.dns-b`) goes through the search suffixes before an absolute query. A trailing dot forces the absolute name and skips the search list:

```sh
kubectl -n dns-a exec client -- dig +short cats.dns-b.svc.cluster.local.
```

## Headless Services

A headless Service (`clusterIP: None`) has no virtual IP; DNS returns the Pod IPs directly:

```sh
kubectl apply -f 02-headless.yaml
kubectl -n dns-a scale deployment/cats --replicas=2
kubectl -n dns-a rollout status deployment/cats
kubectl -n dns-a exec client -- dig +short cats-headless.dns-a.svc.cluster.local
```

With two replicas the answer contains two A records. Compare with the ClusterIP returned for `cats.dns-a.svc.cluster.local`.

## ExternalName Services

An `ExternalName` Service is only a DNS alias: it has no ClusterIP and no proxy. `03-externalname.yaml` maps `example-external` to `example.com`:

```sh
kubectl apply -f 03-externalname.yaml
kubectl -n dns-a get svc example-external
kubectl -n dns-a exec client -- dig +short example-external.dns-a.svc.cluster.local
```

`dig` returns the CNAME target (`example.com.`) instead of an internal IP. The client then resolves that external name and connects directly:

```sh
kubectl -n dns-a exec client -- curl -s -o /dev/null -w '%{http_code}\n' \
  -H 'Host: example.com' http://example-external.dns-a.svc.cluster.local
```

```text
200
```

Without the `Host` header the request still reaches `example.com`, but the target sees the cluster DNS name as the HTTP host and may reject it (`409` in this example). An `ExternalName` Service does not proxy or rewrite requests: it only changes DNS, so the application's own host-based rules still apply.

Use it to give an external dependency (a managed database, a third-party API) a stable cluster name. It does not balance traffic, enforce ports or terminate TLS, and it fails if the external name cannot be resolved from the Pod.

## Cleanup

```sh
kubectl -n dns-a scale deployment/cats --replicas=1
kubectl delete -f 02-headless.yaml -f 03-externalname.yaml --ignore-not-found
kubectl delete -f 01-apps.yaml
```

The namespaces are deleted with their Deployments, Services and the `client` Pod.
