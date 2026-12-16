# Terraform first lab — instructor walkthrough

**11 slides · 90 minutes · English · hands-on.** Work from `course/infra/labs/aws/00-terraform-state` in `raelga/kubernetes-talks`. Two brief platform engineering slides and a Terraform introduction lead into the [canonical lab](labs/aws/00-terraform-state/README.md). No cloud-provider overview, VMs, Azure or GCP. The 90 minutes are optional preparation, not an extra approved course session.

| Slide | Activity | Minutes |
| --- | --- | --- |
| 1 | Goal and authorized Academy environment | 2 |
| 2 | What platform engineering is | 3 |
| 3 | Systems Engineer → DevOps → SRE → Platform Engineer | 3 |
| 4 | What Terraform is; module catalog | 2 |
| 5 | Read the two roots and configuration | 10 |
| 6 | Explain init, plan and apply | 5 |
| 7 | Create and prepare the backend bucket | 15 |
| 8 | Create the exercise; change content and observe drift | 20 |
| 9 | Migrate state and verify stable IDs | 15 |
| 10 | Observe concurrent state locking | 5 |
| 11 | Destroy only the exercise and review evidence | 10 |

## 1. Goal and preflight

Say: “Terraform records which real resources it manages. We will create a bucket, change it, and move its state without recreating it.”

Use Terraform >= 1.10 and < 2.0, AWS CLI v2 and the authorized Academy credentials. Confirm the assigned account, permitted region, expiry, persistence, limits and cleanup rules. Never put credentials in HCL, slides or Git.

```bash
cd course/infra/labs/aws/00-terraform-state/local
terraform version
aws --version
aws sts get-caller-identity
```

Instructor prerequisite: rehearse Cloud Control bucket operations and backend object/lock permissions with the actual role. Identity lookup alone does not prove S3 access. Stop before migration if permissions fail; do not broaden IAM or disable protections. S3 requests, objects and versions can cost money. Billing is delayed; budget alerts do not stop spending.

## 2. What is platform engineering?

