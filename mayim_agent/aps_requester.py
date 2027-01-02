"""APS preparation, quote, and purchaser read adapters for requester registration."""
from __future__ import annotations

import copy
import secrets

from . import requester_registration_contract as c
from ._contract_schema import validate, validate_atomic_amount
from ._product_response import fields as response_fields, project

BASE = "/api/agent/aps"
PREPARE = BASE + "/preparations"
QUOTE_RENEWALS = BASE + "/quote-renewals"
PARTICIPATION_FIELDS = ("country_rule", "entry")

PREPARE_FIELDS = ("target", "usage_input", "private_reference_items", "selections")
QUOTE_FIELDS = ("plan_id", "profile_selected", "economic_terms", *c.POLICY_FIELDS)
READ_FIELDS = (("audience", "string"), ("action", "string"), ("resourceKind", "string"),
               ("resourceId", "string"), ("payer", "address"), ("nonce", "bytes32"),
               ("issuedAt", "uint256"), ("expiresAt", "uint256"))
READ_DOMAIN = {"name": "LNChurch APS Read", "version": "1", "chainId": 8453}
READ_TYPES = {
    "EIP712Domain": [{"name": name, "type": kind} for name, kind in
                     (("name", "string"), ("version", "string"), ("chainId", "uint256"))],
    "APSRead": [{"name": name, "type": kind} for name, kind in READ_FIELDS],
}


def draft_input(kind, value):
    from ._requester_participation_input import participation_input, normalized_conditions
    explicit,_=participation_input(kind,value)
    fields = (*PREPARE_FIELDS, *QUOTE_FIELDS, *(("source_study_id",) if kind == "aps_add" else ()))
    if explicit:
        fields += PARTICIPATION_FIELDS
        normalized_conditions(kind,value)
    c.exact(value, fields)
    c.require(value["plan_id"] == value["economic_terms"]["plan_id"], "REQUEST_INVALID")
    return copy.deepcopy(value)


def prepare(client, draft, timeout):
    from ._requester_participation_input import normalized_conditions
    explicit="country_rule" in draft.input
    if draft.preparation_request is None:
        fields = (*PREPARE_FIELDS, *(("source_study_id",) if draft.kind == "aps_add" else ()))
        if explicit:
            fields += PARTICIPATION_FIELDS
        draft.preparation_request = {
            "schema_version": "ln_church.aps_prepare_request.v2" if explicit else "ln_church.aps_prepare_request.v1",
            "preparation_key": "prep_" + secrets.token_hex(32),
            "preparation_token": secrets.token_hex(32),
            **{key: draft.input[key] for key in fields},
            **source_fields(draft.source_proof, draft.input.get("source_study_id"), client._clock()),
        }
        c.aps_schema("prepare_request", draft.preparation_request)
    if draft.preparation is None:
        source_fields(draft.source_proof, draft.input.get("source_study_id"), client._clock())
        value = c.request_json(client, PREPARE, draft.preparation_request, timeout)
    elif draft.preparation["state"] == "PREPARING":
        value = c.request_json(client, PREPARE + "/read", dict(
            schema_version="ln_church.aps_preparation_read.v1",
            preparation_id=draft.preparation["preparation_id"],
            preparation_token=draft.preparation_request["preparation_token"]), timeout)
    else:
        value = draft.preparation
    value = response_fields(value, ("schema_version", "preparation_id", "state", "input_digest", "retry_after_ms", "warnings"),
            ("preview", "error"))
    c.require(value["schema_version"] == ("ln_church.aps_preparation.v3" if explicit else "ln_church.aps_preparation.v2")
              and value["state"] in {"READY", "PREPARING", "FAILED"}
              and type(value["retry_after_ms"]) is int and value["retry_after_ms"] >= 0)
    c.identifier(value["preparation_id"])
    c.match(value["input_digest"], r"[a-f0-9]{64}")
    plain = {key: item for key, item in draft.preparation_request.items()
             if key not in ("preparation_token", "source_read_proof")}
    c.require(value["input_digest"] == c.wire.digest(plain))
    if draft.preparation is not None:
        c.require(all(value[key] == draft.preparation[key] for key in ("preparation_id", "input_digest")))
    draft.warnings = warnings_value(value["warnings"], value["input_digest"], draft)
    if value["state"] == "READY":
        preview = _preview(value["preview"],participation=explicit)
        value["preview"] = preview
        c.require(preview["selections"] == draft.input["selections"]
                  and preview["target"] == draft.input["target"]
                  and preview["preparation_input_digest"] == value["input_digest"]
                  and preview["preparation_profile_id"] == ("aps-preparation.v4" if explicit else "aps-preparation.v3"))
        if explicit:
            c.require(preview["applied_conditions"] == normalized_conditions(draft.kind,draft.input))
            # A returned service ID is an option only. Do not mutate the input.
            if draft.input["entry"]["scope"]=="INITIAL" and "service_id" in draft.input["entry"]:
                c.require(preview["existing_public_service_id"] == draft.input["entry"]["service_id"])
        c.match(preview["preview_revision"], r"[a-f0-9]{64}")
    value["warnings"] = draft.warnings
    draft.preparation = value
    draft.phase = value["state"]


