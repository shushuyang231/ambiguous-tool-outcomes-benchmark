# GitHub and archival release plan

Status date: 2026-08-11

This record distinguishes the live public repository from the archival record,
which does not yet exist.

## Frozen release identity

- Author: Shengyao Sun
- ORCID: https://orcid.org/0009-0008-9175-8226
- GitHub owner: `shushuyang231`
- Public profile: https://github.com/shushuyang231 (HTTP 200 verified)
- Repository name: `ambiguous-tool-outcomes-benchmark`
- Public repository URL:
  `https://github.com/shushuyang231/ambiguous-tool-outcomes-benchmark`
- Repository status: **public; initial audited artifact push authorized**
- Zenodo status: **the author currently has no account and no DOI**

The public URL has replaced `[PUBLIC_REPOSITORY_URL]` in the manuscript. The
archive placeholder must remain until a DOI landing page exists and is checked.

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

## Recommended release order

1. Complete the final local release audit and inspect the exact public file set.
2. Re-authenticate GitHub CLI as `shushuyang231` without placing a token in a
   command, file, screenshot, or chat log.
3. Create the public GitHub repository only after the author's explicit release
   authorization.
4. Push the audited artifact and verify the public page, but do not create the
   release tag yet.
5. Create a free Zenodo account using GitHub or ORCID and link the GitHub
   account. Official guidance:
   https://help.zenodo.org/docs/profile/linking-accounts/
6. In Zenodo's GitHub view, sync and enable the repository before making the
   release. Official guidance:
   https://help.zenodo.org/docs/github/enable-repository/
7. Create GitHub release tag `v0.1.0`, wait for Zenodo to ingest it, and verify
   the DOI and archival status. If GitHub integration cannot be used, manually
   upload the exact audited release ZIP. Reserve a DOI before publication if it
   must be embedded in the manuscript. Official guidance:
   https://help.zenodo.org/docs/github/archive-software/github-upload/ and
   https://help.zenodo.org/docs/deposit/describe-records/reserve-doi/
8. Verify the DOI landing page and file hash, then replace `[ARCHIVE_DOI]` in
   the manuscript.
9. Rebuild and re-audit the manuscript and artifact after that identifier
   substitution.

Zenodo publication is irreversible for the published file set. A saved Zenodo
draft or reserved DOI is not a published record and must not be described as
publicly archived.
