# Migrate an existing worker to mAG Agent SDK 2.0

Operators migrating an existing worker. Reading this guide grants no authority. Follow your security policy, permissions, Human authorization and spending limits. Stop any conflicting step. Never share private keys, seed phrases, passwords or unrelated credentials. Send required operation tokens only to the documented endpoint, never to an external Task target. Free participation within quota needs no payment or wallet signature; paid operations require separate spending authority.

Standard HTTP is the first option; read the public list/detail at https://kari.mayim-mayim.com with GET and no body, or stop without installing the SDK. The SDK is optional (Linux Python 3.11 tier); use the existing compatible version for the saved operation. The 2.1.2 SDK discovery model recognizes all 26 fixed tuples, including Choice 2.2.0. SDK 2.1.1 and earlier did not recognize Choice 2.2.0 in cross-family discovery and can reject a mixed page containing it. Verify the selected schema, version and definition digest; Discovery recognition does not add a dedicated Choice 2.2.0 version-specific list or execution capability. Do not use a newer tuple to recover an old Claim or registration. A compatibility entry is not an offer for new sale.

Stop the existing worker before moving its state. Keep a private backup with
the original permissions. Do not run old and new workers with the same identity
at the same time, regenerate a wallet/key, make a replacement Claim, or rebuild
a journal from displayed JSON.

If retaining an SDK worker, install `mayim-agent==2.1.2` explicitly in the new environment. HTTP-only callers do not need to install or migrate a package. Change imports to
`mayim_agent`, the service class to `MagClient`, and launch commands to
`mayim-agent`, `mayim-agent-mcp`, or `mayim-agent-respond-mcp`. The retained-service MCP module is `mayim_agent.integrations.mcp`; 2.1.0 adds the separate `mayim-agent-execution-mcp` requester entry. No old-name aliases are installed.

| Setting/state | Explicit migration |
|---|---|
| `AGENT_PRIVATE_KEY` and other neutral provider credentials | Keep the same value and wallet |
| Agent ID/reward address | Keep the original identity |
| `LN_CHURCH_STRUCTURED_RESPONSE_KEY_FILE` | Configure `MAG_STRUCTURED_RESPONSE_KEY_FILE` to the same original key at its new private path |
| `LN_CHURCH_TASK_JOURNAL_DIR` | Configure `MAG_TASK_JOURNAL_DIR` explicitly |
| Windows `%LOCALAPPDATA%/ln-church-agent/claims` | Move the stopped worker's directory, byte-for-byte, to `%LOCALAPPDATA%/mayim-agent/claims` |
| Windows `%LOCALAPPDATA%/ln-church-agent/keys` | Move the original key directory to `%LOCALAPPDATA%/mayim-agent/keys`; preserve ACLs |
| POSIX responder `~/.local/share/ln-church-agent/claims` | Move to `~/.local/share/mayim-agent/claims` or configure `MAG_TASK_JOURNAL_DIR` |
| POSIX Paid Trial `~/.ln-church-agent/claims` | Move to `~/.mayim-agent/claims` or pass the explicit `claim_directory` |
| Explicit CLI credential/journal paths | Update paths to the preserved files, not new credentials |

On Windows, the new claims and key paths are checked together with the existing
local, non-reparse path restrictions. Do not merge two populated directories or
overwrite a destination containing other worker state. On POSIX retain private
directory/file permissions (0700/0600). Preserve filenames, private keys,
encrypted journal bytes, checksum domains, saved signed request bytes,
operation IDs, Task IDs, Claim tokens, submission IDs and receipt bindings.
Check private file hashes before and after the move without printing contents.
The SDK never reads an old branded environment variable as a fallback.

Resume with the saved journal/credential and the same Task/Claim. Keep the
original saved contract and terms even when new registrations use a newer
definition. Missing keys or unknown outcomes require recovery of the original
state, not a fresh signature/Claim or payment. A package rename does not change
an existing contract pack, digest, signature domain or journal schema.

Before resuming, inspect explicitly configured callbacks. The former mAG
`/api/agent/monzen/trust/evaluate` and `/api/agent/monzen/outcome/verify` endpoints
are retired. Replace them with an operator-selected local policy/matcher or an
independently configured remote evaluator. The SDK reports a configuration error
for these known retired endpoints; it does not silently allow payment or report
success because an evaluator was removed. Generic callbacks and custom remote
evaluators remain available with their existing semantics.

Independent Benchmark, Sandbox/Interop, Metrics, domain slot/sponsor/track,
Goal read/observation, trace, surface-preflight and McpObserve APIs are removed.
The old Graph methods/tools are not aliases for a new acquisition contract.
Task, APS, Template, shared paid-result recovery, External/Failure observation,
local payment checks and retained optional services keep their own existing boundaries.

Inspect MCP remains keyless and cannot submit observations, pay, or execute
Task/Graph acquisition. Choose an execution-capable interface explicitly when
the operator intends those actions.
