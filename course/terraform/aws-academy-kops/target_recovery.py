"""AWS-only recovery when the Kubernetes API cannot be used.

This path never assumes an inaccessible API means an empty cluster.  It first
journals a verified inventory, stops the state-owned node groups, and only
then removes the workload resources proved by AWS identities and tags.
"""
import json
import os
import re
import time

import target_cleanup as c


def _ids(env):
    if not os.path.exists(env["TARGET_TF_STATE"]):
        return {}
    with open(env["TARGET_TF_STATE"], encoding="utf-8") as f:
        state = json.load(f)
    if state.get("version") != 4 or not isinstance(state.get("resources"), list):
        raise RuntimeError("Invalid Terraform state; cannot establish recovery scope")
    ids = {}
    for resource in state["resources"]:
        if resource.get("mode") == "managed":
            for instance in resource.get("instances", []):
                ident = instance.get("attributes", {}).get("id")
                if not isinstance(ident, str) or not ident:
                    raise RuntimeError("Managed Terraform instance lacks an identity; cannot establish recovery scope")
                ids.setdefault(resource["type"], set()).add(ident)
    return ids


def _fingerprint(eni):
    result = {k: eni.get(k) for k in ("NetworkInterfaceId", "OwnerId", "RequesterId", "RequesterManaged", "Description", "VpcId", "SubnetId")}
    result["Groups"] = sorted(x["GroupId"] for x in eni.get("Groups", []))
    return result


def _volume_identity(volume):
    tags = c._tags(volume)
    identity = {"pv": tags.get("kubernetes.io/created-for/pv/name"),
                "name": tags.get("kubernetes.io/created-for/pvc/name"),
                "namespace": tags.get("kubernetes.io/created-for/pvc/namespace")}
    if not all(identity.values()) or tags.get("CSIVolumeName") != identity["pv"]:
        raise RuntimeError(f"Volume lacks complete PVC identity tags: {volume['VolumeId']}")
    return identity


def _saved_volume_identities(journal):
    if not journal:
        return {}
    saved = dict(journal.get("recovery_volume_identities", {}))
    # A healthy-API journal already captured the PVC/PV association independently.
    for claim in journal.get("claims", []):
        identity = {key: claim.get(key) for key in ("pv", "name", "namespace")}
        vid = claim.get("volume")
        if not vid or not all(identity.values()) or (vid in saved and saved[vid] != identity):
            raise RuntimeError("Invalid recorded PVC identity")
        saved[vid] = identity
    if set(saved) != set(journal.get("volumes", [])) or any(
            not isinstance(identity, dict) or set(identity) != {"pv", "name", "namespace"}
            or not all(identity.values()) for identity in saved.values()):
        raise RuntimeError("Cleanup journal lacks original PVC identities; refusing recovery")
    return saved


def _check_volume_identity(volume, cluster, saved):
    vid = volume["VolumeId"]
    if not c._owned(volume, cluster) or _volume_identity(volume) != saved[vid]:
        raise RuntimeError(f"Recorded workload volume ownership identity changed: {vid}")


