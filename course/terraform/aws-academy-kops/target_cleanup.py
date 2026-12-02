"""Fail-closed Kubernetes workload cleanup before the experimental TF destroy.

The caller must supply TARGET_CLEANUP_JOURNAL in env, on durable private storage.
The journal is created before deletion and retained on every failure, so an
interrupted invocation can continue observing the same resource identities.
"""

import fcntl
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlparse


_TIMEOUT = 1200
_INTERVAL = 10


def _run(env, *args, data=None, json_output=True):
    p = subprocess.run(args, env=env, input=data, text=True, stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE, timeout=120)
    if p.returncode:
        raise RuntimeError(f"Command failed ({' '.join(args)}): {p.stderr.strip()}")
    if json_output:
        try:
            return json.loads(p.stdout)
        except ValueError as exc:
            raise RuntimeError(f"Invalid JSON from {args[0]}") from exc
    return p.stdout.strip()


def _delete_aws_when_ready(env, allowed_errors, *args):
    p = subprocess.run(("aws", *args, "--output", "json"), env=env, text=True,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120)
    if p.returncode and not any(f"({error})" in p.stderr for error in allowed_errors):
        raise RuntimeError(f"AWS deletion failed: {p.stderr.strip()}")


def _tags(obj):
    result = {}
    for tag in obj.get("Tags", []):
        if tag["Key"] in result:
            raise RuntimeError("Duplicate AWS tag")
        result[tag["Key"]] = tag["Value"]
    return result


def _owned(obj, cluster):
    tags = _tags(obj)
    return (tags.get("kubernetes.io/cluster/" + cluster) == "owned"
            and tags.get("KubernetesCluster", cluster) == cluster
            and not any(k.startswith("kubernetes.io/cluster/") and k != "kubernetes.io/cluster/" + cluster
                        for k in tags))


def _meta(obj):
    m = obj["metadata"]
    name, ns, uid = m["name"], m.get("namespace", ""), m["uid"]
    if not all(re.fullmatch(r"[a-z0-9][a-z0-9.-]*", x) for x in (name, ns) if x):
        raise RuntimeError("Unsafe Kubernetes resource name")
    if not re.fullmatch(r"[0-9a-f-]{36}", uid):
        raise RuntimeError("Unexpected Kubernetes UID")
    return ns, name, uid


def _items(env, resource):
    return _run(env, "kubectl", "get", resource, "--all-namespaces", "-o", "json")["items"]


def _healthy(env, cluster, account):
    if _run(env, "aws", "sts", "get-caller-identity", "--output", "json")["Account"] != account:
        raise RuntimeError("AWS account does not match bootstrap account")
    config = _run(env, "kubectl", "config", "view", "--minify", "-o", "json")
    if config.get("current-context") != cluster or len(config.get("contexts", [])) != 1 or config["contexts"][0]["context"].get("cluster") != cluster:
        raise RuntimeError("kubectl context does not identify the target cluster")
    server = urlparse(config["clusters"][0]["cluster"]["server"])
    if server.scheme != "https" or not server.hostname:
        raise RuntimeError("Kubernetes API endpoint is not HTTPS")
    _run(env, "kubectl", "get", "--raw=/readyz", json_output=False)
    nodes = _items(env, "nodes")
    if not nodes:
        raise RuntimeError("No Kubernetes nodes; cluster health is unknown")
    ids = set()
    for node in nodes:
        if node.get("metadata", {}).get("deletionTimestamp") or not any(c.get("type") == "Ready" and c.get("status") == "True" for c in node.get("status", {}).get("conditions", [])):
            raise RuntimeError("A Kubernetes node is not ready")
        provider = node.get("spec", {}).get("providerID", "")
        match = re.fullmatch(r"aws:///[^/]+/(i-[0-9a-f]+)", provider)
        if not match:
            raise RuntimeError("Node has an unknown AWS provider identity")
        ids.add(match.group(1))
    return server.hostname.lower().rstrip("."), ids


def _aws(env, *args):
    return _run(env, "aws", *args, "--output", "json")