Ask: “How many manual requests does a developer need to get a working environment?” Explain platform engineering as building and operating an internal platform that helps developers deliver software through supported self-service workflows. The platform is a product: identify user needs, provide documentation and ownership, collect feedback and improve the experience. The goal is reduced friction, not adding tools. A portal or Kubernetes cluster alone is not a complete platform. Reference: [CNCF glossary](https://glossary.cncf.io/platform-engineering/).

## 3. From systems to platforms

Explain the progression in emphasis: **Systems Engineer** runs infrastructure; **DevOps** connects development and operations through shared ownership and delivery automation; **Site Reliability Engineer** engineers reliability using SLOs, error budgets and toil reduction; **Platform Engineer** offers supported self-service capabilities through an internal platform treated as a product.

These are overlapping practices, not replacements or a mandatory career ladder. DevOps is primarily a culture and set of practices, even when used as a job title. Historical caveat: [Google SRE began in 2003](https://sre.google/sre-book/introduction/), before the [first DevOpsDays in 2009](https://legacy.devopsdays.org/events/2009-ghent/). Platform engineering has no single founding date. A platform team can use both DevOps practices and SRE techniques. Finish with private storage: a platform could expose the bucket workflow as self-service; today learners explore its Terraform building block manually.

## 4. What is Terraform?

[Terraform](https://developer.hashicorp.com/terraform/intro) is HashiCorp’s Infrastructure as Code tool: describe desired infrastructure in HCL configuration, preview changes with `plan`, and execute reviewed changes with `apply`. Providers call service APIs; state links configuration to the real resources being managed.

A **module** is a reusable collection of Terraform configuration. Open the [Terraform Registry module catalog](https://registry.terraform.io/browse/modules) and show documentation, source, versions, inputs and outputs. Explain the distinction: providers implement resource operations; modules compose resources. The catalog includes community modules, not a guarantee of security or compatibility with Academy permissions. Review source and permissions and constrain versions before adoption.

The lab uses direct resources to expose the lifecycle; no public module deployment is required. `bootstrap/` and `exercise/` are already separate root modules. See the [module concepts reference](https://developer.hashicorp.com/terraform/language/modules).

## 5. Read the two roots

- `bootstrap/` creates the **backend bucket**. Its own state stays local, secure and outside Git and the backend bucket.
- `exercise/` creates a **different private bucket** and `hello.txt`. Its state starts local and later moves to S3.
- Configuration expresses intent; state links resource addresses to actual IDs. State may contain sensitive data.

Open `bootstrap/main.tf`, `bootstrap/variables.tf` and the example tfvars. Point to a resource, variable and output rather than introducing every HCL feature.

Names are unique by default: account + `lab_id` + a random suffix persisted in each root’s state. Keep `bucket_name = null`. An optional exact `bucket_name` bypasses the suffix and must be globally available. A copied state still manages the same resources; it is not an independent student run.

## 6. Explain the workflow

`init` installs providers; `fmt` formats HCL; `validate` checks configuration; `plan` queries and proposes changes; `apply` executes them. Validation does not prove cloud permissions or cost. Review create/update/replace/destroy before approval. A saved plan does not change when variables change afterward.

## 7. Create and prepare the backend

```bash
cp bootstrap/terraform.tfvars.example bootstrap/terraform.tfvars
```

Edit the real account, authorized region and `lab_id`. Initially keep `enable_versioning = false` and `stage = "basics"`.

```bash
terraform -chdir=bootstrap init
terraform -chdir=bootstrap fmt
terraform -chdir=bootstrap validate
terraform -chdir=bootstrap plan -out=private-bootstrap.tfplan
terraform -chdir=bootstrap apply private-bootstrap.tfplan
terraform -chdir=bootstrap output
```

Review private access, encryption, disabled ACLs and `prevent_destroy`. Keep the bootstrap directory and local state securely persistent. The lab uses AWSCC for buckets; it does not create IAM.

Set `enable_versioning = true` and `stage = "backend-ready"`, then:

```bash
terraform -chdir=bootstrap plan -out=private-versioning.tfplan
terraform -chdir=bootstrap apply private-versioning.tfplan
export AWS_REGION="YOUR-AUTHORIZED-REGION"
export STATE_BUCKET="$(terraform -chdir=bootstrap output -raw state_bucket_name)"
aws s3api get-bucket-versioning --bucket "$STATE_BUCKET" --region "$AWS_REGION"
```

Require `Status: Enabled`. After first enabling versioning, wait **15 minutes before writing objects**. Use that time for slide 8. Before migration, follow the canonical instructor preflight to verify state read/write and lock create/read/delete permissions; do not use the real state key for a disposable write test.

## 8. Create, change and reconcile the exercise

```bash
cp exercise/terraform.tfvars.example exercise/terraform.tfvars
```

Set the same account, region and `lab_id`; use `demo_tag = "initial"`. Do not copy backend examples yet.

```bash
terraform -chdir=exercise init
terraform -chdir=exercise validate
terraform -chdir=exercise plan -out=private-exercise.tfplan
terraform -chdir=exercise apply private-exercise.tfplan
export EXERCISE_BUCKET="$(terraform -chdir=exercise output -raw exercise_bucket_name)"
aws s3api get-object --bucket "$EXERCISE_BUCKET" --key hello.txt --region "$AWS_REGION" exercise/private-hello.download.txt
```

Read the downloaded greeting. An anonymous URL is not a valid test of this private object.

Change `files/hello.txt` and set `demo_tag = "updated"`; review and apply a new saved plan. Download again to verify content. Ask learners to predict the change before applying.

For drift, change **only** `Demonstration` to `outside-terraform` on the exact exercise bucket in the console. Keep all other tags. Review and apply a new plan: it should restore the declared tag without replacing the bucket. Never change the backend or hide the difference with `ignore_changes`.

```bash
terraform -chdir=exercise output -json > exercise/private-ids.before.json
terraform -chdir=exercise state list
terraform -chdir=exercise state show awscc_s3_bucket.exercise
terraform -chdir=exercise state show aws_s3_object.hello
```

## 9. Migrate only the exercise state

Proceed only after versioning propagation, successful preflight and exclusive access. Save a secure copy:

```bash
terraform -chdir=exercise state pull > exercise/private-before-migration.tfstate
cp exercise/backend.tf.example exercise/backend.tf
cp exercise/backend.hcl.example exercise/backend.hcl
```

Edit `backend.hcl` with the actual backend bucket, account and region. Keep `key = "exercise/terraform.tfstate"`, `encrypt = true` and `use_lockfile = true`. No credentials. Backend configuration is separate from tfvars and provider authentication.

```bash
terraform -chdir=exercise init -migrate-state -backend-config=backend.hcl
terraform -chdir=exercise output -json > exercise/private-ids.after.json
diff exercise/private-ids.before.json exercise/private-ids.after.json
terraform -chdir=exercise plan
aws s3api head-object --bucket "$STATE_BUCKET" --key exercise/terraform.tfstate --region "$AWS_REGION"
```

Confirm the migration prompt only for the intended source/destination. Do not substitute `-reconfigure` or force copying. Evidence: unchanged IDs, a no-change plan and an S3 state object with `AES256` and a `VersionId`. Bootstrap stays local.

## 10. Observe locking

Temporarily set `demo_tag = "lock-observation"`. Start interactive apply in terminal A and leave the approval prompt open:

```bash
terraform -chdir=exercise apply
```

In terminal B, using the same authorized environment:

```bash
terraform -chdir=exercise plan -lock-timeout=5s
```

Expect a lock failure, not simultaneous access. Answer **no** in A, restore `demo_tag = "updated"` and confirm a no-change plan. Do not delete a legitimate lock or force-unlock it. The temporary S3 `.tflock` protects state operations; `.terraform.lock.hcl` pins provider versions/checksums. No DynamoDB is needed here.

## 11. Clean up and explain the result

```bash
terraform -chdir=exercise plan -destroy -out=private-destroy.tfplan
terraform -chdir=exercise show private-destroy.tfplan
```

Review the exact exercise bucket, object and suffix. **Never destroy the backend here.** Only after review:

```bash
terraform -chdir=exercise apply private-destroy.tfplan
terraform -chdir=exercise state list
```

Expect no managed exercise resources. Check the exact exercise bucket is absent in AWS; an empty state alone does not prove deletion. A normal plan now proposes recreation: do not apply it. Keep the backend, bootstrap local state and secure state copies. Backend retirement is a separate authorized procedure, not this lab’s closing step. AWSCC does not empty unrelated bucket contents automatically.

Ask each learner to explain: configuration vs state; why there are two buckets; generated naming vs exact override; migration vs recreation; provider lockfile vs state lock; what remains after cleanup. Keep private plans, state, outputs and identity evidence out of Git.
