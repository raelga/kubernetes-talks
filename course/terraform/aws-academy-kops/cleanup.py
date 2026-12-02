#!/usr/bin/env python3
"""Conservative, account-bound cleanup for the AWS Academy kOps lab."""
import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REGION = "us-east-1"
# Retain verified service-interface identity while ELB deletion propagates.
VERIFIED_ELB_ENIS = {}


def run(*args, json_output=True, input_text=None):
    p = subprocess.run(args, cwd=ROOT, input=input_text, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if p.returncode:
        raise RuntimeError(f"Command failed ({' '.join(args)}):\n{p.stderr.strip()}")
    return json.loads(p.stdout) if json_output and p.stdout.strip() else p.stdout.strip()


def aws(*args):
    return run("aws", "--region", REGION, "--output", "json", *args)


def tf(*args):
    return run("terraform", "-chdir=bootstrap", *args, json_output=False)


def tags(item):
    return {t["Key"]: t["Value"] for t in item.get("Tags", [])}


def owned(item):
    resource_tags = tags(item)
    cluster_key = "kubernetes.io/cluster/" + NAME
    return resource_tags.get(cluster_key) == "owned" and not any(
        key.startswith("kubernetes.io/cluster/") and key != cluster_key
        for key in resource_tags
    )


def require_owned(items, description):
    for item in items:
        if not owned(item):
            raise RuntimeError(f"Unowned or ambiguously tagged {description}: {json.dumps(item, default=str)}")


def reject_conflicting_tags(items, description):
    key = "kubernetes.io/cluster/" + NAME
    for item in items:
        if key in tags(item) and not owned(item):
            raise RuntimeError(f"Conflicting cluster tags on {description}: {json.dumps(item, default=str)}")


def preflight(inv):
    """Reject known blockers before any destructive operation."""
    if inv["network"].get("nat_gateways"):
        raise RuntimeError("NAT gateway cleanup is unsupported; state retained")
    if any(key.get("KeyName") == "vockey" for key in inv["keys"]):
        raise RuntimeError("Shared vockey is unexpectedly cluster-tagged; state retained")
    if any(address.get("AssociationId") for address in inv["addresses"]):
        raise RuntimeError("Cluster-tagged elastic IP is associated; state retained")
    for arn in inv["extra"]:
        parts = arn.split(":", 5)
        if len(parts) != 6 or parts[:2] != ["arn", "aws"] or parts[3:5] != [REGION, ACCOUNT]:
            raise RuntimeError(f"Unsupported cluster-tagged resource {arn}; state retained")
        service, resource = parts[2], parts[5]
        is_queue = service == "sqs" and bool(resource) and "/" not in resource
        is_kops_rule = service == "events" and resource in {
            f"rule/{NAME}-{suffix}" for suffix in
            ("InstanceStateChange", "ASGLifecycle", "InstanceScheduledChange", "SpotInterruption")
        }
        if not (is_queue or is_kops_rule):
            raise RuntimeError(f"Unsupported cluster-tagged resource {arn}; state retained")


def verify_elb_interface(eni, classic, modern):
    """Match a managed interface to an owned ELB, or its prior exact identity."""
    groups = frozenset(group["GroupId"] for group in eni.get("Groups", []))
    fingerprint = (eni.get("VpcId"), eni.get("SubnetId"), eni.get("Description"),
                   eni.get("InterfaceType"), eni.get("RequesterManaged"),
                   eni.get("RequesterId"), groups)
    if not eni.get("RequesterManaged") or not eni.get("RequesterId") or not groups:
        return False
    for lb in classic:
        if (eni.get("RequesterId") == "amazon-elb"
                and eni.get("Description") == "ELB " + lb["LoadBalancerName"]
                and eni.get("VpcId") == lb.get("VPCId")
                and eni.get("SubnetId") in lb.get("Subnets", [])
                and groups == frozenset(lb.get("SecurityGroups", []))):
            VERIFIED_ELB_ENIS[eni["NetworkInterfaceId"]] = fingerprint
            return True
    for lb in modern:
        suffix = lb["LoadBalancerArn"].split(":loadbalancer/", 1)[-1]
        if (eni.get("InterfaceType") in ("load_balancer", "network_load_balancer")
                and eni.get("Description") == "ELB " + suffix
                and eni.get("VpcId") == lb.get("VpcId")
                and eni.get("SubnetId") in {az["SubnetId"] for az in lb.get("AvailabilityZones", [])}
                and groups == frozenset(lb.get("SecurityGroups", []))):
            VERIFIED_ELB_ENIS[eni["NetworkInterfaceId"]] = fingerprint
            return True
    return VERIFIED_ELB_ENIS.get(eni["NetworkInterfaceId"]) == fingerprint


def collect():
    """Use service APIs as well as tags: Service ELB names are random."""
    all_vpcs = aws("ec2", "describe-vpcs")["Vpcs"]
    reject_conflicting_tags(all_vpcs, "VPC")
    vpcs = [x for x in all_vpcs if owned(x)]
    if len(vpcs) > 1:
        raise RuntimeError("Multiple owned VPCs; refusing ambiguous scope")
    vpc_ids = {x["VpcId"] for x in vpcs}
    all_groups = aws("autoscaling", "describe-auto-scaling-groups")["AutoScalingGroups"]
    reject_conflicting_tags(all_groups, "auto scaling group")
    groups = [x for x in all_groups if owned(x)]
    if groups and not vpc_ids:
        raise RuntimeError("Owned ASG without an owned VPC; state retained")
    instances = [i for r in aws("ec2", "describe-instances")["Reservations"] for i in r["Instances"] if i["State"]["Name"] != "terminated"]
    reject_conflicting_tags(instances, "instance")
    scoped_instances = [i for i in instances if owned(i) or i.get("VpcId") in vpc_ids]
    require_owned(scoped_instances, "instance in cluster VPC")
    if any(i.get("VpcId") not in vpc_ids for i in scoped_instances):
        raise RuntimeError("Cluster-tagged instance outside owned VPC; state retained")
    instance_by_id = {i["InstanceId"]: i for i in instances}
    for group in groups:
        for member in group.get("Instances", []):
            instance = instance_by_id.get(member["InstanceId"])
            if not instance or not owned(instance) or instance.get("VpcId") not in vpc_ids:
                raise RuntimeError(f"Unowned or out-of-scope ASG member: {member['InstanceId']}")
    volumes = aws("ec2", "describe-volumes")["Volumes"]
    reject_conflicting_tags(volumes, "volume")
    volumes = [v for v in volumes if owned(v) or any(a.get("InstanceId") in {i["InstanceId"] for i in scoped_instances} for a in v["Attachments"])]
    require_owned(volumes, "volume attached to cluster instance")
    scoped_ids = {i["InstanceId"] for i in scoped_instances}
    for volume in volumes:
        if any(a.get("InstanceId") not in scoped_ids for a in volume["Attachments"]):
            raise RuntimeError(f"Volume attached outside cluster: {volume['VolumeId']}")
    classic = []
    for lb in aws("elb", "describe-load-balancers")["LoadBalancerDescriptions"]:
        name = lb["LoadBalancerName"]
        tagset = aws("elb", "describe-tags", "--load-balancer-names", name)["TagDescriptions"][0]
        reject_conflicting_tags([tagset], "classic load balancer")
        if owned(tagset) or lb.get("VPCId") in vpc_ids:
            if not owned(tagset) or lb.get("VPCId") not in vpc_ids:
                raise RuntimeError(f"Unowned or out-of-scope classic load balancer: {name}")
            classic.append(lb)
    modern = []
    for lb in aws("elbv2", "describe-load-balancers")["LoadBalancers"]:
        tagset = aws("elbv2", "describe-tags", "--resource-arns", lb["LoadBalancerArn"])["TagDescriptions"][0]
        reject_conflicting_tags([tagset], "ELBv2")
        if owned(tagset) or lb.get("VpcId") in vpc_ids:
            if not owned(tagset) or lb.get("VpcId") not in vpc_ids:
                raise RuntimeError(f"Unowned or out-of-scope ELBv2: {lb['LoadBalancerArn']}")
            modern.append(lb)
    # Academy can explicitly deny ELBv2 DescribeTags on target groups. Use
    # Resource Groups Tagging API rather than bypassing an ownership check.
    mappings = aws("resourcegroupstaggingapi", "get-resources", "--tag-filters", f"Key=kubernetes.io/cluster/{NAME}")["ResourceTagMappingList"]
    require_owned(mappings, "cluster-tagged resource")
    tagged_arns = {m["ResourceARN"] for m in mappings if owned(m)}
    cluster_lb_arns = {lb["LoadBalancerArn"] for lb in modern}
    target_groups = []
    for tg in aws("elbv2", "describe-target-groups")["TargetGroups"]:
        arn = tg["TargetGroupArn"]
        attached = set(tg.get("LoadBalancerArns", []))
        if arn in tagged_arns or tg.get("VpcId") in vpc_ids or attached.intersection(cluster_lb_arns):
            if arn not in tagged_arns or attached - cluster_lb_arns or tg.get("VpcId") not in vpc_ids:
                raise RuntimeError(f"Unowned or shared target group: {arn}")
            target_groups.append(tg)
    all_templates = aws("ec2", "describe-launch-templates")["LaunchTemplates"]
    all_keys = aws("ec2", "describe-key-pairs")["KeyPairs"]
    all_addresses = aws("ec2", "describe-addresses")["Addresses"]
    for items, description in ((all_templates, "launch template"), (all_keys, "key pair"), (all_addresses, "elastic IP")):
        reject_conflicting_tags(items, description)
    templates = [x for x in all_templates if owned(x)]
    keys = [x for x in all_keys if owned(x)]
    addresses = [x for x in all_addresses if owned(x)]
    network = {}
    if vpc_ids:
        vpc = next(iter(vpc_ids))
        for key, command, result in [("subnets", "describe-subnets", "Subnets"), ("security_groups", "describe-security-groups", "SecurityGroups"), ("route_tables", "describe-route-tables", "RouteTables"), ("acls", "describe-network-acls", "NetworkAcls"), ("interfaces", "describe-network-interfaces", "NetworkInterfaces"), ("endpoints", "describe-vpc-endpoints", "VpcEndpoints"), ("nat_gateways", "describe-nat-gateways", "NatGateways")]:
            filter_flag = "--filter" if command == "describe-nat-gateways" else "--filters"
            network[key] = aws("ec2", command, filter_flag, f"Name=vpc-id,Values={vpc}")[result]
        network["nat_gateways"] = [x for x in network["nat_gateways"] if x["State"] != "deleted"]
        network["gateways"] = aws("ec2", "describe-internet-gateways", "--filters", f"Name=attachment.vpc-id,Values={vpc}")["InternetGateways"]
        for gateway in network["gateways"]:
            if any(attachment.get("VpcId") not in vpc_ids for attachment in gateway.get("Attachments", [])):
                raise RuntimeError(f"Shared internet gateway: {gateway['InternetGatewayId']}")
        subnet_ids = {x["SubnetId"] for x in network["subnets"]}
        for group in groups:
            group_subnets = set(filter(None, group.get("VPCZoneIdentifier", "").split(",")))
            if not group_subnets or not group_subnets <= subnet_ids:
                raise RuntimeError(f"ASG has unverified subnets: {group['AutoScalingGroupName']}")
        for group in all_groups:
            if subnet_ids.intersection(group.get("VPCZoneIdentifier", "").split(",")) and not owned(group):
                raise RuntimeError(f"Unowned ASG in cluster VPC: {group['AutoScalingGroupName']}")
        for key in ("subnets", "gateways", "endpoints", "nat_gateways"):
            require_owned(network[key], key)
        require_owned([x for x in network["security_groups"] if x["GroupName"] != "default"], "security group")
        require_owned([x for x in network["route_tables"] if not any(a.get("Main") for a in x.get("Associations", []))], "route table")
        require_owned([x for x in network["acls"] if not x["IsDefault"]], "network ACL")
        # ELB interfaces are often untagged. Never delete them directly:
        # accept only an exact match to an owned ELB and its network placement.
        for eni in network["interfaces"]:
            reject_conflicting_tags([eni], "network interface")
            if not owned(eni) and not verify_elb_interface(eni, classic, modern):
                raise RuntimeError(f"Unverified network interface in cluster VPC: {eni['NetworkInterfaceId']}")
    # DHCP option sets survive VPC deletion; inventory them for manual
    # reconciliation rather than deleting a potentially shared set.
    dhcp_ids = {m["ResourceARN"].split("/", 1)[1] for m in mappings if m["ResourceARN"].split(":", 5)[2] == "ec2" and m["ResourceARN"].split(":", 5)[5].startswith("dhcp-options/")}
    if dhcp_ids:
        dhcp_options = aws("ec2", "describe-dhcp-options", "--dhcp-options-ids", *sorted(dhcp_ids))["DhcpOptions"]
        if {item["DhcpOptionsId"] for item in dhcp_options} != dhcp_ids:
            raise RuntimeError("Could not resolve every tagged DHCP options set")
        require_owned(dhcp_options, "DHCP options set")
        for vpc_item in all_vpcs:
            if vpc_item.get("DhcpOptionsId") in dhcp_ids and vpc_item["VpcId"] not in vpc_ids:
                raise RuntimeError(f"DHCP options set used by another VPC: {vpc_item['DhcpOptionsId']}")
        network["dhcp_options_preserved"] = dhcp_options
    else:
        network["dhcp_options_preserved"] = []

    # A rule is removed only as part of deleting its owned parent security
    # group. Its own tag alone is not evidence that the parent is ours.
    rule_arns = {m["ResourceARN"] for m in mappings if m["ResourceARN"].split(":", 5)[2] == "ec2" and m["ResourceARN"].split(":", 5)[5].startswith("security-group-rule/")}
    if rule_arns:
        rule_ids = {arn.split("/", 1)[1] for arn in rule_arns}
        # A filter returns no match for a deleted rule, unlike the explicit-ID
        # parameter which fails the entire request on stale tagging API data.
        rules = aws("ec2", "describe-security-group-rules", "--filters",
                    "Name=security-group-rule-id,Values=" + ",".join(sorted(rule_ids)))["SecurityGroupRules"]
        found_ids = {rule["SecurityGroupRuleId"] for rule in rules}
        if not found_ids <= rule_ids:
            raise RuntimeError("Unexpected security group rules returned by EC2")
        network["stale_security_group_rule_ids"] = sorted(rule_ids - found_ids)
        parents = {sg["GroupId"]: sg for sg in network.get("security_groups", []) if sg["GroupName"] != "default" and owned(sg)}
        for rule in rules:
            if not owned(rule) or rule["GroupId"] not in parents:
                raise RuntimeError(f"Tagged security group rule has unowned or out-of-scope parent: {rule}")
        network["security_group_rules"] = rules
    else:
        network["security_group_rules"] = []

    known_ec2 = ("vpc/", "subnet/", "security-group/", "security-group-rule/", "dhcp-options/", "route-table/", "network-acl/", "network-interface/", "internet-gateway/", "natgateway/", "vpc-endpoint/", "instance/", "volume/", "launch-template/", "key-pair/", "elastic-ip/")
    # Reuse the ownership inventory above for non-network resources.
    extra = []
    for m in mappings:
        arn = m["ResourceARN"]
        parts = arn.split(":", 5)
        service, resource = parts[2], parts[5]
        if service == "ec2" and not resource.startswith(known_ec2):
            raise RuntimeError(f"Unsupported tagged EC2 resource {arn}; investigate manually")
        if service == "elasticloadbalancing" and not resource.startswith(("loadbalancer/", "targetgroup/")):
            raise RuntimeError(f"Unsupported tagged load balancer resource {arn}; investigate manually")
        if service not in ("ec2", "elasticloadbalancing", "autoscaling"):
            extra.append(arn)
    return {"vpcs": vpcs, "groups": groups, "instances": scoped_instances, "volumes": volumes, "classic": classic, "modern": modern, "target_groups": target_groups, "templates": templates, "keys": keys, "addresses": addresses, "network": network, "extra": extra}


def wait_until(label, predicate, timeout=900):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(10)
    raise RuntimeError(f"Timed out waiting for {label}; retain both Terraform states and retry")

def short(inv):
    for key in ("vpcs", "groups", "instances", "volumes", "classic", "modern", "target_groups", "templates", "keys", "addresses", "extra"):
        print(f"{key}: {json.dumps(inv[key], default=str)}")
    for key, value in inv["network"].items():
        print(f"network/{key}: {json.dumps(value, default=str)}")



def delete_compute(inv):
    for group in inv["groups"]:
        name = group["AutoScalingGroupName"]
        hooks = aws("autoscaling", "describe-lifecycle-hooks", "--auto-scaling-group-name", name)["LifecycleHooks"]
        for hook in hooks:
            aws("autoscaling", "delete-lifecycle-hook", "--auto-scaling-group-name", name, "--lifecycle-hook-name", hook["LifecycleHookName"])
        if group.get("Status") != "Delete in progress":
            aws("autoscaling", "update-auto-scaling-group", "--auto-scaling-group-name", name, "--min-size", "0", "--desired-capacity", "0")
            aws("autoscaling", "delete-auto-scaling-group", "--auto-scaling-group-name", name, "--force-delete")
    if inv["groups"]:
        wait_until("ASG deletion", lambda: not collect()["groups"])
    current = collect()
    ids = [x["InstanceId"] for x in current["instances"] if x["State"]["Name"] not in ("shutting-down", "terminated")]
    if ids:
        aws("ec2", "terminate-instances", "--instance-ids", *ids)
    wait_until("instance termination", lambda: not collect()["instances"])
    for lb in current["classic"]:
        aws("elb", "delete-load-balancer", "--load-balancer-name", lb["LoadBalancerName"])
    for lb in current["modern"]:
        aws("elbv2", "delete-load-balancer", "--load-balancer-arn", lb["LoadBalancerArn"])
    wait_until("load balancer deletion", lambda: not collect()["classic"] and not collect()["modern"])
    for tg in collect()["target_groups"]:
        aws("elbv2", "delete-target-group", "--target-group-arn", tg["TargetGroupArn"])
    wait_until("target group deletion", lambda: not collect()["target_groups"])
    current = collect()
    for vol in current["volumes"]:
        if vol["Attachments"]:
            raise RuntimeError(f"Volume still attached: {vol['VolumeId']}")
        aws("ec2", "delete-volume", "--volume-id", vol["VolumeId"])
    wait_until("volume deletion", lambda: not collect()["volumes"])


def delete_network():
    current = collect()
    preflight(current)
    if not current["vpcs"]:
        return
    vpc = current["vpcs"][0]["VpcId"]
    net = current["network"]
    for endpoint in net["endpoints"]:
        result = aws("ec2", "delete-vpc-endpoints", "--vpc-endpoint-ids", endpoint["VpcEndpointId"])
        if result.get("Unsuccessful"):
            raise RuntimeError(f"Endpoint deletion failed: {result}")
    wait_until("network interfaces, endpoints and NAT gateways", lambda: not any(collect()["network"].get(k) for k in ("interfaces", "endpoints", "nat_gateways")))
    net = collect()["network"]
    for gateway in net["gateways"]:
        gid = gateway["InternetGatewayId"]
        aws("ec2", "detach-internet-gateway", "--internet-gateway-id", gid, "--vpc-id", vpc)
        aws("ec2", "delete-internet-gateway", "--internet-gateway-id", gid)
    for table in net["route_tables"]:
        if any(a.get("Main") for a in table.get("Associations", [])):
            continue
        for association in table.get("Associations", []):
            aws("ec2", "disassociate-route-table", "--association-id", association["RouteTableAssociationId"])
        aws("ec2", "delete-route-table", "--route-table-id", table["RouteTableId"])
    for subnet in net["subnets"]:
        aws("ec2", "delete-subnet", "--subnet-id", subnet["SubnetId"])
    for acl in net["acls"]:
        if not acl["IsDefault"]:
            aws("ec2", "delete-network-acl", "--network-acl-id", acl["NetworkAclId"])
    # Delete cross-references between owned groups before deleting the groups.
    sgs = [x for x in net["security_groups"] if x["GroupName"] != "default"]
    for sg in sgs:
        for field, action in (("IpPermissions", "revoke-security-group-ingress"), ("IpPermissionsEgress", "revoke-security-group-egress")):
            if sg.get(field):
                aws("ec2", action, "--group-id", sg["GroupId"], "--ip-permissions", json.dumps(sg[field]))
    for sg in sgs:
        aws("ec2", "delete-security-group", "--group-id", sg["GroupId"])
    aws("ec2", "delete-vpc", "--vpc-id", vpc)



def main():
    global NAME, ACCOUNT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", help="enable deletion after interactive confirmation")
    args = parser.parse_args()
    outputs = json.loads(tf("output", "-json"))
    ACCOUNT = outputs["account_id"]["value"]
    NAME = outputs["cluster_name"]["value"]
    store = outputs["state_store"]["value"]
    match = re.fullmatch(r"academy-kops-([0-9a-f]{8})\.k8s\.local", NAME)
    if not match or not re.fullmatch(r"\d{12}", ACCOUNT):
        raise RuntimeError("Unexpected bootstrap cluster name or account ID")
    prefix = "academy-kops-" + match.group(1)
    bucket = prefix + "-" + ACCOUNT
    if store != "s3://" + bucket:
        raise RuntimeError("Bootstrap bucket does not match cluster/account")
    if aws("sts", "get-caller-identity")["Account"] != ACCOUNT:
        raise RuntimeError("Active credentials do not match bootstrap account")
    worker = outputs["worker_profile_arn"]["value"]
    control = outputs["control_profile_arn"]["value"]
    if not worker.endswith(":instance-profile/" + prefix + "-worker") or not control.endswith(":instance-profile/LabInstanceProfile") or f":{ACCOUNT}:" not in worker or f":{ACCOUNT}:" not in control:
        raise RuntimeError("Unexpected instance profiles in bootstrap outputs")
    print(f"Account: {ACCOUNT}\nRegion: {REGION}\nCluster: {NAME}\nState bucket: {bucket}\nWorker profile: {worker}\nShared profile (preserved): {control}")
    inv = collect()
    short(inv)
    preflight(inv)
    if not args.execute:
        print("DRY RUN: no resources or state changed. Inventory may omit unsupported/untagged resources; see README.")
        return
    if not sys.stdin.isatty() or input(f"DESTRUCTIVE: type the exact cluster name {NAME} to continue: ") != NAME:
        raise RuntimeError("Confirmation not supplied; nothing deleted")
    # Revalidate identity and inventory immediately before destructive calls.
    if aws("sts", "get-caller-identity")["Account"] != ACCOUNT:
        raise RuntimeError("Account changed after confirmation")
    inv = collect()
    preflight(inv)
    delete_compute(inv)
    delete_network()
    remaining = collect()
    if any(remaining[k] for k in ("vpcs", "groups", "instances", "volumes", "classic", "modern", "target_groups")):
        raise RuntimeError("Cluster inventory is not empty; retaining Terraform and S3 state")
    preserved = {key: remaining[key] for key in ("templates", "keys", "addresses", "extra") if remaining[key]}
    if preserved:
        raise RuntimeError(f"Partial cleanup: potentially shared resources preserved: {json.dumps(preserved, default=str)}; all state retained")
    all_instances = [i for r in aws("ec2", "describe-instances")["Reservations"] for i in r["Instances"]]
    users = [i["InstanceId"] for i in all_instances if i["State"]["Name"] != "terminated" and i.get("IamInstanceProfile", {}).get("Arn") == worker]
    if users:
        raise RuntimeError(f"Dedicated worker profile still used by instances: {users}")
    print("Deletable cluster inventory is empty. Tagged launch templates, key pairs, elastic IPs, SQS queues and DHCP options are preserved; independently verify all resources and billing.")
    print("All Terraform state and S3 objects are preserved. Reconcile the state, bucket and bootstrap resources manually after independent verification; preserve shared LabRole and LabInstanceProfile.")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, KeyError, ValueError, OSError, json.JSONDecodeError) as exc:
        print(f"Cleanup stopped: {exc}", file=sys.stderr)
        sys.exit(1)