def _inventory(env, cluster, account, endpoint, nodes, tracked_volumes=()):
    vpcs = [x for x in _aws(env, "ec2", "describe-vpcs")["Vpcs"] if _owned(x, cluster)]
    if len(vpcs) != 1 or vpcs[0].get("OwnerId") != account:
        raise RuntimeError("Expected exactly one account-owned cluster VPC")
    vpc = vpcs[0]["VpcId"]
    instances = ([i for r in _aws(env, "ec2", "describe-instances", "--instance-ids", *sorted(nodes))["Reservations"] for i in r["Instances"]]
                 if nodes else [])
    if {i["InstanceId"] for i in instances} != nodes or any(i.get("VpcId") != vpc or not _owned(i, cluster) for i in instances):
        raise RuntimeError("Kubernetes nodes do not match owned AWS instances in the cluster VPC")
    lbs, api_lbs = [], set()
    for kind, key, idkey in (("elb", "LoadBalancerDescriptions", "LoadBalancerName"), ("elbv2", "LoadBalancers", "LoadBalancerArn")):
        for lb in _aws(env, kind, "describe-load-balancers")[key]:
            if lb.get("VPCId", lb.get("VpcId")) != vpc:
                continue
            ident = lb[idkey]
            flag = "--load-balancer-names" if kind == "elb" else "--resource-arns"
            desc = _aws(env, kind, "describe-tags", flag, ident)["TagDescriptions"]
            if len(desc) != 1 or not _owned(desc[0], cluster):
                raise RuntimeError(f"Unowned load balancer in cluster VPC: {ident}")
            tags = _tags(desc[0])
            dns = lb["DNSName"].lower().rstrip(".")
            if tags.get("Name") == "api." + cluster and dns == endpoint:
                api_lbs.add(ident)
                continue
            lbs.append({"kind": kind, "id": ident, "name": lb.get("LoadBalancerName"), "dns": dns,
                        "tags": tags, "groups": lb.get("SecurityGroups", [])})
    target_groups, api_targets = [], []
    for tg in _aws(env, "elbv2", "describe-target-groups")["TargetGroups"]:
        if tg.get("VpcId") != vpc:
            continue
        attached = set(tg.get("LoadBalancerArns", []))
        if attached and attached <= api_lbs:
            api_targets.append(tg["TargetGroupArn"])
            continue
        if attached & api_lbs:
            raise RuntimeError("Target group is shared with the Kubernetes API load balancer")
        target_groups.append(tg)
    if target_groups:
        mappings = _aws(env, "resourcegroupstaggingapi", "get-resources", "--tag-filters",
                        "Key=kubernetes.io/cluster/" + cluster)["ResourceTagMappingList"]
        tag_by_arn = {m["ResourceARN"]: m for m in mappings}
        for tg in target_groups:
            mapping = tag_by_arn.get(tg["TargetGroupArn"])
            if not mapping or not _owned(mapping, cluster):
                raise RuntimeError(f"Unverified target group {tg['TargetGroupArn']}")
            tg["_verified_tags"] = _tags(mapping)
    volumes = _aws(env, "ec2", "describe-volumes")["Volumes"]
    # Distinguish workload volumes from kOps control-plane and instance volumes.
    dynamic = []
    for volume in volumes:
        t = _tags(volume)
        if (volume["VolumeId"] in tracked_volumes or t.get("KubernetesCluster") == cluster or t.get("ebs.csi.aws.com/cluster-name") == cluster
                or "kubernetes.io/cluster/" + cluster in t):
            if volume["VolumeId"] in tracked_volumes or any(k in t for k in ("CSIVolumeName", "kubernetes.io/created-for/pv/name", "kubernetes.io/created-for/pvc/name")):
                if not _owned(volume, cluster):
                    raise RuntimeError(f"Unowned workload volume {volume['VolumeId']}")
                if any(a.get("InstanceId") not in nodes for a in volume.get("Attachments", [])):
                    raise RuntimeError(f"Workload volume {volume['VolumeId']} is attached outside the verified cluster")
                dynamic.append(volume)
    groups = _aws(env, "ec2", "describe-security-groups", "--filters", "Name=vpc-id,Values=" + vpc)["SecurityGroups"]
    return vpc, lbs, dynamic, groups, target_groups, api_targets


def _controllers(env, pods, claims):
    """Resolve PVC consumers to exact Deployment/StatefulSet identities."""
    deployments = _current_by_key(_items(env, "deployments"))
    statefulsets = _current_by_key(_items(env, "statefulsets"))
    replicasets = _current_by_key(_items(env, "replicasets"))
    selected, standalone = {}, []

    def select(ns, ref):
        kind, name, uid = ref.get("kind"), ref.get("name"), ref.get("uid")
        if kind == "ReplicaSet":
            rs = replicasets.get((ns, name))
            if not rs or rs["metadata"]["uid"] != uid:
                raise RuntimeError("PVC consumer has an unverified ReplicaSet")
            owners = [x for x in rs["metadata"].get("ownerReferences", []) if x.get("controller")]
            if len(owners) != 1 or owners[0].get("kind") != "Deployment":
                raise RuntimeError("PVC consumer ReplicaSet has no verified Deployment")
            return select(ns, owners[0])
        objects = {"Deployment": deployments, "StatefulSet": statefulsets}
        obj = objects.get(kind, {}).get((ns, name))
        if not obj or obj["metadata"]["uid"] != uid or obj["metadata"].get("ownerReferences"):
            raise RuntimeError(f"Unsupported or unverified PVC controller {kind}/{name}")
        _meta(obj)
        selected[(ns, kind, name)] = {"namespace": ns, "kind": kind, "name": name, "uid": uid}

    claim_keys = {(c["metadata"]["namespace"], c["metadata"]["name"]) for c in claims}
    for claim in claims:
        ns = claim["metadata"]["namespace"]
        for ref in claim["metadata"].get("ownerReferences", []):
            if ref.get("kind") != "StatefulSet":
                raise RuntimeError("PVC has an unsupported owner")
            select(ns, ref)
    for pod in pods:
        ns = pod["metadata"]["namespace"]
        if not any((ns, v["persistentVolumeClaim"]["claimName"]) in claim_keys
                   for v in pod.get("spec", {}).get("volumes", []) if "persistentVolumeClaim" in v):
            continue
        refs = pod["metadata"].get("ownerReferences", [])
        owners = [x for x in refs if x.get("controller")]
        if not refs and not pod["metadata"].get("annotations", {}).get("kubernetes.io/config.mirror"):
            ns, name, uid = _meta(pod)
            standalone.append({"namespace": ns, "name": name, "uid": uid})
        elif len(owners) == 1 and len(refs) == 1:
            select(ns, owners[0])
        else:
            raise RuntimeError(f"PVC consumer pod {ns}/{pod['metadata']['name']} has an unsupported owner")
    for hpa in _items(env, "horizontalpodautoscalers"):
        ref = hpa.get("spec", {}).get("scaleTargetRef", {})
        if (hpa["metadata"]["namespace"], ref.get("kind"), ref.get("name")) in selected:
            raise RuntimeError("PVC consumer is managed by an HPA; disable it first")
    return list(selected.values()), standalone


