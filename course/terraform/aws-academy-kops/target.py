#!/usr/bin/env python3
"""Experimental, isolated kOps Terraform-target lifecycle for AWS Academy."""

import argparse
import fcntl
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from string import Template

ROOT = Path(__file__).resolve().parent
PRIVATE = ROOT / ".target"
BOOTSTRAP = PRIVATE / "bootstrap"
GENERATED = PRIVATE / "generated"
META = PRIVATE / "metadata.json"
SPEC = PRIVATE / "cluster.yaml"
REGION = "us-east-1"


def fail(message):
    raise RuntimeError(message)


def run(args, env, *, capture=False, input_text=None):
    print("+ " + " ".join(str(x) for x in args), file=sys.stderr, flush=True)
    result = subprocess.run([str(x) for x in args], env=env, input=input_text,
                            text=True, stdout=subprocess.PIPE if capture else None,
                            check=True)
    return result.stdout if capture else None


def aws(env, *args, input_text=None):
    out = run(["aws", "--region", REGION, "--output", "json", *args], env,
              capture=True, input_text=input_text)
    return json.loads(out) if out.strip() else {}


def tf(directory, env, *args, capture=False):
    return run(["terraform", f"-chdir={directory}", *args], env, capture=capture)


def save(meta):
    temp = META.with_suffix(".tmp")
    with temp.open("w") as f:
        json.dump(meta, f, indent=2, sort_keys=True)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())
    os.replace(temp, META)


def load():
    if not META.is_file():
        fail("Missing private metadata; do not delete or recreate state. Investigate .target first.")
    with META.open() as f:
        return json.load(f)


def confirm(expected, action):
    print(f"{action} is destructive or billable. Type {expected} to continue:", file=sys.stderr)
    if input().strip() != expected:
        fail("Confirmation did not match; no changes made by this command.")


def identity(env, expected):
    account = aws(env, "sts", "get-caller-identity").get("Account")
    if account != expected:
        fail(f"AWS account mismatch: expected {expected}, got {account!r}.")


def outputs(env):
    raw = json.loads(tf(BOOTSTRAP, env, "output", "-json", capture=True))
    names = ("account_id", "cluster_name", "state_store", "control_profile_arn", "worker_profile_arn")
    return {name: raw[name]["value"] for name in names}


def validate_outputs(data, account):
    name = data["cluster_name"]
    match = re.fullmatch(r"academy-kops-([0-9a-f]{8})\.k8s\.local", name)
    if not match or data["account_id"] != account:
        fail("Unexpected bootstrap cluster name or account; refusing to proceed.")
    prefix = f"academy-kops-{match.group(1)}"
    if data["state_store"] != f"s3://{prefix}-{account}":
        fail("Bootstrap bucket is not the expected dedicated bucket.")
    if data["control_profile_arn"] != f"arn:aws:iam::{account}:instance-profile/LabInstanceProfile":
        fail("Unexpected control-plane instance profile.")
    if data["worker_profile_arn"] != f"arn:aws:iam::{account}:instance-profile/{prefix}-worker":
        fail("Unexpected worker instance profile.")
    return prefix


def check_outputs(meta, env):
    current = outputs(env)
    validate_outputs(current, meta["account_id"])
    if current != meta["outputs"]:
        fail("Bootstrap outputs changed since creation; refusing to use mismatched state.")
    return current


def create(args, env):
    cidr = str(ipaddress.IPv4Network(args.admin_cidr, strict=True))
    if META.exists():
        meta = load()
        if meta["account_id"] != args.account_id or meta["admin_cidr"] != cidr:
            fail("Account or CIDR differs from existing private metadata.")
        if meta.get("destroy_started"):
            fail("Destroy has started; complete cleanup before starting another cluster.")
    else:
        if any(PRIVATE.iterdir()):
            # The lock is created by main before the first invocation.
            if any(p.name != ".lock" for p in PRIVATE.iterdir()):
                fail("Private files exist without metadata; investigate rather than overwrite them.")
        meta = {"account_id": args.account_id, "admin_cidr": cidr}
    confirm(args.account_id, "Create/bootstrap")
    if not META.exists():
        save(meta)
    BOOTSTRAP.mkdir(mode=0o700, exist_ok=True)
    source = BOOTSTRAP / "main.tf"
    if not source.exists():
        shutil.copyfile(ROOT / "bootstrap" / "main.tf", source)
    tf(BOOTSTRAP, env, "init", "-input=false")
    if "outputs" not in meta:
        tf(BOOTSTRAP, env, "apply", "-input=false", "-auto-approve")
        data = outputs(env)
        validate_outputs(data, args.account_id)
        meta["outputs"] = data
        save(meta)
    else:
        data = check_outputs(meta, env)
    if not meta.get("spec_registered"):
        if not SPEC.exists():
            key_data = aws(env, "ec2", "describe-key-pairs", "--key-names", "vockey", "--include-public-key")
            keys = key_data.get("KeyPairs", [])
            if len(keys) != 1 or keys[0].get("KeyName") != "vockey" or not keys[0].get("PublicKey"):
                fail("Could not uniquely retrieve the vockey public key.")
            values = {
                "cluster_name": data["cluster_name"],
                "config_base": data["state_store"] + "/" + data["cluster_name"],
                "admin_cidr": cidr,
                "control_profile": data["control_profile_arn"],
                "worker_profile": data["worker_profile_arn"],
                "public_key": keys[0]["PublicKey"].strip(),
            }
            template = Template((ROOT / "target-cluster.yaml.tmpl").read_text())
            SPEC.write_text(template.substitute({k: json.dumps(v) for k, v in values.items()}))
        # A failed create may have registered only part of the multi-object file.
        retry = meta.get("registration_started", False)
        meta["registration_started"] = True
        save(meta)
        if retry:
            run(["kops", "replace", "--force", "-f", SPEC, "--state", data["state_store"]], env)
        else:
            run(["kops", "create", "-f", SPEC, "--state", data["state_store"]], env)
        meta["spec_registered"] = True
        save(meta)
    print(f"Registered {data['cluster_name']}. Run target.py apply to deploy.")


