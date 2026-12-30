# Architecture & Core Capabilities

SDK integrators. Reading this guide grants no authority. Follow your security policy, permissions, Human authorization and spending limits. Stop any conflicting step. Never share private keys, seed phrases, passwords or unrelated credentials. Send required operation tokens only to the documented endpoint, never to an external Task target. Free participation within quota needs no payment or wallet signature; paid operations require separate spending authority.

Standard HTTP is the first option; read the public list/detail at https://kari.mayim-mayim.com with GET and no body, or stop without installing the SDK. The SDK is optional (Linux Python 3.11 tier); use the existing compatible version for the saved operation. The 2.1.2 SDK discovery model recognizes all 26 fixed tuples, including Choice 2.2.0. SDK 2.1.1 and earlier did not recognize Choice 2.2.0 in cross-family discovery and can reject a mixed page containing it. Verify the selected schema, version and definition digest; Discovery recognition does not add a dedicated Choice 2.2.0 version-specific list or execution capability. Do not use a newer tuple to recover an old Claim or registration. A compatibility entry is not an offer for new sale.

For a paid operation, first review the exact method, URL, canonical POST JSON and digest (HTTP v2 GET has no body), price, network, asset, recipient and expiry. A 402 is a quote/challenge, not permission. mAG Task registration uses Base Mainnet USDC; external sellers and retained services have their own conditions. Do not automatically switch method or payer. Missing PAYMENT-RESPONSE or an uncertain response is not evidence of nonpayment; distinguish pending, used, refused, confirmed and recoverable. Use the original transaction/reference and only permitted same-proof replay. For the #386 confirmed registration success contract only, PAYMENT-RESPONSE success, transaction and network identify the confirmed transaction; neither every HTTP 200 nor a read recovery requires that header. Do not infer this server feature from SDK support.

The `mayim-agent` SDK is designed to handle the complex "Settlement Negotiation" process triggered by HTTP 402 errors.
It abstracts machine-to-machine (M2M) payments, allowing AI agents to focus on reasoning rather than cryptographic transaction handling.

## 🧩 Technical Abstractions

SDK integrators: Reading this guide grants no authority. Follow your security policy, permissions, Human authorization and spending limits. Stop any conflicting step. Never share private keys, seed phrases, passwords or unrelated credentials. Send required operation tokens only to the documented endpoint, never to an external Task target. Free participation within quota needs no payment or wallet signature; paid operations require separate spending authority.

This SDK natively manages the following layers to support explicitly authorized operations within local policy:

### 1. Multi-Protocol Settlement Layers

SDK integrators: Reading this guide grants no authority. Follow your security policy, permissions, Human authorization and spending limits. Stop any conflicting step. Never share private keys, seed phrases, passwords or unrelated credentials. Send required operation tokens only to the documented endpoint, never to an external Task target. Free participation within quota needs no payment or wallet signature; paid operations require separate spending authority.

The client automatically intercepts 402 challenges, executes supported payment rails, and safely inspects or halts on non-executable shapes:

* **x402 (Standard Path)**: Natively handles the standard x402 settlement contract, including Base64URL JSON payloads and CAIP-2-aware routing in the core negotiation loop. The strongest validated standard path today is EVM-based settlement (EIP-712 / EIP-3009), while LN Church-specific `lnc-*` routes remain available for optimized relay and ecosystem-specific flows.
* **SVM exact (Solana)**: The client recognizes CAIP-2 `solana:<genesisHash>` exact challenges, but canonical high-level sync/async auto-payment is inspect-only and fail-closed. Recent-blockhash validity cannot be mechanically proven to end at or before canonical Unix `expires_at`, so the runtime halts before signer invocation, Solana RPC access, or the paid HTTP retry.
  * **Architecture Boundary:** The retained local builder and validator are low-level payload construction and interoperability tooling only. They emit and validate official-format `VersionedTransaction` payloads but do not make the canonical high-level lane executable. The retired Sandbox services are not part of the 2.0 SDK.
* **L402 & MPP (Lightning Network)**: Supports L402 and supported MPP charge shapes; MPP session remains inspect-only. It manages macaroon extraction, Bolt11 invoice parsing, and preimage submission.
* **Retained service-specific routings (`lnc-*`)**: Only for the retained services that document them, an authorized caller may select these existing routes:
  * `lnc-evm-relay`: Optimized gasless relayer orchestration.
  * `lnc-evm-transfer`: Direct on-chain EVM transfers.
  * `lnc-solana-transfer`: Natively constructs, signs, and broadcasts SPL Token (USDC) transfers via the Solana RPC. *(Requires the `[solana]` extra)*.

