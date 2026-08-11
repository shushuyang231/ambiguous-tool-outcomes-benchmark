# Serving-source and venue access audit

Original audit date: 2026-07-31  
Source-correction date: 2026-08-01  
Status: **source mapping corrected before pilot or formal execution**  
Formal model API calls: **0**

## Source correction

Protocol v1.2 incorrectly represented the user's promotional GLM and Kimi
access as direct Zhipu and Moonshot official APIs. The account actually exposes
Qwen, GLM, and Kimi through Alibaba Cloud Model Studio with one Alibaba Cloud
API key. A single non-confirmatory GLM smoke was consequently sent to the wrong
Zhipu endpoint and returned HTTP 401 with zero billed tokens. That failed smoke
is retained under `runs/authenticated_smoke/zhipu_glm/`; it is an execution
configuration error, not model evidence.

Protocol v1.3 makes the serving source explicit. Qwen, GLM, and Kimi are three
model IDs served by one Alibaba Cloud platform. They are cross-model checks, not
three independent-provider replications. DeepSeek is the only independently
operated model-developer API in the confirmatory plan.

## Serving-source decisions

### Main cell: Alibaba Cloud Qwen

- Freeze model ID `qwen3.7-plus-2026-05-26`, not the moving
  `qwen3.7-plus` alias.
- Freeze the user-verified Beijing compatible base URL:
  `https://dashscope.aliyuncs.com/compatible-mode/v1`.
- Disable thinking for the main study.
- Listed Beijing snapshot price below 256K input is CNY 2/M input and CNY 8/M
  output. The Alibaba Cloud usage console remains the billing authority.

Sources: [model card](https://help.aliyun.com/zh/model-studio/qwen3-7-plus),
[Function Calling](https://help.aliyun.com/zh/model-studio/qwen-function-calling),
[pricing](https://help.aliyun.com/zh/model-studio/model-pricing), and
[thinking-mode control](https://help.aliyun.com/zh/model-studio/deep-thinking).

### Same-platform cross-model cell: Alibaba Cloud GLM

- Alibaba Cloud Model Studio serves model ID `glm-5.2` through its
  OpenAI-compatible interface using `DASHSCOPE_API_KEY`.
- Freeze the same user-verified Beijing compatible base URL as Qwen.
- Set `reasoning_effort="none"`; Alibaba Cloud documents this as no reasoning.
- Alibaba Cloud lists CNY 8/M input and CNY 28/M output.
- Record the returned model ID, endpoint, serving source, and timestamp.
- Do not label this as a direct or official Zhipu API evaluation.

Sources: [Alibaba Cloud GLM interface and Function Calling](https://help.aliyun.com/en/model-studio/glm),
[Alibaba Cloud pricing](https://help.aliyun.com/en/model-studio/model-pricing),
and [Model Studio serving-source description](https://help.aliyun.com/zh/model-studio/what-is-model-studio).

### Same-platform cross-model cell: Alibaba Cloud Kimi

- Alibaba Cloud Model Studio serves exact model ID `kimi-k2.7-code` through
  the same frozen Beijing compatible base URL and `DASHSCOPE_API_KEY`.
- It supports multi-step tool use but is coding-oriented and thinking-only.
- For thinking-model multi-step tool calls, retain returned
  `reasoning_content` in the assistant history. The offline runner has a
  dedicated regression test for this wire requirement.
- Alibaba Cloud lists CNY 6.5/M input and CNY 27/M output; cap output at 1,024
  tokens.
- Report separately; never pool it with other model-endpoint cells, infer model
  architecture, or label it as a direct Moonshot API evaluation.

Sources: [Alibaba Cloud Kimi API and capability table](https://help.aliyun.com/zh/model-studio/kimi-api),
[Alibaba Cloud Kimi K2.7 Code model card](https://help.aliyun.com/zh/model-studio/kimi-k2-7-code),
and [Alibaba Cloud pricing](https://help.aliyun.com/en/model-studio/model-pricing).

### Independent-source replication: DeepSeek official API

- Model ID `deepseek-v4-pro` at `https://api.deepseek.com`.
- Tool calling and non-thinking mode are documented.
- Listed cache-miss price is USD 0.435/M input and USD 0.87/M output.
- The subset fits the current CNY 15 balance; the extra CNY 30 remains optional
  and is not automatically authorized.

Sources: [pricing/model IDs](https://api-docs.deepseek.com/quick_start/pricing),
[tool calls](https://api-docs.deepseek.com/guides/tool_calls), and
[thinking toggle](https://api-docs.deepseek.com/guides/thinking_mode).

### Prism decision

Prism is excluded from the confirmatory study. Extra aliases do not strengthen
the paired causal contrast enough to offset unverifiable serving identity and
endpoint drift. A future separately versioned exploratory study may use it.

## Request and cost design

- Qwen main plus C0 subset: at most 5,985 requests.
- Each six-template secondary model cell: at most 430 requests.
- Total: at most 7,275 requests and 3,060 episodes, below caps of 8,000 and
  3,200.
- No extra final-answer call is required after the environment reaches a
  terminal invariant or a condition-family turn ceiling.

At 1,200 input tokens/request and 200 non-thinking output tokens, estimates are
CNY 23.94 for Qwen and CNY 6.54 for Alibaba Cloud GLM. At 1,000 Kimi output
tokens/request, Alibaba Cloud Kimi is about CNY 15.0. DeepSeek is about USD
0.30. These are planning estimates, not bills; actual serving-platform usage is
the stopping authority.

## TMLR fit and cost

TMLR's official scope includes experimental studies of learning-system
behavior, applications revealing strengths and weaknesses, and formalization
of new tasks and assessment methods. Its criteria prioritize accurate evidence
and interest to some part of the audience rather than a new SOTA method. It
uses rolling, double-blind, open review; the FAQ targets about nine weeks
without a guarantee. TMLR charges authors no fees. Conference presentation is
optional through later Journal-to-Conference certification, not required for
publication.

Sources: [scope, review and no-fee policy](https://jmlr.org/tmlr/editorial-policies.html),
[acceptance criteria](https://jmlr.org/tmlr/acceptance-criteria.html), and
[FAQ](https://jmlr.org/tmlr/faq.html).

TMLR is not easy: a synthetic benchmark with one model would be narrow. The
three task families, full-state evaluator, same-platform cross-model checks,
one independent-source directional replication, failure taxonomy, and explicit
generalization limits are required. The design does not support a claim of
generalization across three independent providers.