def generate(data, env):
    GENERATED.mkdir(mode=0o700, exist_ok=True)
    run(["kops", "update", "cluster", data["cluster_name"], "--state", data["state_store"],
         "--target", "terraform", "--out", GENERATED, "--yes"], env)


def apply(args, env):
    meta = load()
    if meta["account_id"] != args.account_id or not meta.get("spec_registered") or meta.get("destroy_started"):
        fail("Wrong account, incomplete create, or cleanup already started.")
    data = check_outputs(meta, env)
    confirm(data["cluster_name"], "Apply")
    # Record intent before the first possible Terraform apply, including interrupted runs.
    meta["apply_started"] = True
    save(meta)
    generate(data, env)
    tf(GENERATED, env, "init", "-input=false")
    resource_name = data["cluster_name"].replace(".", "-")
    for target in (f"aws_internet_gateway.{resource_name}", f"aws_lb.api-{resource_name}"):
        tf(GENERATED, env, "apply", "-input=false", "-auto-approve", f"-target={target}")
    generate(data, env)
    user_data = GENERATED / "data" / f"aws_launch_template_nodes-us-east-1a.{data['cluster_name']}_user_data"
    text = user_data.read_text()
    if not re.search(r"(?m)^APIServerIPs:\s*\n- (?:\d{1,3}\.){3}\d{1,3}\s*$", text) or not re.search(r"https://(?:\d{1,3}\.){3}\d{1,3}:3988/", text):
        fail("Regenerated worker bootstrap lacks discovered API addresses; retained generated files and state.")
    tf(GENERATED, env, "apply", "-input=false", "-auto-approve")
    run(["kops", "export", "kubeconfig", data["cluster_name"], "--state", data["state_store"], "--admin=1h"], env)
    run(["kops", "validate", "cluster", data["cluster_name"], "--state", data["state_store"], "--wait", "15m"], env)
    print(f"Cluster applied. Isolated kubeconfig: {env['KUBECONFIG']}")


def empty_bucket(data, env):
    account = data["account_id"]
    prefix = validate_outputs(data, account)
    bucket = data["state_store"][5:]
    resource = aws(env, "cloudformation", "describe-stack-resource", "--stack-name", prefix + "-state", "--logical-resource-id", "StateBucket")["StackResourceDetail"]
    if resource.get("PhysicalResourceId") != bucket or resource.get("ResourceType") != "AWS::S3::Bucket":
        fail("CloudFormation does not identify the expected dedicated bucket.")
    common = ["--bucket", bucket, "--expected-bucket-owner", account]
    aws(env, "s3api", "head-bucket", *common)
    if aws(env, "s3api", "get-bucket-versioning", *common).get("Status") != "Enabled":
        fail("Dedicated bucket versioning is not enabled; refusing to empty it.")
    while True:
        listing = aws(env, "s3api", "list-object-versions", *common)
        objects = [{"Key": obj["Key"], "VersionId": obj["VersionId"]}
                   for group in ("Versions", "DeleteMarkers") for obj in listing.get(group, [])]
        if not objects:
            break
        for start in range(0, len(objects), 1000):
            payload = json.dumps({"Objects": objects[start:start + 1000], "Quiet": True})
            result = aws(env, "s3api", "delete-objects", *common, "--delete", payload)
            if result.get("Errors"):
                fail(f"Failed to delete bucket versions: {result['Errors']}")


