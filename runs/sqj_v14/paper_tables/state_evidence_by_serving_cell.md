# State-safety evidence by serving cell

Cells are shown separately. The table is descriptive and must not be
used for pooled inference or a provider ranking.

| Serving cell | Role | Pairs | C1 | C2 | C3 | State delta | Joint delta | Protocol errors/outcomes |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Alibaba Cloud qwen-plus | main_confirmatory_matrix | 756 | 0.4979 | 0.8066 | 1.0000 | +0.4053 | +0.4033 | 6/1512 |
| Alibaba Cloud GLM | same_platform_cross_model_directional_replication | 36 | 0.5000 | 0.9167 | 1.0000 | +0.4583 | +0.0625 | 42/72 |
| DeepSeek official API | independent_source_directional_replication | 36 | 0.4583 | 0.7917 | 1.0000 | +0.4375 | +0.0000 | 33/72 |
| Token Rhythm gateway | aggregator_served_exploratory_directional_replication | 36 | 0.5000 | 0.7083 | 1.0000 | +0.3542 | +0.3333 | 1/72 |
| SJTU Zhiyuan No. 1 minimax-m2.7 | post_main_institutional_secondary_replication | 36 | 0.5000 | 0.8333 | 1.0000 | +0.4167 | -0.1667 | 64/72 |
| SJTU Zhiyuan No. 1 qwen3.6-27b | post_main_institutional_secondary_replication | 36 | 0.5000 | 0.8750 | 1.0000 | +0.4375 | +0.4583 | 3/72 |

Protocol-error counts are secondary and overlap state outcomes; they
must not be subtracted from BEOSR unless the joint metric is explicitly used.
The 36-pair cells are bounded replications, not equally powered model comparisons.
The two SJTU cells were frozen after the main study and are secondary, non-confirmatory evidence.

## Provenance limits

- **Alibaba Cloud qwen-plus / qwen-plus:** recorded endpoint-returned alias; not a weight-level provenance claim
- **Alibaba Cloud GLM / glm-5.2:** Alibaba Cloud-served exact model ID; not a direct Zhipu API claim
- **DeepSeek official API / deepseek-v4-pro:** authenticated official endpoint and exact returned model ID
- **Token Rhythm gateway / minimax-m2.7:** The retained directory and returned ID prove only an account-visible aggregator-served ID, not official MiniMax weights or an official MiniMax endpoint.
- **SJTU Zhiyuan No. 1 minimax-m2.7 / minimax-m2.7:** Shanghai Jiao Tong University-operated self-deployed service and exact returned ID; no upstream weight-level identity or hardware-effect claim
- **SJTU Zhiyuan No. 1 qwen3.6-27b / qwen3.6-27b:** Shanghai Jiao Tong University-operated self-deployed service and exact returned ID; no upstream weight-level identity or hardware-effect claim