def _snapshot(env, cluster, account, journal, ids):
    volume_identities = _saved_volume_identities(journal)
    if c._aws(env, "sts", "get-caller-identity")["Account"] != account:
        raise RuntimeError("AWS account changed during recovery")
    vpcs = [x for x in c._aws(env, "ec2", "describe-vpcs")["Vpcs"] if c._owned(x, cluster)]
    if not vpcs:
        if journal and journal.get("vpc"):
            raise RuntimeError("The journaled VPC disappeared during recovery")
        if ids:
            raise RuntimeError("No owned cluster VPC found while Terraform state still contains managed resources")
        c._pre_apply_check(env, cluster, account)
        return {"version": 1, "cluster": cluster, "account": account, "region": env["AWS_REGION"],
                "vpc": None, "endpoint": "", "api_targets": [], "complete": False, "recovery": True,
                "services": [], "claims": [], "controllers": [], "pods": [], "lbs": [], "volumes": [],
                "groups": [], "target_groups": [], "recovery_enis": [], "recovery_nodes": [],
                "recovery_volume_identities": {}}
    if len(vpcs) != 1 or vpcs[0].get("OwnerId") != account or vpcs[0]["VpcId"] not in ids.get("aws_vpc", set()):
        raise RuntimeError("Recovery requires exactly one state-owned cluster VPC")
    vpc = vpcs[0]["VpcId"]
    if journal and journal.get("vpc") != vpc:
        raise RuntimeError("Recovery VPC differs from the cleanup journal")
    instances = [i for r in c._aws(env, "ec2", "describe-instances", "--filters", "Name=vpc-id,Values=" + vpc)["Reservations"] for i in r["Instances"] if i["State"]["Name"] != "terminated"]
    nodes = {x["InstanceId"] for x in instances}
    api = []
    for lb in c._aws(env, "elbv2", "describe-load-balancers")["LoadBalancers"]:
        if lb.get("VpcId") != vpc or lb["LoadBalancerArn"] not in ids.get("aws_lb", set()):
            continue
        tags = c._aws(env, "elbv2", "describe-tags", "--resource-arns", lb["LoadBalancerArn"])["TagDescriptions"]
        if len(tags) != 1 or not c._owned(tags[0], cluster) or c._tags(tags[0]).get("Name") != "api." + cluster:
            raise RuntimeError("State-owned API load balancer has unexpected identity")
        api.append(lb)
    if len(api) > 1:
        raise RuntimeError("Multiple state-owned API load balancers")
    endpoint = api[0]["DNSName"].lower().rstrip(".") if api else ""
    vpc, lbs, volumes, groups, targets, api_targets = c._inventory(env, cluster, account, endpoint, nodes, journal.get("volumes", []) if journal else ())
    group_by_id = {g["GroupId"]: g for g in groups}
    result = {"services": [], "claims": [], "controllers": [], "pods": [], "lbs": [], "volumes": [], "groups": [], "target_groups": []}
    for lb in lbs:
        service = lb["tags"].get("kubernetes.io/service-name", "")
        if not service and lb["kind"] == "elb" and re.fullmatch(r"a[0-9a-f]{31}", lb["name"] or "") and len(lb["groups"]) == 1:
            group = group_by_id.get(lb["groups"][0], {})
            prefix = f"Security group for Kubernetes ELB {lb['name']} ("
            description = group.get("Description", "")
            if description.startswith(prefix) and description.endswith(")"):
                service = description[len(prefix):-1]
        if not re.fullmatch(r"[a-z0-9][a-z0-9.-]*/[a-z0-9][a-z0-9.-]*", service):
            raise RuntimeError(f"Load balancer lacks unambiguous Kubernetes Service identity: {lb['id']}")
        result["lbs"].append(lb)
        for gid in lb["groups"]:
            g = group_by_id.get(gid)
            if (not g or not c._owned(g, cluster) or g.get("OwnerId") != account
                    or g.get("GroupName") != "k8s-elb-" + lb["name"]
                    or g.get("Description") != f"Security group for Kubernetes ELB {lb['name']} ({service})"):
                raise RuntimeError(f"Load balancer security group is shared or unverified: {gid}")
            if any(x["id"] == gid for x in result["groups"]):
                raise RuntimeError("Load balancers share a dynamic security group")
            result["groups"].append({"id": gid, "name": g["GroupName"], "description": g["Description"]})
    known = {x["id"] for x in result["groups"]}
    saved_groups = {x["id"]: x for x in (journal or {}).get("groups", [])}
    for g in groups:
        if g.get("GroupName", "").startswith("k8s-elb-") and g["GroupId"] not in known:
            saved = saved_groups.get(g["GroupId"])
            if not saved or not c._owned(g, cluster) or g.get("OwnerId") != account or (g.get("GroupName"), g.get("Description")) != (saved["name"], saved["description"]):
                raise RuntimeError(f"Unmatched orphaned ELB security group: {g['GroupId']}")
            result["groups"].append(saved)
    saved_targets = {x["id"]: x for x in (journal or {}).get("target_groups", [])}
    for tg in targets:
        attached = tg.get("LoadBalancerArns", [])
        saved = saved_targets.get(tg["TargetGroupArn"])
        if len(attached) == 1 and attached[0] in {x["id"] for x in lbs}:
            result["target_groups"].append({"id": tg["TargetGroupArn"], "lb": attached[0], "tags": tg["_verified_tags"]})
        elif not attached and saved and saved["tags"] == tg["_verified_tags"]:
            result["target_groups"].append(saved)
        else:
            raise RuntimeError(f"Unmatched or shared target group: {tg['TargetGroupArn']}")
    for volume in volumes:
        vid = volume["VolumeId"]
        identity = _volume_identity(volume)
        if vid in volume_identities and volume_identities[vid] != identity:
            raise RuntimeError(f"Recorded workload volume ownership identity changed: {vid}")
        volume_identities[vid] = identity
        result["volumes"].append(vid)
    candidate = {"version": 1, "cluster": cluster, "account": account, "region": env["AWS_REGION"], "vpc": vpc,
                 "endpoint": endpoint, "api_targets": api_targets, "complete": False, "recovery": True,
                 "recovery_volume_identities": volume_identities, **result}
    if journal:
        if journal.get("endpoint") and journal["endpoint"] != endpoint and api:
            raise RuntimeError("API load balancer identity changed")
        # Preserve identities after AWS has removed resources, for post-destroy checks.
        for field in ("lbs", "groups", "target_groups"):
            current = {x["id"]: x for x in candidate[field]}
            for old in journal.get(field, []):
                if old["id"] in current and old != current[old["id"]]:
                    raise RuntimeError(f"Recorded {field} identity changed: {old['id']}")
                current.setdefault(old["id"], old)
            candidate[field] = list(current.values())
        candidate["volumes"] = sorted(set(candidate["volumes"]) | set(journal.get("volumes", [])))
        candidate["recovery_enis"] = journal.get("recovery_enis", [])
    else:
        candidate["recovery_enis"] = []
    candidate["recovery_nodes"] = (journal or {}).get("recovery_nodes", [])
    c._state_guard(env, cluster, account, candidate)
    candidate["recovery_nodes"] = sorted(set(candidate["recovery_nodes"]) | nodes)
    return candidate


