variable "region" {
  description = "AWS region"
  type        = string
  default     = "ap-northeast-1"
}

variable "github_repo" {
  description = "GitHub repository (owner/name) allowed to assume the plan role"
  type        = string
  default     = "FRED2030/taskflow-devops"
}

variable "github_plan_role_name" {
  description = "Name of the IAM role GitHub Actions assumes for terraform plan"
  type        = string
  default     = "taskflow-github-plan"
}

variable "create_github_oidc_provider" {
  description = "Set to false if the account already has the GitHub OIDC provider"
  type        = bool
  default     = true
}
