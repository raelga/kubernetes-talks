variable "name" {
  description = "EC2 instance name"
  type        = string
}

variable "region" {
  description = "EC2 region"
  type        = string
  default     = "eu-west-1"
}
variable "vpc" {
  description = "EC2 VPC"
  type        = string
}
variable "subnet" {
  description = "EC2 VPC Subnet"
  type        = string
}

variable "tcp_allowed_ingress" {
  description = "EC2 SG TCP ingress open ports"
  type        = list(any)
  default     = [22]
}

variable "instance_type" {
  description = "EC2 Instance type"
  type        = string
  default     = "t3a.large"
}

variable "spot_price" {
  description = "Maximum Spot price, empty to use the On-Demand price"
  type        = string
  default     = ""
}

variable "system_user" {
  description = "EC2 instance user"
  type        = string
  default     = "rael"
}
variable "ssh_public_keys" {
  description = "SSH public keys installed for the system user"
  type        = list(string)
  default     = ["ssh-rsa AAAAB3NzaC1yc2EAAAADAQABAAACAQClnEIdQUQM71PQDwcn74u0A2VYGwLQU/Bpey9kFOsKPj1EonbHV9k4Ol9hiShXOqzk+N08VaXNWOiQxJr82oiXidB//NTBAERIIzvFMvQ8PhKP06EA7mvrhbR7sd+G6/EDqAflMWsUByMNPStIMo7bWafA0RJ0bLTZEIvl+DmRBcFOWhAV5TE8EB9PvEHg/+zpiTrmD9tYmOkg3XOReDedPm7lX+V4WUo0WeozJvFgLKEJMtLkkZk1ZsTEX8K6NMDXomXdClyiiETifxcD9ZBpsDvqWNhHifZLL7lMb1DBepFhn9LWZ0eNDKOIVFRCl4pgbbIVo42QDzQTNZUgBcXgdoKWEJUCE28h5aJCun+Apqxq2W0btXm0uL5RT2cObiIGRhGBb88KgHIQ2xA63yWhvDRtXpRUT54JNzHo1/WVD1Y9h8OQSMuVkExOIA1bnkf1R77gUd89MAUEJqCxc7rZh4hqDOisfbh/KSwg9nhS0hSIzpC83EjCo22E4rvPHzO5V9vxFNOS7nhOa5izgqD7l6320KmCn/kGbdeqYCBX8/rVOp2xTGytvm4Xz4olN0dLYuhT/hGwcUn+fRiKJmQgDdPENHgU6Z2NrBTrxmylciDFaFj7cVah1BBYKmR7b6W5El43o2IT5r5Viz7R1uPxNPd4UN+prVsQXpw0HYgCPw== rael@redhat.com"]
}
