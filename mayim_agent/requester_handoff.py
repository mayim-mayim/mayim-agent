"""Private client handles for the requester-handoff capability."""
from __future__ import annotations

import base64
import re
import secrets
from urllib.parse import urlsplit

from . import aps_requester as aps
from . import requester_registration_contract as c
from .offer_registration import reference
from .task_economic_terms import validate_economic_terms

PATH = "/api/agent/requester-handoffs"
SCHEMA = "ln_church.requester_handoff_"
BINDING = r"bnd_[a-f0-9]{32}"


def product_page(kind):
    return "/aps.html" if kind.startswith("aps_") else "/for-agents.html"


def parse_url(url):
    parts = urlsplit(url)
    c.require(parts.scheme == "https" and parts.netloc == urlsplit(c.ORIGIN).netloc
              and parts.path in ("/aps.html", "/for-agents.html")
              and parts.query in ("lang=ja", "lang=en"), "REQUEST_INVALID")
    found = re.fullmatch(r"requester-handoff=(hnd_[a-f0-9]{32})\.([A-Za-z0-9_-]{43})", parts.fragment)
    c.require(found is not None, "REQUEST_INVALID")
    handoff_id, token = found.groups()
    c.require(base64.urlsafe_b64encode(base64.urlsafe_b64decode(token + "=")).decode().rstrip("=") == token,
              "REQUEST_INVALID")
    return handoff_id, token, parts.path


class Handoff:
    __slots__ = ("id", "token", "snapshot", "expires_at", "kind", "source_proof", "confirmation",
                 "confirm_request", "begin_request", "binding", "operation_ref", "payer", "profile",
                 "input", "state", "url", "purchase_request", "authorization_nonce",
                 "closed_generation", "previous_review")

    def __init__(self, handoff_id, token, kind=None, source_proof=None):
        self.id, self.token, self.kind, self.source_proof = handoff_id, token, kind, source_proof
        self.snapshot = self.expires_at = self.input = self.state = self.url = None
        self.confirmation = self.confirm_request = self.begin_request = self.binding = None
        self.operation_ref = self.payer = self.profile = None
        self.purchase_request = self.authorization_nonce = None
        self.closed_generation = self.previous_review = None

    def __repr__(self):
        return "Handoff(<private>)"

    def __reduce_ex__(self, protocol):
        raise TypeError("Handoff capabilities stay in memory.")

    def body(self, action, **fields):
        return dict(schema_version=SCHEMA + action + "_request.v1", handoff_id=self.id,
                    handoff_token=self.token, **fields)

    def proof_fields(self, now):
        study = self.input.get("source_study_id") if self.input is not None else None
        return aps.source_fields(self.source_proof, study, now)


def call(client, suffix, body, timeout, *, statuses=(200,), expected_profile=None):
    status, _, value = client._send(PATH + ("/" + suffix if suffix else ""),
                                   c.wire.canonical_bytes(body, c.MAX_BODY), timeout,
                                   response_limit=c.MAX_BODY)
    if status not in statuses:
        c.require(value.get("schema_version") == SCHEMA + "error.v1")
        code = value.get("error_code")
        if status == 409 and code == "original_registration_required" and "operation_ref" in value:
            c.exact(value, ("schema_version", "error_code", "profile", "operation_ref", "payer", "chain_id"))
            return_status = original_reference(value)
            c.require(expected_profile is None or return_status["profile"] == expected_profile)
            client._remember(return_status)
            raise c.RequesterRegistrationError(code, status, return_status["operation_ref"])
        c.exact(value, ("schema_version", "error_code"))
        raise c.RequesterRegistrationError(code, status)
    c.require(value.get("schema_version") == SCHEMA + (suffix or "create") + "_response.v1")
    return value


def original_reference(value):
    c.require(type(value["chain_id"]) is int and value["chain_id"] == 8453)
    c.read_path(value["profile"])
    return dict(profile=value["profile"], operation_ref=reference(value["operation_ref"]),
                payer=c.wire.address(value["payer"]), chain_id=8453, phase="REGISTRATION_STARTED")


def common(handoff, value, client):
    c.require(value["handoff_id"] == handoff.id and value["operation_kind"] in c.PRODUCTS)
    c.require(handoff.kind is None or value["operation_kind"] == handoff.kind)
    c.match(value["snapshot_digest"], r"[a-f0-9]{64}")
    created, expiry = c.timestamp(value["created_at"]), c.timestamp(value["expires_at"])
    c.require(created < expiry <= created + 86400 and client._clock() < expiry)
    if handoff.snapshot is not None:
        c.require(value["snapshot_digest"] == handoff.snapshot and value["expires_at"] == handoff.expires_at)
    handoff.kind, handoff.snapshot, handoff.expires_at = (
        value["operation_kind"], value["snapshot_digest"], value["expires_at"])


