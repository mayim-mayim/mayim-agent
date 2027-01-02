"""Fixed requester wire validation and private-value boundaries."""
from __future__ import annotations

import base64
import copy
import hashlib
import json
import re
from datetime import datetime
from functools import lru_cache, wraps
from urllib.parse import urlsplit

from eth_account import Account
from eth_account.messages import encode_typed_data

from . import endpoint_choice_reason_contract as wire
from ._contract_schema import load_economic_pack, validate, validate_atomic_amount
from ._product_response import fields as response_fields, project
from .crypto.evm import build_eip3009_typed_data, validate_eip3009_payload
from .offer_registration import PATH, READ_PATH, OfferRegistrationError
from .paid_service_trial_contract import decode_base64_object
from .task_activity_conditions import ANSWER_REVIEW_POLICY_ID

ORIGIN = wire.PUBLIC_API_ORIGIN
MAX_BODY = 262144
SURVEY_READ = "/api/survey/registration-recovery/"
TEMPLATE_NEW = "SURVEY_TEMPLATE_BUNDLE_TERMS_V1"
TEMPLATE_ADD = "SURVEY_TEMPLATE_TASK_TERMS_V1"
APS = "APS_ORDER_V1"
PRODUCTS = {
    "template_new": (TEMPLATE_NEW, "/api/bazaar/survey-templates"),
    "template_add": (TEMPLATE_ADD, "/api/bazaar/survey-tasks"),
    "aps_new": (APS, PATH),
    "aps_add": (APS, PATH),
}
POLICY_FIELDS = ("activity_map_policy_id", "activity_map_epoch", "answer_review_policy_id")
LEGACY_SURVEY = {
    TEMPLATE_NEW: (True, (4, 5, 6, 7)),
    TEMPLATE_ADD: (False, (3, 4, 5, 6)),
    "SURVEY_TEMPLATE_BUNDLE_V1": (True, (3,)),
    "SURVEY_TEMPLATE_TASK_V2_2": (False, (2,)),
    "SURVEY_TEMPLATE_V1": (True, (1, 2)),
    "SURVEY_TEMPLATE_TASK_V1": (False, (1,)),
}
ERRORS = frozenset({
    "REQUEST_INVALID", "RESPONSE_INVALID", "TRANSPORT_ERROR", "CLIENT_CLOSED",
    "REGISTRATION_OUTCOME_UNKNOWN", "REGISTRATION_REJECTED", "SIGNING_FAILED",
    "READ_PROOF_EXPIRED", "READ_PROOF_INVALID", "INVALID_HANDLE", "SIGNER_REQUIRED",
    "MANDATE_REQUIRED", "APS_PREPARATION_PENDING", "APS_PREPARATION_FAILED",
    "APS_QUOTE_EXPIRED", "APS_READ_MISMATCH", "terms_confirmation_required",
    "original_registration_required", "handoff_closed", "handoff_expired",
    "handoff_not_found", "idempotency_conflict", "invalid_structure",
    "temporarily_unavailable", "registration_recovery_unavailable",
    "invalid_recovery_proof", "recovery_proof_expired", "recovery_temporarily_unavailable",
    "invalid_request", "invalid_read_proof", "read_proof_expired", "not_found",
    "source_read_required", "analysis_mismatch", "snapshot_unavailable", "cursor_invalid",
    "registration_temporarily_unavailable", "invalid_source_read_proof", "source_authentication_required",
})


class RequesterRegistrationError(Exception):
    def __init__(self, code, status_code=None, operation_ref=None):
        self.code = code if isinstance(code, str) and code in ERRORS else "RESPONSE_INVALID"
        self.status_code = status_code
        self.operation_ref = operation_ref
        super().__init__(self.code)


def boundary(function):
    @wraps(function)
    def call(*args, **kwargs):
        try:
            return function(*args, **kwargs)
        except RequesterRegistrationError as exc:
            error = RequesterRegistrationError(exc.code, exc.status_code, exc.operation_ref)
        except OfferRegistrationError as exc:
            error = RequesterRegistrationError(exc.code, exc.status_code)
        except Exception:
            error = RequesterRegistrationError("REQUEST_INVALID")
        raise error
    return call


def require(condition, code="RESPONSE_INVALID"):
    if not condition:
        raise RequesterRegistrationError(code)


def match(value, pattern, code="RESPONSE_INVALID"):
    require(type(value) is str and re.fullmatch(pattern, value) is not None, code)
    return value