def recover(env, cluster, account, path, journal):
    ids = _ids(env)
    deadline = time.monotonic() + c._TIMEOUT
    journal = _snapshot(env, cluster, account, journal, ids)
    c._write_journal(path, journal)
    if journal["vpc"] is None:
        journal["complete"] = True
        c._write_journal(path, journal)
        return
    # The state guard verified every ASG using the VPC and its member instances.
    for group in c._aws(env, "autoscaling", "describe-auto-scaling-groups")["AutoScalingGroups"]:
        name = group["AutoScalingGroupName"]
        if name in ids.get("aws_autoscaling_group", set()):
            if not c._owned(group, cluster):
                raise RuntimeError(f"State-owned ASG has unexpected tags: {name}")
            c._run(env, "aws", "autoscaling", "update-auto-scaling-group", "--auto-scaling-group-name", name,
                   "--min-size", "0", "--desired-capacity", "0", "--max-size", "0", "--output", "json",
                   json_output=False)
    while True:
        journal = _snapshot(env, cluster, account, journal, ids)
        c._write_journal(path, journal)
        instances = [i for r in c._aws(env, "ec2", "describe-instances", "--filters", "Name=vpc-id,Values=" + journal["vpc"])["Reservations"] for i in r["Instances"] if i["State"]["Name"] != "terminated"]
        if not instances:
            break
        if time.monotonic() >= deadline:
            raise RuntimeError("Timed out quiescing cluster nodes; recovery journal retained")
        time.sleep(c._INTERVAL)
    # Re-scan after quiescence and record exact managed-interface identities before LB deletion.
    journal = _snapshot(env, cluster, account, journal, ids)
    for eni in c._aws(env, "ec2", "describe-network-interfaces", "--filters", "Name=vpc-id,Values=" + journal["vpc"])["NetworkInterfaces"]:
        if eni.get("RequesterManaged") and eni.get("RequesterId"):
            fp = _fingerprint(eni)
            if fp not in journal["recovery_enis"]:
                journal["recovery_enis"].append(fp)
    c._write_journal(path, journal)
    for lb in journal["lbs"]:
        if lb["kind"] == "elb":
            c._delete_aws_when_ready(env, ("LoadBalancerNotFound",), "elb", "delete-load-balancer", "--load-balancer-name", lb["id"])
        else:
            c._delete_aws_when_ready(env, ("LoadBalancerNotFound",), "elbv2", "delete-load-balancer", "--load-balancer-arn", lb["id"])
    while True:
        journal = _snapshot(env, cluster, account, journal, ids)
        c._write_journal(path, journal)
        live_lbs = {x["LoadBalancerName"] for x in c._aws(env, "elb", "describe-load-balancers")["LoadBalancerDescriptions"]} | {x["LoadBalancerArn"] for x in c._aws(env, "elbv2", "describe-load-balancers")["LoadBalancers"]}
        for tg in journal["target_groups"]:
            if tg["lb"] not in live_lbs:
                c._delete_aws_when_ready(env, ("ResourceInUse", "TargetGroupNotFound"), "elbv2", "delete-target-group", "--target-group-arn", tg["id"])
        for group in journal["groups"]:
            if not c._aws(env, "ec2", "describe-network-interfaces", "--filters", "Name=group-id,Values=" + group["id"])["NetworkInterfaces"]:
                c._delete_aws_when_ready(env, ("DependencyViolation", "InvalidGroup.NotFound"), "ec2", "delete-security-group", "--group-id", group["id"])
        volumes = {v["VolumeId"]: v for v in c._aws(env, "ec2", "describe-volumes")["Volumes"]}
        identities = _saved_volume_identities(journal)
        for vid in journal["volumes"]:
            if vid in volumes:
                _check_volume_identity(volumes[vid], cluster, identities)
        for vid in journal["volumes"]:
            v = volumes.get(vid)
            if v and not v.get("Attachments"):
                c._delete_aws_when_ready(env, ("InvalidVolume.NotFound", "VolumeInUse"), "ec2", "delete-volume", "--volume-id", vid)
        try:
            c._post_check(env, cluster, account, journal)
            break
        except RuntimeError as exc:
            pending = ("Recorded workload load balancer still exists:",
                       "Recorded workload target group still exists:",
                       "Workload volume remains or appeared:",
                       "Workload security group remains or appeared:")
            if not str(exc).startswith(pending) or time.monotonic() >= deadline:
                raise
        time.sleep(c._INTERVAL)
    journal["complete"] = True
    c._write_journal(path, journal)
