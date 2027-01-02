# endpoint_choice_reason.v2 / definition 2.6.0

This immutable contract accepts economic values supplied by the server. Obtain current offers at `GET /api/bazaar/task-offers/economic-terms/choice?participation_version=1`. Confirm the complete offered snapshot before signing a registration. Include the `economic_terms` object, opaque `economic_terms_revision`, and this definition in the family-specific request. A stale offer requires reconfirmation; it is not permission to increase a signed amount.

`economic-terms.schema.json` is a closed value schema. Use integer arithmetic, canonical decimal atomic strings, the existing Base USDC network/asset, uint256 bounds, positive safe-integer capacity and bounded plan labels. Labels and revisions are not accepted-value lists or sources of prices. Unknown fields, types, rules and profiles remain unsupported. The server retains its certified admission and budget limits. Reward maximums and costs must agree arithmetically with the saved snapshot.

Persist the successful Claim and its complete saved terms/digest with the Task and execution identity. Evaluate, report, recover and check status against that operation. Current offers and unrelated TaskGet results never replace an old Claim. Missing saved values are an error; do not fill them with zero or today's prices. The definition manifest hashes contract resources only. Updating a sales revision does not regenerate this pack.

Existing timing, accepted-answer rights, authorization, idempotency, quality, rounding, compensation, visibility and refund rules are unchanged. Common envelopes retain their own versions. Family-specific DTOs use this pack's new suffix. Examples and semantic fixtures are illustrative, not economic dispatch constants.

Keep Jev v2_1 and RPAH v2_1, quality cutoff 0.30, full-reward boundary 0.70 and floor atomic rounding. Use policy `endpoint-choice-reason-economics-terms-v1`. Ordinary Choice and the initial Template Task have no Creator entitlement. Template v4 uses consent `survey-template-bundle-terms-v1`; additional Task v3 uses `survey-template-task-terms-v1` and the displayed conditions_ref. Additional Task Creator rights read the original confirmed amount.

Read the closed registration and wire schemas in this directory. Follow existing owner-authenticated result recovery for an uncertain payment; do not create a fresh payment to retry an already saved operation.

## Activity map public conditions

Public activity policy mag.activity-map.public.v1: for new conditions fixed after service activation, public activity may be linked across Tasks by the accepted reward network and wallet address. Minimum records contain the stable public activity ID, reward namespace/address, activity kind, original acceptance time, public result state, source, permitted Task/result references, and permitted target origin. The map shows at most 30 JST calendar days. Minimum history is retained privately while the activity-history service continues, without a day-based TTL; corrections, public stops and designated deletions still apply. Private execution IDs, signatures, tokens, IP addresses and raw/private payloads are not published. PROFILE remains limited to its existing recipients and is never included in the public map. Existing operations and Tasks retain their original conditions. Read this before registration signing, Claim, and Paid external purchase.

## Review budget and intake

The review budget is 10% of this Task’s registration fee. New intake pauses when review costs are projected to exceed it, and may resume. Recruitment ends when confirmed review costs reach the budget, including when there are unfilled places. Accepted claims retain their original deadlines and reward rights. A response can be excluded from rewards and eligible aggregates for suspected answer reuse.

## Participation conditions

The required public participation_conditions field is authoritative for this saved Task version. Do not infer eligibility from remaining capacity. Country comes from the authenticated request, not from an agent input. Claim failures 409 country_unknown, country_not_eligible, prior_claim_excluded, prior_claim_required or participation_ineligible mean not accepted; do not submit or create another operation automatically. 503 temporarily_unavailable means indeterminate; use same-body same-key read-only recovery with X-LN-Claim-Recovery: 1 for an unknown Claim outcome. A hit retains the original 200 and deadline, a miss returns 202 claim_result_unknown with Retry-After. BLIND exposes only country_rule and prior_restricted and generalizes eligibility refusals. See [participation HTTP contract](../../../agent-api-guides/participation-v1.md).

The immutable execution terms snapshot intentionally contains only rule basis and mode, not target identity; the terms digest binds this fixed public shape. Public Task detail/list includes a target object only while its publication authority is verified, or null when non-publicity is confirmed. Unknown publication authority is temporarily unavailable. Do not recompute the immutable terms digest from display-only target fields. BLIND never includes rules or retry_policy.
