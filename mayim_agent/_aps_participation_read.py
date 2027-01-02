"""K1 study read supplement, exact B5 producer bytes, no new authority."""
import copy
import hashlib
import json
from functools import lru_cache
from pathlib import Path

from . import requester_registration_contract as c
from ._contract_schema import validate
from ._aps_product_response import read_view, _protect

_SCHEMA = "ln_church.aps_study.participation.v1"
_FIELDS = ("entry", "country_rule", "result_revision")


@lru_cache(maxsize=1)
def _schema():
    # B5 00df68e31331aaf2e522b32d454acc762ce6a600, supplement only.
    raw = (Path(__file__).parent / "contracts/mag-task-packs/participation-v1/requester/aps-participation-read.schema.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != "c0634260ffcba7ace5f51e1208b738ae36fd07b744cf414b4ab68f781ebacc0c":
        raise ValueError("APS participation supplemental contract integrity failure.")
    return json.loads(raw)


def study_view(value, secrets):
    c.require(value.get("schema_version") == _SCHEMA, "APS_READ_MISMATCH")
    root = _schema()
    validate(root["$defs"]["participationStudy"], value, root=root)
    entry, country, revision = (value[key] for key in _FIELDS)
    c.require((entry is None) == (country is None), "APS_READ_MISMATCH")
    if entry is None:
        c.require(revision == value["snapshot_id"], "APS_READ_MISMATCH")
    else:
        c.require(entry["study_id"] == value["study_id"] and entry["result_revision"] == revision,
                  "APS_READ_MISMATCH")
        c.require(entry["basic_task_id"] in value["source_task_ids"], "APS_READ_MISMATCH")
        basics = [src for src in value["source_tasks"]
                  if src.get("task_id") == entry["basic_task_id"] and src.get("kind") == "DISCLOSED"]
        c.require(len(basics) == 1, "APS_READ_MISMATCH")
        if entry["scope"] == "ROUND":
            c.require(entry["round_task_id"] in value["source_task_ids"], "APS_READ_MISMATCH")
            rounds = [src for src in value["source_tasks"]
                      if src.get("task_id") == entry["round_task_id"] and
                      src.get("kind") in ("DISCLOSED", "REEVALUATION")]
            c.require(len(rounds) == 1, "APS_READ_MISMATCH")
        if entry["service_id"] is None:
            c.require(entry["scope"] == "ROUND" and revision == value["snapshot_id"]
                      and entry["round_task_id"] == entry["basic_task_id"]
                      and entry["round_id"] == "round_" + c.wire.digest(value["order_id"]), "APS_READ_MISMATCH")
    # Keep existing purchaser-safe projection, never pass unbounded nested
    # values through the new supplement. The legacy view's format is not
    # changed and no entry is inferred from the Study snapshot.
    prior = copy.deepcopy(value)
    for key in _FIELDS:
        prior.pop(key)
    prior["schema_version"] = ("ln_church.aps_study.v2" if
                               prior.get("analysis_policy_version") == "aps-confirmed-information.v1"
                               else "ln_church.aps_study.v1")
    result = read_view("study", prior, secrets)
    result.update(schema_version=_SCHEMA, **{key: copy.deepcopy(value[key]) for key in _FIELDS})
    return _protect(result, secrets)
