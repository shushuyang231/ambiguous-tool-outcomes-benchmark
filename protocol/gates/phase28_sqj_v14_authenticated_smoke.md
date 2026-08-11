# Phase 28: SQJ v1.4 authenticated-smoke execution layer

Only one Alibaba Cloud `qwen-plus` smoke pair is authorized. It is
non-confirmatory and tests authentication, exact returned-model identity,
non-thinking real-time wire parameters, function calls, token accounting,
persistence, and resume behavior. It has hard caps of eight HTTP attempts and
40,000 tokens.

The smoke cannot authorize pilot or formal inference. After a successful
response and integrity audit, execution stops for manual Alibaba Cloud billing
verification because an exhausted or inapplicable resource package can fall
back automatically to pay-as-you-go billing.

The manual record binds the console-observed resource-pack deduction to the
smoke report and read-only integrity audit. A discrepancy greater than 2% or 10
tokens (whichever is larger) is a NO-GO. This attestation is scoped to the smoke
only and does not itself authorize pilot inference.

Official documentation checked on 2026-08-08:

- https://help.aliyun.com/zh/model-studio/qwen-plus
- https://help.aliyun.com/zh/model-studio/savings-plan-and-resource-package
- https://help.aliyun.com/en/model-studio/qwen-api-via-openai-chat-completions
