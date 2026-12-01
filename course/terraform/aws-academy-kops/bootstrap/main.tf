terraform {
  required_version = ">= 1.5.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

variable "bucket_name" {
  description = "Globally unique, dedicated kOps state bucket name."
  type        = string
}

variable "node_profile_name" {
  description = "Unique name for the dedicated worker instance profile."
  type        = string
}

variable "account_id" {
  description = "Expected AWS Academy account ID."
  type        = string
}

provider "aws" {
  region              = "us-east-1"
  allowed_account_ids = [var.account_id]
}

data "aws_iam_instance_profile" "control" {
  name = "LabInstanceProfile"
}

resource "aws_iam_instance_profile" "worker" {
  name = var.node_profile_name
  role = "LabRole"
}

resource "aws_s3_bucket" "state" {
  bucket        = var.bucket_name
  force_destroy = false
}

resource "aws_s3_bucket_versioning" "state" {
  bucket = aws_s3_bucket.state.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_public_access_block" "state" {
  bucket                  = aws_s3_bucket.state.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

output "state_store" {
  value = "s3://${aws_s3_bucket.state.bucket}"
}

output "control_profile_arn" {
  value = data.aws_iam_instance_profile.control.arn
}

output "worker_profile_arn" {
  value = aws_iam_instance_profile.worker.arn
}
