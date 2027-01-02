"""Template Survey and APS requester execution using the original registration owners."""
from __future__ import annotations

import copy
import secrets
import threading

from . import aps_requester as aps
from . import requester_handoff as handoff_wire
from . import requester_registration_contract as c
from .offer_registration import (
    OfferRegistrationClient, PAYMENT_STATES, _Private, _status,
    _validate_registration_read_challenge, reference,
)
from .task_economic_terms import validate_economic_terms
from .requester_registration_contract import RequesterRegistrationError

__all__ = ["PreparedRegistration", "RequesterRegistrationClient", "RequesterRegistrationError"]

_CHOICES = "choice"
_APS_TERMS = "structured"


class PreparedRegistration(_Private):
    """Opaque process-local handle. Use review_prepared() for a safe projection."""
    __slots__ = ("_id", "_owner")

    def __init__(self, owner):
        self._id, self._owner = secrets.token_urlsafe(24), owner

    @property
    def handle_id(self):
        return self._id


class _Draft(_Private):
    def __init__(self, kind, value, source_proof=None):
        self.kind, self.input, self.source_proof = kind, value, source_proof
        self.phase = "PREPARED"
        self.lock = threading.RLock()
        self.envelope = self.body = self.expires_at = self.creator = self.handoff = None
        self.preparation_request = self.preparation = self.quote = self.warnings = None
        self.attempt = None
        self.previous_quote = None

    def secret_values(self):
        values = []
        if self.preparation_request:
            values.extend(self.preparation_request[key] for key in ("preparation_key", "preparation_token"))
        if self.quote:
            values.append(self.quote["quote_token"])
        if self.handoff:
            values.append(self.handoff.token)
            if self.handoff.closed_generation is not None:
                values.append(self.handoff.closed_generation["quote_token"])
            for request, key in ((self.handoff.confirm_request, "confirmation_key"),
                                 (self.handoff.begin_request, "begin_key")):
                if request is not None:
                    values.append(request[key])
        if self.source_proof:
            values.extend(self.source_proof._value[key] for key in ("signature", "challenge_token"))
        return values


class _Attempt(_Private):
    def __init__(self, profile, path, body, envelope, authorization, terms, *, creator=None, binding=None, applied_conditions=None):
        self.profile, self.path, self.body, self.envelope = profile, path, body, envelope
        self.authorization, self.terms, self.binding, self.creator = authorization, terms, binding, creator
        self.payer = c.wire.address(authorization["from"])
        self.reference = c.operation_ref(profile, authorization)
        self.expected_result = body["schema_version"].replace("_request.", "_response.")
        self.applied_conditions=copy.deepcopy(applied_conditions)
        self.header = None
        self.dispatched = False
        self.signature_started = False

    def projection(self):
        snapshot=self.terms if self.applied_conditions is None else dict(economic_terms=self.terms,conditions=self.applied_conditions)
        return dict(profile=self.profile, operation_ref=self.reference, payer=self.payer, chain_id=8453,
                    phase="PREPARED_TO_SIGN", conditions_digest=c.wire.digest(snapshot))