def warnings_value(value, digest, draft):
    value = response_fields(value, ("profile_id", "input_digest", "checks"))
    c.require(value["profile_id"] == "aps-input-warnings.v1" and value["input_digest"] == digest)
    checks = response_fields(value["checks"], ("english", "blind"))
    value["checks"] = checks
    blind = any(item["kind"] == "BLIND" for item in draft.input["selections"])
    for name, check in checks.items():
        check = response_fields(check, ("state", "p", "error_code"))
        checks[name] = check
        state = check["state"]
        states = ("pending", "completed", "failed") if name == "english" or blind else ("not_applicable",)
        c.require(state in states)
        if state == "completed":
            c.match(check["p"], r"(?:0(?:\.\d+)?|1(?:\.0+)?)")
        else:
            c.require(check["p"] is None)
        if state == "failed":
            c.require(check["error_code"] in ("input_too_large", "provider_unavailable",
                                              "invalid_provider_response", "check_timeout"))
        else:
            c.require(check["error_code"] is None)
    return copy.deepcopy(value)


def check_warnings(client, draft, timeout):
    value = c.request_json(client, PREPARE + "/warnings", dict(
        schema_version="ln_church.aps_preparation_warning_request.v1",
        preparation_id=draft.preparation["preparation_id"],
        preparation_token=draft.preparation_request["preparation_token"]), timeout)
    value = response_fields(value, ("schema_version", "preparation_id", "input_digest", "warnings"))
    c.require(value["schema_version"] == "ln_church.aps_preparation_warnings.v1"
              and value["preparation_id"] == draft.preparation["preparation_id"]
              and value["input_digest"] == draft.preparation["input_digest"])
    draft.warnings = warnings_value(value["warnings"], value["input_digest"], draft)
    return copy.deepcopy(draft.warnings)


def _validate_renewal_error(body):
    c.aps_schema("error", body)


def _preview(value, *, participation=False):
    if participation:
        from ._requester_participation_input import formal_schema
        root=formal_schema('preparation.schema.json')
        props=root['properties']['preview']['properties']
        keys=("preview_revision","target","selections","context_id","preparation_input_digest",
              "preparation_profile_id","question_bank_version","applied_conditions","existing_public_service_id")
        result={key:project(props[key],item,root=root) for key,item in response_fields(value,keys).items()}
        for key,item in result.items():
            validate(props[key],item,root=root)
        return result
    root = c._aps_contract()
    req = root["$defs"]["prepare_request"]["properties"]
    out = response_fields(value, ("preview_revision", "target", "selections", "context_id"),
                 ("preparation_input_digest", "preparation_profile_id"))
    for key in ("target", "selections"):
        out[key] = project(req[key], out[key], root=root)
    c.identifier(out["context_id"])
    c.match(out["preview_revision"], r"[a-f0-9]{64}")
    return out


def _quote_response(value, *, participation=False):
    root = c._aps_contract(participation)
    props = root["$defs"]["quote_response"]["properties"]
    required = ("schema_version", "quote_id", "quote_token", "state", "expires_at",
                "study_id", "context_id", "economic_terms", "economic_terms_revision",
                "economic_terms_digest", "task_definition_version", *c.POLICY_FIELDS)
    if participation:
        required += ("applied_conditions",)
    result = {key: project(props[key], item, root=root)
              for key, item in response_fields(value, required).items()}
    result["preview"] = _preview(value["preview"],participation=participation)
    if type(value["reservations"]) is not list or type(value["profile_groups"]) is not list:
        raise ValueError("Invalid quote groups.")
    result["reservations"] = [response_fields(item, ("reservation_key", "kind", "source_snapshot_id"))
                              for item in value["reservations"]]
    # Only the presence of a selected profile group is used. Do not copy group data.
    result["profile_groups"] = [None] if value["profile_groups"] else []
    price = response_fields(value["pricing"], ("currency", "network", "base_fee_atomic", "unit_fee_atomic",
                   "total_atomic", "research_count", "profile_group_count", "capacity_per_task"))
    for key in ("base_fee_atomic", "unit_fee_atomic", "total_atomic"):
        validate_atomic_amount(price[key], allow_zero=key == "base_fee_atomic")
    for key in ("research_count", "profile_group_count", "capacity_per_task"):
        c.require(type(price[key]) is int and 0 <= price[key] <= 9007199254740991)
    result["pricing"] = price
    return result


