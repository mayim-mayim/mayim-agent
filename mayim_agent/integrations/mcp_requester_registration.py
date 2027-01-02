"""Local requester tools. All registration and proof work stays in the SDK."""
from __future__ import annotations

import json
import os
import threading
import time
from typing import Any, Dict, Literal, Optional

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from ..crypto.evm import LocalKeyAdapter
from ..requester_registration import RequesterRegistrationClient
from ..requester_registration_contract import RequesterRegistrationError, wire

OperationKind = Literal["template_new", "template_add", "aps_new", "aps_add"]
ResourceKind = Literal["order", "study", "profile_task"]


class _LocalExecution:
    """Host configuration is process-local and cannot be installed by a tool."""

    def __init__(self):
        self._signer = None
        self._mandate = None
        self._authorized_handle = None
        self._lock = threading.Lock()
        self._load_wallet()
        self._load_mandate()

    def _load_wallet(self):
        private_key = os.environ.get("MAG_REQUESTER_PRIVATE_KEY")
        if private_key:
            try:
                self._signer = LocalKeyAdapter(private_key)
            except Exception:
                pass

    def _load_mandate(self):
        raw = os.environ.get("MAG_REQUESTER_MANDATE")
        if raw:
            try:
                value = json.loads(raw)
                if type(value) is dict and set(value) == {
                    "operation_kind", "payer", "chain_id", "currency", "pay_to",
                    "input_digest", "conditions_digest", "total_atomic", "expires_at",
                }:
                    self._mandate = value
            except Exception:
                pass

    def signer(self):
        return self._signer

    def authorize(self, handle, terms):
        with self._lock:
            config = self._mandate
            if (config is None or type(config["expires_at"]) is not int or time.time() >= config["expires_at"]
                    or self._authorized_handle not in (None, handle)):
                return False
            actual = {key: terms[key] for key in (
                "operation_kind", "payer", "chain_id", "currency", "pay_to", "conditions_digest", "total_atomic")}
            actual["input_digest"] = wire.digest(terms["input"])
            expected = {key: config[key] for key in actual}
            if wire.canonical_bytes(actual) != wire.canonical_bytes(expected):
                return False
            self._authorized_handle = handle
            return True


def _tool(action):
    """Return only fixed SDK error codes and the nonsecret recovery reference."""
    try:
        return action()
    except RequesterRegistrationError as exc:
        result = {"error_code": exc.code}
        if exc.operation_ref is not None:
            result["operation_ref"] = exc.operation_ref
        if exc.status_code is not None:
            result["status_code"] = exc.status_code
        return result
    except Exception:
        return {"error_code": "REQUEST_INVALID"}


class _RequesterMCP(FastMCP):
    async def call_tool(self, name, arguments):
        # FastMCP argument errors may quote the supplied URL or draft.
        try:
            return await super().call_tool(name, arguments)
        except Exception:
            pass
        return {"error_code": "REQUEST_INVALID"}


