terraform {
  required_version = ">= 1.5.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.0"
    }
  }
}

provider "aws" {
  region = "us-east-1"
}

data "aws_caller_identity" "current" {}

data "aws_iam_instance_profile" "control" {
  name = "LabInstanceProfile"
}

resource "random_id" "cluster" {
  byte_length = 4
}

locals {
  name = "academy-kops-${random_id.cluster.hex}"
}

resource "aws_iam_instance_profile" "worker" {
  name = "${local.name}-worker"
  role = "LabRole"
}

# CloudFormation avoids the AWS provider's denied GetBucketObjectLockConfiguration
# read in Academy. It creates and owns this dedicated, versioned bucket.
resource "aws_cloudformation_stack" "state" {
  name = "${local.name}-state"
  template_body = jsonencode({
    Resources = {
      StateBucket = {
        Type = "AWS::S3::Bucket"
        Properties = {
          BucketName = "${local.name}-${data.aws_caller_identity.current.account_id}"
          VersioningConfiguration = { Status = "Enabled" }
          PublicAccessBlockConfiguration = {
            BlockPublicAcls       = true
            BlockPublicPolicy     = true
            IgnorePublicAcls      = true
            RestrictPublicBuckets = true
          }
        }
      }
    }
    Outputs = { BucketName = { Value = { Ref = "StateBucket" } } }
  })
}

output "account_id" {
  value = data.aws_caller_identity.current.account_id
}
output "cluster_name" {
  value = "${local.name}.k8s.local"
}
output "state_store" {
  value = "s3://${aws_cloudformation_stack.state.outputs.BucketName}"
}
output "control_profile_arn" {
  value = data.aws_iam_instance_profile.control.arn
}
output "worker_profile_arn" {
  value = aws_iam_instance_profile.worker.arn
}