def create(client, draft, timeout):
    handoff = draft.handoff
    if handoff is None:
        handoff = Handoff("hnd_" + secrets.token_hex(16), secrets.token_urlsafe(32), draft.kind, draft.source_proof)
        handoff.input = draft.input
        draft.handoff = handoff
    if handoff.url is None:
        fields = {}
        if draft.kind.startswith("aps_"):
            c.require(draft.preparation is not None and draft.preparation["state"] == "READY",
                      "APS_PREPARATION_PENDING")
            fields = dict(preparation_id=draft.preparation["preparation_id"],
                          preparation_token=draft.preparation_request["preparation_token"])
        value = call(client, "", handoff.body("create", operation_kind=draft.kind, input=draft.input,
                                             **fields, **handoff.proof_fields(client._clock())),
                     timeout, statuses=(200, 201))
        c.exact(value, ("schema_version", "handoff_id", "operation_kind", "handoff_url",
                        "created_at", "expires_at", "snapshot_digest"))
        hid, token, page = parse_url(value["handoff_url"])
        c.require((hid, token, page) == (handoff.id, handoff.token, product_page(draft.kind)))
        common(handoff, value, client)
        handoff.url = value["handoff_url"]
    c.require(client._clock() < c.timestamp(handoff.expires_at), "handoff_expired")
    return {"handoff_url": handoff.url, "expires_at": handoff.expires_at,
            "operation_kind": draft.kind, "link_shares_input": True}


def read(client, url, source_proof, timeout):
    hid, token, page = parse_url(url)
    handoff = Handoff(hid, token, source_proof=source_proof)
    fields = {}
    if source_proof is not None:
        c.require(isinstance(source_proof, aps.APSSourceProof), "READ_PROOF_INVALID")
        fields = aps.source_fields(source_proof, source_proof._study, client._clock())
    value = call(client, "read", handoff.body("read", **fields), timeout)
    base = ("schema_version", "handoff_id", "operation_kind", "created_at", "expires_at", "snapshot_digest", "state")
    state = value["state"]
    common(handoff, value, client)
    c.require(page == product_page(handoff.kind))
    if state == "READY":
        c.exact(value, (*base, "input", "preview", "source_access"))
        c.require(value["source_access"] in ("PUBLIC", "AUTHENTICATION_REQUIRED", "AUTHORIZED"))
        if value["source_access"] == "AUTHORIZED":
            c.require(source_proof is not None)
        if value["input"] is not None:
            handoff.input = (aps.draft_input(handoff.kind, value["input"]) if handoff.kind.startswith("aps_")
                             else c.template_body(handoff.kind, value["input"]))
        if source_proof is not None and handoff.input is not None:
            c.require(handoff.input.get("source_study_id") == source_proof._study)
    else:
        c.require(state == "REGISTRATION_STARTED")
        c.exact(value, (*base, "profile", "operation_ref", "payer", "chain_id"))
    handoff.state = state
    if state == "REGISTRATION_STARTED":
        projected = original_reference(value)
        c.require(projected["profile"] == c.PRODUCTS[handoff.kind][0])
        handoff.operation_ref, handoff.profile, handoff.payer = (
            projected["operation_ref"], projected["profile"], projected["payer"])
        client._remember(projected)
    proof_values = (source_proof._value["challenge_token"], source_proof._value["signature"]) if source_proof else ()
    return handoff, c.public_value({k: v for k, v in value.items() if k not in ("schema_version", "handoff_id")},
                                   (handoff.token, *proof_values))


def confirm(client, handoff, input, timeout):
    c.require(handoff.state == "READY" and handoff.begin_request is None, "original_registration_required")
    c.require(client._clock() < c.timestamp(handoff.expires_at), "handoff_expired")
    c.require(input is not None, "REQUEST_INVALID")
    kind = handoff.kind
    value = aps.draft_input(kind, input) if kind.startswith("aps_") else c.template_body(kind, input)
    if handoff.source_proof is not None:
        c.require(value.get("source_study_id") == handoff.source_proof._study, "READ_PROOF_INVALID")
    if handoff.confirm_request is None or handoff.confirm_request["input"] != value:
        handoff.confirm_request = handoff.body("confirm", input=value, snapshot_digest=handoff.snapshot,
                                               confirmation_key=secrets.token_hex(16))
        handoff.confirmation = None
    fields = aps.source_fields(handoff.source_proof, value.get("source_study_id"), client._clock())
    response = call(client, "confirm", dict(handoff.confirm_request, **fields), timeout)
    c.exact(response, ("schema_version", "confirmation_ref", "confirmation_digest", "operation_kind",
                       "preview", "payment_required", "economic_terms", "expires_at"))
    c.require(response["operation_kind"] == kind and
              client._clock() < c.timestamp(response["expires_at"]) <= c.timestamp(handoff.expires_at))
    c.match(response["confirmation_ref"], r"cnf_[a-f0-9]{32}")
    if handoff.closed_generation is not None:
        c.require(response["confirmation_ref"] != handoff.closed_generation["confirmation_ref"])
    c.match(response["confirmation_digest"], r"[a-f0-9]{64}")
    aps_kind = kind.startswith("aps_")
    terms = validate_economic_terms("structured" if aps_kind else "choice", response["economic_terms"])
    price = None if aps_kind else terms["registration_amount_atomic"]
    envelope = c.challenge(response["payment_required"], c.PRODUCTS[kind][1], price)
    handoff.input = value
    handoff.confirmation = response
    return envelope, terms