class RequesterRegistrationClient(OfferRegistrationClient):
    """Use a compatible signer and a host-owned callable mandate only when purchasing.

    The mandate receives a copy of the reviewed target, payer, Base USDC total
    and condition digest. An exact True authorizes that purchase. Model/tool
    input must not be used as the host's mandate.
    """
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._drafts = {}
        self._handoff_handles = {}
        self._handoff_versions = {}
        self._operations = {}
        self._attempts = {}
        self._lock = threading.RLock()

    def close(self):
        with self._lock:
            super().close()
            self._drafts.clear()
            self._handoff_handles.clear()
            self._handoff_versions.clear()
            self._operations.clear()
            self._attempts.clear()

    def _save(self, draft):
        handle = PreparedRegistration(self)
        with self._lock:
            c.require(not self._closed, "CLIENT_CLOSED")
            self._drafts[handle.handle_id] = (handle, draft)
        return handle

    def _resolve(self, handle):
        if isinstance(handle, PreparedRegistration):
            c.require(handle._owner is self, "INVALID_HANDLE")
            handle = handle.handle_id
        c.require(type(handle) is str, "INVALID_HANDLE")
        with self._lock:
            entry = self._drafts.get(handle)
        c.require(entry is not None, "INVALID_HANDLE")
        return entry

    def _remember(self, state):
        with self._lock:
            ref = state["operation_ref"]
            current = self._operations.get(ref)
            c.require(not self._closed, "CLIENT_CLOSED")
            if current is not None:
                c.require(all(state[key] == current[key] for key in ("profile", "payer", "chain_id")))
                if current["phase"] in ("COMMITTED", "TERMINAL_NO_CHARGE"):
                    return copy.deepcopy(current)
            merged = dict(current or {}, **state)
            self._operations[ref] = copy.deepcopy(merged)
            return copy.deepcopy(merged)

    def _economic(self, draft, family, timeout):
        from .task_economic_terms import selected_offer
        terms = validate_economic_terms(family, draft.input["economic_terms"])
        try:
            from ._requester_participation_input import participation_input
            explicit,_=participation_input(draft.kind,draft.input)
            contract = selected_offer(family, self._economic_offers_response(family, timeout, participation_version=explicit), terms)
        except (ValueError,KeyError,TypeError):
            raise c.RequesterRegistrationError("terms_confirmation_required") from None
        expected = ("2.6.0" if explicit else "2.5.0") if family == _CHOICES else ("3.4.0" if explicit else "3.3.0")
        c.require(contract.get("task_definition_version") == expected and
                  all(contract.get(key) == draft.input[key] for key in c.POLICY_FIELDS), "terms_confirmation_required")
        if draft.kind == "template_add":
            self._template_offer(draft, timeout)
        return terms

    def _template_offer(self, draft, timeout):
        req = draft.input
        explicit="country_rule" in req
        value = c.request_json(self, "/api/survey/templates/" + req["template_id"], None, timeout, method="GET",
                               query="participation_version=1" if explicit else None)
        meta, data = value["meta"], value["data"]
        c.require(value["schema_version"] in (("ln_church.survey_catalog.v4",) if explicit else ("ln_church.survey_catalog.v2", "ln_church.survey_catalog.v3"))
                  and value["state"] == "ready" and data.get("registration_availability") == "available"
                  and all(meta.get(key) == req[key] for key in ("template_id", "revision", "content_digest")),
                  "terms_confirmation_required")
        from ._product_response import project
        schema = c.schema_pack("choice", "economic-terms.schema.json")
        digest = c.wire.digest(req["economic_terms"])
        matches = [row for row in data["registration_offers"] if type(row) is dict and
                   row.get("conditions_ref") == req["conditions_ref"] and
                   row.get("economic_terms_digest") == digest]
        c.require(len(matches) == 1, "terms_confirmation_required")
        selected = matches[0]
        c.require(project(schema, selected["economic_terms"]) == req["economic_terms"]
                  and selected.get("task_definition_version") == ("2.6.0" if explicit else "2.5.0")
                  and all(selected.get(key) == req[key] for key in c.POLICY_FIELDS),
                  "terms_confirmation_required")
        draft.creator = c.wire.address(data["creator_wallet"])

    def _challenge_for(self, draft, amount, timeout):
        path = c.PRODUCTS[draft.kind][1]
        body = c.wire.canonical_bytes(draft.body, 65536)
        status, headers, value = self._send(path, body, timeout, response_limit=c.MAX_BODY)
        if status != 402:
            raise c.RequesterRegistrationError(
                "terms_confirmation_required" if status == 409 else "REGISTRATION_REJECTED", status)
        c.require("payment-required" in headers)
        return c.challenge(value, path, amount, header=headers["payment-required"])

    def _prepare_template(self, kind, value, timeout):
        body = c.template_body(kind, value)
        draft = _Draft(kind, body)
        draft.body = body
        terms = self._economic(draft, _CHOICES, timeout)
        draft.envelope = self._challenge_for(draft, terms["registration_amount_atomic"], timeout)
        return self._save(draft)

    @c.boundary
    def prepare_template_new(self, input, *, timeout_seconds=20.0):
        return self._prepare_template("template_new", input, timeout_seconds)

    @c.boundary
    def prepare_template_add(self, input, *, timeout_seconds=20.0):
        return self._prepare_template("template_add", input, timeout_seconds)

    def _prepare_aps(self, kind, value, source_proof, timeout):
        draft = _Draft(kind, aps.draft_input(kind, value), source_proof)
        self._economic(draft, _APS_TERMS, timeout)
        aps.prepare(self, draft, timeout)
        if draft.phase == "READY":
            aps.quote(self, draft, timeout)
            draft.envelope = self._challenge_for(draft, draft.quote["pricing"]["total_atomic"], timeout)
        return self._save(draft)

    @c.boundary
    def prepare_aps_new(self, input, *, timeout_seconds=20.0):
        return self._prepare_aps("aps_new", input, None, timeout_seconds)

    @c.boundary
    def prepare_aps_add(self, input, source_proof=None, *, timeout_seconds=20.0):
        return self._prepare_aps("aps_add", input, source_proof, timeout_seconds)

    @c.boundary
    def continue_aps_preparation(self, handle, *, timeout_seconds=20.0):
        """Explicitly check an existing pending preparation and quote when ready."""
        handle, draft = self._resolve(handle)
        with draft.lock:
            c.require(draft.preparation is not None and draft.attempt is None, "INVALID_HANDLE")
            if draft.quote is None:
                aps.prepare(self, draft, timeout_seconds)
                if draft.phase == "READY":
                    aps.quote(self, draft, timeout_seconds)
            if draft.quote is not None and draft.envelope is None:
                draft.envelope = self._challenge_for(draft, draft.quote["pricing"]["total_atomic"], timeout_seconds)
            return self.review_prepared(handle)

    @c.boundary
    def select_initial_aps_service_exclusion(self, handle, service_id, *, timeout_seconds=20.0):
        """Explicit user choice; invalidate the old draft and re-prepare from scratch."""
        handle,draft=self._resolve(handle)
        with draft.lock:
            c.require(draft.kind=="aps_new" and draft.handoff is None and draft.attempt is None and
                      draft.preparation is not None and draft.preparation["state"]=="READY","INVALID_HANDLE")
            from ._aps_initial_participation import explicit_service_edit
            from ._requester_participation_input import normalized_conditions
            inp=copy.deepcopy(draft.input)
            inp.update(normalized_conditions(draft.kind,inp))
            edited=explicit_service_edit(inp,draft.preparation,selected_service_id=service_id,
                input_digest=draft.preparation["input_digest"],response_schema="ln_church.aps_preparation.v3",
                preparation_profile="aps-preparation.v4",purchase_started=False)
            # Discard the old unsigned challenge and quote even if re-preparation fails.
            draft.phase="INVALIDATED"
            draft.envelope=draft.quote=draft.body=None
            with self._lock:
                del self._drafts[handle.handle_id]
            return self._prepare_aps("aps_new",edited,None,timeout_seconds)

    @c.boundary
    def renew_aps_quote(self, handle, *, input=None, source_proof=None, timeout_seconds=20.0):
        """Explicitly renew an expired, unbound quote against the same prepared input."""
        handle, draft = self._resolve(handle)
        with draft.lock:
            c.require(draft.quote is not None and draft.attempt is None
                      and (draft.handoff is None or draft.handoff.begin_request is None),
                      "original_registration_required")
            old_input = draft.input
            new = aps.draft_input(draft.kind, input) if input is not None else old_input
            c.require(all(new.get(key) == old_input.get(key) for key in (
                *aps.PREPARE_FIELDS, *aps.PARTICIPATION_FIELDS, "source_study_id", "plan_id", "profile_selected")), "REQUEST_INVALID")
            replay = self._clock() < draft.expires_at
            if replay:
                c.require(draft.previous_quote is not None, "REQUEST_INVALID")
                c.require(new == old_input, "idempotency_conflict")
                predecessor = draft.previous_quote
            else:
                predecessor = draft.quote

            # Retain the old quote until both the successor and its unsigned
            # payment challenge validate. A lost response can use the same
            # predecessor and canonical input again.
            aps.same_source_scope(draft.source_proof, source_proof)
            proof = source_proof if source_proof is not None else draft.source_proof
            revised = _Draft(draft.kind, new, proof)
            revised.preparation, revised.preparation_request = draft.preparation, draft.preparation_request
            revised.quote = predecessor
            self._economic(revised, _APS_TERMS, timeout_seconds)
            aps.quote(self, revised, timeout_seconds, renewal=predecessor["quote_id"])
            if replay:
                c.require(revised.quote == draft.quote, "idempotency_conflict")
            revised.envelope = self._challenge_for(revised, revised.quote["pricing"]["total_atomic"], timeout_seconds)
            draft.previous_quote = predecessor
            draft.input, draft.source_proof = revised.input, revised.source_proof
            draft.quote, draft.body, draft.expires_at = revised.quote, revised.body, revised.expires_at
            draft.envelope = revised.envelope
            return c.public_value(dict(self.review_prepared(handle),
                                       previous_pricing=predecessor["pricing"],
                                       previous_economic_terms=predecessor["economic_terms"]),
                                  (*draft.secret_values(), predecessor["quote_token"]))

    @c.boundary
    def refresh_aps_source_proof(self, handle, order_id, signer, *, timeout_seconds=20.0):
        """Explicitly refresh source authentication separately from renewal."""
        _, draft = self._resolve(handle)
        with draft.lock:
            c.require(draft.kind == "aps_add" and draft.preparation is not None and draft.attempt is None,
                      "INVALID_HANDLE")
            study = draft.input["source_study_id"]
            previous = draft.source_proof
            if previous is not None:
                c.require(previous._value["query"]["order_id"] == order_id and
                          previous._value["typed_data"]["message"]["payer"] == c.signer_address(signer),
                          "READ_PROOF_INVALID")
            draft.source_proof = aps.source_proof(self, study, order_id, signer, timeout_seconds)
            if draft.handoff is not None:
                draft.handoff.source_proof = draft.source_proof
            return {"source_study_id": study, "source_access": "AUTHORIZED"}

    @c.boundary
    def review_prepared(self, handle):
        handle, draft = self._resolve(handle)
        with draft.lock:
            result = {"handle": handle.handle_id, "operation_kind": draft.kind, "phase": draft.phase}
            if draft.kind.startswith("aps_"):
                result.update(aps.review(draft))
            if draft.input is not None and "economic_terms" in draft.input:
                terms = draft.input["economic_terms"]
                if draft.handoff is not None and draft.handoff.confirmation is not None:
                    terms = draft.handoff.confirmation["economic_terms"]
                result.update(economic_terms=terms, conditions_digest=c.wire.digest(terms),
                              input_digest=c.wire.digest(draft.input))
            if draft.input is not None and "country_rule" in draft.input:
                from ._requester_participation_input import normalized_conditions
                result["requested_conditions"]=normalized_conditions(draft.kind,draft.input)
                if draft.handoff and draft.handoff.confirmation and "applied_conditions" in draft.handoff.confirmation:
                    result["applied_conditions"]=copy.deepcopy(draft.handoff.confirmation["applied_conditions"])
                snapshot=dict(economic_terms=terms,conditions=result.get("applied_conditions",result["requested_conditions"]))
                result["conditions_digest"]=c.wire.digest(snapshot)
            if draft.envelope is not None:
                result["total_atomic"] = draft.envelope["accepted"]["amount"]
                result["pay_to"] = c.wire.address(draft.envelope["accepted"]["payTo"])
            if draft.kind == "template_new":
                result["rights"] = "The paying wallet becomes the public Creator and future Creator reward recipient."
            elif draft.kind == "template_add":
                result.update(rights="The original Template Creator keeps Creator rewards.",
                              creator_wallet=draft.creator, template_id=draft.input.get("template_id") if draft.input else None)
            else:
                result["rights"] = "Purchaser reads use the paying wallet. Existing private access stays with its owner."
            return c.public_value(result, draft.secret_values())

    @c.boundary
    def check_aps_warnings(self, handle, *, timeout_seconds=20.0):
        _, draft = self._resolve(handle)
        with draft.lock:
            c.require(draft.preparation is not None and draft.preparation["state"] == "READY"
                      and draft.attempt is None, "INVALID_HANDLE")
            return c.public_value(aps.check_warnings(self, draft, timeout_seconds), draft.secret_values())

    @c.boundary
    def create_handoff(self, handle, *, timeout_seconds=20.0):
        _, draft = self._resolve(handle)
        with draft.lock:
            c.require(draft.attempt is None and draft.input is not None
                      and draft.phase in ("PREPARED", "READY"), "original_registration_required")
            result = handoff_wire.create(self, draft, timeout_seconds)
            key = handoff_wire.parse_url(result["handoff_url"])
            with self._lock:
                self._handoff_versions[key] = draft.handoff.wire_version - 1
            return result

    def _handoff_read_version(self, url, participation_version):
        key = handoff_wire.parse_url(url)
        c.require(participation_version is None or type(participation_version) is int and participation_version in (0, 1),
                  "REQUEST_INVALID")
        with self._lock:
            known = self._handoff_versions.get(key)
        c.require(known is None or participation_version is None or known == participation_version, "REQUEST_INVALID")
        return known if known is not None else participation_version

    @c.boundary
    def read_handoff(self, url, source_proof=None, *, participation_version=None, timeout_seconds=20.0):
        selected = self._handoff_read_version(url, participation_version)
        handoff, projection = handoff_wire.read(self, url, source_proof, timeout_seconds, participation_version=selected)
        key = (handoff.id, handoff.token)
        version_key = handoff_wire.parse_url(url)
        with self._lock:
            c.require(self._handoff_versions.get(version_key, handoff.wire_version - 1) == handoff.wire_version - 1)
            self._handoff_versions[version_key] = handoff.wire_version - 1
            handle = self._handoff_handles.get(key)
            if handle is None:
                draft = _Draft(handoff.kind, handoff.input, source_proof)
                draft.handoff, draft.phase = handoff, handoff.state
                handle = self._save(draft)
                self._handoff_handles[key] = handle
                return dict(projection, handle=handle.handle_id)
        _, draft = self._resolve(handle)
        with draft.lock:
            saved = draft.handoff
            c.require(saved.snapshot == handoff.snapshot and saved.expires_at == handoff.expires_at and saved.wire_version==handoff.wire_version)
            if source_proof is not None:
                draft.source_proof = saved.source_proof = source_proof
            if draft.phase == "READY":
                draft.input = saved.input = handoff.input
                draft.phase = saved.state = handoff.state
        return dict(projection, handle=handle.handle_id)

    @c.boundary
    def confirm_handoff(self, handle, input, *, source_proof=None, timeout_seconds=20.0):
        handle, draft = self._resolve(handle)
        with draft.lock:
            c.require(draft.handoff is not None and draft.attempt is None, "INVALID_HANDLE")
            if source_proof is not None:
                aps.source_fields(source_proof, input.get("source_study_id"), self._clock())
                draft.source_proof = draft.handoff.source_proof = source_proof
            try:
                envelope, terms = handoff_wire.confirm(self, draft.handoff, input, timeout_seconds)
            except Exception:
                if draft.handoff.confirmation is None:
                    draft.phase, draft.envelope = "READY", None
                raise
            draft.input = draft.handoff.input
            draft.phase, draft.envelope = "CONFIRMED", envelope
            review = dict(self.review_prepared(handle), economic_terms=terms,
                          preview=draft.handoff.confirmation["preview"])
            if "applied_conditions" in draft.handoff.confirmation:
                review["applied_conditions"]=draft.handoff.confirmation["applied_conditions"]
            if draft.handoff.previous_review is not None:
                review.update(draft.handoff.previous_review)
            return c.public_value(review, draft.secret_values())

    def _authorize(self, draft, signer, mandate, terms, envelope):
        payer = c.signer_address(signer)
        c.require(callable(mandate), "MANDATE_REQUIRED")
        handoff = draft.handoff
        preview = handoff.confirmation["preview"] if handoff is not None else (draft.quote["preview"] if draft.quote and "applied_conditions" in draft.quote else None)
        # The host receives the supplied target and applicable private input
        # locally so its existing policy can match the action deterministically.
        request = dict(operation_kind=draft.kind, payer=payer, chain_id=8453,
                       total_atomic=envelope["accepted"]["amount"], currency="USDC",
                       pay_to=c.wire.address(envelope["accepted"]["payTo"]),
                       conditions_digest=c.wire.digest(terms), economic_terms=terms,
                       input=draft.input, preview=c.public_value(preview, draft.secret_values()))
        if "country_rule" in draft.input:
            from ._requester_participation_input import normalized_conditions
            requested=normalized_conditions(draft.kind,draft.input)
            applied=(draft.handoff.confirmation.get("applied_conditions") if draft.handoff else
                     draft.quote.get("applied_conditions") if draft.quote else None)
            request["requested_conditions"]=requested
            if applied is not None:
                request["applied_conditions"]=applied
            request["conditions_digest"]=c.wire.digest(dict(economic_terms=terms,conditions=applied if applied is not None else requested))
        allowed = mandate(copy.deepcopy(request))
        c.require(allowed is True, "MANDATE_REQUIRED")
        c.require(c.signer_address(signer) == payer, "SIGNING_FAILED")
        return payer

    @c.boundary
    def purchase(self, handle, signer, mandate, *, timeout_seconds=20.0):
        _, draft = self._resolve(handle)
        with draft.lock:
            if draft.attempt is not None and draft.attempt.dispatched:
                observed = self.describe_operation(draft.attempt.reference)
                if observed["phase"] == "COMMITTED":
                    return observed
                raise c.RequesterRegistrationError("original_registration_required",
                                                   operation_ref=draft.attempt.reference)
            c.signer_address(signer)
            c.require(callable(mandate), "MANDATE_REQUIRED")
            profile, path = c.PRODUCTS[draft.kind]
            if draft.handoff is not None:
                c.require(draft.phase == "CONFIRMED", "original_registration_required")
                confirmation = draft.handoff.confirmation
                terms = confirmation["economic_terms"]
                c.require(terms == draft.input["economic_terms"], "terms_confirmation_required")
                c.require(self._clock() < c.timestamp(confirmation["expires_at"]), "handoff_expired")
                envelope = draft.envelope
                payer = self._authorize(draft, signer, mandate, terms, envelope)
                self._economic(draft, _APS_TERMS if profile == c.APS else _CHOICES, timeout_seconds)
                if draft.attempt is None:
                    bound = handoff_wire.begin(self, draft.handoff, payer, timeout_seconds)
                    c.require(self.describe_operation(bound["operation_ref"])["phase"] != "TERMINAL_NO_CHARGE")
                    draft.attempt = _Attempt(profile, path, bound["purchase_request"], envelope,
                                             bound["authorization"], terms, creator=draft.creator,
                                             binding=bound["binding_id"],applied_conditions=confirmation.get("applied_conditions"))
            else:
                if profile == c.APS:
                    c.require(draft.quote is not None, "APS_PREPARATION_PENDING")
                    c.require(self._clock() < draft.expires_at, "APS_QUOTE_EXPIRED")
                    amount = draft.quote["pricing"]["total_atomic"]
                else:
                    amount = draft.input["economic_terms"]["registration_amount_atomic"]
                terms = self._economic(draft, _APS_TERMS if profile == c.APS else _CHOICES, timeout_seconds)
                current = self._challenge_for(draft, amount, timeout_seconds)
                c.require(draft.envelope is None or current == draft.envelope, "terms_confirmation_required")
                draft.envelope = current
                payer = self._authorize(draft, signer, mandate, terms, current)
                if draft.attempt is None:
                    now = int(self._clock())
                    expires = min(now + 300, int(draft.expires_at)) if draft.expires_at is not None else now + 300
                    auth = {"from": payer, "to": current["accepted"]["payTo"], "value": amount,
                            "validAfter": "0", "validBefore": str(expires), "nonce": "0x" + secrets.token_hex(32)}
                    c.check_authorization(auth, payer, current["accepted"], now)
                    draft.attempt = _Attempt(profile, path, draft.body, current, auth, terms, creator=draft.creator,
                                             applied_conditions=draft.quote.get("applied_conditions") if draft.quote else None)
            attempt = draft.attempt
            c.require(attempt.payer == payer, "original_registration_required")
            return self._purchase_attempt(attempt, signer, timeout_seconds)

    def _purchase_attempt(self, attempt, signer, timeout):
        now = int(self._clock())
        with self._lock:
            self._attempts[attempt.reference] = attempt
            self._remember(attempt.projection())
        c.check_authorization(attempt.authorization, attempt.payer, attempt.envelope["accepted"], now)
        if attempt.header is None:
            if attempt.signature_started:
                raise c.RequesterRegistrationError("original_registration_required", operation_ref=attempt.reference)
            attempt.signature_started = True
            try:
                attempt.header = c.payment_header(attempt.envelope, attempt.authorization, signer, attempt.payer, now)
            except c.RequesterRegistrationError as exc:
                raise c.RequesterRegistrationError(exc.code, operation_ref=attempt.reference) from None
        c.check_authorization(attempt.authorization, attempt.payer, attempt.envelope["accepted"], int(self._clock()))
        c.require(c.signer_address(signer) == attempt.payer, "SIGNING_FAILED")
        private_headers = {"X-Requester-Handoff-Binding": attempt.binding} if attempt.binding else None
        body = c.wire.canonical_bytes(attempt.body, 65536)
        # Keep DISPATCHED on uncertain transport failure. A later call can
        # only read the original reference, never send another authorization.
        attempt.dispatched = True
        self._remember(dict(attempt.projection(), phase="DISPATCHED"))
        try:
            status, _, raw = self._send(attempt.path, body, timeout, attempt.header, private_headers=private_headers)
            if status == 202:
                return self._pending(attempt, raw)
            if status in (200, 201):
                result = c.result(attempt.profile, attempt.reference, attempt.payer, raw, attempt=attempt)
                return self._remember(dict(attempt.projection(), phase="COMMITTED", result=result))
        except Exception:
            pass
        self._remember(dict(attempt.projection(), phase="OUTCOME_UNKNOWN"))
        raise c.RequesterRegistrationError("REGISTRATION_OUTCOME_UNKNOWN", operation_ref=attempt.reference)

    def _pending(self, attempt, raw):
        c.require(raw.get("registration_ref") == attempt.reference and raw.get("payment_state") in PAYMENT_STATES)
        if attempt.profile == c.APS:
            c.require(raw.get("schema_version") == attempt.expected_result and raw.get("task_ids") == []
                      and raw.get("registration_state") in ("PAYMENT_PENDING", "PAYMENT_UNKNOWN"))
        else:
            c.require(raw.get("schema_version") == "ln_church.survey_registration_status.v1"
                      and raw.get("profile") == attempt.profile)
        return self._remember(dict(attempt.projection(), phase="PENDING", payment_state=raw["payment_state"]))

    def _recovery_proof(self, profile, ref, signer, timeout):
        payer, path = c.signer_address(signer), c.read_path(profile)
        value = c.request_json(self, path + "challenge", dict(
            schema_version="ln_church.registration_read_challenge_request.v1",
            profile=profile, operation_ref=reference(ref), payer=payer), timeout)
        typed = _validate_registration_read_challenge(value, profile, path, ref, payer, self._clock())
        sig = c.signature(signer, typed["typed_data"], payer)
        _validate_registration_read_challenge(value, profile, path, ref, payer, self._clock())
        return dict(typed, schema_version="ln_church.registration_read_request.v1", signature=sig)

    @c.boundary
    def recover_registration(self, profile, operation_ref, signer, *, timeout_seconds=20.0):
        payer, path = c.signer_address(signer), c.read_path(profile)
        with self._lock:
            known = self._operations.get(operation_ref)
            attempt = self._attempts.get(operation_ref)
        if known is not None:
            c.require(known["payer"] == payer and known["profile"] == profile, "READ_PROOF_INVALID")
        value = c.request_json(self, path + "status",
                               self._recovery_proof(profile, operation_ref, signer, timeout_seconds), timeout_seconds)
        from ._product_response import fields
        value=fields(value,("schema_version", "profile", "operation_ref", "kind", "result", "status"))
        c.require(value["schema_version"] == "ln_church.registration_read_result.v1"
                  and value["profile"] == profile and value["operation_ref"] == operation_ref)
        state = dict(profile=profile, operation_ref=operation_ref, payer=payer, chain_id=8453)
        if value["kind"] == "COMMITTED":
            c.require(value["status"] is None)
            state.update(phase="COMMITTED", result=c.result(
                profile, operation_ref, payer, value["result"], attempt=attempt, recovered=True))
        else:
            c.require(value["kind"] == "STATUS" and value["result"] is None)
            state.update(phase="PENDING", status=_status(value["status"]))
        return self._remember(state)

    @c.boundary
    def retry_handoff(self, handle, signer, *, timeout_seconds=20.0):
        handle, draft = self._resolve(handle)
        with draft.lock:
            c.require(draft.handoff is not None, "INVALID_HANDLE")
            handoff_wire.retry(self, draft.handoff, signer, timeout_seconds)
            draft.attempt = None
            draft.body = draft.quote = draft.expires_at = draft.previous_quote = None
            draft.phase, draft.envelope = "READY", None
            return self.review_prepared(handle)

    @c.boundary
    def read_aps(self, resource_kind, resource_id, view, signer, query, *, timeout_seconds=20.0):
        return aps.read(self, resource_kind, resource_id, view, signer, query, timeout_seconds)

    @c.boundary
    def prepare_aps_source_proof(self, study_id, order_id, signer, *, timeout_seconds=20.0):
        return aps.source_proof(self, study_id, order_id, signer, timeout_seconds)

    @c.boundary
    def describe_operation(self, operation_ref):
        with self._lock:
            value = self._operations.get(reference(operation_ref))
        c.require(value is not None, "INVALID_HANDLE")
        return copy.deepcopy(value)