def _snapshot(env, cluster, vpc, lbs, volumes, groups, target_groups):
    services = [s for s in _items(env, "services") if s.get("spec", {}).get("type") == "LoadBalancer"]
    claims = _items(env, "persistentvolumeclaims")
    pvs = _items(env, "persistentvolumes")
    pods = _items(env, "pods")
    controllers, standalone = _controllers(env, pods, claims)
    result = {"services": [], "claims": [], "volumes": [], "groups": [], "lbs": [], "target_groups": [], "controllers": controllers, "pods": standalone}
    matched_lbs, matched_volumes, matched_groups = set(), set(), set()
    group_by_id = {group["GroupId"]: group for group in groups}
    for service in services:
        ns, name, uid = _meta(service)
        if service["metadata"].get("ownerReferences"):
            raise RuntimeError(f"Service {ns}/{name} has a reconciler; remove it first")
        ingress = service.get("status", {}).get("loadBalancer", {}).get("ingress", [])
        if not ingress or any(not x.get("hostname") or x.get("ip") for x in ingress):
            raise RuntimeError(f"Service {ns}/{name} has no unambiguous LB hostname")
        found = [lb for lb in lbs if lb["dns"] in {x["hostname"].lower().rstrip(".") for x in ingress}]
        if len(found) != len(ingress) or len(found) != 1:
            raise RuntimeError(f"Cannot uniquely match Service {ns}/{name} to AWS")
        lb = found[0]
        identity = lb["tags"].get("kubernetes.io/service-name")
        generated = "a" + uid.replace("-", "")[:31]
        if identity != ns + "/" + name and not (identity is None and lb["kind"] == "elb" and lb["name"] == generated):
            raise RuntimeError(f"LB identity does not prove Service ownership: {lb['id']}")
        if lb["id"] in matched_lbs:
            raise RuntimeError("Multiple Services refer to the same load balancer")
        matched_lbs.add(lb["id"])
        result["lbs"].append(lb)
        result["services"].append({"namespace": ns, "name": name, "uid": uid, "dns": lb["dns"]})
        for gid in lb["groups"]:
            group = group_by_id.get(gid)
            if not group or not _owned(group, cluster) or group.get("VpcId") != vpc or group.get("GroupName") != "k8s-elb-" + lb["name"] or group.get("Description") != f"Security group for Kubernetes ELB {lb['name']} ({ns}/{name})":
                raise RuntimeError(f"LB security group {gid} is shared or not demonstrably dynamically created")
            if gid in matched_groups:
                raise RuntimeError(f"Shared LB security group {gid}")
            matched_groups.add(gid)
            result["groups"].append({"id": gid, "name": group["GroupName"], "description": group["Description"]})
    if {lb["id"] for lb in lbs} != matched_lbs:
        raise RuntimeError("Unmatched load balancers in cluster VPC; investigate before destroy")
    for tg in target_groups:
        attached = tg.get("LoadBalancerArns", [])
        if len(attached) != 1 or attached[0] not in matched_lbs:
            raise RuntimeError(f"Unmatched or shared target group {tg['TargetGroupArn']}")
        result["target_groups"].append({"id": tg["TargetGroupArn"], "lb": attached[0], "tags": tg["_verified_tags"]})
    # Discover orphaned in-tree ELB security groups, not just groups attached to a live LB.
    if any(g.get("GroupName", "").startswith("k8s-elb-") and g["GroupId"] not in matched_groups for g in groups):
        raise RuntimeError("Unmatched Kubernetes ELB security group; investigate before destroy")
    pv_by_name = {p["metadata"]["name"]: p for p in pvs}
    volume_by_id = {v["VolumeId"]: v for v in volumes}
    for claim in claims:
        ns, name, uid = _meta(claim)
        owners = claim["metadata"].get("ownerReferences", [])
        if any(not any(c["kind"] == r.get("kind") and c["namespace"] == ns and c["name"] == r.get("name") and c["uid"] == r.get("uid") for c in controllers) for r in owners):
            raise RuntimeError(f"PVC {ns}/{name} has an unverified owner")
        pv_name = claim.get("spec", {}).get("volumeName")
        if not pv_name:
            raise RuntimeError(f"PVC {ns}/{name} is not bound; provisioning state is unknown")
        pv = pv_by_name.get(pv_name)
        if not pv:
            raise RuntimeError(f"PVC {ns}/{name} has a missing PV")
        spec = pv["spec"]
        ref = spec.get("claimRef", {})
        csi = spec.get("csi", {})
        if (ref.get("uid"), ref.get("namespace"), ref.get("name")) != (uid, ns, name) or spec.get("persistentVolumeReclaimPolicy") != "Delete" or csi.get("driver") != "ebs.csi.aws.com":
            raise RuntimeError(f"PV {pv_name} is retained, foreign or mismatched")
        vid = csi.get("volumeHandle", "")
        vol = volume_by_id.get(vid)
        if not re.fullmatch(r"vol-[0-9a-f]+", vid) or not vol:
            raise RuntimeError(f"PV {pv_name} does not match a cluster-owned EBS volume")
        tags = _tags(vol)
        if (tags.get("CSIVolumeName") != pv_name or tags.get("kubernetes.io/created-for/pv/name") != pv_name
                or tags.get("kubernetes.io/created-for/pvc/name") != name or tags.get("kubernetes.io/created-for/pvc/namespace") != ns):
            raise RuntimeError(f"EBS volume {vid} tags do not prove PVC identity")
        if vid in matched_volumes:
            raise RuntimeError(f"EBS volume {vid} is shared")
        matched_volumes.add(vid)
        result["claims"].append({"namespace": ns, "name": name, "uid": uid, "owners": owners, "pv": pv_name, "pv_uid": pv["metadata"]["uid"], "volume": vid})
        result["volumes"].append(vid)
    if set(pv_by_name) != {c["pv"] for c in result["claims"]} or set(volume_by_id) != matched_volumes:
        raise RuntimeError("Unmatched PV or workload volume; retained/orphaned resources require investigation")
    return result


def _delete(env, resource, obj, resource_version):
    body = json.dumps({"apiVersion": "v1", "kind": "DeleteOptions", "preconditions": {"uid": obj["uid"], "resourceVersion": resource_version}})
    path = f"/api/v1/namespaces/{obj['namespace']}/{resource}/{obj['name']}"
    _run(env, "kubectl", "delete", "--raw", path, "-f", "-", data=body, json_output=False)


def _current_by_key(items):
    return {(x["metadata"].get("namespace", ""), x["metadata"]["name"]): x for x in items}


