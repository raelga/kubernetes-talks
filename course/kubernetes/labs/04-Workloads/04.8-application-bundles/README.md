# Application bundles

Kubernetes runs Pods, but applications arrive as a bundle: several manifests,
configuration, dependencies, versions and lifecycle. This directory compares the
main ways to package and operate that bundle.

| Approach | What it does | What it does not do |
|---|---|---|
| Plain manifests | Declarative resources applied with `kubectl` | No packaging, templating, versioning or reconciliation |
| [Kustomize](02-kustomize/) | Composes and patches plain YAML without templates, per environment, including remote manifests | Does not watch the cluster or repair drift |
| [Helm](03-helm-hello/) | Packages manifests into charts, renders templates, tracks releases and revisions | Does not watch the cluster or repair drift |
| [Operators](04-helm+operators/) | A controller reconciles custom resources continuously | Not a packaging format; packaged and installed with Helm or Kustomize |
| Higher-level platforms | GitOps, cloud composition, operator lifecycle | Different problem spaces; not interchangeable |

The key distinction: **Helm and Kustomize produce manifests**. They run once, at
install or render time. An **operator runs all the time**: it compares desired and
actual state and acts on the difference. A GitOps controller such as Argo CD or
Flux has that same continuous loop, but for arbitrary manifests stored in Git.

## Kustomize

Kustomize has no templates: it starts from plain YAML and applies overlays. It is
built into `kubectl`.

- [Environments](02-kustomize/environments/): one base, three overlays (dev,
  stage, prod) with different replicas, resources, namespaces and images.
- [Guestbook](02-kustomize/guestbook/): fetch a manifest from the internet and
  patch its `frontend` Service into a LoadBalancer.
- [Argo CD](02-kustomize/argocd/): Kustomize overlays that install Argo CD.

Generated ConfigMaps are content-hashed. Changing a value changes the generated
name, which changes the Pod template, which triggers a rollout. That is the
intended way to force Pods to pick up configuration.

## Helm

A chart is a directory of templates plus `values.yaml` and metadata. A release is
a named installation of a chart in a namespace, with its own values and
revision history. `helm template` renders locally without touching the cluster;
`helm upgrade` creates a new revision; `helm rollback` returns to a previous one.

- [Helm hello](03-helm-hello/): render, install, upgrade, roll back, uninstall.
- [Helm and operators](04-helm+operators/): install Prometheus, ingress-nginx and
  cert-manager from charts, and watch cert-manager reconcile certificates.

## Operators

Three different things are often confused:

- A **CRD** extends the API with a new kind, for example `Certificate`.
- A **custom resource** is an instance of that kind: your desired state.
- A **controller** watches those objects and reconciles the real world.

cert-manager is the clearest example: you create a `Certificate`, the controller
creates a Secret with the key pair, renews it before expiry and updates
`status.conditions`. Nothing else in the cluster manages that lifecycle.

- [cert-manager lab](04-helm+operators/): install, issue a certificate, inspect
  the generated Secret, read conditions.

## Higher-level platforms

- **OLM** (Operator Lifecycle Manager) installs, upgrades and manages the
  dependencies of other operators. It manages operators the way a package
  manager manages packages.
- **Argo CD** and **Flux** reconcile manifests from Git into a cluster
  (GitOps). They are not operators in the "domain-specific CRD" sense, although
  they are implemented as controllers.
- **Crossplane** exposes cloud resources as Kubernetes objects and reconciles
  them, composing platform capabilities declaratively.
- **Grafana Operator** is a domain-specific operator: it manages Grafana
  instances, dashboards and datasources. Managing several CRDs does not make it
  a "meta-operator"; that term is not standardised in Kubernetes.

## Lab map

```text
02-kustomize              Overlays, patches and Argo CD
03-helm-hello             Helm basics, releases and custom values files
04-helm+operators         Charts, cert-manager, continuous reconciliation
05-helm+grafana-operator  A domain-specific operator
```

The Kubernetes Dashboard exercise lives in `02-kustomize/dashboard`: it applies
Kustomize to the upstream dashboard manifest instead of repeating the raw
`kubectl apply`.

## Prerequisites

- A cluster (Kind is enough for Helm, Kustomize and cert-manager).
- Helm 3 for the chart labs.
- `kubectl` 1.29 or newer for Kustomize `labels` and `configMapGenerator`.

## Version and compatibility notes

These labs install third-party components. Check compatibility before running
them in a shared cluster:

- `cert-manager` is pinned to `v1.21.3`. Older releases, including the `v1.12`
  used historically, do not support current Kubernetes versions.
- `grafana-operator` is pinned to chart `5.26.0` from the Grafana Helm
  repository. The chart version has no `v` prefix; the operator image is
  `v5.26.0`. The old `ghcr.io/grafana-operator/helm-charts` registry stopped
  publishing after `v5.5.2`, so that URL fails with `not found`.
- The `cloudecho/hello` chart is pinned to `0.1.2` and kept as a historical,
  minimal example of a third-party chart.
- `ingress-nginx` is **retired upstream** (March 2026): there will be no more
  releases, bug fixes or security patches. The lab keeps it because it is the
  historical baseline, but new deployments should use Gateway API or a
  maintained controller. See
  [Gateway API with Traefik](../../05-Networking/04-Ingress-Traefik/gateway/README.md).
- The Prometheus chart is installed without a version pin to keep the lab
  current; pin it in reproducible environments.

## Cleanup

Each lab ends with its own cleanup. Destructive examples delete their namespace;
cluster-scoped objects such as ClusterIssuers and CRDs must be removed
explicitly:

```sh
kubectl get clusterissuer,crd | grep -E 'cert-manager|grafana'
```

Remove only the objects the lab created.
