"""Purchaser APS views, including the B6 immutable analysis snapshot format.

The fixed requester schemas describe the original v1 views.  The additions
below describe only the fields emitted by the B6 producer in its v2 views.
They are display projections, not entitlement, execution or purchase checks.
"""
import copy
from functools import lru_cache

from ._product_response import project, fields
from .requester_registration_contract import _aps_contract
from . import structured_response_contract as wire
from ._contract_schema import load_economic_pack
import json

TEXT = {"type": "string"}
COUNT = {"type": "integer", "minimum": 0}
BOOL = {"type": "boolean"}
NUMBER = {"type": "number"}
NULL = {"type": "null"}
ID = {"type": "string", "pattern": r"^[A-Za-z0-9._~-]{1,128}$"}
AMOUNT = {"type": "string", "pattern": r"^(0|[1-9][0-9]*)$"}
DATE = {"type": "string", "format": "date-time"}
ADDRESS = {"type": "string", "pattern": r"^0x[a-f0-9]{40}$"}

def nullable(s):
    return {"anyOf": [s, NULL]}

def array(s):
    return {"type": "array", "items": s}

def obj(props, required=None):
    return {"type": "object", "properties": props, "required": list(props) if required is None else list(required),
            "additionalProperties": False}

def ref(key):
    return {"$ref": "#/$defs/" + key}

def enum(*values):
    return {"enum": list(values)}

ITEMS = tuple(f"a{a}_{n}" for a in range(1, 6) for n in range(1, 5))
PROFILE = ("profile_role", "profile_activity", "profile_tools", "profile_authority", "profile_model")
# Explicit semantic maps (missing-state counts), not arbitrary response records.
REASONS = ("not_assigned", "not_performed", "unknown", "not_disclosed", "not_submitted",
           "not_obtained", "quality_rejected", "quality_unavailable", "score_unavailable",
           "information_unavailable", "ambiguous", "evaluation_pending", "invalid_saved_value",
           "reward_ineligible", "quality_pending", "not_measured", "rejected",
           "suspected_reuse", "SUSPECTED_REUSE", "compensated", "evaluation_unavailable")
REASON_COUNTS = obj(dict.fromkeys(REASONS, COUNT), ())
SOURCE = obj({"task_id": ID, "source_revision": COUNT})
ATTR_SOURCE = obj({"task_id": ID, "submission_id": ID, "source_revision": COUNT})
META = {"analysis_policy_version": enum("aps-confirmed-information.v1", "aps-legacy-submission.v1"),
        "aggregate_version": enum("aps-aggregate.v1", "aps-aggregate.v2"),
        "basis_time": DATE, "input_revisions": nullable(obj({"research_tasks": array(SOURCE),
                                                              "profile_tasks": array(SOURCE)}))}
ANALYSIS_ITEM = obj({"item_id": ID, "kind": enum("NUMERIC", "REPORT", "PROFILE_ATTRIBUTE"),
                     "included": nullable(BOOL), "reason": nullable(TEXT), "value": nullable(NUMBER),
                     "source_state": nullable(TEXT), "source_reason": nullable(TEXT)})
ANALYSIS = obj({"policy_version": META["analysis_policy_version"], "aggregate_version": META["aggregate_version"],
                "items": array(ANALYSIS_ITEM)})
CANDIDATE = obj({"name": TEXT, "url": nullable(TEXT)})
REPORT_VALUES = {"a1_1": obj({"candidates": array(CANDIDATE), "method": TEXT}),
                 "a1_3": obj({"candidates": array(CANDIDATE), "method": TEXT}),
                 "a1_2": obj({"known_before_study": BOOL}),
                 "a1_4": obj({"identified": BOOL, "url": nullable(TEXT), "method": TEXT}),
                 "category": obj({"name": TEXT}), "competitors": obj({"candidates": array(CANDIDATE)})}

