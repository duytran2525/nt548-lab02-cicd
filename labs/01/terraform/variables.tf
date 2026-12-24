variable "name" {
  type    = string
  default = "nt548-lab-tf"
}

variable "region" {
  type    = string
  default = "us-east-1"
}

variable "operator_cidr" {
  description = "Single IPv4 address allowed to reach the public instance over SSH."
  type        = string

  validation {
    condition     = can(cidrnetmask(var.operator_cidr)) && endswith(var.operator_cidr, "/32")
    error_message = "operator_cidr must be one valid IPv4 /32."
  }
}

variable "operator_public_key" {
  description = "OpenSSH public key only."
  type        = string

  validation {
    condition     = can(regex("^ssh-(ed25519|rsa) [A-Za-z0-9+/]+=*( .*)?$", trimspace(var.operator_public_key)))
    error_message = "operator_public_key must be an OpenSSH RSA or Ed25519 public key."
  }
}

variable "instance_profile_name" {
  description = "Existing EC2 instance profile with Systems Manager access."
  type        = string
  default     = "LabInstanceProfile"
}

variable "instance_type" {
  type    = string
  default = "t3.micro"

  validation {
    condition     = contains(["t3.micro", "t3.small"], var.instance_type)
    error_message = "Use t3.micro or t3.small for the lab."
  }
}