def quote(client, draft, timeout, renewal=None):
    inp = draft.input
    preview = draft.preparation["preview"]
    explicit="country_rule" in inp
    body = dict(schema_version="ln_church.aps_quote_request.v3_4" if explicit else "ln_church.aps_quote_request.v3_3",
                preparation_id=draft.preparation["preparation_id"],
                preparation_token=draft.preparation_request["preparation_token"],
                preview_revision=preview["preview_revision"], selections=inp["selections"],
                **{key: inp[key] for key in QUOTE_FIELDS},
                **({key:inp[key] for key in PARTICIPATION_FIELDS} if explicit else {}),
                **({"source_study_id": inp["source_study_id"]} if draft.kind == "aps_add" else {}),
                **source_fields(draft.source_proof, inp.get("source_study_id"), client._clock()))
    c.aps_schema("quote_request", body)
    if renewal is None:
        value = c.request_json(client, BASE + "/quotes", body, timeout)
    else:
        renewal_request = dict(schema_version="ln_church.aps_quote_renewal_request.v2" if explicit else "ln_church.aps_quote_renewal_request.v1",
                               renewal_of_quote_id=c.identifier(renewal), quote_request=body)
        value = c.request_json(client, QUOTE_RENEWALS, renewal_request, timeout,
                               error_validator=_validate_renewal_error)
    value = _quote_response(value,participation=explicit)
    if explicit:
        from ._aps_initial_participation import validate_quote_preview_binding
        validate_quote_preview_binding(draft.preparation,value)
    c.require(value["state"] == "QUOTED" and value["quote_id"] != renewal
              and c.timestamp(value["expires_at"]) > client._clock()
              and value["preview"]["preview_revision"] == preview["preview_revision"]
              and value["preview"]["selections"] == inp["selections"]
              and value["context_id"] == preview["context_id"]
              and value["economic_terms"] == inp["economic_terms"]
              and value["economic_terms_revision"] == inp["economic_terms"]["economic_terms_revision"]
              and value["economic_terms_digest"] == c.wire.digest(inp["economic_terms"])
              and c.policy_fields(value) == c.policy_fields(inp))
    if draft.kind == "aps_add":
        c.require(value["study_id"] == inp["source_study_id"])
    c.identifier(value["quote_id"])
    price = value["pricing"]
    c.require(price["currency"] == "USDC" and price["network"] == "eip155:8453"
              and bool(value["profile_groups"]) == inp["profile_selected"])
    c.require([(r["reservation_key"], r["kind"], r["source_snapshot_id"]) for r in value["reservations"]]
              == [(s["reservation_key"], s["kind"], s.get("source_snapshot_id")) for s in inp["selections"]])
    purchase = purchase_body(value)
    expiry = c.timestamp(value["expires_at"])
    if renewal is not None:
        c.require(value["quote_token"] != draft.quote["quote_token"]
                  and expiry <= client._clock() + 1800)
    draft.quote, draft.body, draft.expires_at = value, purchase, expiry
    draft.envelope = None


def purchase_body(quote):
    body = dict(schema_version="ln_church.task_offer_registration_request.structured_response.v3_4" if quote["task_definition_version"]=="3.4.0" else "ln_church.task_offer_registration_request.structured_response.v3_3",
                registration_profile=c.APS, quote_id=quote["quote_id"], quote_token=quote["quote_token"],
                confirmed_preview_revision=quote["preview"]["preview_revision"],
                economic_terms_revision=quote["economic_terms_revision"],
                economic_terms_digest=quote["economic_terms_digest"], **c.policy_fields(quote))
    c.aps_schema("purchase_request", body)
    return body