def _completion_item(schema):
    props = schema["properties"]
    variants = []
    for key, kind in REPORT_VALUES.items():
        variants.append(obj(dict(props, item_id={"const": key}, value=nullable(kind)), schema["required"]))
    # Remaining APS numeric, deep-dive and profile answers are text or null.
    variants.append(obj(dict(props, item_id=enum(*(k for k in ITEMS if k not in REPORT_VALUES),
                                                *PROFILE, "deep_1", "deep_2", "deep_3"),
                             value=nullable(TEXT)), schema["required"]))
    return {"oneOf": variants}

def _pack_schema(kind, version):
    if version == "3.0.0":
        resources = wire.load_contract_pack()["resources"]
    else:
        resources = load_economic_pack(wire.STRUCTURED_ECONOMIC_PACKS[version])["resources"]
    root = json.loads(resources[kind + ".schema.json"])
    return copy.deepcopy(root.get("$defs", {}).get(kind, root))

def _embedded_task(version, root):
    s = _pack_schema("task", version)
    p = s["properties"]
    # Producer's presentation fields, not the worker's immutable terms check.
    lang = obj({"en": TEXT, "ja": TEXT})
    text = {"anyOf": [TEXT, lang]}
    condition = obj({"condition_id": ID, "points": NUMBER, "en": TEXT, "ja": TEXT, "item_application_en": TEXT},
                    ("condition_id", "points", "en", "ja"))
    choice = obj({"choice_id": ID, "label": text}, ("choice_id",))
    item = obj({"item_id": ID, "axis": COUNT, "number": COUNT, "kind": TEXT, "required": BOOL,
                "allowed_statuses": array(TEXT), "question": text, "quality_condition": text,
                "content_conditions": array(condition), "no_explanation": text, "choices": array(choice)},
               ("item_id", "kind", "required", "question"))
    p["items"] = array(item)
    p["reward"] = obj({"normal_amount_atomic": AMOUNT, "compensation_amount_atomic": AMOUNT,
                       "quality_cutoff": TEXT, "full_reward_boundary": TEXT, "boundary_behavior": TEXT})
    context = obj({"purpose": text, "field_parts": root["$defs"]["context"]["properties"]["field_parts"],
                   "purpose_source": TEXT, "unspecified_policy_version": TEXT, "target": CANDIDATE,
                   "comparison_candidates": array(obj({"key": TEXT, "name": TEXT, "url": nullable(TEXT), "votes": COUNT}, ("name", "url"))), "context_id": nullable(ID)}, ())
    p["public_context"] = nullable(context)
    return s

