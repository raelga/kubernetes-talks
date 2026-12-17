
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
    from_port   = 30000
    to_port     = 32767
    protocol    = "TCP"
    cidr_blocks = ["0.0.0.0/0"]
  }

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = {
    Name    = "${var.name}-sg"
    account = "talks"
  }
}

resource "aws_spot_instance_request" "instance" {
  ami                    = data.aws_ami.ubuntu.id
  instance_type          = var.instance_type
  subnet_id              = var.subnet
  vpc_security_group_ids = [aws_security_group.instance-sg.id]

  spot_price                      = var.spot_price != "" ? var.spot_price : null
  wait_for_fulfillment            = true
  instance_interruption_behavior = "stop"

  user_data = <<EOF
#!/bin/bash
# User configuration
if ! id -u "${var.system_user}" >/dev/null 2>&1; then
  useradd --create-home --shell /bin/bash --comment "${var.system_user}" "${var.system_user}"
fi
usermod -aG sudo "${var.system_user}"
echo "${var.system_user} ALL=(ALL) NOPASSWD:ALL" > /etc/sudoers.d/90-cloud-init-users
install -d -m 0700 -o "${var.system_user}" -g "${var.system_user}" /home/${var.system_user}/.ssh
cat > /home/${var.system_user}/.ssh/authorized_keys <<'KEYS'
%{ for key in var.ssh_public_keys ~}
${key}
%{ endfor ~}
KEYS
chmod 0600 /home/${var.system_user}/.ssh/authorized_keys
chown "${var.system_user}:${var.system_user}" /home/${var.system_user}/.ssh/authorized_keys
# Package installation
apt-get -y update
apt-get -y install ca-certificates curl git jq
## Docker
install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
chmod a+r /etc/apt/keyrings/docker.asc
echo "deb [arch=amd64 signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu focal stable" > /etc/apt/sources.list.d/docker.list
apt-get -y update
apt-get -y install docker-ce=5:24.0.* docker-ce-cli=5:24.0.* containerd.io
usermod -aG docker "${var.system_user}"
EOF

  # Tagging still doesn't work for spot instances
  # https://github.com/terraform-providers/terraform-provider-aws/issues/32
  tags = {
    Name    = var.name
    account = "talks"
  }
}
