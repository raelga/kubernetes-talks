# Environments with Kustomize

One application, three environments, no duplicated YAML. The `base` directory
holds the Deployment and Service. Each overlay in `overlays/` keeps the same
resources and changes only what makes that environment different: name,
namespace, replicas, resource requests, image tag, and configuration.

```text
environments/
├── base/
│   ├── deployment.yaml
│   ├── service.yaml
│   └── kustomization.yaml
└── overlays/
    ├── dev/
    ├── stage/
    └── prod/
```

| | dev | stage | prod |
|---|---|---|---|
| Image | `raelga/cats:blanca` | `raelga/cats:lia` | `raelga/cats:liam` |
| Namespace | `cats-dev` | `cats-stage` | `cats-prod` |
| Name prefix | `dev-` | `stage-` | `prod-` |
| Replicas | 1 | 2 | 4 |
| CPU request | 50m | 100m | 200m |
| Memory request | 32Mi | 64Mi | 128Mi |
| CPU/memory limit | none | none | 500m / 256Mi |
| `CAT_ENV` | development | staging | production |
| `LOG_LEVEL` | debug | info | warn |

## Inspect what each overlay builds

`kubectl kustomize` renders the overlay without touching the cluster. Run it
from this directory:

```sh
kubectl kustomize overlays/dev
kubectl kustomize overlays/stage
kubectl kustomize overlays/prod
```

Compare two environments:

```sh
diff <(kubectl kustomize overlays/stage) <(kubectl kustomize overlays/prod)
```

Look for the prefixed names (`dev-cats`, `stage-cats`, `prod-cats`), the
namespace, the replica count, the image tag, the resource block, and the
generated ConfigMap.

Each overlay pins its own `raelga/cats` tag through an `images` block, so the
same manifest ships a different build per environment:

```sh
kubectl kustomize overlays/stage | grep image:
```

The base keeps `blanca` as a working default so it can be rendered alone, but no
overlay relies on it. In a real pipeline the tag or digest here is what a release
process bumps; production should be pinned by digest, not by a moving tag.

## Deploy one environment

Each overlay creates its own namespace:

```sh
kubectl apply -k overlays/dev
kubectl get all -n cats-dev
```

Check the configuration that reached the Pod:

```sh
kubectl -n cats-dev exec deploy/dev-cats -- env | grep -E 'CAT_ENV|LOG_LEVEL'
```

Open the application with a port-forward:

```sh
kubectl -n cats-dev port-forward service/dev-cats 8080:80
curl http://localhost:8080/
```

Repeat with `stage` or `prod` if you want to compare them side by side.

## Why the name prefix and the ConfigMap hash matter

The prefix lets three environments live in the same cluster without renaming
files. The base references a ConfigMap called `cats-config`; each overlay
generates it from different literals, and Kustomize renames it with a content
hash (`dev-cats-config-tgg5bg5k2f`). When the configuration changes, the hash
changes, the Deployment template changes, and Kubernetes rolls out new Pods.
That is the same mechanism a Deployment uses to detect template changes.

The image is pinned in the `prod` overlay. The cats image is tagged per
character, not per release, so the overlay repeats the same tag; in a real
application this is where you pin the tag or digest that production runs.

## Clean up

```sh
kubectl delete -k overlays/dev
kubectl delete -k overlays/stage
kubectl delete -k overlays/prod
```

Each command removes its workload and namespace.
