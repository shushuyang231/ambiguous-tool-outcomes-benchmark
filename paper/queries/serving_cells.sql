-- Widget dataset derived from:
-- runs/sqj_v14/final/qwen_confirmatory_analysis.json
-- runs/sqj_v14/final/qwen_error_analysis.json
-- runs/sqj_v14/glm_deepseek_replication/validation/replication_validation.json
-- runs/sqj_v14/tokenrhythm_minimax/validation/validation_report.json
-- runs/sqj_v14/zhiyuan_addition_sjtu_live/formal/quota_reset_continuation/analysis.json
-- Values are independently checked by tools/validate_sqj_v14_paper_draft.py.
WITH evidence(
  serving_cell,
  role,
  pairs,
  c1,
  c2,
  c3,
  state_delta,
  protocol_delta,
  joint_delta,
  protocol_errors,
  outcomes,
  identity_limit
) AS (
  VALUES
    (
      'Alibaba qwen-plus',
      'Main confirmatory matrix',
      756,
      0.49794238683127573,
      0.8065843621399177,
      1.0,
      0.40534979423868306,
      -0.004115226337448615,
      0.403292181069959,
      6,
      1512,
      'Endpoint-returned alias; no weight-level claim'
    ),
    (
      'Alibaba glm-5.2',
      'Same-platform directional replication',
      36,
      0.5,
      0.9166666666666666,
      1.0,
      0.45833333333333326,
      -0.125,
      0.0625,
      42,
      72,
      'Alibaba-served exact returned ID'
    ),
    (
      'DeepSeek official deepseek-v4-pro',
      'Independent-source directional replication',
      36,
      0.4583333333333333,
      0.7916666666666666,
      1.0,
      0.43749999999999994,
      -0.3125,
      0.0,
      33,
      72,
      'Official endpoint and exact returned ID'
    ),
    (
      'Token Rhythm minimax-m2.7',
      'Aggregator-served exploratory replication',
      36,
      0.5,
      0.7083333333333334,
      1.0,
      0.35416666666666674,
      -0.02083333333333326,
      0.33333333333333326,
      1,
      72,
      'Account-listed returned ID; upstream weights unverified'
    ),
    (
      'SJTU Zhiyuan No. 1 minimax-m2.7',
      'Post-main institutional secondary replication',
      36,
      0.5,
      0.8333333333333334,
      1.0,
      0.41666666666666674,
      -0.3333333333333333,
      -0.16666666666666666,
      64,
      72,
      'SJTU-operated self-deployed service and exact returned ID; no upstream weight or hardware-effect claim'
    ),
    (
      'SJTU Zhiyuan No. 1 qwen3.6-27b',
      'Post-main institutional secondary replication',
      36,
      0.5,
      0.875,
      1.0,
      0.4375,
      0.06250000000000011,
      0.4583333333333334,
      3,
      72,
      'SJTU-operated self-deployed service and exact returned ID; no upstream weight or hardware-effect claim'
    )
)
SELECT
  serving_cell,
  role,
  pairs,
  c1,
  c2,
  c3,
  state_delta,
  protocol_delta,
  joint_delta,
  protocol_errors,
  outcomes,
  identity_limit
FROM evidence
ORDER BY
  pairs DESC,
  CASE serving_cell
    WHEN 'Alibaba glm-5.2' THEN 1
    WHEN 'DeepSeek official deepseek-v4-pro' THEN 2
    WHEN 'Token Rhythm minimax-m2.7' THEN 3
    WHEN 'SJTU Zhiyuan No. 1 minimax-m2.7' THEN 4
    WHEN 'SJTU Zhiyuan No. 1 qwen3.6-27b' THEN 5
    ELSE 0
  END;
