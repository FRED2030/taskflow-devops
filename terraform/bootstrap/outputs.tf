output "state_bucket" {
  description = "Pass to the main stack: terraform init -backend-config=\"bucket=<this>\""
  value       = aws_s3_bucket.state.bucket
}

output "github_plan_role_arn" {
  description = "Save as GitHub repository variable AWS_PLAN_ROLE_ARN"
  value       = aws_iam_role.github_plan.arn
}