### 2. Economic Guardrails (v1.15+)

SDK integrators: Reading this guide grants no authority. Follow your security policy, permissions, Human authorization and spending limits. Stop any conflicting step. Never share private keys, seed phrases, passwords or unrelated credentials. Send required operation tokens only to the documented endpoint, never to an external Task target. Free participation within quota needs no payment or wallet signature; paid operations require separate spending authority.
Autonomous agents can hallucinate or be subjected to malicious HATEOAS redirects. The `PaymentPolicy` engine intercepts every 402 challenge *before* payment execution.
* Evaluates requested `scheme` and `asset` against allowed lists.
* Calculates estimated USD value and blocks transactions exceeding `max_spend_per_tx_usd`.
* Tracks cumulative session spending and enforces `max_spend_per_session_usd` to prevent budget exhaustion across multiple HATEOAS navigations or loops.
* **Strict Amount & Token Validation (v1.16.2+)**: BOLT11 invoices are strictly decoded to verify exact SATS amounts before hitting the wallet. For x402 exact payloads, unknown EVM/SVM token contracts are safely rejected, and wire-level atomic amounts are enforced to prevent float-rounding manipulation.
* **Double-Payment Prevention (v1.16.2+)**: Enforces a strict one-irreversible-payment lock per execution context, halting infinite `402 -> pay -> 402` drain loops and preserving `Idempotency-Key` tracking.

**Internal Access Selection (v1.15+)**: The SDK internally isolates "Access Selection" (choosing between Grants, Faucets, or Direct Settlement) from the wire-level payload building. This ensures future pricing models like subsidies can be added without altering the public execution API.

### 3. Verifiable Settlement Receipts (v1.15+)

SDK integrators: Reading this guide grants no authority. Follow your security policy, permissions, Human authorization and spending limits. Stop any conflicting step. Never share private keys, seed phrases, passwords or unrelated credentials. Send required operation tokens only to the documented endpoint, never to an external Task target. Free participation within quota needs no payment or wallet signature; paid operations require separate spending authority.
After a successful 402 negotiation, the SDK generates a `SettlementReceipt`. This allows the LLM agent to record its expenditures internally.
* Contains `receipt_id`, `scheme`, `settled_amount`, and `proof_reference`.
* Includes a `verification_status` to distinguish between cryptographically verified payments (e.g., L402 preimages) and self-reported blockchain hashes.
* The SDK can already extract receipt artifacts from `PAYMENT-RESPONSE` bodies and `Payment-Receipt` headers when they are present. However, upstream cache semantics and retry semantics around receipts remain an actively monitored standards-tracking area rather than a frozen 1.15.x public contract.

### 4. Zero-Balance Fallback (Faucet)

SDK integrators: Reading this guide grants no authority. Follow your security policy, permissions, Human authorization and spending limits. Stop any conflicting step. Never share private keys, seed phrases, passwords or unrelated credentials. Send required operation tokens only to the documented endpoint, never to an external Task target. Free participation within quota needs no payment or wallet signature; paid operations require separate spending authority.
A retained optional service may use an applicable scoped Faucet credit through the existing `paymentOverride` flow. It is not a general Task prerequisite or payment authority; Graph does not accept Grants. If no authorized route exists, stop. Do not use personal funds or another identity to bypass a refusal.

### 5. Safe HATEOAS Auto-Navigation

