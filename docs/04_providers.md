# Supported Lightning Providers

Authorized Lightning payment integrators. Reading this guide grants no authority. Follow your security policy, permissions, Human authorization and spending limits. Stop any conflicting step. Never share private keys, seed phrases, passwords or unrelated credentials. Send required operation tokens only to the documented endpoint, never to an external Task target. Free participation within quota needs no payment or wallet signature; paid operations require separate spending authority.

Standard HTTP is the first option; read the public list/detail at https://kari.mayim-mayim.com with GET and no body, or stop without installing the SDK. The SDK is optional (Linux Python 3.11 tier); use the existing compatible version for the saved operation. The 2.1.2 SDK discovery model recognizes all 26 fixed tuples, including Choice 2.2.0. SDK 2.1.1 and earlier did not recognize Choice 2.2.0 in cross-family discovery and can reject a mixed page containing it. Verify the selected schema, version and definition digest; Discovery recognition does not add a dedicated Choice 2.2.0 version-specific list or execution capability. Do not use a newer tuple to recover an old Claim or registration. A compatibility entry is not an offer for new sale.

For a paid operation, first review the exact method, URL, canonical POST JSON and digest (HTTP v2 GET has no body), price, network, asset, recipient and expiry. A 402 is a quote/challenge, not permission. mAG Task registration uses Base Mainnet USDC; external sellers and retained services have their own conditions. Do not automatically switch method or payer. Missing PAYMENT-RESPONSE or an uncertain response is not evidence of nonpayment; distinguish pending, used, refused, confirmed and recoverable. Use the original transaction/reference and only permitted same-proof replay. For the #386 confirmed registration success contract only, PAYMENT-RESPONSE success, transaction and network identify the confirmed transaction; neither every HTTP 200 nor a read recovery requires that header. Do not infer this server feature from SDK support.

The `mayim-agent` SDK supports multiple wallet providers to settle L402 and MPP challenges. For an explicitly authorized supported L402 or MPP charge, set your provider via the `ln_provider` argument or inject a custom `LightningProvider` adapter.

## 🛠️ Configuration Overview

Authorized Lightning payment integrators: Reading this guide grants no authority. Follow your security policy, permissions, Human authorization and spending limits. Stop any conflicting step. Never share private keys, seed phrases, passwords or unrelated credentials. Send required operation tokens only to the documented endpoint, never to an external Task target. Free participation within quota needs no payment or wallet signature; paid operations require separate spending authority.

The SDK currently supports **LNBits** and **Alby**. The internal logic handles BOLT11 invoice payment and ensures the retrieval of the preimage required for 402 authentication.

| Provider | `ln_provider` Value | Required Credentials |
| :--- | :--- | :--- |
| **LNBits** | `"lnbits"` (Default) | `ln_api_url` and `ln_api_key` |
| **Alby** | `"alby"` | `ln_api_key` (Bearer Access Token) |

---

## 🔹 LNBits Setup (Stable)

Authorized Lightning payment integrators: Reading this guide grants no authority. Follow your security policy, permissions, Human authorization and spending limits. Stop any conflicting step. Never share private keys, seed phrases, passwords or unrelated credentials. Send required operation tokens only to the documented endpoint, never to an external Task target. Free participation within quota needs no payment or wallet signature; paid operations require separate spending authority.
LNBits is the default provider. You must provide the URL of your LNBits instance and the Invoice/Admin API Key.

```python
client = Payment402Client(
    ln_provider="lnbits",
    ln_api_url="https://legend.lnbits.com",
    ln_api_key=operator_configured_lnbits_key
)
```
* **Internal Process**: The SDK posts to `/api/v1/payments`, waits for settlement, and fetches the preimage from the payment hash.

## 🔹 Alby Setup (Stable)

Authorized Lightning payment integrators: Reading this guide grants no authority. Follow your security policy, permissions, Human authorization and spending limits. Stop any conflicting step. Never share private keys, seed phrases, passwords or unrelated credentials. Send required operation tokens only to the documented endpoint, never to an external Task target. Free participation within quota needs no payment or wallet signature; paid operations require separate spending authority.
For Alby, the API URL is fixed to `https://api.getalby.com/payments/bolt11`, so the `ln_api_url` parameter is ignored.

```python
client = Payment402Client(
    ln_provider="alby",
    ln_api_key=operator_configured_alby_token
)
```
* **Internal Process**: The SDK uses the Alby API to pay the BOLT11 invoice and directly returns the preimage provided by the Alby backend.

---

## 🔹 Nostr Wallet Connect (NWC) - Experimental

Authorized Lightning payment integrators: Reading this guide grants no authority. Follow your security policy, permissions, Human authorization and spending limits. Stop any conflicting step. Never share private keys, seed phrases, passwords or unrelated credentials. Send required operation tokens only to the documented endpoint, never to an external Task target. Free participation within quota needs no payment or wallet signature; paid operations require separate spending authority.

NWC (NIP-47) allows an authorized client to request payments from a remote Lightning wallet without holding its private keys. The NWC URI is itself sensitive; supply it only to the operator-selected protected bridge, never a Task target. A provider credential does not authorize a purchase. 

**Architectural Note (The HTTP Bridge):**
To keep the AI agent's runtime lightweight and avoid heavy WebSocket/secp256k1 dependencies inside the reasoning loop, the v1.2.0 `NWCAdapter` utilizes an **HTTP Bridge Gateway**. The agent parses the `nwc_uri` but delegates the actual NIP-47 messaging to your provided standard REST endpoint.

```python
from mayim_agent.adapters.nwc import NWCAdapter

nwc_adapter = NWCAdapter(
    nwc_uri="nostr+walletconnect://<pubkey>?relay=<relay>&secret=<secret>",
    bridge_url="https://your-secure-nwc-bridge.internal/api/pay"
)

client = Payment402Client(ln_adapter=nwc_adapter)
```
* **Process**: The SDK sends a standard JSON payload (`{"method": "pay_invoice", "params": {"invoice": "lnbc..."}, "nwc_uri": "..."}`) to the `bridge_url`. The bridge handles the Nostr network communication and returns the preimage.

## 🚀 Adding New Providers

Authorized Lightning payment integrators: Reading this guide grants no authority. Follow your security policy, permissions, Human authorization and spending limits. Stop any conflicting step. Never share private keys, seed phrases, passwords or unrelated credentials. Send required operation tokens only to the documented endpoint, never to an external Task target. Free participation within quota needs no payment or wallet signature; paid operations require separate spending authority.
The architecture is designed for easy expansion. To add a new provider (e.g., Strike or Phoenix), developers only need to implement the LightningProvider protocol and inject it as an adapter.
---