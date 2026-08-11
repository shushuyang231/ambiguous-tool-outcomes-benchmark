# GitHub and archival release plan

Status date: 2026-08-11

This record documents the completed public repository and archival release.

## Frozen release identity

- Author: Shengyao Sun
- ORCID: https://orcid.org/0009-0008-9175-8226
- GitHub owner: `shushuyang231`
- Public profile: https://github.com/shushuyang231 (HTTP 200 verified)
- Repository name: `ambiguous-tool-outcomes-benchmark`
- Public repository URL:
  `https://github.com/shushuyang231/ambiguous-tool-outcomes-benchmark`
- Repository status: **public; audited main branch and v0.1.0 release published**
- GitHub release: https://github.com/shushuyang231/ambiguous-tool-outcomes-benchmark/releases/tag/v0.1.0
- Zenodo version DOI: https://doi.org/10.5281/zenodo.21888869
- Zenodo concept DOI: https://doi.org/10.5281/zenodo.21888868
- Zenodo record status: **public; metadata and repository relation verified through the public API**

The public repository URL and version DOI have replaced their manuscript
placeholders.

## Public content boundary

Release the deterministic artifact candidate containing code, frozen schedules,
public prompts, simulator and scorer, tests, aggregate evidence, sanitized
outcome rows, hashes, and documentation. Do not publish raw model response
bodies, final-state payloads, model-input audit text, provider request IDs, API
keys, account data, or billing records.

The original software is MIT licensed. Original data, documentation, tables,
and figures are CC BY 4.0 licensed. Third-party Springer template files retain
their own notices.

The runnable public verification set contains only tests whose complete inputs
are redistributed. Internal authenticated-smoke and live-ledger tests are
excluded because their required raw provider records and request identifiers
are intentionally not public.

## Completed release record

1. Completed the final local release audit and inspected the exact public file set.
2. Re-authenticated GitHub CLI as `shushuyang231` without placing a token in a
   command, file, screenshot, or chat log.
3. Created the public GitHub repository after the author's explicit release
   authorization and pushed the audited artifact.
4. Created a free Zenodo account and linked the GitHub account. Official guidance:
   https://help.zenodo.org/docs/profile/linking-accounts/
5. Synced and enabled the repository in Zenodo before making the release.
   Official guidance:
   https://help.zenodo.org/docs/github/enable-repository/
6. Published GitHub release tag `v0.1.0`; Zenodo ingested it as record
   `21888869`. Official guidance:
   https://help.zenodo.org/docs/github/archive-software/github-upload/ and
   https://help.zenodo.org/docs/deposit/describe-records/reserve-doi/
7. Verified the public Zenodo API metadata: title, author, ORCID, affiliation,
   version `v0.1.0`, MIT license, and GitHub tag relation.
8. Replaced `[ARCHIVE_DOI]` in the manuscript with the version DOI.
9. Re-audit the manuscript and public main branch after that identifier
   substitution; do not rewrite the immutable `v0.1.0` tag.

Zenodo publication is irreversible for the published file set. A saved Zenodo
draft or reserved DOI is not a published record and must not be described as
publicly archived.