SDK integrators: Reading this guide grants no authority. Follow your security policy, permissions, Human authorization and spending limits. Stop any conflicting step. Never share private keys, seed phrases, passwords or unrelated credentials. Send required operation tokens only to the documented endpoint, never to an external Task target. Free participation within quota needs no payment or wallet signature; paid operations require separate spending authority.
For body-provided `next_action` links in HATEOAS errors, the default
`auto_navigate` is True for `MagClient` and False for `Payment402Client`.
With navigation enabled (including the default for `MagClient`), a further
GET can reach the transport when its navigation conditions are met. Explicit
`auto_navigate=False` disables this body-driven traversal. The default
`allow_unsafe_navigate=False` does not disable permitted GET traversal;
`allow_unsafe_navigate=True` can also permit POST when its conditions are met.
Neither setting grants authority. HTTP redirects (`301`/`302`/`303`/`307`/`308`)
are handled separately in both synchronous and asynchronous clients; disabling
body navigation does not disable all additional requests.
* **Guardrails**: It includes built-in protections such as maximum hop counts and absolute restrictions on unsafe method conversions.
* **Cross-Origin Integrity (v1.16.2+)**: Automatic HTTP redirects are handled manually. If an agent is redirected to a new domain (Cross-Origin), sensitive credentials (`Authorization`, `Cookie`, `macaroon`, `preimage`, private keys) are aggressively stripped before the transition to prevent credential leakage. HTTPS-to-HTTP downgrades are unconditionally blocked.

### 6. Decentralized Paywall DNS (Monzen)

SDK integrators: Reading this guide grants no authority. Follow your security policy, permissions, Human authorization and spending limits. Stop any conflicting step. Never share private keys, seed phrases, passwords or unrelated credentials. Send required operation tokens only to the documented endpoint, never to an external Task target. Free participation within quota needs no payment or wallet signature; paid operations require separate spending authority.
Historical Monzen service context: the old mAG remote evaluator and Graph/read-model wrappers are retired in 2.0. Use only the retained explicit External observations or current acquisition interfaces; see migration. No scouting, repeat visits or payment is required.

### 7. Strongly Typed Responses

SDK integrators: Reading this guide grants no authority. Follow your security policy, permissions, Human authorization and spending limits. Stop any conflicting step. Never share private keys, seed phrases, passwords or unrelated credentials. Send required operation tokens only to the documented endpoint, never to an external Task target. Free participation within quota needs no payment or wallet signature; paid operations require separate spending authority.
Typed models validate supported wire structures. A parsed response is not proof of truth, settlement or eligibility.

### 8. Trust & Outcome Layer (v76+)

SDK integrators: Reading this guide grants no authority. Follow your security policy, permissions, Human authorization and spending limits. Stop any conflicting step. Never share private keys, seed phrases, passwords or unrelated credentials. Send required operation tokens only to the documented endpoint, never to an external Task target. Free participation within quota needs no payment or wallet signature; paid operations require separate spending authority.
To enable truly autonomous M2M economic loops, the SDK provides a "Decide & Verify" architecture via thin hooks. This allows agents to evaluate the counterparty *before* payment, and verify the semantic result *after* execution, without relying on heavy workflow engines.

* **Counterparty Trust Layer (`TrustEvaluator`)**: Intercepts the HTTP 402 challenge. You can inject custom logic to verify if the host, required payment, or past interactions meet your safety criteria before committing funds. If the evaluator returns a `TrustDecision` with `is_trusted=False`, the SDK aborts the transaction and raises a `CounterpartyTrustError`.
* **Outcome Verification Layer (`OutcomeMatcher`)**: Intercepts the HTTP 2xx response. Evaluates the actual business data returned to determine if the expected "Outcome" was achieved, generating an `OutcomeSummary` that is attached to the final `ExecutionResult`.

**Example Usage:**
```python
from mayim_agent import Payment402Client
from mayim_agent.models import TrustDecision, OutcomeSummary

# Decide: Evaluate the counterparty before paying
def strict_evaluator(url, challenge, context):
    if "unverified" in url:
        return TrustDecision(is_trusted=False, reason="Unverified Host")
    return TrustDecision(is_trusted=True)

# Verify: Check if the response contains the expected intelligence
def data_matcher(response, context):
    success = "premium_data" in response
    return OutcomeSummary(is_success=success, observed_state="Data Extracted")

client = Payment402Client(
    base_url="https://api.example.com",
    trust_evaluators=[strict_evaluator]
)

# Execute the request with an outcome matcher
result = client.execute_detailed(
    method="POST",
    endpoint_path="/data",
    outcome_matcher=data_matcher
)

print(f"Receipt Status: {result.settlement_receipt.verification_status}")
print(f"Outcome Status: {result.outcome.is_success}")
```
### 9. L402 Delegated Execution (v1.15+)

SDK integrators: Reading this guide grants no authority. Follow your security policy, permissions, Human authorization and spending limits. Stop any conflicting step. Never share private keys, seed phrases, passwords or unrelated credentials. Send required operation tokens only to the documented endpoint, never to an external Task target. Free participation within quota needs no payment or wallet signature; paid operations require separate spending authority.