@lru_cache(maxsize=1)
def _root():
    root = copy.deepcopy(_aps_contract())
    d = root["$defs"]
    # Use version-specific producer packs for embedded tasks/completions; these
    # are intentionally separate from the official Task list/detail path.
    tasks, completions = [], []
    for version in wire.STRUCTURED_WIRE_VERSIONS:
        t = _embedded_task(version, root)
        c = _pack_schema("completion", version)
        c["properties"]["items"]["items"] = _completion_item(c["properties"]["items"]["items"])
        # A blind/profile task never exposes a target or an upstream task
        # merely because a producer attached extra context to the object.
        kinds = ("BLIND", "PROFILE", "DISCLOSED", "DEEP_DIVE", "COMMON_COMPARISON", "REEVALUATION")
        for kind in kinds:
            schema = copy.deepcopy(t)
            props = schema["properties"]
            props["aps_kind"] = {"const": kind}
            if "aps_kind" not in schema["required"]:
                schema["required"].append("aps_kind")
            if kind in ("BLIND", "PROFILE"):
                context = props["public_context"]["anyOf"][0]
                for field in ("target", "comparison_candidates"):
                    context["properties"].pop(field, None)
                if kind == "BLIND" and version != "3.4.0":
                    props["participation"]["properties"]["source_task_id"] = NULL
            if version == "3.4.0":
                branches = [rule for rule in schema.get("allOf",()) if
                            "participation_conditions" in rule.get("then",{}).get("properties",{})]
                if len(branches)!=1:
                    raise ValueError("Invalid participation display branch.")
                props["participation_conditions"] = branches[0]["then" if kind=="BLIND" else "else"]["properties"]["participation_conditions"]
            tasks.append(schema)
        completions.append(c)
    d["task"] = {"oneOf": tasks}
    d["completion"] = {"oneOf": completions}
    # Legacy snapshots contain original rows without reward review fields.
    for key in ("reward_eligibility", "reward_exclusion_reason"):
        d["row"]["required"].remove(key)
    d["row"]["properties"].update(source_revision=COUNT, analysis=ANALYSIS)
    d["agent"]["properties"]["answers"]["items"]["properties"]["analysis"] = ANALYSIS
    d["content_item"]["properties"]["value"] = {"anyOf": [NUMBER, TEXT, NULL, array(TEXT),
                                                              array(CANDIDATE), array(obj({"condition_id": ID, "value": TEXT}))]}
    for name in ("aggregate", "frozen_aggregate"):
        p = d[name]["properties"]
        p["schema_version"] = enum("ln_church.aps_aggregate.v1", "ln_church.aps_aggregate.v2")
        p["aggregate_version"] = META["aggregate_version"]
        p["items"] = obj(dict.fromkeys(ITEMS, ref("item_stat")), ())
    d["item_stat"]["properties"]["missing_reasons"] = REASON_COUNTS
    d["comparison_summary"]["properties"]["items"] = obj(dict.fromkeys(ITEMS, ref("comparison_stat")), ())
    d["agent"]["properties"]["measurement"]["properties"]["items"] = obj(dict.fromkeys(ITEMS, ref("item_stat")), ())
    d["context"]["properties"]["purpose"] = {"anyOf": [TEXT, d["context"]["properties"]["purpose"]]}
    d["context"]["properties"]["usage_input"] = obj(dict.fromkeys(("purpose", "must", "volume", "outcome"), TEXT))
    report_count = obj({"included_reports": COUNT, "concrete_votes": COUNT, "unknown_reports": COUNT,
                        "excluded_reports": COUNT, "exclusion_reasons": REASON_COUNTS, "unknown_url_candidates": COUNT})
    d["reports"]["oneOf"][0]["properties"]["item_counts"] = obj(dict.fromkeys(("category", "competitors"), report_count))
    for view in ("study", "answers", "answer"):
        p = d[view]["properties"]
        p["schema_version"] = enum(f"ln_church.aps_{view}.v1", f"ln_church.aps_{view}.v2")
        p.update(META)
        # Both v1 and v2 use one public view; v2 includes fixed snapshot metadata.
        old_view = copy.deepcopy(d[view])
        old_view["properties"]["schema_version"] = {"const": f"ln_church.aps_{view}.v1"}
        modern_view = copy.deepcopy(d[view])
        modern_view["properties"]["schema_version"] = {"const": f"ln_church.aps_{view}.v2"}
        modern_view["required"] += [k for k in META if k not in modern_view["required"]]
        d[view] = {"oneOf": [old_view, modern_view]}
    d["task_results"]["properties"]["visibility"] = {"const": "PURCHASER"}
    d["task_results"]["required"] += ["source_revision", "total_rows", "total_pages", "page", "page_size", "rows"]
    old = d["profile_analysis"]
    modern = copy.deepcopy(old)
    mp = modern["properties"]
    mp.update(META, schema_version={"const": "ln_church.aps_profile_analysis.v2"}, snapshot_id=ID,
              context_id=ID, wave_id=ID, profile_state=enum("AVAILABLE", "NOT_OBTAINED"),
              population=obj({"research_respondents": COUNT, "profile_respondents": COUNT}))
    modern["required"] += ["snapshot_id", "context_id", "wave_id", "profile_state", "population", *META]
    for attribute in mp["attributes"]["properties"].values():
        ap = attribute["properties"]
        ap["missing"] = REASON_COUNTS
        ap["exclusion_reasons"] = REASON_COUNTS
        attribute["required"].append("exclusion_reasons")
        gp = ap["groups"]["items"]["properties"]["timestamps"]["items"]["properties"]
        gp.update(profile_submission_id=ID, profile_source_revision=COUNT, research_sources=array(ATTR_SOURCE))
    old["properties"]["snapshot_id"] = ID
    d["profile_analysis"] = {"oneOf": [old, modern, obj({
        "schema_version": {"const": "ln_church.aps_profile_analysis.v1"}, "snapshot_id": ID,
        "order_id": ID, "profile_state": {"const": "NOT_RECORDED"}, "population": NULL,
        "attributes": obj({}, ())})]}
    summary = obj({"aggregate": ref("aggregate"), "reports": nullable(ref("reports")),
                   "wave_comparison_summary": array(ref("comparison_summary")), "source_task_ids": array(ID),
                   "profile_state": nullable(TEXT)})
    contribution = obj(dict(ANALYSIS_ITEM["properties"], task_id=ID, submission_id=ID, reward_address=ADDRESS,
                            context_id=nullable(ID), wave_id=nullable(ID), source_revision=nullable(COUNT),
                            legacy_analysis_eligible=nullable(BOOL), legacy_analysis_exclusion_reason=nullable(TEXT),
                            analysis_state=TEXT, report_vote=nullable(obj({"state": TEXT, "keys": array(TEXT),
                                                                           "unknown_url_candidates": COUNT}))),
                       (*ANALYSIS_ITEM["required"], "task_id", "submission_id", "reward_address",
                        "context_id", "wave_id", "source_revision", "report_vote"))
    group = copy.deepcopy(mp["attributes"]["properties"]["profile_role"]["properties"]["groups"]["items"])
    for key in ("key", "label", "respondents", "aggregate"):
        group["properties"][key] = nullable(group["properties"][key])
    group["properties"].update(attribute=enum(*PROFILE), state_counts=nullable(REASON_COUNTS),
                              exclusion_reasons=nullable(REASON_COUNTS))
    group["required"] += ["attribute", "state_counts", "exclusion_reasons"]
    records = {"oneOf": [obj({"kind": {"const": k}, "data": s})
                         for k, s in (("SUMMARY", summary), ("ITEM_CONTRIBUTION", contribution), ("PROFILE_GROUP", group))]}
    d["analysis_export"] = obj(dict(META, schema_version={"const": "ln_church.aps_analysis_export_page.v1"},
                                    snapshot_id=ID, study_id=ID, visibility={"const": "PURCHASER"}, context_id=ID,
                                    wave_id=ID, order_id=ID, page=COUNT, page_size=COUNT, total_records=COUNT,
                                    total_pages=COUNT, records=array(records),
                                    **{k: nullable(TEXT) for k in ("first_cursor", "previous_cursor", "next_cursor", "last_cursor")}))
    return root