def review(draft):
    value = draft.preparation
    if value is None:
        return {}
    result = {"preparation_state": value["state"], "warnings": copy.deepcopy(draft.warnings)}
    if value["state"] == "PREPARING":
        result["retry_after_ms"] = value["retry_after_ms"]
    if value["state"] == "READY":
        preview = value["preview"]
        # Show selections and target from this request. Inherited context,
        # private items and internal evidence stay inside the private handle.
        result.update({key: copy.deepcopy(preview[key]) for key in ("preview_revision", "target", "selections")})
        if "applied_conditions" in preview:
            result.update(applied_conditions=copy.deepcopy(preview["applied_conditions"]),
                          existing_public_service_id=preview["existing_public_service_id"])
    if draft.quote is not None:
        result.update(pricing=copy.deepcopy(draft.quote["pricing"]), expires_at=draft.quote["expires_at"])
    return result


class APSSourceProof:
    """An execution-only proof scoped to the original purchaser's study and order."""
    __slots__ = ("_value", "_study", "_expires")

    def __init__(self, value, study, expires):
        self._value, self._study, self._expires = value, study, expires

    def __repr__(self):
        return "APSSourceProof(<private>)"

    def __reduce_ex__(self, protocol):
        raise TypeError("Read proofs stay in memory.")


def source_fields(proof, study, now):
    if proof is None:
        return {}
    c.require(isinstance(proof, APSSourceProof) and proof._study == study, "READ_PROOF_INVALID")
    c.require(now < proof._expires, "READ_PROOF_EXPIRED")
    return {"source_read_proof": copy.deepcopy(proof._value)}



def same_source_scope(previous, renewed):
    """Compare original authorization scope without comparing proof secrets."""
    if previous is not None and renewed is not None:
        c.require(isinstance(renewed, APSSourceProof), "READ_PROOF_INVALID")
        c.require(previous._study == renewed._study
                  and previous._value["query"] == renewed._value["query"]
                  and previous._value["typed_data"]["message"]["payer"] ==
                  renewed._value["typed_data"]["message"]["payer"], "READ_PROOF_INVALID")

def read_proof(client, resource_kind, resource_id, signer, timeout):
    payer = c.signer_address(signer)
    c.require(resource_kind in ("order", "study", "profile_task"), "REQUEST_INVALID")
    c.identifier(resource_id)
    body = dict(schema_version="ln_church.aps_read_challenge_request.v1", resource_kind=resource_kind,
                resource_id=resource_id, payer=payer)
    response = c.request_json(client, BASE + "/read-challenges", body, timeout)
    c.exact(response, ("schema_version", "challenge_token", "typed_data", "expires_at"))
    c.require(response["schema_version"] == "ln_church.aps_read_challenge.v1")
    token = c.match(response["challenge_token"], r"[A-Za-z0-9._~-]{1,256}")
    typed = c.exact(response["typed_data"], ("domain", "types", "primaryType", "message"))
    msg = c.exact(typed["message"], [name for name, _ in READ_FIELDS])
    c.require(typed["domain"] == READ_DOMAIN and type(typed["domain"]["chainId"]) is int
              and typed["types"] == READ_TYPES and typed["primaryType"] == "APSRead"
              and msg["audience"] == c.ORIGIN + BASE + "/read" and msg["action"] == "read_aps"
              and msg["resourceKind"] == resource_kind and msg["resourceId"] == resource_id
              and msg["payer"] == payer)
    issued, expires = (int(c.wire.atomic(msg[key])) for key in ("issuedAt", "expiresAt"))
    c.require(expires == issued + 300 and c.timestamp(response["expires_at"]) == expires)
    c.require(issued <= client._clock() < expires, "READ_PROOF_EXPIRED")
    c.match(msg["nonce"], r"0x[a-f0-9]{64}")
    return dict(challenge_token=token, typed_data=typed, signature=c.signature(signer, typed, payer)), expires


def source_proof(client, study, order, signer, timeout):
    c.identifier(order)
    proof, expires = read_proof(client, "study", study, signer, timeout)
    return APSSourceProof(dict(proof, schema_version="ln_church.aps_read_request.v1",
                               view="study", query={"order_id": order}), study, expires)