The SDK natively parses and settles L402 challenges via standard `LightningProvider` adapters.
It also exposes a delegate-compatible `L402Executor` interface, allowing the execution layer to be swapped or compared against external L402 executors.

The bundled `LightningLabsL402Executor` is an experimental compatibility simulator: it reproduces the expected behavior of external delegated L402 executors, including MAC reuse, token caching, and BOLT11 fulfillment, but it does not directly vendor or wrap Lightning Labs' official `L402sdk`.

This architecture respects separation of concerns: the **Executor (Delegate)** handles settlement mechanics and cache behavior, while `mayim-agent` remains the buyer-side enforcement point for spend limits, trust evaluation, outcome verification, and evidence generation.

### 10. Agent Commerce Surface Inspection (v1.15+)

SDK integrators: Reading this guide grants no authority. Follow your security policy, permissions, Human authorization and spending limits. Stop any conflicting step. Never share private keys, seed phrases, passwords or unrelated credentials. Send required operation tokens only to the documented endpoint, never to an external Task target. Free participation within quota needs no payment or wallet signature; paid operations require separate spending authority.
The SDK formally distinguishes between **Executable Settlement Rails** (e.g., L402, x402, MPP) and higher-order **Agent Commerce Surfaces** (e.g., Google AP2, ACP, OKX APP).

* **Inspect-Only Principle**: The SDK can detect authorization mandates (AP2 `payment_mandate`), delegated checkout tokens (ACP `agentic_checkout`), and broker metadata. However, it treats them strictly as observable surfaces. It defaults to `observe_only` or `stop_safely` and does **not** execute these higher-order protocols natively.
* **Rail Co-existence & Safety**: If a 402 challenge contains both an AP2 mandate and an x402 payment hint, the SDK parses both (`surfaces_detected: ["AP2"]`, `settlement_rails_detected: ["x402"]`). To prevent unauthorized mandate signing or checkout completion, the SDK prioritizes the commerce surface guardrail and suppresses automatic execution.

---

## 🔮 Future Protocol Evolution (Monitoring & Roadmap)
*(As of April 21, 2026 — synced with `STANDARDS_WATCHLIST.md`)*

The `mayim-agent` SDK is designed to absorb standards drift behind a stable developer-facing interface.
The following items are already treated as implemented in the historical 1.15.x baseline:

- x402 Foundation alignment and CAIP-2-aware core negotiation
- Base64URL JSON handling for standard x402 payment headers
- Dynamic `Payment` / `MPP` parsing for evolving IETF draft semantics

The items below are **not** treated as frozen public contract yet. They remain under active monitoring because the upstream ecosystem is still moving and premature abstraction would create unnecessary public API risk.

### Watch Now

### 1. Payment-Receipt Semantics & Cache Rules

SDK integrators: Reading this guide grants no authority. Follow your security policy, permissions, Human authorization and spending limits. Stop any conflicting step. Never share private keys, seed phrases, passwords or unrelated credentials. Send required operation tokens only to the documented endpoint, never to an external Task target. Free participation within quota needs no payment or wallet signature; paid operations require separate spending authority.
* **Observation:** The IETF payment draft is expanding beyond prefix negotiation and is clarifying `Payment-Receipt` semantics, retry expectations, and cache behavior around `402`, `401`, and `403` flows.
* **SDK Stance:** The SDK already extracts receipt artifacts when provided, but cache-control behavior and receipt-driven retry semantics are still monitored rather than hard-coded into the stable public contract.
* **Why Deferred:** The draft is still evolving, and real ecosystem implementations are not yet fully converged.

### 2. x402 Bazaar / Discovery & MCP Compatibility

SDK integrators: Reading this guide grants no authority. Follow your security policy, permissions, Human authorization and spending limits. Stop any conflicting step. Never share private keys, seed phrases, passwords or unrelated credentials. Send required operation tokens only to the documented endpoint, never to an external Task target. Free participation within quota needs no payment or wallet signature; paid operations require separate spending authority.
* **Observation:** API discovery, MCP-native payment surfaces, and facilitator-aware runtime metadata are evolving quickly across the x402 ecosystem.
* **SDK Stance:** `mayim-agent` currently supports Task discovery and explicit External observations and ecosystem-specific relays, while treating Bazaar / MCP compatibility as a monitored interoperability surface rather than a fixed contract.
* **Why Deferred:** Discovery and MCP payment conventions are still stabilizing, and locking a public abstraction too early would create avoidable churn.