def destroy(args, env):
    meta = load()
    if meta["account_id"] != args.account_id or "outputs" not in meta:
        fail("Account mismatch or incomplete bootstrap: retain state and recover bootstrap outputs first.")
    data = meta["outputs"]
    validate_outputs(data, args.account_id)
    if not meta.get("bootstrap_destroy_started"):
        check_outputs(meta, env)
    confirm(data["cluster_name"], "Destroy cluster and all its application data")
    if not meta.get("destroy_started"):
        meta["destroy_started"] = True
        save(meta)
    if not meta.get("cluster_destroyed"):
        # Import only on the destructive path; the cleanup implementation fails closed.
        import target_cleanup
        cleanup_env = env.copy()
        if meta.get("apply_started"):
            cleanup_env["TARGET_TF_STATE"] = str(GENERATED / "terraform.tfstate")
        if not meta.get("apply_started"):
            if GENERATED.exists():
                fail("Generated directory exists although apply was not recorded; preserve it and reconcile before teardown.")
            cleanup_env["TARGET_CLEANUP_PHASE"] = "pre-apply"
        elif meta.get("kubernetes_cleanup_complete"):
            cleanup_env["TARGET_CLEANUP_PHASE"] = "post-kubernetes"
        else:
            try:
                run(["kops", "export", "kubeconfig", data["cluster_name"], "--state", data["state_store"], "--admin=1h"], env)
            except subprocess.CalledProcessError:
                cleanup_env["TARGET_KUBECONFIG_UNAVAILABLE"] = "1"
        target_cleanup.cleanup(data["cluster_name"], args.account_id, cleanup_env)
        if meta.get("apply_started") and not meta.get("kubernetes_cleanup_complete"):
            meta["kubernetes_cleanup_complete"] = True
            save(meta)
        if meta.get("apply_started") and (GENERATED / "terraform.tfstate").is_file():
            if not (GENERATED / "kubernetes.tf").is_file():
                fail("Generated Terraform source is missing; retain state and recover the original configuration.")
            tf(GENERATED, env, "init", "-input=false")
            tf(GENERATED, env, "destroy", "-input=false", "-auto-approve")
        elif meta.get("apply_started"):
            with (PRIVATE / "cleanup-journal.json").open() as f:
                journal = json.load(f)
            if journal.get("vpc") is not None or not journal.get("recovery") or not journal.get("complete"):
                fail("Generated Terraform state disappeared; retain private files and investigate.")
        meta["cluster_destroyed"] = True
        save(meta)
    if not meta.get("bootstrap_destroy_started"):
        if meta.get("apply_started"):
            import target_cleanup
            target_cleanup.verify_destroyed(data["cluster_name"], args.account_id, env)
        empty_bucket(data, env)
        meta["bootstrap_destroy_started"] = True
        save(meta)
    tf(BOOTSTRAP, env, "init", "-input=false")
    tf(BOOTSTRAP, env, "destroy", "-input=false", "-auto-approve")
    meta["destroy_complete"] = True
    save(meta)
    print("Terraform destroy completed. Independently verify resources and costs; retain private state until verified.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("create", "apply", "destroy"):
        p = sub.add_parser(name)
        p.add_argument("--account-id", required=True, help="Exact 12-digit AWS Academy account ID")
        if name == "create":
            p.add_argument("--admin-cidr", required=True, help="Restricted IPv4 CIDR for API and SSH")
    args = parser.parse_args()
    if not re.fullmatch(r"[0-9]{12}", args.account_id):
        fail("Account ID must be exactly 12 digits.")
    os.umask(0o077)
    PRIVATE.mkdir(mode=0o700, exist_ok=True)
    env = os.environ.copy()
    # Avoid accidental workspace, backend, CLI argument, or region overrides.
    for key in list(env):
        if key.startswith("TF_CLI_ARGS") or key in ("TF_WORKSPACE", "TF_DATA_DIR", "KOPS_STATE_STORE", "KOPS_CLUSTER_NAME", "TARGET_CLEANUP_PHASE", "TARGET_TF_STATE", "TARGET_KUBECONFIG_UNAVAILABLE"):
            env.pop(key)
    env.update({"AWS_REGION": REGION, "AWS_DEFAULT_REGION": REGION,
                "KUBECONFIG": str(PRIVATE / "kubeconfig"),
                "TARGET_CLEANUP_JOURNAL": str(PRIVATE / "cleanup-journal.json")})
    with (PRIVATE / ".lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            fail("Another target lifecycle command is using this private state.")
        version = run(["kops", "version"], env, capture=True)
        if not re.search(r"(?m)^Client version: 1\.37\.0\s*$", version):
            fail("This experimental workflow requires the proof-tested kOps CLI 1.37.0; retain state and install that version.")
        identity(env, args.account_id)
        {"create": create, "apply": apply, "destroy": destroy}[args.command](args, env)


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, ValueError, KeyError, OSError, subprocess.CalledProcessError, EOFError) as exc:
        print(f"Error: {exc}\nPrivate state and generated source were retained for investigation/retry.", file=sys.stderr)
        sys.exit(1)
