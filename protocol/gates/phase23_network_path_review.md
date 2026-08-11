# Phase 23 gate: pilot network-path review

Review date: 2026-08-01  
Decision: **NO VISIBLE TUN ROUTE — RETAIN FAILURES AND RESUME FROZEN SCHEDULE**  
Model API calls used by this review: **0**

## Trigger

The Qwen pilot recorded two post-transmission `RemoteDisconnected` events
among 41 stored HTTP attempts. Both are permanently retained as
infrastructure failures. No failed logical request is retried or regenerated.

## Zero-network diagnostic

The user's normal PowerShell session reported:

- no `HTTP_PROXY`, `HTTPS_PROXY`, or `ALL_PROXY` process variable;
- Windows Internet proxy enabled;
- default IPv4 route on the physical `WLAN` adapter;
- no active TUN/TAP/VPN-like adapter candidate;
- a running process named `aTrustXtunnel`.

The frozen Python transport uses `http.client.HTTPSConnection` directly and
does not read Windows Internet/WinINET proxy settings. A process name without a
tunnel adapter or route is not evidence that the DashScope connection traversed
that process. A lower-level packet filter cannot be excluded, and the ledger
does not identify which peer or middlebox sent the TCP close.

## Execution decision

Do not toggle the user's network configuration merely to seek a better result.
Resume the unchanged frozen schedule from endpoint order 12. All existing
successes and infrastructure failures remain in the pilot denominator. The
precommitted transport-failure ceiling remains 0.10 across 180 pilot pairs; it
is neither relaxed nor evaluated from the incomplete prefix.

This review changes no prompt, model, provider, schedule, runtime, estimator,
metric, threshold, or stopping rule.