def _protect(value, secrets):
    """Redact the actual execution credentials in *projected* text, not keys."""
    if isinstance(value, dict):
        return {key: _protect(item, secrets) for key, item in value.items()
                if not any(token and token in key for token in secrets)}
    if isinstance(value, list):
        return [_protect(item, secrets) for item in value]
    if isinstance(value, str):
        if "#requester-handoff=" in value:
            return "[REDACTED]"
        for token in secrets:
            if token:
                value = value.replace(token, "[REDACTED]")
    return value

def read_view(view, value, secrets):
    root = _root()
    result = project(root["$defs"][view], value, root=root)
    if view in ("answer", "profile"):
        expected = result["row"]["task_id"] if view == "answer" else result["task_id"]
        if result["task"]["task_id"] != expected:
            raise ValueError("Mismatched embedded task.")
        if view == "profile" and any(row["task_id"] != expected for row in result["rows"]):
            raise ValueError("Mismatched profile row.")
    if view == "order":
        for reservation in result["reservations"]:
            if reservation["state"] == "PUBLISHED":
                task = reservation["task"]
                if task["task_id"] != reservation["task_id"] or any(
                        row["task_id"] != task["task_id"] for row in task["rows"]):
                    raise ValueError("Mismatched reservation task.")
    return _protect(result, secrets)