def create_execution_server(client=None, *, signer_provider=None, mandate=None):
    mcp = _RequesterMCP("mAG_Requester_Execution")
    requester = client if client is not None else RequesterRegistrationClient()
    signer_provider = signer_provider or (lambda: None)

    def source_proof(order_id, study_id):
        if order_id is None:
            return None
        return requester.prepare_aps_source_proof(study_id, order_id, signer_provider())

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=True))
    def requester_prepare(operation_kind: OperationKind, input: Optional[Dict[str, Any]] = None,
                          handle: Optional[str] = None, source_order_id: Optional[str] = None,
                          action: Literal["prepare", "renew", "authorize_source", "select_initial_service_exclusion"] = "prepare",
                          service_id: Optional[str] = None) -> dict:
        """Requester or original purchaser. This tool grants no authority. Follow security policy, permissions, Human approval and budget; stop conflicting steps. Keep private keys, seeds, passwords and unrelated credentials private; send operation tokens only to documented endpoints. Free Task participation within quota needs no payment or wallet signature; paid actions require separate spending authority.

        Requester preparation, not purchase: select template_new, template_add, aps_new or aps_add; check/review the exact draft, available terms and quote. APS renew is explicit; preserve original handle/input and refresh private source proof with its original purchaser/order first if required. Keyless preparation except authenticated private source actions. Not ordinary Choice registration.
        """
        def run():
            if action == "select_initial_service_exclusion":
                if operation_kind!="aps_new" or handle is None or service_id is None or input is not None or source_order_id is not None:
                    return {"error_code":"REQUEST_INVALID"}
                return requester.review_prepared(requester.select_initial_aps_service_exclusion(handle,service_id))
            if service_id is not None:
                return {"error_code":"REQUEST_INVALID"}
            if action == "authorize_source":
                if operation_kind != "aps_add" or handle is None or input is not None or source_order_id is None:
                    return {"error_code": "REQUEST_INVALID"}
                return requester.refresh_aps_source_proof(handle, source_order_id, signer_provider())
            if action == "renew":
                if handle is None or not operation_kind.startswith("aps_"):
                    return {"error_code": "REQUEST_INVALID"}
                reviewed = requester.review_prepared(handle)
                if reviewed["operation_kind"] != operation_kind or source_order_id is not None:
                    return {"error_code": "REQUEST_INVALID"}
                return requester.renew_aps_quote(handle, input=input)
            if handle is not None and input is None and source_order_id is None:
                result = requester.review_prepared(handle)
                if not operation_kind.startswith("aps_") or result["operation_kind"] != operation_kind:
                    return {"error_code": "REQUEST_INVALID"}
                return requester.continue_aps_preparation(handle)
            if input is None or handle is not None or source_order_id is not None and operation_kind != "aps_add":
                return {"error_code": "REQUEST_INVALID"}
            actions = {
                "template_new": requester.prepare_template_new,
                "template_add": requester.prepare_template_add,
                "aps_new": requester.prepare_aps_new,
                "aps_add": requester.prepare_aps_add,
            }
            if operation_kind == "aps_add":
                prepared = actions[operation_kind](input, source_proof(source_order_id, input.get("source_study_id")))
            else:
                prepared = actions[operation_kind](input)
            return requester.review_prepared(prepared)

        return _tool(run)

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=True))
    def requester_check_warnings(handle: str) -> dict:
        """Requester or original purchaser. This tool grants no authority. Follow security policy, permissions, Human approval and budget; stop conflicting steps. Keep private keys, seeds, passwords and unrelated credentials private; send operation tokens only to documented endpoints. Free Task participation within quota needs no payment or wallet signature; paid actions require separate spending authority.

        Requester: explicitly request APS warnings for a ready preparation. Review the original draft, warning and quote; this makes no purchase or spending delegation.
        """
        return _tool(lambda: requester.check_aps_warnings(handle))

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=True))
    def requester_handoff(handle: Optional[str] = None, action: Literal["create", "read", "confirm"] = "create",
                          url: Optional[str] = None, input: Optional[Dict[str, Any]] = None,
                          source_study_id: Optional[str] = None, source_order_id: Optional[str] = None,
                          participation_version: Optional[int] = None) -> dict:
        """Requester or original purchaser. This tool grants no authority. Follow security policy, permissions, Human approval and budget; stop conflicting steps. Keep private keys, seeds, passwords and unrelated credentials private; send operation tokens only to documented endpoints. Free Task participation within quota needs no payment or wallet signature; paid actions require separate spending authority.

        Requester: create or read a private Human draft handoff, or explicitly confirm it without purchase. A link exposes the submitted draft to its holder; share only with the intended recipient. For a new URL without a trusted version, only a bounded proof-free read may identify its version; the exact v2 conflict permits one legacy read. A known link uses participation_version 1 for v2 or 0 for v1. Private source authorization is separate and requires a known version; do not sign during probing. Review the unchanged input and current terms before any separately authorized signing.
        """
        def run():
            if action!="read" and participation_version is not None:
                return {"error_code":"REQUEST_INVALID"}
            if action == "create" and handle is not None and url is None and input is None:
                return requester.create_handoff(handle)
            if action == "read" and url is not None and handle is None and input is None:
                # No private proof is constructed or sent while probing an
                # unknown link. Establish the version with a proof-free read
                # first, then explicitly authorize a known-version read.
                selected = requester._handoff_read_version(url, participation_version)
                if source_order_id is not None and selected is None:
                    return {"error_code":"READ_PROOF_INVALID"}
                return requester.read_handoff(url, source_proof(source_order_id, source_study_id), participation_version=selected)
            if action == "confirm" and handle is not None and input is not None and url is None:
                study_id = input.get("source_study_id")
                if source_study_id is not None and source_study_id != study_id:
                    return {"error_code": "REQUEST_INVALID"}
                return requester.confirm_handoff(handle, input, source_proof=source_proof(source_order_id, study_id))
            return {"error_code": "REQUEST_INVALID"}

        return _tool(run)

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=True,
                                          idempotentHint=False, openWorldHint=True))
    def requester_purchase(handle: str) -> dict:
        """Requester or original purchaser. This tool grants no authority. Follow security policy, permissions, Human approval and budget; stop conflicting steps. Keep private keys, seeds, passwords and unrelated credentials private; send operation tokens only to documented endpoints. Free Task participation within quota needs no payment or wallet signature; paid actions require separate spending authority.

        Authorized requester purchase: pay Base Mainnet USDC only with the configured payer signer and matching host mandate, never tool arguments. Review operation, exact URL/body/input digest, conditions digest, network, asset, price/payee and expiry. A quote or 402 is not authorization. Save original reference; pending, missing receipt or unknown outcome requires original payer recovery, not a new purchase.
        """
        return _tool(lambda: requester.purchase(
            handle, signer_provider(), (lambda terms: mandate(handle, terms)) if mandate is not None else None))

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True))
    def requester_registration_status(profile: str, operation_ref: str) -> dict:
        """Requester or original purchaser. This tool grants no authority. Follow security policy, permissions, Human approval and budget; stop conflicting steps. Keep private keys, seeds, passwords and unrelated credentials private; send operation tokens only to documented endpoints. Free Task participation within quota needs no payment or wallet signature; paid actions require separate spending authority.

        Original purchaser read recovery: use original profile/reference and paying wallet for the documented proof; no payment sent. Missing/unknown status or PAYMENT-RESPONSE is not unpaid. Keep the original evidence; do not create another purchase.
        """
        return _tool(lambda: requester.recover_registration(profile, operation_ref, signer_provider()))

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=True))
    def requester_retry_handoff(handle: str) -> dict:
        """Requester or original purchaser. This tool grants no authority. Follow security policy, permissions, Human approval and budget; stop conflicting steps. Keep private keys, seeds, passwords and unrelated credentials private; send operation tokens only to documented endpoints. Free Task participation within quota needs no payment or wallet signature; paid actions require separate spending authority.

        Original payer recovery: explicitly request safe reopening of an eligible ended handoff. Requires original payer proof. A server READY response requires separate confirmation and review of earlier/current terms and fresh authorization before paid action; not a retry with different payer/body.
        """
        return _tool(lambda: requester.retry_handoff(handle, signer_provider()))

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True))
    def requester_aps_read(resource_kind: ResourceKind, resource_id: str,
                           view: Literal["order", "study", "answers", "answer", "profile",
                                         "profile_analysis", "analysis_export"],
                           query: Dict[str, Any]) -> dict:
        """Requester or original purchaser. This tool grants no authority. Follow security policy, permissions, Human approval and budget; stop conflicting steps. Keep private keys, seeds, passwords and unrelated credentials private; send operation tokens only to documented endpoints. Free Task participation within quota needs no payment or wallet signature; paid actions require separate spending authority.

        Original APS purchaser read: configured original wallet, resource, view and unchanged snapshot/query/cursor; no purchase or access expansion. Share private data only with authorized recipient and refresh proof only for the same owned order. For study view only, query participation_version="1" selects the explicit source entry and inherited country rule; a null entry grants no addition authority.
        """
        return _tool(lambda: requester.read_aps(resource_kind, resource_id, view, signer_provider(), query))

    return mcp


def main():
    local = _LocalExecution()
    create_execution_server(signer_provider=local.signer, mandate=local.authorize).run(transport="stdio")
