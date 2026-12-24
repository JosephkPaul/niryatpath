# Checks the bootstrap without an AWS account: every answer of AWS is invented. Run it with: tofu test
# It only plans, because the bucket for the state protects itself and a test could not clean up.

mock_provider "aws" {
  mock_data "aws_iam_policy_document" {
    defaults = { json = "{}" }
  }
  mock_data "aws_caller_identity" {
    defaults = { account_id = "111122223333" }
  }
}

run "an_image_for_a_plan_never_pushes_out_the_image_of_a_release" {
  command = plan
  assert {
    condition = alltrue([
      for policy in aws_ecr_lifecycle_policy.this :
      [for rule in jsondecode(policy.policy).rules : rule.selection.tagStatus] == ["tagged", "any"]
    ])
    error_message = "A function stops when its image disappears. The images of releases need the first rule for themselves."
  }
}