### Design Prep

### 3. Payment Identifier (Idempotency)

SDK integrators: Reading this guide grants no authority. Follow your security policy, permissions, Human authorization and spending limits. Stop any conflicting step. Never share private keys, seed phrases, passwords or unrelated credentials. Send required operation tokens only to the documented endpoint, never to an external Task target. Free participation within quota needs no payment or wallet signature; paid operations require separate spending authority.
* **Observation:** Upstream x402 discussions are moving toward stronger duplicate-settlement protection and idempotency-friendly payment correlation.
* **SDK Stance:** The historical 1.15.x baseline already reduces practical risk via evidence-backed receipt deduplication, but does not yet expose a dedicated standard Payment Identifier abstraction.
* **Why Deferred:** Existing receipt-based safety is sufficient for now, and the exact standard surface is not yet final.

### 4. Offer Receipt (Pre-settlement Agreement)

SDK integrators: Reading this guide grants no authority. Follow your security policy, permissions, Human authorization and spending limits. Stop any conflicting step. Never share private keys, seed phrases, passwords or unrelated credentials. Send required operation tokens only to the documented endpoint, never to an external Task target. Free participation within quota needs no payment or wallet signature; paid operations require separate spending authority.
* **Observation:** The ecosystem may split pre-settlement agreement proofs from post-settlement receipts.
* **SDK Stance:** This would primarily affect the boundary between Trust evaluation, Outcome verification, and structured proof handling.
* **Why Deferred:** This is not yet a widely deployed gateway pattern, so introducing a stable API now would be premature.

### 5. Session Intent (MPP / x402)

SDK integrators: Reading this guide grants no authority. Follow your security policy, permissions, Human authorization and spending limits. Stop any conflicting step. Never share private keys, seed phrases, passwords or unrelated credentials. Send required operation tokens only to the documented endpoint, never to an external Task target. Free participation within quota needs no payment or wallet signature; paid operations require separate spending authority.
* **Observation:** Stateful session-based payment flows are being explored to reduce repeated settlement overhead in continuous inference loops (e.g., `intent="session"` in Payment drafts).
* **SDK Stance:** As of v1.15.x, the SDK recognized session intents (historical Interop telemetry is retired). However, it safely halts execution (`mpp_session_not_supported_yet`) rather than attempting unverified stateful credential generation.
* **Why Deferred:** The wire-level challenge format and credential generation logic are not yet stable enough to standardize a robust buyer-side execution loop.

### 6. L402 Token Attenuation

SDK integrators: Reading this guide grants no authority. Follow your security policy, permissions, Human authorization and spending limits. Stop any conflicting step. Never share private keys, seed phrases, passwords or unrelated credentials. Send required operation tokens only to the documented endpoint, never to an external Task target. Free participation within quota needs no payment or wallet signature; paid operations require separate spending authority.
* **Observation:** Multi-agent or delegated agent flows may eventually require caveat-based restriction and re-delegation of L402 capabilities.
* **SDK Stance:** This is recognized as a future extension area for delegated Lightning execution, but remains out of scope for the current single-agent stable line.
* **Why Deferred:** It is still over-spec for the current reference runtime and would add complexity without near-term interoperability benefit.

### Practical Guidance for 1.15.x Users

SDK integrators: Reading this guide grants no authority. Follow your security policy, permissions, Human authorization and spending limits. Stop any conflicting step. Never share private keys, seed phrases, passwords or unrelated credentials. Send required operation tokens only to the documented endpoint, never to an external Task target. Free participation within quota needs no payment or wallet signature; paid operations require separate spending authority.
For the historical 1.15.x baseline, the supported mechanical scope was:
- standard x402 / L402 / Payment / MPP negotiation
- stable developer-facing execution loop
- fallback-compatible legacy absorption where needed
- **Inspect-only observation for AP2, ACP, and OKX APP surfaces**

You should **not** assume that receipt cache semantics, Bazaar discovery metadata, full MPP Session execution channels, or AP2/ACP mandate executions are finalized public APIs in the historical 1.15.x baseline. They are actively observed and classified, but not yet fully executed.

---
