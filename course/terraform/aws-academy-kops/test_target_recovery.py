import copy
import json
import os
import tempfile
import unittest
from unittest.mock import patch

import target_recovery as recovery


CLUSTER = "cluster.example"
ENV = {"AWS_REGION": "us-east-1"}
IDENTITY = {"pv": "pvc-original", "name": "data", "namespace": "app"}


def volume(identity=IDENTITY):
    tags = {"kubernetes.io/cluster/" + CLUSTER: "owned",
            "CSIVolumeName": identity["pv"],
            "kubernetes.io/created-for/pv/name": identity["pv"],
            "kubernetes.io/created-for/pvc/name": identity["name"],
            "kubernetes.io/created-for/pvc/namespace": identity["namespace"]}
    return {"VolumeId": "vol-123", "Tags": [{"Key": k, "Value": v} for k, v in tags.items()],
            "Attachments": []}


def aws_snapshot(_env, service, operation, *args):
    return {
        ("sts", "get-caller-identity"): {"Account": "123"},
        ("ec2", "describe-vpcs"): {"Vpcs": [{"VpcId": "vpc-1", "OwnerId": "123", "Tags": [
            {"Key": "kubernetes.io/cluster/" + CLUSTER, "Value": "owned"}]}]},
        ("ec2", "describe-instances"): {"Reservations": []},
        ("elbv2", "describe-load-balancers"): {"LoadBalancers": []},
    }[(service, operation)]


class RecoveryVolumeIdentityTests(unittest.TestCase):
    def snapshot(self, volumes, journal=None):
        with patch.object(recovery.c, "_aws", side_effect=aws_snapshot), \
             patch.object(recovery.c, "_inventory", return_value=("vpc-1", [], volumes, [], [], [])), \
             patch.object(recovery.c, "_state_guard"):
            return recovery._snapshot(ENV, CLUSTER, "123", journal, {"aws_vpc": {"vpc-1"}})

    def test_journal_persists_identity_and_rejects_consistent_retagging(self):
        journal = self.snapshot([volume()])
        self.assertEqual(journal["recovery_volume_identities"], {"vol-123": IDENTITY})
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "journal.json")
            recovery.c._write_journal(path, journal)
            with open(path, encoding="utf-8") as f:
                journal = json.load(f)
        self.assertEqual(self.snapshot([volume()], copy.deepcopy(journal))["recovery_volume_identities"],
                         {"vol-123": IDENTITY})
        changed = {"pv": "pvc-new", "name": "other", "namespace": "other"}
        with self.assertRaisesRegex(RuntimeError, "identity changed"):
            self.snapshot([volume(changed)], journal)
        self.assertEqual(self.snapshot([], journal)["recovery_volume_identities"], {"vol-123": IDENTITY})

    def test_healthy_journal_identity_is_not_replaced_and_legacy_fails_closed(self):
        journal = self.snapshot([volume()])
        journal.pop("recovery_volume_identities")
        journal["recovery"] = False
        journal["claims"] = [{"volume": "vol-123", **IDENTITY}]
        self.assertEqual(self.snapshot([volume()], journal)["recovery_volume_identities"], {"vol-123": IDENTITY})
        with self.assertRaisesRegex(RuntimeError, "identity changed"):
            self.snapshot([volume({**IDENTITY, "name": "other"})], journal)
        journal["claims"] = []
        with self.assertRaisesRegex(RuntimeError, "lacks original PVC identities"):
            self.snapshot([volume()], journal)

    def test_final_inventory_is_checked_before_deletion(self):
        journal = self.snapshot([volume()])

        def run(final_volume):
            def aws(_env, service, operation, *args):
                return {
                    ("autoscaling", "describe-auto-scaling-groups"): {"AutoScalingGroups": []},
                    ("ec2", "describe-instances"): {"Reservations": []},
                    ("ec2", "describe-network-interfaces"): {"NetworkInterfaces": []},
                    ("elb", "describe-load-balancers"): {"LoadBalancerDescriptions": []},
                    ("elbv2", "describe-load-balancers"): {"LoadBalancers": []},
                    ("ec2", "describe-volumes"): {"Volumes": [final_volume]},
                }[(service, operation)]

            with patch.object(recovery, "_ids", return_value={}), \
                 patch.object(recovery, "_snapshot", return_value=copy.deepcopy(journal)), \
                 patch.object(recovery.c, "_aws", side_effect=aws), \
                 patch.object(recovery.c, "_write_journal"), \
                 patch.object(recovery.c, "_post_check"), \
                 patch.object(recovery.c, "_delete_aws_when_ready") as delete:
                if final_volume == volume():
                    recovery.recover(ENV, CLUSTER, "123", "unused", journal)
                    delete.assert_called_once_with(ENV, ("InvalidVolume.NotFound", "VolumeInUse"),
                                                   "ec2", "delete-volume", "--volume-id", "vol-123")
                else:
                    with self.assertRaisesRegex(RuntimeError, "identity changed"):
                        recovery.recover(ENV, CLUSTER, "123", "unused", journal)
                    delete.assert_not_called()

        run(volume())
        run(volume({**IDENTITY, "name": "other"}))
        unowned = volume()
        unowned["Tags"] = unowned["Tags"][1:]
        run(unowned)


if __name__ == "__main__":
    unittest.main()
