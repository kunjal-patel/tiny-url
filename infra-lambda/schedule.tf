resource "aws_cloudwatch_event_rule" "flush" {
  name                = "${var.project_name}-flush-schedule"
  description         = "Periodic click-flush (replaces the in-process asyncio loop)"
  schedule_expression = "rate(1 minute)"
}

resource "aws_cloudwatch_event_target" "flush" {
  rule      = aws_cloudwatch_event_rule.flush.name
  target_id = "flush-lambda"
  arn       = aws_lambda_function.flush.arn
}

resource "aws_lambda_permission" "allow_eventbridge" {
  statement_id  = "AllowExecutionFromEventBridge"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.flush.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.flush.arn
}