def _resume(env, cluster, account, journal):
    deadline = time.monotonic() + _TIMEOUT
    while True:
        endpoint, nodes = _healthy(env, cluster, account)
        vpc, lbs, volumes, groups, target_groups, api_targets = _inventory(env, cluster, account, endpoint, nodes, journal["volumes"])
        if vpc != journal["vpc"]:
            raise RuntimeError("Cluster VPC changed since cleanup began")
        if set(api_targets) != set(journal["api_targets"]):
            raise RuntimeError("API target groups changed during cleanup")
        known_targets = {t["id"]: t for t in journal["target_groups"]}
        for tg in target_groups:
            saved = known_targets.get(tg["TargetGroupArn"])
            if not saved or tg["_verified_tags"] != saved["tags"] or set(tg.get("LoadBalancerArns", [])) - {saved["lb"]}:
                raise RuntimeError("Unmatched or changed target group during cleanup")
        services = _current_by_key(_items(env, "services"))
        claims = _current_by_key(_items(env, "persistentvolumeclaims"))
        pvs = _current_by_key(_items(env, "persistentvolumes"))
        pods = _items(env, "pods")
        expected_services = {(x["namespace"], x["name"]): x for x in journal["services"]}
        expected_claims = {(x["namespace"], x["name"]): x for x in journal["claims"]}
        if any(s.get("spec", {}).get("type") == "LoadBalancer" and key not in expected_services for key, s in services.items()):
            raise RuntimeError("New/unmatched LoadBalancer Service appeared during cleanup")
        if set(claims) - set(expected_claims):
            raise RuntimeError("New/unmatched PVC appeared during cleanup")
        expected_pvs = {x["pv"]: x for x in journal["claims"]}
        if any(name not in expected_pvs or pv["metadata"]["uid"] != expected_pvs[name]["pv_uid"] or pv["spec"].get("persistentVolumeReclaimPolicy") != "Delete" or pv["spec"].get("csi", {}).get("volumeHandle") != expected_pvs[name]["volume"] or pv["spec"].get("claimRef", {}).get("uid") != expected_pvs[name]["uid"] for (_, name), pv in pvs.items()):
            raise RuntimeError("PV identity or reclaim policy changed during cleanup")
        selected, standalone = _controllers(env, pods, list(claims.values()))
        if any(c not in journal["controllers"] for c in selected) or any(p not in journal["pods"] for p in standalone):
            raise RuntimeError("New or changed PVC consumer during cleanup")
        consumers = {(p["metadata"]["namespace"], v["persistentVolumeClaim"]["claimName"])
                     for p in pods for v in p.get("spec", {}).get("volumes", []) if "persistentVolumeClaim" in v}
        known_lbs = {x["id"]: x for x in journal["lbs"]}
        if any(lb["id"] not in known_lbs or lb != known_lbs[lb["id"]] for lb in lbs):
            raise RuntimeError("Unmatched or changed load balancer during cleanup")
        known_volumes = set(journal["volumes"])
        if any(v["VolumeId"] not in known_volumes for v in volumes):
            raise RuntimeError("Unmatched workload volume during cleanup")
        volume_claims = {c["volume"]: c for c in journal["claims"]}
        for volume in volumes:
            claim = volume_claims[volume["VolumeId"]]
            tags = _tags(volume)
            if (tags.get("CSIVolumeName") != claim["pv"] or tags.get("kubernetes.io/created-for/pv/name") != claim["pv"]
                    or tags.get("kubernetes.io/created-for/pvc/name") != claim["name"]
                    or tags.get("kubernetes.io/created-for/pvc/namespace") != claim["namespace"]):
                raise RuntimeError("Workload volume ownership identity changed")
        known_groups = {g["id"]: g for g in journal["groups"]}
        for group in groups:
            if group.get("GroupName", "").startswith("k8s-elb-") and group["GroupId"] not in known_groups:
                raise RuntimeError("Unmatched dynamic LB security group during cleanup")
            if group["GroupId"] in known_groups:
                saved = known_groups[group["GroupId"]]
                if not _owned(group, cluster) or group.get("OwnerId") != account or group.get("GroupName") != saved["name"] or group.get("Description") != saved["description"]:
                    raise RuntimeError("Dynamic LB security group identity changed")
        # Scale the verified workload owners down with a resource-version precondition.
        for saved in journal["controllers"]:
            resource = "deployments" if saved["kind"] == "Deployment" else "statefulsets"
            objects = _current_by_key(_items(env, resource))
            obj = objects.get((saved["namespace"], saved["name"]))
            if not obj or obj["metadata"]["uid"] != saved["uid"] or obj["metadata"].get("ownerReferences"):
                raise RuntimeError("PVC consumer controller was removed, replaced or acquired an owner")
            if obj.get("spec", {}).get("replicas", 1) != 0:
                _run(env, "kubectl", "scale", resource, saved["name"], "-n", saved["namespace"],
                     "--replicas=0", "--resource-version=" + obj["metadata"]["resourceVersion"], json_output=False)
        current_pods = _current_by_key(pods)
        for saved in journal["pods"]:
            obj = current_pods.get((saved["namespace"], saved["name"]))
            if obj:
                if obj["metadata"]["uid"] != saved["uid"] or obj["metadata"].get("ownerReferences"):
                    raise RuntimeError("Standalone PVC consumer pod changed identity")
                if not obj["metadata"].get("deletionTimestamp"):
                    _delete(env, "pods", saved, obj["metadata"]["resourceVersion"])
        for objects, expected, resource in ((services, expected_services, "services"), (claims, expected_claims, "persistentvolumeclaims")):
            for key, saved in expected.items():
                obj = objects.get(key)
                if obj:
                    allowed_owners = saved.get("owners", [])
                    if obj["metadata"]["uid"] != saved["uid"] or obj["metadata"].get("ownerReferences", []) != allowed_owners:
                        raise RuntimeError(f"{resource} {key} was replaced or acquired a reconciler")
                    if not obj["metadata"].get("deletionTimestamp"):
                        if resource == "services" and (obj.get("spec", {}).get("type") != "LoadBalancer" or {x.get("hostname", "").lower().rstrip(".") for x in obj.get("status", {}).get("loadBalancer", {}).get("ingress", [])} != {saved["dns"]}):
                            raise RuntimeError(f"Service {key} load balancer identity changed")
                        if resource == "persistentvolumeclaims" and obj.get("spec", {}).get("volumeName") != saved["pv"]:
                            raise RuntimeError(f"PVC {key} binding changed")
                    if resource == "persistentvolumeclaims" and key in consumers:
                        continue
                    if not obj["metadata"].get("deletionTimestamp"):
                        _delete(env, resource, saved, obj["metadata"]["resourceVersion"])
        # Only remove the exact service-specific SG after its LB and ENIs are gone.
        live_lb_ids = {x["id"] for x in lbs}
        for tg in target_groups:
            if not tg.get("LoadBalancerArns") and known_targets[tg["TargetGroupArn"]]["lb"] not in live_lb_ids:
                _delete_aws_when_ready(env, ("ResourceInUse",), "elbv2", "delete-target-group", "--target-group-arn", tg["TargetGroupArn"])
        for group in groups:
            gid = group["GroupId"]
            if gid not in known_groups or any(gid in lb["groups"] for lb in lbs):
                continue
            interfaces = _aws(env, "ec2", "describe-network-interfaces", "--filters", "Name=group-id,Values=" + gid)["NetworkInterfaces"]
            if not interfaces:
                _delete_aws_when_ready(env, ("DependencyViolation", "InvalidGroup.NotFound"), "ec2", "delete-security-group", "--group-id", gid)
        remaining_groups = {g["GroupId"] for g in groups} & set(known_groups)
        if not (set(services) & set(expected_services) or set(claims) & set(expected_claims) or pvs or live_lb_ids or volumes or remaining_groups or target_groups):
            return
        if time.monotonic() >= deadline:
            raise RuntimeError("Timed out waiting for Kubernetes/AWS cleanup; retain Terraform state and journal")
        time.sleep(_INTERVAL)