def identifier(value):
    return match(value, r"[A-Za-z0-9._~-]{1,128}")


def exact(value, required, optional=()):
    required = set(required)
    require(type(value) is dict and required <= set(value) <= required | set(optional))
    return value


def timestamp(value):
    match(value, r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z")
    return datetime.fromisoformat(value[:-1] + "+00:00").timestamp()


@lru_cache(maxsize=None)
def schema_pack(family, filename):
    return json.loads(load_economic_pack(family)["resources"][filename])


@lru_cache(maxsize=2)
def _aps_contract(participation=False):
    root = copy.deepcopy(schema_pack("structured_participation" if participation else "structured_review", "requester-contract.json"))
    # Resolve the sole external reference on the quote preview from the fixed
    # APS Preparation 2.0.0 purpose schema (blob 3c3d8073). No network resolver.
    preview = root["$defs"]["quote_response"]["properties"]["preview"]["oneOf"][0]
    purpose = preview["properties"]["context"]["properties"]
    if participation:
        from ._requester_participation_input import formal_schema
        require(purpose["purpose"] == {"$ref":"../../../aps-api-specs/preparation/3.0.0/purpose.schema.json"})
        purpose["purpose"]=formal_schema("purpose.schema.json")
        return root
    require(purpose["purpose"] == {"$ref": "purpose.schema.json"})
    text = {"type": "string"}
    purpose["purpose"] = {"oneOf": [text, {"type": "object", "properties": {"en": text, "ja": text},
                                         "required": ["en", "ja"], "additionalProperties": False}]}
    return root


def aps_schema(name, value, *, participation=None):
    if participation is None:
        participation=value.get("schema_version","").endswith((".v3_4",)) or value.get("schema_version")=="ln_church.aps_prepare_request.v2"
    root = _aps_contract(participation)
    validate(root["$defs"][name], value, root=root)


def template_body(kind, value):
    key = "template" if kind == "template_new" else "task"
    from ._requester_participation_input import participation_input
    explicit,_ = participation_input(kind,value)
    schema = schema_pack("choice_participation" if explicit else "choice_review", "catalog-registration.schema.json")[key]
    validate(schema, value, root=schema)
    terms = value["economic_terms"]
    if kind == "template_new":
        require(terms["creator_amount_atomic"] == "0", "REQUEST_INVALID")
        data = copy.deepcopy(value)
        data["title"] = re.sub(
            r"[\u0009-\u000d\u0020\u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]+",
            " ", data["title"]).strip(" ")
        require(1 <= len(data["title"]) <= 120 and not re.search(r"[\x00-\x1f\x7f-\x9f]", data["title"]),
                "REQUEST_INVALID")
        data["question"] = survey_text(data["question"])
        data["options"] = [option for item in data["options"] if (option := survey_text(item))]
        require(bool(data["question"]) and bool(data["options"]) and
                len(set(data["options"])) == len(data["options"]), "REQUEST_INVALID")
    else:
        require(value["plan_amount_atomic"] == terms["registration_amount_atomic"], "REQUEST_INVALID")
        data = dict(copy.deepcopy(value), supplement=survey_text(value["supplement"]))
    return data


def survey_text(value):
    spaces = "\t\n\v\f\r \u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"
    return value.replace("\r\n", "\n").replace("\r", "\n").strip(spaces)


def template_content_digest(body):
    return wire.digest(dict(
        options=[{"option_id": f"o{i:02d}", "text": text} for i, text in enumerate(body["options"], 1)],
        question=body["question"], question_subject=body["question_subject"],
        renderer_version="survey-choice-renderer-v1", revision=1))


def policy_fields(value):
    return {key: value[key] for key in POLICY_FIELDS}


def operation_ref(profile, authorization):
    material = ["ln-church/x402-eip3009/v1", "eip155:8453", wire.ASSET,
                wire.address(authorization["from"]), match(authorization["nonce"], r"0x[0-9a-fA-F]{64}").lower()]
    value = hashlib.sha256((profile + "\0" + wire.digest(material)).encode()).hexdigest()
    return f"{value[:8]}-{value[8:12]}-4{value[13:16]}-8{value[17:20]}-{value[20:32]}"


def challenge(value, path, amount, *, header=None):
    # Gateway's Bazaar extension is descriptive. The signed envelope carries
    # only the canonical resource and a single selected requirement.
    exact(value, ("x402Version", "resource", "accepts"), ("extensions",))
    require(type(value["x402Version"]) is int and value["x402Version"] == 2)
    if header is not None:
        require(decode_base64_object(header) == value)
    if "extensions" in value:
        require(path != PATH)
        exact(value["extensions"], ("bazaar",))
        exact(value["extensions"]["bazaar"], ("info", "schema"))
        require(all(type(item) is dict for item in value["extensions"]["bazaar"].values()))
    resource = exact(value["resource"], ("url", "description", "mimeType"))
    require(resource["url"] == ORIGIN + path and resource["mimeType"] == "application/json")
    require(type(resource["description"]) is str and len(resource["description"]) <= 2048)
    accepts = value["accepts"]
    require(type(accepts) is list and len(accepts) == 1)
    accepted = exact(accepts[0], ("scheme", "network", "asset", "amount", "payTo", "maxTimeoutSeconds", "extra"))
    validate_atomic_amount(accepted["amount"])
    extra = exact(accepted["extra"], ("name", "version"), ("assetTransferMethod",))
    require(accepted["scheme"] == "exact" and accepted["network"] == "eip155:8453"
            and wire.address(accepted["asset"]) == wire.ASSET
            and (amount is None or accepted["amount"] == amount)
            and type(accepted["maxTimeoutSeconds"]) is int and accepted["maxTimeoutSeconds"] == 300
            and extra["name"] == "USD Coin" and extra["version"] == "2"
            and extra.get("assetTransferMethod", "eip3009") == "eip3009")
    wire.address(accepted["payTo"])
    return copy.deepcopy({"x402Version": 2, "resource": resource,
                          "accepted": dict(accepted, extra={"name": "USD Coin", "version": "2"})})


def check_authorization(authorization, payer, accepted, now, deadline=None):
    exact(authorization, ("from", "to", "value", "validAfter", "validBefore", "nonce"))
    after, before = int(wire.atomic(authorization["validAfter"])), int(wire.atomic(authorization["validBefore"]))
    require(wire.address(authorization["from"]) == payer
            and wire.address(authorization["to"]) == wire.address(accepted["payTo"])
            and authorization["value"] == accepted["amount"]
            and after < now < before <= min(now + 300, deadline if deadline is not None else now + 300))
    match(authorization["nonce"], r"0x[0-9a-fA-F]{64}")


def signer_address(signer):
    require(signer is not None and callable(getattr(signer, "sign_typed_data", None)), "SIGNER_REQUIRED")
    return wire.address(signer.address)


def signature(signer, typed_data, payer):
    try:
        require(signer_address(signer) == payer, "SIGNING_FAILED")
        signed = match(signer.sign_typed_data(copy.deepcopy(typed_data)), r"0x[0-9a-fA-F]{130}", "SIGNING_FAILED")
        recovered = Account.recover_message(encode_typed_data(full_message=typed_data), signature=signed)
        require(wire.address(recovered) == payer and signer_address(signer) == payer, "SIGNING_FAILED")
        return signed
    except Exception:
        pass
    raise RequesterRegistrationError("SIGNING_FAILED")


def payment_header(envelope, authorization, signer, payer, now):
    accepted = envelope["accepted"]
    domain, types, message = build_eip3009_typed_data(
        chain_id=8453, token_address=accepted["asset"], asset="USDC", authorization=authorization)
    typed = dict(domain=domain, types=types, primaryType="TransferWithAuthorization", message=message)
    payload = dict(authorization=authorization, signature=signature(signer, typed, payer))
    validate_eip3009_payload(payload, expected_signer=payer, chain_id=8453, token_address=wire.ASSET,
                            asset="USDC", atomic_amount=accepted["amount"], pay_to=accepted["payTo"], now=now,
                            max_valid_before=int(authorization["validBefore"]), expected_nonce=authorization["nonce"])
    return base64.b64encode(wire.canonical_bytes(dict(envelope, payload=payload), 24576)).decode("ascii")


def read_path(profile):
    require(profile in LEGACY_SURVEY or profile in (APS, "STRUCTURED_RESPONSE_V3"), "REQUEST_INVALID")
    return SURVEY_READ if profile in LEGACY_SURVEY else READ_PATH


def request_json(client, path, value, timeout, *, method="POST", statuses=(200,), error_validator=None, query=None):
    status, _, body = client._send(path, wire.canonical_bytes(value, MAX_BODY) if value is not None else b"",
                                   timeout, method=method, response_limit=4 * 1024 * 1024, query=query)
    if status not in statuses:
        if error_validator is not None:
            try:
                error_validator(body)
            except ValueError:
                raise RequesterRegistrationError("RESPONSE_INVALID", status) from None
        code = body.get("error_code", body.get("code"))
        raise RequesterRegistrationError(code, status)
    return body


def review_url(value, path):
    parts = urlsplit(value)
    require(parts.scheme == "https" and parts.netloc == urlsplit(ORIGIN).netloc
            and parts.path == path and not parts.query and not parts.fragment)
    return value


def result(profile, ref, payer, value, *, attempt=None, recovered=False):
    require(type(value) is dict and value.get("registration_ref") == ref)
    schema = value["schema_version"]
    if attempt is not None:
        require(schema == attempt.expected_result)
    if profile in LEGACY_SURVEY:
        data = _survey_result(profile, payer, value, recovered)
    else:
        data = _aps_result(profile, value, recovered)
    if attempt is not None:
        terms = attempt.terms
        if profile in LEGACY_SURVEY:
            require(data["plan_amount_atomic"] == terms["registration_amount_atomic"]
                    and data["capacity_total"] == terms["capacity_total"]
                    and data["economic_terms_revision"] == terms["economic_terms_revision"])
            if "country_rule" in attempt.body:
                from ._requester_participation_input import normalized_conditions
                kind="template_new" if profile==TEMPLATE_NEW else "template_add"
                require(data["applied_conditions"]==normalized_conditions(kind,attempt.body))
            if profile == TEMPLATE_NEW:
                require(data["content_digest"] == template_content_digest(attempt.body))
                if "title" in data:
                    require(data["title"] == attempt.body["title"])
            if profile == TEMPLATE_ADD:
                require(all(data[key] == attempt.body[key] for key in ("template_id", "content_digest", "revision"))
                        and data["creator_reward"]["amount_atomic"] == terms["creator_amount_atomic"])
                if attempt.creator is not None:
                    require(data["creator_reward"]["creator_wallet"] == attempt.creator)
        else:
            require(data["registration_amount_atomic"] == attempt.envelope["accepted"]["amount"]
                    and data["economic_terms_revision"] == terms["economic_terms_revision"])
            if attempt.expected_result.endswith(".v3_4"):
                require(attempt.applied_conditions is not None and data["applied_conditions"] == attempt.applied_conditions)
    return data


def _survey_result(profile, payer, value, recovered):
    is_bundle, versions = LEGACY_SURVEY[profile]
    prefix = "ln_church.survey_template" + ("" if is_bundle else "_task") + "_registration_response.v"
    schema = value["schema_version"]
    require(schema in {prefix + str(version) for version in versions})
    version = int(schema[-1])
    common = ("schema_version", "registration_ref", "template_id", "revision", "content_digest", "published_at")
    terms = ("economic_terms_revision", "terms_digest") if profile in (TEMPLATE_NEW, TEMPLATE_ADD) else ()
    participation = version == (7 if is_bundle else 6)
    review = ("answer_review_policy_id",) if version in ((6,7) if is_bundle else (5,6)) else ()
    if participation:
        from ._requester_participation_input import formal_schema
        cat = formal_schema('survey-template-catalog.v6.json')
        spec=cat['schemas']['TemplateRegistrationResultV7' if is_bundle else 'TaskRegistrationResultV6']
        condition_schema = spec['properties']['applied_conditions']
        # The formal country rule has conditional ANY/non-ANY branches.
        # Pass the pinned root, and validate the exact applied condition
        # object before projection; it is an order binding, not display data.
        validate(condition_schema, value['applied_conditions'], root=spec)
        conditions=project(condition_schema, value['applied_conditions'], root=spec)
        if 'template_id' in conditions:
            require(conditions['template_id'] == value['template_id'])
        review += ('applied_conditions',)
        value=dict(value,applied_conditions=conditions)
    if review:
        require(value.get("answer_review_policy_id") == ANSWER_REVIEW_POLICY_ID)
    if terms:
        identifier(value["economic_terms_revision"])
        match(value["terms_digest"], r"[0-9a-f]{64}")
    tid = identifier(value["template_id"])
    require(type(value["revision"]) is int and value["revision"] > 0)
    match(value["content_digest"], r"[a-f0-9]{64}")
    timestamp(value["published_at"])
    if is_bundle:
        initial = ("initial_task_id", "initial_task_url", "initial_task_result_url", "plan_amount_atomic",
                   "capacity_total") if version >= 3 else ()
        title = ("title",) if version >= 2 else ()
        value = response_fields(value, (*common, "creator_wallet", "template_url", *initial, *terms, *review,
                      *(title if not recovered else ())), title if recovered else ())
        require(wire.address(value["creator_wallet"]) == payer)
        if "title" in value:
            require(type(value["title"]) is str and 1 <= len(value["title"]) <= 120)
        review_url(value["template_url"], "/api/survey/templates/" + tid)
        if initial:
            task = identifier(value["initial_task_id"])
            review_url(value["initial_task_url"], "/api/agent/tasks/" + task)
            review_url(value["initial_task_result_url"], "/api/survey/tasks/" + task)
    else:
        value = response_fields(value, (*common, "task_id", "task_type", "task_url", "result_url", "listing_ends_at",
                      "plan_amount_atomic", "capacity_total", "creator_reward", *terms, *review))
        task = identifier(value["task_id"])
        require(value["task_type"] == "endpoint_choice_reason.v2")
        review_url(value["task_url"], "/api/agent/tasks/" + task)
        review_url(value["result_url"], "/api/survey/tasks/" + task)
        timestamp(value["listing_ends_at"])
        creator = response_fields(value["creator_reward"], ("operation_ref", "creator_wallet", "amount_atomic", "state"))
        value["creator_reward"] = creator
        wire.address(creator["creator_wallet"])
        validate_atomic_amount(creator["amount_atomic"], allow_zero=True)
        require(creator["operation_ref"] in (None, "SURVEY_TEMPLATE_CREATOR_REWARD#" + task)
                and creator["state"] in ("not_applicable", "pending", "processing", "retryable",
                                         "ambiguous", "failed", "paid_confirmed"))
    if "plan_amount_atomic" in value:
        validate_atomic_amount(value["plan_amount_atomic"])
        require(type(value["capacity_total"]) is int and 0 < value["capacity_total"] <= 9007199254740991)
    return value


def _aps_result(profile, value, recovered):
    schema = value["schema_version"]
    stem = "ln_church.task_offer_registration_response."
    current = stem + "structured_response.v3_3"
    if schema in (current,stem+"structured_response.v3_4"):
        root = _aps_contract(schema.endswith(".v3_4"))
        value = project(root["$defs"]["purchase_result"], value, root=root)
        if schema.endswith(".v3_4"):
            validate(root["$defs"]["purchase_result"]["properties"]["applied_conditions"],value["applied_conditions"],root=root)
    else:
        require(recovered and schema in {stem + "v1814", stem + "structured_response.v3_1",
                                         stem + "structured_response.v3_2"})
        fields = ("economic_terms_revision", "terms_digest", "registration_amount_atomic") if schema != stem + "v1814" else ()
        value = response_fields(value, ("schema_version", "registration_ref", "registration_state", "order_id", "task_ids",
                      "payment_state", "recovery", *fields))
    require(value["registration_state"] == "COMMITTED" and value["payment_state"] == "CONFIRMED")
    if schema != stem + "v1814":
        identifier(value["economic_terms_revision"])
        match(value["terms_digest"], r"[a-f0-9]{64}")
        validate_atomic_amount(value["registration_amount_atomic"])
    if profile == APS:
        identifier(value["order_id"])
    else:
        require(value["order_id"] is None)
    require(type(value["task_ids"]) is list and bool(value["task_ids"]))
    require(len({identifier(task) for task in value["task_ids"]}) == len(value["task_ids"]))
    recovery = response_fields(value["recovery"], ("registration_ref", "read_path"))
    value["recovery"] = recovery
    require(recovery["registration_ref"] == value["registration_ref"] and recovery["read_path"] == READ_PATH + "status")
    return value


def public_value(value, secrets=()):
    """Redact actual credential values from already-projected authorized output."""
    tokens = tuple(item for item in secrets if isinstance(item, str) and item)
    if isinstance(value, dict):
        return {key: public_value(item, tokens) for key, item in value.items()
                if not any(token in key for token in tokens)}
    if isinstance(value, list):
        return [public_value(item, tokens) for item in value]
    if isinstance(value, str):
        if "#requester-handoff=" in value:
            return "[REDACTED]"
        for token in tokens:
            value = value.replace(token, "[REDACTED]")
    return value
