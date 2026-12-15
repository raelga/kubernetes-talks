# Helm hello chart

A chart is a package: templates, default values and metadata. A **release** is a
named installation of that chart in a namespace, with its own values and a
revision history. `helm template` renders the manifests locally, which is the
fastest way to see what Helm would send to the API.

Install Helm 3 by following the [official instructions](https://helm.sh/docs/intro/install/).

## Inspect the chart before installing

```sh
helm repo add cloudecho https://cloudecho.github.io/charts/
helm repo update
helm pull cloudecho/hello --version 0.1.2 --untar
helm lint hello/
```

Render the manifests without touching the cluster:

```sh
helm template hello hello/ --namespace hello-local
```

Compare that output with the templates in `hello/templates/`. Everything Helm
adds (release name, namespace, labels, values) is visible there. Useful flags:

```sh
helm template hello hello/ --namespace hello-local --set service.port=8081
helm template hello hello/ --namespace hello-local --debug
```

`--debug` also shows values and computed templates, which helps when a template
fails to render.

### Chart, values, release, revision

- `Chart.yaml` describes the chart: name, version, dependencies.
- `values.yaml` holds defaults; `--set` and `-f my-values.yaml` override them.
- `helm install` creates release 1; each `helm upgrade` creates a new revision.
- `helm history` lists revisions; `helm rollback` returns to a previous one.
- Dependencies declared in `Chart.yaml` are fetched by `helm dependency build`
  and stored under `charts/`.

## Install the local chart

```sh
helm upgrade --install hello hello/ \
  --namespace hello-local --create-namespace --wait
helm list --namespace hello-local
```

Access the local release through a port-forward on either EKS or Kind:

```sh
kubectl port-forward --namespace hello-local service/hello 8080:8080
```

Open <http://localhost:8080/>.

### Upgrade and roll back

Change a value and observe the revision history:

```sh
helm upgrade hello hello/ --namespace hello-local --set replicaCount=2 --wait
helm history hello --namespace hello-local
helm rollback hello 1 --namespace hello-local
helm get values hello --namespace hello-local
```

`helm rollback` re-applies a previous revision, but it cannot reverse changes a
chart made outside Kubernetes (deleted buckets, external DNS records or
migrations). Rollback is a manifest operation, not a time machine.

## Per-environment values files

`--set` is convenient for one value, but a release with replicas, service type,
resources, affinity and autoscaling needs a file. This lab includes two:

| File | Intent |
|---|---|
| `values-dev.yaml` | One replica, ClusterIP, tiny resources; runs on Kind |
| `values-prod.yaml` | Three replicas, LoadBalancer, limits, anti-affinity |

Render each one before installing. Nothing reaches the cluster:

```sh
helm template hello hello/ --namespace hello-dev -f values-dev.yaml
helm template hello hello/ --namespace hello-prod -f values-prod.yaml
```

Diff the two results to see exactly what the environment changes:

```sh
diff <(helm template hello hello/ -f values-dev.yaml) \
     <(helm template hello hello/ -f values-prod.yaml)
```

Install the development release. It is the one that works on Kind, because it
asks for ClusterIP:

```sh
helm upgrade --install hello hello/ \
  --namespace hello-local --create-namespace \
  -f values-dev.yaml --wait
```

Confirm what the release stored. `helm get values` shows only the values that
**you** provided, not the chart defaults:

```sh
helm get values hello --namespace hello-local
```

The chart defaults are still there underneath. To see them merged with your
file, use `--all`:

```sh
helm get values hello --namespace hello-local --all
```

### Precedence: later wins

Values are merged in this order, and the last one applied wins:

1. `values.yaml` inside the chart.
2. Every `-f` file, left to right.
3. Every `--set`, left to right.

So this keeps the dev file as the base and overrides just the replica count:

```sh
helm template hello hello/ -f values-dev.yaml --set replicaCount=2
```

And this layers a shared file under an environment file:

```sh
helm template hello hello/ -f values-dev.yaml -f values-prod.yaml
```

The second file only overrides the keys it declares; `values-prod.yaml` sets
`service.type: LoadBalancer`, so the result is a load-balanced service even
though the dev file said ClusterIP.

### Why a file and not a flag

- A file is reviewable in a pull request; a long `--set` chain is not.
- A file is reproducible: the same file always produces the same release.
- `helm get values` returns the file contents, so an incident review can see the
  exact configuration that was applied.

Nested keys need dots with `--set` (`--set service.type=LoadBalancer`) but plain
YAML nesting in a file. When a key contains a dot, `--set` requires escaping
(`--set 'annotations.service\.beta\.kubernetes\.io/aws-load-balancer-type=nlb'`),
which is another reason to prefer a file.

## When the resources already exist

If the objects were created outside Helm (a `kubectl apply`, an earlier manual
lab, or another release), `helm install` refuses to continue:

```text
Error: INSTALLATION FAILED: unable to continue with install: Service "hello" in
namespace "hello-local" exists and cannot be imported into the current release:
invalid ownership metadata; annotation validation error: missing key
"meta.helm.sh/release-name": must be set to "hello"
```

Helm keeps three annotations and one label on every object it owns
(`meta.helm.sh/release-name`, `meta.helm.sh/release-namespace`,
`meta.helm.sh/release`, and `app.kubernetes.io/managed-by: Helm`). Without them
it cannot tell whether another release is already managing that object, and two
releases fighting over one Deployment is how a cluster ends up with deleted
resources nobody asked about.

### Adopt the existing objects

`--take-ownership` skips that check and adds the ownership metadata to the
resources it finds. It works with the normal client-side apply, so it does not
need server-side apply:

```sh
helm upgrade --install hello hello/ \
  --namespace hello-local --create-namespace \
  -f values-dev.yaml --take-ownership --wait
```

Once adopted, the objects belong to the release: `helm uninstall` deletes them.
Add the `helm.sh/resource-policy: keep` annotation to an object you want Helm to
leave alone.

### Why `--force-conflicts` is not the answer

`--force-conflicts` only applies to **server-side apply** and deals with field
ownership conflicts inside the API server, not with Helm's release annotations:

```text
--force-conflicts   if set server-side apply will force changes against conflicts
```

If server-side apply is not available in your cluster, or you simply do not want
to use it, `--force-conflicts` does nothing useful. `--take-ownership` is the
flag for this error. You can also be explicit about the apply mode:

```sh
helm upgrade --install hello hello/ -n hello-local \
  -f values-dev.yaml --server-side=false --take-ownership --wait
```

### The option that hides fewer problems

Delete the unmanaged objects and let Helm create them from scratch:

```sh
kubectl delete -n hello-local \
  service/hello deployment/hello pod/hello-test-connection --ignore-not-found
helm upgrade --install hello hello/ -n hello-local \
  -f values-dev.yaml --wait
```

For a lab this is usually better: you see exactly what Helm creates, and you do
not inherit objects whose history you do not know. Adoption is the right tool
when the resource is expensive to recreate, such as a PersistentVolumeClaim with
data, or when the objects were created by another tool you are migrating away
from.

## Install directly from the repository

On EKS, expose the chart through an AWS load balancer:

```sh
helm upgrade --install my-hello cloudecho/hello \
  --namespace hello --create-namespace --version 0.1.2 \
  --set service.type=LoadBalancer --set service.port=80 --wait
kubectl get service my-hello --namespace hello -w
```

Open `http://<EXTERNAL-HOSTNAME>/`.

On Kind, keep the service internal and use a port-forward:

```sh
helm upgrade --install my-hello cloudecho/hello \
  --namespace hello --create-namespace --version 0.1.2 --wait
kubectl port-forward --namespace hello service/my-hello 8080:8080
```

Open <http://localhost:8080/>.

The chart is pinned to `0.1.2` because it is a minimal historical example, not a
maintained dependency.

`values-dev.yaml` and `values-prod.yaml` live next to the chart, not inside it.
A chart ships defaults; the environment-specific files belong to whoever installs
the chart, which is why they are versioned here and passed with `-f`.

## What Helm does not do

Helm renders and records releases. It does not watch the cluster: if someone
edits or deletes a resource, Helm does not restore it until the next upgrade.
For continuous reconciliation use a GitOps controller or an operator.

## Cleanup

```sh
helm uninstall hello --namespace hello-local
helm uninstall my-hello --namespace hello
kubectl delete namespace hello-local hello --ignore-not-found
```
