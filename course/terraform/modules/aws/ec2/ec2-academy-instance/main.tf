data "aws_ami" "ubuntu" {
  most_recent = true

  filter {
    name   = "name"
    values = ["ubuntu/images/hvm-ssd/ubuntu-focal-20.04-amd64-server-*"]
  }

  filter {
    name   = "virtualization-type"
    values = ["hvm"]
  }

  owners = ["099720109477"] # Canonical
}

resource "aws_security_group" "instance-sg" {
  vpc_id = var.vpc

  dynamic "ingress" {
    for_each = var.tcp_allowed_ingress

    content {
      from_port   = ingress.value
      to_port     = ingress.value
      protocol    = "TCP"
      cidr_blocks = ["0.0.0.0/0"]
    }
  }

  ingress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = {
    Name = format("%s-sg", var.name)
  }
}

data "aws_iam_instance_profile" "this" {
  name = var.instance_profile
}

data "aws_key_pair" "managed" {
  count              = var.managed_ssh_key_name != "" ? 1 : 0
  key_name           = var.managed_ssh_key_name
  include_public_key = true
}

# Private Key
resource "tls_private_key" "terraform" {
  algorithm = "RSA"
  rsa_bits  = 4096
}

resource "local_file" "private_key_file" {
  content         = tls_private_key.terraform.private_key_pem
  filename        = pathexpand("~/.ssh-pek8s/terraform-ec2.pem")
  file_permission = "0600"
}

resource "aws_eip" "this" {
  domain   = "vpc"
  instance = aws_instance.this.id
}

resource "aws_instance" "this" {
  ami                    = var.ami != "" ? var.ami : data.aws_ami.ubuntu.id
  instance_type          = var.instance_type
  iam_instance_profile   = data.aws_iam_instance_profile.this.name
  subnet_id              = var.subnet
  vpc_security_group_ids = [aws_security_group.instance-sg.id]

  key_name = try(data.aws_key_pair.managed[0].key_name, null)

  root_block_device {
    volume_size = 32
    volume_type = "gp3"
    tags = {
      Name = var.name
    }
  }

  user_data = <<EOF
#!/bin/bash
# User configuration
hostnamectl set-hostname ${var.name}
if ! id -u "${var.system_user}" >/dev/null 2>&1; then
  useradd --create-home --shell /bin/bash --comment "${var.system_user}" "${var.system_user}"
fi
usermod -aG sudo "${var.system_user}"
echo "${var.system_user} ALL=(ALL) NOPASSWD:ALL" > /etc/sudoers.d/90-cloud-init-users
install -d -m 0700 -o "${var.system_user}" -g "${var.system_user}" /home/${var.system_user}/.ssh
echo "${tls_private_key.terraform.public_key_openssh}" | tee -a /home/${var.system_user}/.ssh/authorized_keys
chmod 0600 /home/${var.system_user}/.ssh/authorized_keys
chown "${var.system_user}:${var.system_user}" /home/${var.system_user}/.ssh/authorized_keys
# PS1 with line break (user@host:path on first line, prompt on second)
echo 'PS1='"'"'\n\[\e[38;5;245m\]┌─ \[\e[1;32m\]\u\[\e[0m\]@\[\e[1;34m\]\h\[\e[0m\]:\[\e[1;33m\]\w\[\e[0m\]\n\[\e[38;5;245m\]└─\[\e[0m\] \$ '"'"'' >> /home/${var.system_user}/.bashrc
# Package installation
sudo apt update && sudo apt -y install make apt-transport-https ca-certificates curl gnupg2 software-properties-common jq cgroup-tools tree awscli
# Docker: pinned to 20.10.x because kubelet v1.16 (dockershim) is incompatible with docker.io 24.x/26.x on Ubuntu 20.04.
sudo apt -y install --allow-downgrades docker.io=20.10.21-0ubuntu1~20.04.2
sudo apt-mark hold docker.io
# Docker Compose v2 for the container labs.
curl -fsSL https://github.com/docker/compose/releases/download/v2.39.3/docker-compose-linux-x86_64 -o /tmp/docker-compose-linux-x86_64
echo '065836e21bce25674d2876dc64321ac707808fcd120e1c3ba700b0ce5ce8ff16  /tmp/docker-compose-linux-x86_64' | sha256sum -c - && install -D -m 0755 /tmp/docker-compose-linux-x86_64 /usr/local/lib/docker/cli-plugins/docker-compose
rm -f /tmp/docker-compose-linux-x86_64
usermod -aG docker ${var.system_user}
# Terraform installation
wget -O - https://apt.releases.hashicorp.com/gpg | sudo gpg --dearmor -o /usr/share/keyrings/hashicorp-archive-keyring.gpg
echo "deb [arch=$(dpkg --print-architecture) signed-by=/usr/share/keyrings/hashicorp-archive-keyring.gpg] https://apt.releases.hashicorp.com $(grep -oP '(?<=UBUNTU_CODENAME=).*' /etc/os-release || lsb_release -cs) main" | sudo tee /etc/apt/sources.list.d/hashicorp.list
sudo apt update && sudo apt -y install terraform
git clone --depth=1 https://github.com/raelga/kubernetes-talks.git /home/${var.system_user}/kubernetes-talks &&
  chown -R ${var.system_user}:${var.system_user} /home/${var.system_user}/kubernetes-talks
reboot
EOF

  tags = {
    Name = var.name
  }
}