def begin(client, handoff, payer, timeout):
    confirmation = handoff.confirmation
    if handoff.begin_request is None:
        handoff.begin_request = handoff.body(
            "begin", confirmation_ref=confirmation["confirmation_ref"],
            confirmation_digest=confirmation["confirmation_digest"], payer=payer, begin_key=secrets.token_hex(16))
    c.require(handoff.begin_request["payer"] == payer, "original_registration_required")
    profile, path = c.PRODUCTS[handoff.kind]
    value = call(client, "begin", handoff.begin_request, timeout, expected_profile=profile)
    c.exact(value, ("schema_version", "binding_id", "profile", "operation_ref", "payer", "chain_id",
                    "request_digest", "terms_digest", "paid_path", "purchase_request", "payment_required",
                    "authorization"))
    saved = original_reference(value)
    c.require(saved["profile"] == profile and value["paid_path"] == path and saved["payer"] == payer)
    c.match(value["binding_id"], BINDING)
    auth = value["authorization"]
    c.require(saved["operation_ref"] == c.operation_ref(profile, auth))
    previous = handoff.closed_generation
    if previous is not None:
        c.require(value["binding_id"] != previous["binding_id"]
                  and saved["operation_ref"] != previous["operation_ref"]
                  and auth["nonce"].lower() != previous["nonce"])
    handoff.operation_ref, handoff.profile, handoff.payer = saved["operation_ref"], profile, payer
    handoff.binding = value["binding_id"]
    client._remember(saved)
    terms = confirmation["economic_terms"]
    body = value["purchase_request"]
    c.require(c.wire.digest(body) == value["request_digest"] and c.wire.digest(terms) == value["terms_digest"])
    envelope = c.challenge(value["payment_required"], path, None)
    c.require(envelope == c.challenge(confirmation["payment_required"], path, None))
    confirmed = handoff.input
    c.require(terms == confirmed["economic_terms"], "terms_confirmation_required")
    if profile == c.APS:
        c.aps_schema("purchase_request", body)
        if previous is not None and previous["quote_id"] is not None:
            c.require(body["quote_id"] != previous["quote_id"] and body["quote_token"] != previous["quote_token"])
        c.require(body["registration_profile"] == c.APS and
                  body["confirmed_preview_revision"] == confirmation["preview"]["preview_revision"] and
                  body["economic_terms_digest"] == c.wire.digest(terms) and
                  body["economic_terms_revision"] == terms["economic_terms_revision"] and
                  c.policy_fields(body) == c.policy_fields(confirmed))
    else:
        c.require(c.template_body(handoff.kind, body) == confirmed)
    c.check_authorization(auth, payer, envelope["accepted"], int(client._clock()),
                          int(c.timestamp(confirmation["expires_at"])))
    handoff.purchase_request, handoff.authorization_nonce = body, auth["nonce"].lower()
    return value


def retry(client, handoff, signer, timeout):
    c.require(handoff.binding is not None and handoff.operation_ref is not None, "original_registration_required")
    c.require(c.signer_address(signer) == handoff.payer, "READ_PROOF_INVALID")
    proof = client._recovery_proof(handoff.profile, handoff.operation_ref, signer, timeout)
    value = call(client, "retry", handoff.body("retry", binding_id=handoff.binding, recovery_proof=proof),
                 timeout, expected_profile=handoff.profile)
    c.exact(value, ("schema_version", "handoff_id", "state"))
    c.require(value["handoff_id"] == handoff.id and value["state"] == "READY")
    client._remember(dict(profile=handoff.profile, operation_ref=handoff.operation_ref,
                          payer=handoff.payer, chain_id=8453, phase="TERMINAL_NO_CHARGE"))
    purchase = handoff.purchase_request or {}
    confirmed = handoff.confirmation
    if confirmed is not None:
        accepted = c.challenge(confirmed["payment_required"], c.PRODUCTS[handoff.kind][1], None)["accepted"]
        handoff.previous_review = dict(previous_economic_terms=confirmed["economic_terms"],
                                       previous_total_atomic=accepted["amount"])
    handoff.closed_generation = dict(binding_id=handoff.binding, operation_ref=handoff.operation_ref,
                                     confirmation_ref=confirmed["confirmation_ref"] if confirmed is not None else None,
                                     nonce=handoff.authorization_nonce,
                                     quote_id=purchase.get("quote_id"), quote_token=purchase.get("quote_token"))
    handoff.purchase_request = handoff.authorization_nonce = None
    handoff.binding = handoff.operation_ref = handoff.payer = handoff.profile = None
    handoff.confirmation = handoff.confirm_request = handoff.begin_request = None
    handoff.state = "READY"
