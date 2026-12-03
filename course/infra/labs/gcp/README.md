# Google Cloud: CLI and project setup

Use an instructor-provided or otherwise approved Google Cloud project. The session's live Azure/GCP demonstrations run in instructor accounts.

Labs: [00 · Terraform state in Cloud Storage](00-terraform-state/README.md), [01 · Compute Engine basics and SSH](01-compute-basics/README.md), [02 · WordPress and Cloud SQL](02-wordpress/README.md), and [03 · WordPress module](03-wordpress-module/README.md).

## Install the Google Cloud CLI

- **macOS:** Follow Google's [macOS installation instructions](https://cloud.google.com/sdk/docs/install#mac) for your processor and shell. Open a new terminal after updating `PATH`.
- **macOS (Homebrew):** Install the CLI, Terraform and kubectl with:

  ```sh
  brew install --cask google-cloud-sdk
  brew install terraform kubectl
  gcloud components install gke-gcloud-auth-plugin
  ```

  The cask prints the shell lines to add to `~/.zshrc` (normally `source "$(brew --prefix)/share/google-cloud-sdk/path.zsh.inc"` and `.../completion.zsh.inc`); open a new terminal afterwards. Homebrew-managed `gcloud` updates with `brew upgrade --cask google-cloud-sdk`.
- **Windows:** Follow Google's [Windows installation instructions](https://cloud.google.com/sdk/docs/install#windows) and open a new PowerShell window after installation.
- **Windows (WSL):** Install the CLI and Terraform **inside** the WSL distribution, not on the Windows host, so paths and credentials stay consistent. If WSL is missing, run `wsl --install -d Ubuntu` in an elevated PowerShell and reboot. In the WSL shell on Debian/Ubuntu:

  ```sh
  sudo apt-get update && sudo apt-get install -y apt-transport-https ca-certificates gnupg curl
  curl -fsSL https://packages.cloud.google.com/apt/doc/apt-key.gpg | sudo gpg --dearmor -o /usr/share/keyrings/cloud.google.gpg
  echo "deb [signed-by=/usr/share/keyrings/cloud.google.gpg] https://packages.cloud.google.com/apt cloud-sdk main" | sudo tee /etc/apt/sources.list.d/google-cloud-sdk.list
  wget -O- https://apt.releases.hashicorp.com/gpg | sudo gpg --dearmor -o /usr/share/keyrings/hashicorp-archive-keyring.gpg
  echo "deb [signed-by=/usr/share/keyrings/hashicorp-archive-keyring.gpg] https://apt.releases.hashicorp.com $(lsb_release -cs) main" | sudo tee /etc/apt/sources.list.d/hashicorp.list
  sudo apt-get update && sudo apt-get install -y google-cloud-cli google-cloud-cli-kubectl terraform
  ```

  Alternatively install the Linux tarballs from the Google Cloud and HashiCorp download pages. Run `gcloud init` inside WSL; if the browser does not open, copy the printed URL into Windows. Use `export` for environment variables and keep the kubeconfig and ADC files inside WSL rather than mixing Windows and Linux paths.

Verify the installation and sign in through the browser:

```sh
gcloud version
gcloud init
```

`gcloud init` lets you choose an account and project. Use your approved identity; do not share credentials or browser authentication links.

## Select and verify a project

In [Google Cloud Console](https://console.cloud.google.com/projectselector2/home/dashboard), select the approved project. If you must create one, use **New Project**, choose the authorized organization/folder if applicable, and obtain a globally unique project ID. Project creation and billing linkage require appropriate permissions; follow Google's [project creation guide](https://cloud.google.com/resource-manager/docs/creating-managing-projects). Do not create a project in a managed organization without authorization.

In a terminal or PowerShell, replace `PROJECT_ID` with the actual project ID (not its display name):

```sh
gcloud config set project PROJECT_ID
gcloud config list
gcloud projects describe PROJECT_ID
```

Check the active account and project before any live work:

```sh
gcloud auth list
gcloud config get-value project
```

`gcloud config set project` only configures the CLI. Terraform does **not** read that value, so export `GOOGLE_CLOUD_PROJECT` (next section) or pass `project_id` explicitly; otherwise the plan fails with `project: required field is not set`.

Confirm the project has an approved billing account in **Billing → My projects**. See [Google's billing guide](https://cloud.google.com/billing/docs/how-to/modify-project).

## Sign in for Terraform

Terraform uses **Application Default Credentials (ADC)**, which are separate from the `gcloud` CLI login. Sign in again and select the intended account in the browser:

```sh
gcloud auth application-default login
```

If Terraform reports a different account or a permission error, check for `GOOGLE_APPLICATION_CREDENTIALS` or service-account impersonation overriding ADC. The account needs permissions in the selected project. Never share credentials or authentication links.

Set the Terraform provider's project explicitly: the provider does not read the `gcloud config` project.

macOS:

```sh
export GOOGLE_CLOUD_PROJECT="$(gcloud config get-value project)"
```

Windows PowerShell:

```powershell
$env:GOOGLE_CLOUD_PROJECT = gcloud config get-value project
```

Confirm the active project is approved. Repeat this step in each new terminal or after changing the active project; the environment variable does not update automatically.

`gcloud` CLI commands (for example `gcloud compute ssh` or `gcloud container clusters get-credentials`) do **not** read `GOOGLE_CLOUD_PROJECT`; they use the `gcloud config` project or `CLOUDSDK_CORE_PROJECT`. Either pass `--project` explicitly or also export `CLOUDSDK_CORE_PROJECT="$GOOGLE_CLOUD_PROJECT"` in the same terminal:

```sh
export CLOUDSDK_CORE_PROJECT="$GOOGLE_CLOUD_PROJECT"
```

## Enable required APIs

Google Cloud services require their APIs to be enabled in the project. Check the lab prerequisites first; enabling services can require Service Usage permissions and must be authorized by the project owner. For the Compute Engine and OS Login demonstration, replace `PROJECT_ID` and run:

```sh
gcloud services enable compute.googleapis.com oslogin.googleapis.com --project=PROJECT_ID
gcloud services list --enabled --project=PROJECT_ID
```

Alternatively, use **APIs & Services → Library** in Google Cloud Console and enable the required APIs in the selected project. See [Google's API enablement guide](https://cloud.google.com/service-usage/docs/enable-disable). API enablement alone does not grant OS Login IAM permissions or guarantee that organization policies allow the lab. Service usage can incur charges; do not disable shared APIs during lab cleanup.

Review costs and budgets before deploying. Billing data may be delayed, and budgets/alerts **do not automatically stop spending**. Delete only resources created for the exercise, following the lab's cleanup instructions; never delete a shared project or billing account.
