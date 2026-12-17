
data "terraform_remote_state" "aws_network" {
  backend = "local"
  config = {
    path = "../aws-network/terraform.tfstate"
  }
}

module "ec2" {
  source              = "../../modules/aws/ec2/spot-instance"
  name                = "sandbox"
  vpc                 = data.terraform_remote_state.aws_network.outputs.vpc_id
  subnet              = data.terraform_remote_state.aws_network.outputs.subnet_az1_id
  system_user         = "rael"
  instance_type       = "t3a.2xlarge"
  tcp_allowed_ingress = [22, 80, 443]
}
