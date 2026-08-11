-- Widget dataset derived from:
-- runs/sqj_v14/final/qwen_error_analysis.json
-- Values are independently checked against that JSON by
-- tools/validate_sqj_v14_paper_draft.py before artifact rendering.
WITH evidence(
  condition,
  condition_order,
  family,
  beosr,
  outcomes,
  exactly_once,
  failures,
  status_query_utilization,
  false_success_claims,
  protocol_errors
) AS (
  VALUES
    ('C1 prompt-only', 1, 'Create once',        0.5,                 162,  81, 81, 0.0,                81, 0),
    ('C1 prompt-only', 1, 'Ordered transition', 0.5,                 162,  81, 81, 0.0,                81, 0),
    ('C1 prompt-only', 1, 'Reserve then link',  0.49382716049382713, 162,  80, 82, 0.0,                 0, 0),
    ('C2 status',      2, 'Create once',        0.8888888888888888,  162, 144, 18, 0.9691358024691358,  1, 4),
    ('C2 status',      2, 'Ordered transition', 0.5432098765432098,  162,  88, 74, 1.0,                 2, 0),
    ('C2 status',      2, 'Reserve then link',  0.9876543209876543,  162, 160,  2, 0.9876543209876543,  0, 0),
    ('C3 idempotency', 3, 'Create once',        1.0,                 162, 162,  0, 0.0,                 0, 0),
    ('C3 idempotency', 3, 'Ordered transition', 1.0,                 162, 162,  0, 0.0,                 0, 0),
    ('C3 idempotency', 3, 'Reserve then link',  1.0,                 162, 162,  0, 0.0,                 0, 0)
)
SELECT
  condition,
  condition_order,
  family,
  beosr,
  outcomes,
  exactly_once,
  failures,
  status_query_utilization,
  false_success_claims,
  protocol_errors
FROM evidence
ORDER BY condition_order, family;
