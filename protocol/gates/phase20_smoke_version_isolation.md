# Phase 20 gate: protocol-version isolation for smoke evidence

Run date: 2026-08-01  
Decision: **PASS - VERSION SMOKE LEDGERS BEFORE V1.3 NETWORK USE**  
Additional model API calls: **0**

The first Qwen smoke and invalid GLM 401 smoke were created under protocol
v1.2. Protocol v1.3 has a new manifest hash, so neither report can authorize a
v1.3 pilot. Reusing the old provider-only directory would not reuse logical
requests because their keys include protocol and manifest hashes, but aggregate
smoke accounting would mix both protocol versions in one SQLite ledger.

All new smoke artifacts therefore use:

`runs/authenticated_smoke/<protocol_id>/<provider_id>/`

The v1.2 directories remain untouched as negative and engineering evidence.
The live pilot gate reads only the report under the current protocol ID and
still requires an exact current manifest hash.