def _write_journal(path, journal):
    directory = os.path.dirname(path)
    fd, temp = tempfile.mkstemp(prefix=".cleanup-", dir=directory)
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(journal, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, path)
        directory_fd = os.open(directory, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def _post_check(env, cluster, account, journal):
    if _aws(env, "sts", "get-caller-identity")["Account"] != account:
        raise RuntimeError("AWS account changed since cleanup")
    vpc = journal["vpc"]
    vpcs = _aws(env, "ec2", "describe-vpcs")["Vpcs"]
    for item in vpcs:
        if item["VpcId"] == vpc and (item.get("OwnerId") != account or not _owned(item, cluster)):
            raise RuntimeError("Recorded VPC ownership changed")
        if item["VpcId"] != vpc and _owned(item, cluster):
            raise RuntimeError("Another cluster-owned VPC exists")
    known_lbs = {lb["id"] for lb in journal["lbs"]}
    api_arns = set()
    for kind, key, idkey in (("elb", "LoadBalancerDescriptions", "LoadBalancerName"), ("elbv2", "LoadBalancers", "LoadBalancerArn")):
        for lb in _aws(env, kind, "describe-load-balancers")[key]:
            ident = lb[idkey]
            if ident in known_lbs:
                raise RuntimeError(f"Recorded workload load balancer still exists: {ident}")
            if vpc is None or lb.get("VPCId", lb.get("VpcId")) != vpc:
                continue
            flag = "--load-balancer-names" if kind == "elb" else "--resource-arns"
            tags = _aws(env, kind, "describe-tags", flag, ident)["TagDescriptions"]
            if (len(tags) != 1 or not _owned(tags[0], cluster) or _tags(tags[0]).get("Name") != "api." + cluster
                    or lb["DNSName"].lower().rstrip(".") != journal["endpoint"]):
                raise RuntimeError(f"Unmatched load balancer in recorded VPC: {ident}")
            api_arns.add(ident)
    for tg in _aws(env, "elbv2", "describe-target-groups")["TargetGroups"]:
        ident = tg["TargetGroupArn"]
        if ident in {x["id"] for x in journal["target_groups"]}:
            raise RuntimeError(f"Recorded workload target group still exists: {ident}")
        if vpc is not None and tg.get("VpcId") == vpc:
            if ident not in journal["api_targets"] or set(tg.get("LoadBalancerArns", [])) - api_arns:
                raise RuntimeError(f"Unmatched target group in recorded VPC: {ident}")
    for volume in _aws(env, "ec2", "describe-volumes")["Volumes"]:
        tags = _tags(volume)
        relevant = (tags.get("KubernetesCluster") == cluster or tags.get("ebs.csi.aws.com/cluster-name") == cluster
                    or "kubernetes.io/cluster/" + cluster in tags)
        if volume["VolumeId"] in journal["volumes"] or (relevant and any(k in tags for k in ("CSIVolumeName", "kubernetes.io/created-for/pv/name", "kubernetes.io/created-for/pvc/name"))):
            raise RuntimeError(f"Workload volume remains or appeared: {volume['VolumeId']}")
    for group in _aws(env, "ec2", "describe-security-groups")["SecurityGroups"]:
        if group["GroupId"] in {x["id"] for x in journal["groups"]} or (vpc is not None and group.get("VpcId") == vpc and group.get("GroupName", "").startswith("k8s-elb-")):
            raise RuntimeError(f"Workload security group remains or appeared: {group['GroupId']}")


def verify_destroyed(cluster, account, env):
    """Recheck the recorded scope before discarding the kOps state bucket."""
    path = env.get("TARGET_CLEANUP_JOURNAL")
    if not path or not os.path.isabs(path):
        raise RuntimeError("A durable cleanup journal is required for post-destroy verification")
    with open(path, encoding="utf-8") as f:
        journal = json.load(f)
    if (journal.get("version") != 1 or journal.get("cluster") != cluster
            or journal.get("account") != account or journal.get("region") != env.get("AWS_REGION")
            or journal.get("complete") is not True):
        raise RuntimeError("Completed cleanup journal does not match the target")
    if _aws(env, "sts", "get-caller-identity")["Account"] != account:
        raise RuntimeError("AWS account changed before post-destroy verification")
    vpc = journal["vpc"]
    _post_check(env, cluster, account, journal)
    if any(x["VpcId"] == vpc or _owned(x, cluster) for x in _aws(env, "ec2", "describe-vpcs")["Vpcs"]):
        raise RuntimeError("Cluster VPC remains")
    if vpc is not None:
        for kind, key in (("elb", "LoadBalancerDescriptions"), ("elbv2", "LoadBalancers")):
            if any(x.get("VPCId", x.get("VpcId")) == vpc for x in _aws(env, kind, "describe-load-balancers")[key]):
                raise RuntimeError("Load balancer remains in the cluster VPC")
        if any(x.get("VpcId") == vpc for x in _aws(env, "elbv2", "describe-target-groups")["TargetGroups"]):
            raise RuntimeError("Target group remains in the cluster VPC")
        for command, key in (("describe-security-groups", "SecurityGroups"), ("describe-network-interfaces", "NetworkInterfaces")):
            if _aws(env, "ec2", command, "--filters", "Name=vpc-id,Values=" + vpc)[key]:
                raise RuntimeError(f"VPC resources remain: {command}")
    for volume in _aws(env, "ec2", "describe-volumes")["Volumes"]:
        tags = _tags(volume)
        if (volume["VolumeId"] in journal["volumes"] or tags.get("KubernetesCluster") == cluster
                or tags.get("ebs.csi.aws.com/cluster-name") == cluster
                or "kubernetes.io/cluster/" + cluster in tags):
            raise RuntimeError(f"Cluster volume remains: {volume['VolumeId']}")
    for reservation in _aws(env, "ec2", "describe-instances", "--filters",
                            "Name=tag:kubernetes.io/cluster/" + cluster + ",Values=owned")["Reservations"]:
        if any(x["State"]["Name"] != "terminated" for x in reservation["Instances"]):
            raise RuntimeError("Cluster instance remains active")
    for group in _aws(env, "autoscaling", "describe-auto-scaling-groups")["AutoScalingGroups"]:
        if _owned(group, cluster) or group["AutoScalingGroupName"].endswith("." + cluster):
            raise RuntimeError("Cluster auto-scaling group remains")
    for options in _aws(env, "ec2", "describe-dhcp-options")["DhcpOptions"]:
        if _owned(options, cluster):
            raise RuntimeError("Cluster DHCP options remain")
    for gateway in _aws(env, "ec2", "describe-internet-gateways")["InternetGateways"]:
        if _owned(gateway, cluster):
            raise RuntimeError("Cluster internet gateway remains")
    if _aws(env, "ec2", "describe-launch-templates", "--filters",
            "Name=tag:kubernetes.io/cluster/" + cluster + ",Values=owned")["LaunchTemplates"]:
        raise RuntimeError("Cluster launch template remains")
    if _aws(env, "ec2", "describe-key-pairs", "--filters",
            "Name=key-name,Values=kubernetes." + cluster + "-*")["KeyPairs"]:
        raise RuntimeError("Generated cluster key pair remains")
    if _aws(env, "events", "list-rules", "--name-prefix", cluster)["Rules"]:
        raise RuntimeError("Cluster event rules remain")
    queue_name = cluster.replace(".", "-") + "-nth"
    queues = _run(env, "aws", "sqs", "list-queues", "--queue-name-prefix", queue_name,
                  "--output", "json", json_output=False)
    if any(url.rsplit("/", 1)[-1] == queue_name for url in (json.loads(queues) if queues else {}).get("QueueUrls", [])):
        raise RuntimeError("Cluster termination queue remains")


def _pre_apply_check(env, cluster, account):
    if _aws(env, "sts", "get-caller-identity")["Account"] != account:
        raise RuntimeError("AWS account does not match bootstrap account")
    mappings = _aws(env, "resourcegroupstaggingapi", "get-resources", "--tag-filters",
                    "Key=kubernetes.io/cluster/" + cluster)["ResourceTagMappingList"]
    if any(m["ResourceARN"].split(":", 5)[2] in ("ec2", "elasticloadbalancing", "autoscaling") for m in mappings):
        raise RuntimeError("Cluster-tagged infrastructure exists; pre-apply cleanup is unsafe")
    for key, command in (("Vpcs", "describe-vpcs"), ("Volumes", "describe-volumes")):
        for item in _aws(env, "ec2", command)[key]:
            tags = _tags(item)
            if tags.get("KubernetesCluster") == cluster or tags.get("ebs.csi.aws.com/cluster-name") == cluster or "kubernetes.io/cluster/" + cluster in tags:
                raise RuntimeError("Cluster-tagged AWS resources exist; pre-apply cleanup is unsafe")


def _state_guard(env, cluster, account, journal):
    """Reject VPC dependencies not represented by state or proven ASG/ELB ownership."""
    path = env.get("TARGET_TF_STATE")
    if not path or not os.path.isabs(path):
        raise RuntimeError("TARGET_TF_STATE must identify the generated local Terraform state")
    if journal.get("vpc") is None:
        _pre_apply_check(env, cluster, account)
        return
    with open(path, encoding="utf-8") as f:
        state = json.load(f)
    if state.get("version") != 4 or not isinstance(state.get("resources"), list):
        raise RuntimeError("Unknown generated Terraform state format")
    ids = {}
    for resource in state["resources"]:
        if resource.get("mode") != "managed":
            continue
        for instance in resource.get("instances", []):
            ident = instance.get("attributes", {}).get("id")
            if isinstance(ident, str) and ident:
                ids.setdefault(resource["type"], set()).add(ident)
    vpc = journal["vpc"]
    all_vpcs = _aws(env, "ec2", "describe-vpcs")["Vpcs"]
    vpcs = [x for x in all_vpcs if x["VpcId"] == vpc]
    if vpcs and (vpc not in ids.get("aws_vpc", set()) or len(vpcs) != 1 or
                 vpcs[0].get("OwnerId") != account or not _owned(vpcs[0], cluster)):
        raise RuntimeError("Cluster VPC is not represented by this Terraform state")
    if not vpcs:
        return
    dhcp = vpcs[0].get("DhcpOptionsId")
    default_dhcp = {x.get("DhcpOptionsId") for x in all_vpcs if x.get("IsDefault") and x.get("OwnerId") == account}
    tracked_dhcp = ids.get("aws_vpc_dhcp_options", set())
    options = _aws(env, "ec2", "describe-dhcp-options")["DhcpOptions"]
    for option in options:
        option_id = option["DhcpOptionsId"]
        if option_id in tracked_dhcp and (not _owned(option, cluster) or
                any(x.get("DhcpOptionsId") == option_id and x["VpcId"] != vpc for x in all_vpcs)):
            raise RuntimeError("Terraform-managed DHCP options are unowned or shared")
    if dhcp in tracked_dhcp and dhcp not in {x["DhcpOptionsId"] for x in options}:
        raise RuntimeError("Associated Terraform-managed DHCP options cannot be resolved")
    if dhcp not in tracked_dhcp and dhcp not in default_dhcp:
        raise RuntimeError("VPC DHCP options are not the Terraform-managed or verified account-default set")
    expected_groups = ids.get("aws_security_group", set()) | {g["id"] for g in journal["groups"]}
    checks = [
        ("describe-subnets", "Subnets", "SubnetId", "aws_subnet", None),
        ("describe-security-groups", "SecurityGroups", "GroupId", "aws_security_group", "default-group"),
        ("describe-route-tables", "RouteTables", "RouteTableId", "aws_route_table", "main-route"),
        ("describe-network-acls", "NetworkAcls", "NetworkAclId", "aws_network_acl", "default-acl"),
        ("describe-vpc-endpoints", "VpcEndpoints", "VpcEndpointId", "aws_vpc_endpoint", None),
    ]
    for command, result, idkey, typ, exception in checks:
        for item in _aws(env, "ec2", command, "--filters", "Name=vpc-id,Values=" + vpc)[result]:
            ident = item[idkey]
            default = (exception == "default-group" and item.get("GroupName") == "default" or
                       exception == "main-route" and any(a.get("Main") for a in item.get("Associations", [])) or
                       exception == "default-acl" and item.get("IsDefault"))
            allowed = expected_groups if typ == "aws_security_group" else ids.get(typ, set())
            if not default and ident not in allowed:
                raise RuntimeError(f"Unmatched VPC dependency {typ}: {ident}")
            if not default and not _owned(item, cluster):
                raise RuntimeError(f"Foreign VPC dependency {typ}: {ident}")
    gateways = _aws(env, "ec2", "describe-internet-gateways", "--filters", "Name=attachment.vpc-id,Values=" + vpc)["InternetGateways"]
    for item in gateways:
        if item["InternetGatewayId"] not in ids.get("aws_internet_gateway", set()) or not _owned(item, cluster) or any(a.get("VpcId") != vpc for a in item.get("Attachments", [])):
            raise RuntimeError("Unmatched or shared internet gateway")
    nats = _aws(env, "ec2", "describe-nat-gateways", "--filter", "Name=vpc-id,Values=" + vpc)["NatGateways"]
    for item in nats:
        if item["State"] != "deleted" and (item["NatGatewayId"] not in ids.get("aws_nat_gateway", set()) or not _owned(item, cluster)):
            raise RuntimeError("Unmatched or foreign NAT gateway")
    for command, key, filter_name in (
        ("describe-vpc-peering-connections", "VpcPeeringConnections", "requester-vpc-info.vpc-id"),
        ("describe-vpc-peering-connections", "VpcPeeringConnections", "accepter-vpc-info.vpc-id"),
        ("describe-egress-only-internet-gateways", "EgressOnlyInternetGateways", "attachment.vpc-id"),
        ("describe-transit-gateway-vpc-attachments", "TransitGatewayVpcAttachments", "vpc-id"),
        ("describe-vpn-gateways", "VpnGateways", "attachment.vpc-id"),
        ("describe-carrier-gateways", "CarrierGateways", "vpc-id"),
    ):
        for item in _aws(env, "ec2", command, "--filters", f"Name={filter_name},Values={vpc}")[key]:
            if item.get("Status", {}).get("Code") not in ("deleted", "rejected", "expired") and item.get("State") != "deleted":
                raise RuntimeError(f"Unsupported VPC dependency from {command}")
    asgs = _aws(env, "autoscaling", "describe-auto-scaling-groups")["AutoScalingGroups"]
    state_asgs = ids.get("aws_autoscaling_group", set())
    members = set()
    subnet_ids = ids.get("aws_subnet", set())
    for group in asgs:
        group_subnets = set(filter(None, group.get("VPCZoneIdentifier", "").split(",")))
        if group_subnets & subnet_ids or group["AutoScalingGroupName"] in state_asgs:
            if group["AutoScalingGroupName"] not in state_asgs or not _owned(group, cluster) or not group_subnets <= subnet_ids:
                raise RuntimeError("Unmatched, foreign or shared auto-scaling group")
            members.update(x["InstanceId"] for x in group.get("Instances", []))
    instances = [i for r in _aws(env, "ec2", "describe-instances", "--filters", "Name=vpc-id,Values=" + vpc)["Reservations"] for i in r["Instances"] if i["State"]["Name"] != "terminated"]
    members.update(journal.get("recovery_nodes", []))
    if any(i["InstanceId"] not in members or not _owned(i, cluster) for i in instances):
        raise RuntimeError("Unmatched or foreign EC2 instance in cluster VPC")
    instance_ids = {i["InstanceId"] for i in instances}
    root_volumes = {b["Ebs"]["VolumeId"] for i in instances for b in i.get("BlockDeviceMappings", []) if b.get("DeviceName") == i.get("RootDeviceName") and b.get("Ebs", {}).get("DeleteOnTermination")}
    allowed_volumes = root_volumes | ids.get("aws_ebs_volume", set()) | set(journal["volumes"])
    for volume in _aws(env, "ec2", "describe-volumes")["Volumes"]:
        attached = {a.get("InstanceId") for a in volume.get("Attachments", [])}
        if attached & instance_ids and (attached - instance_ids or volume["VolumeId"] not in allowed_volumes):
            raise RuntimeError("Unmatched or shared volume attached to cluster instance")
    balancers = []
    for kind, key in (("elb", "LoadBalancerDescriptions"), ("elbv2", "LoadBalancers")):
        for lb in _aws(env, kind, "describe-load-balancers")[key]:
            if lb.get("VpcId", lb.get("VPCId")) != vpc:
                continue
            if kind == "elb":
                balancers.append(("ELB " + lb["LoadBalancerName"], set(lb.get("Subnets", [])), set(lb.get("SecurityGroups", []))))
            else:
                balancers.append(("ELB " + lb["LoadBalancerArn"].split(":loadbalancer/", 1)[-1],
                                  {a["SubnetId"] for a in lb.get("AvailabilityZones", [])}, set(lb.get("SecurityGroups", []))))
    for eni in _aws(env, "ec2", "describe-network-interfaces", "--filters", "Name=vpc-id,Values=" + vpc)["NetworkInterfaces"]:
        attachment = eni.get("Attachment", {})
        if attachment.get("InstanceId") in instance_ids and eni.get("OwnerId") == account:
            continue
        groups = {g["GroupId"] for g in eni.get("Groups", [])}
        if eni.get("RequesterManaged") and eni.get("RequesterId") and any(
                eni.get("Description") == desc and eni.get("SubnetId") in subnets and groups == sg
                for desc, subnets, sg in balancers):
            continue
        fingerprint = {k: eni.get(k) for k in ("NetworkInterfaceId", "OwnerId", "RequesterId", "RequesterManaged", "Description", "VpcId", "SubnetId")}
        fingerprint["Groups"] = sorted(groups)
        if fingerprint in journal.get("recovery_enis", []):
            continue
        raise RuntimeError(f"Unmatched or foreign network interface {eni['NetworkInterfaceId']}")


def cleanup(cluster_name, account_id, env):
    """Delete only proven workload resources; raise on uncertainty or timeout."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9.-]*", cluster_name) or not re.fullmatch(r"[0-9]{12}", account_id):
        raise RuntimeError("Invalid target cluster or AWS account")
    path = env.get("TARGET_CLEANUP_JOURNAL")
    if not path or not os.path.isabs(path):
        raise RuntimeError("TARGET_CLEANUP_JOURNAL must be an absolute path on durable private storage")
    region = env.get("AWS_REGION") or env.get("AWS_DEFAULT_REGION")
    if not region or (env.get("AWS_REGION") and env.get("AWS_DEFAULT_REGION") and env["AWS_REGION"] != env["AWS_DEFAULT_REGION"]):
        raise RuntimeError("An unambiguous AWS region is required")
    phase = env.get("TARGET_CLEANUP_PHASE", "")
    if phase not in ("", "pre-apply", "post-kubernetes"):
        raise RuntimeError("Unknown cleanup phase")
    # The lock file is never removed: unlinking a held lock permits concurrent runs.
    lock_fd = os.open(path + ".lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        if os.fstat(lock_fd).st_uid != os.geteuid() or os.fstat(lock_fd).st_mode & 0o077:
            raise RuntimeError("Cleanup lock must be private and owned by the current user")
        fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        except FileNotFoundError:
            journal = None
        else:
            with os.fdopen(fd) as f:
                if os.fstat(f.fileno()).st_uid != os.geteuid() or os.fstat(f.fileno()).st_mode & 0o077:
                    raise RuntimeError("Cleanup journal must be private and owned by the current user")
                journal = json.load(f)
            if journal.get("version") != 1 or journal.get("cluster") != cluster_name or journal.get("account") != account_id or journal.get("region") != region:
                raise RuntimeError("Cleanup journal does not match this target")
        if phase == "pre-apply":
            if journal is not None:
                raise RuntimeError("Existing cleanup journal prevents pre-apply cleanup")
            _pre_apply_check(env, cluster_name, account_id)
            return
        if phase == "post-kubernetes":
            if not journal or journal.get("complete") is not True:
                raise RuntimeError("Post-Kubernetes cleanup requires a completed durable journal")
            _post_check(env, cluster_name, account_id, journal)
            _state_guard(env, cluster_name, account_id, journal)
            return
        if journal and journal.get("recovery"):
            from target_recovery import recover
            recover(env, cluster_name, account_id, path, journal)
            return
        try:
            if env.get("TARGET_KUBECONFIG_UNAVAILABLE") == "1":
                raise RuntimeError("Could not export the isolated kubeconfig")
            endpoint, nodes = _healthy(env, cluster_name, account_id)
        except (RuntimeError, subprocess.TimeoutExpired) as exc:
            print(f"Kubernetes health unavailable ({exc}); using guarded AWS recovery.", file=sys.stderr)
            from target_recovery import recover
            recover(env, cluster_name, account_id, path, journal)
            return
        vpc, lbs, volumes, groups, targets, api_targets = _inventory(env, cluster_name, account_id, endpoint, nodes, journal["volumes"] if journal else ())
        if journal is None:
            snapshot = _snapshot(env, cluster_name, vpc, lbs, volumes, groups, targets)
            journal = {"version": 1, "cluster": cluster_name, "account": account_id, "region": region,
                       "vpc": vpc, "endpoint": endpoint, "api_targets": api_targets, "complete": False, **snapshot}
            _write_journal(path, journal)
        elif journal.get("vpc") != vpc or journal.get("endpoint") != endpoint:
            raise RuntimeError("Cleanup journal VPC or API endpoint changed")
        _state_guard(env, cluster_name, account_id, journal)
        _resume(env, cluster_name, account_id, journal)
        _state_guard(env, cluster_name, account_id, journal)
        journal["complete"] = True
        _write_journal(path, journal)
    finally:
        os.close(lock_fd)