def read(client, kind, resource, view, signer, query, timeout):
    root = c.schema_pack("structured_review", "requester-contract.json")
    c.require(view in (*root["view_queries"], "analysis_export"), "REQUEST_INVALID")
    q = copy.deepcopy(query)
    c.require(type(q) is dict, "REQUEST_INVALID")
    selected = "participation_version" in q
    if selected:
        c.require(view == "study" and q["participation_version"] == "1", "REQUEST_INVALID")
    if view in ("profile_analysis", "analysis_export"):
        schema = copy.deepcopy(root["view_queries"]["profile_analysis" if view == "profile_analysis" else "answers"])
        allowed = {"order_id", "snapshot_id", "page", "page_size", *(("cursor",) if view == "analysis_export" else ())}
        schema["properties"] = {k: v for k, v in schema["properties"].items() if k in allowed}
        schema["properties"]["snapshot_id"] = {"type": "string", "pattern": r"^[A-Za-z0-9._~-]{1,128}$"}
        schema["required"] = ["snapshot_id"]
    else:
        schema = copy.deepcopy(root["view_queries"][view])
    if selected:
        schema["properties"]["participation_version"] = {"const": "1"}
    validate(schema, q, root=root)
    if q.get("cursor"):
        c.require("snapshot_id" in q, "REQUEST_INVALID")
    if kind == "order":
        c.require(q.get("order_id", resource) == resource, "REQUEST_INVALID")
    elif kind == "study":
        c.require("order_id" in q and view != "order", "REQUEST_INVALID")
    else:
        c.require(kind == "profile_task" and view == "profile" and q.get("task_id", resource) == resource,
                  "REQUEST_INVALID")
    if view == "profile" and kind in ("order", "study"):
        c.require("task_id" in q, "REQUEST_INVALID")
    if view == "order":
        c.require(kind == "order", "REQUEST_INVALID")
    proof, expires = read_proof(client, kind, resource, signer, timeout)
    c.require(client._clock() < expires, "READ_PROOF_EXPIRED")
    value = c.request_json(client, BASE + "/read",
                           dict(proof, schema_version="ln_church.aps_read_request.v2", view=view, query=q), timeout)
    schemas = {
        "order": ("ln_church.aps_order.v1",),
        "study": ("ln_church.aps_study.v1", "ln_church.aps_study.v2"),
        "answers": ("ln_church.aps_answers.v1", "ln_church.aps_answers.v2"),
        "answer": ("ln_church.aps_answer.v1", "ln_church.aps_answer.v2"),
        "profile": ("ln_church.structured_response_results.v1",),
        "profile_analysis": ("ln_church.aps_profile_analysis.v1", "ln_church.aps_profile_analysis.v2"),
        "analysis_export": ("ln_church.aps_analysis_export_page.v1",),
    }
    expected = ("ln_church.aps_study.participation.v1",) if selected else schemas[view]
    c.require(value.get("schema_version") in expected, "APS_READ_MISMATCH")
    order = resource if kind == "order" else q.get("order_id")
    if order is not None:
        c.require(value.get("order_id") == order, "APS_READ_MISMATCH")
    if kind == "study" and view in ("study", "analysis_export"):
        c.require(value.get("study_id") == resource, "APS_READ_MISMATCH")
    if view == "profile":
        expected_task = resource if kind == "profile_task" else q.get("task_id")
        c.require(value.get("task_id") == expected_task, "APS_READ_MISMATCH")
    if "snapshot_id" in q:
        c.require(value.get("snapshot_id") == q["snapshot_id"], "APS_READ_MISMATCH")
    for key in ("page", "page_size"):
        if key in q and (view != "profile_analysis" or key in value):
            c.require(type(value.get(key)) is int and value[key] == int(q[key]), "APS_READ_MISMATCH")
    if "visibility" in value:
        c.require(value["visibility"] == "PURCHASER", "APS_READ_MISMATCH")
    if view == "answer":
        c.require(value.get("row", {}).get("submission_id") == q["submission_id"], "APS_READ_MISMATCH")
    from ._aps_product_response import read_view
    if selected:
        from ._aps_participation_read import study_view
        result = study_view(value, (proof["challenge_token"], proof["signature"]))
    else:
        result = read_view(view, value, (proof["challenge_token"], proof["signature"]))
    if view == "profile_analysis" and result.get("profile_state") != "NOT_RECORDED":
        for attribute in result["attributes"].values():
            for key in ("page", "page_size"):
                if key in q:
                    c.require(type(attribute.get(key)) is int and attribute[key] == int(q[key]), "APS_READ_MISMATCH")
    if view == "answers":
        for key in ("kind", "view"):
            if key in q:
                c.require(result.get(key) == q[key], "APS_READ_MISMATCH")
    return result
