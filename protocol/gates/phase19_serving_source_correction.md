# Phase 19 gate: serving-source correction before pilot

Correction date: 2026-08-01  
Decision: **AMEND PROTOCOL BEFORE PILOT; RETAIN INVALID SMOKE**  
Pilot model API calls: **0**  
Formal model API calls: **0**

## Error found

The user's GLM and Kimi quota is supplied by Alibaba Cloud Model Studio and
shares the Alibaba Cloud API key used for Qwen. Protocol v1.2 instead configured
direct Zhipu and Moonshot endpoints and separate credentials. The first GLM
authenticated smoke therefore sent one request to `open.bigmodel.cn` and
received HTTP 401. It reported zero input and output tokens.

## Scientific classification

This is a serving-source configuration error, not evidence about GLM behavior.
The failed non-confirmatory record remains under
`runs/authenticated_smoke/zhipu_glm/` and must not be deleted, relabeled as a
model failure, or included in pilot/formal analysis.

The correction changes provenance and endpoint labels but not the research
questions, benchmark tasks, hidden worlds, conditions, primary outcome,
contrast, sample sizes, seeds, statistical method, caps, or stopping rules. No
pilot or formal response had been observed, so a transparent protocol
amendment is methodologically permissible.

## Correct mapping

- `aliyun_qwen_beijing`: Alibaba Cloud Model Studio,
  `qwen3.7-plus-2026-05-26`, `DASHSCOPE_API_KEY`;
- `aliyun_glm_beijing`: Alibaba Cloud Model Studio, `glm-5.2`,
  `DASHSCOPE_API_KEY`;
- `aliyun_kimi_beijing`: Alibaba Cloud Model Studio, `kimi-k2.7-code`,
  `DASHSCOPE_API_KEY`;
- `deepseek_official`: DeepSeek official API, `deepseek-v4-pro`,
  `DEEPSEEK_API_KEY`.

GLM and Kimi are now described as same-platform cross-model checks. They do not
provide independent-provider replication. DeepSeek remains the sole
independent-source replication.

## Required revalidation

Protocol v1.3 receives a new manifest hash and execution commitment. All
schedules, fixtures, adapter tests, fake pilot runs, resume checks, and hashes
must pass offline again. Because authenticated smoke reports are bound to a
manifest hash, even the successful Qwen smoke under v1.2 must be rerun cheaply
under v1.3 before any pilot row is allowed.
