"""Read-only 2.2.0 Task projection; no Claim/worker capability.

The fixed 2.2 task schema is from 61e99d7d, blob
3451ed27db2a3132129e64dc16024f5997ccef30. Only its plan-price-capacity
cross-field allOf is not carried over (R4). No original pack is changed.
"""
import json
from . import _public_task_read as pr
from ._contract_schema import validate
from . import endpoint_choice_reason_contract as c

_SCHEMA = json.loads(r'''{"type":"object","additionalProperties":false,"required":["schema_version","task_id","task_type","task_definition_version","task_definition_digest","question","candidates","reveal_correct_set_after_answer","evaluation_profile_id","reward","plan_id","registration_amount_atomic","capacity_total","terms_digest","capacity_reserved","capacity_consumed","capacity_available","successful_claims_lifetime","rewards_paid_confirmed","pending_result_count","status","published_at","listing_ends_at","answer_acceptance_closed_at","definition_url","summary_url","results_url","evaluation_profile_digest","economic_policy_id","capacity_quality_pending","capacity_compensated","capacity_profile_id"],"properties":{"schema_version":{"const":"ln_church.agent_task.endpoint_choice_reason.v2_2"},"task_id":{"type":"string","pattern":"^[A-Za-z0-9._~-]{1,128}$"},"task_type":{"const":"endpoint_choice_reason.v2"},"task_definition_version":{"const":"2.2.0"},"task_definition_digest":{"type":"string","pattern":"^[a-f0-9]{64}$"},"question":{"type":"string","minLength":1,"maxLength":4096},"candidates":{"type":"array","items":{"type":"object","additionalProperties":false,"required":["candidate_id","url"],"properties":{"candidate_id":{"type":"string","pattern":"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$"},"url":{"type":"string","format":"uri","maxLength":2048}}},"minItems":1,"maxItems":10},"reveal_correct_set_after_answer":{"type":"boolean"},"evaluation_profile_id":{"const":"endpoint-choice-reason-jev-v2_1"},"reward":{"type":"object","additionalProperties":false,"required":["network","asset","asset_address","correct_amount_atomic","incorrect_amount_atomic","full_reward_threshold","rounding"],"properties":{"network":{"const":"eip155:8453"},"asset":{"const":"USDC"},"asset_address":{"const":"0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"},"correct_amount_atomic":{"const":"25000"},"incorrect_amount_atomic":{"const":"10000"},"full_reward_threshold":{"const":"0.7"},"rounding":{"const":"FLOOR_ATOMIC"}}},"plan_id":{"enum":["C3","C21","C221","C2221"]},"registration_amount_atomic":{"enum":["100000","1000000","10000000","100000000"]},"capacity_total":{"enum":[3,21,221,2221]},"terms_digest":{"type":"string","pattern":"^[a-f0-9]{64}$"},"capacity_reserved":{"type":"integer","minimum":0,"maximum":9007199254740991},"capacity_consumed":{"type":"integer","minimum":0,"maximum":9007199254740991},"capacity_available":{"type":"integer","minimum":0,"maximum":9007199254740991},"successful_claims_lifetime":{"anyOf":[{"type":"integer","minimum":0,"maximum":9007199254740991},{"type":"null"}]},"rewards_paid_confirmed":{"anyOf":[{"type":"integer","minimum":0,"maximum":9007199254740991},{"type":"null"}]},"pending_result_count":{"anyOf":[{"type":"integer","minimum":0,"maximum":9007199254740991},{"type":"null"}]},"status":{"enum":["OPEN","LISTING_ENDED","CLOSED","QUALITY_PENDING"]},"published_at":{"type":"string","format":"date-time"},"listing_ends_at":{"type":"string","format":"date-time"},"answer_acceptance_closed_at":{"anyOf":[{"type":"string","format":"date-time"},{"type":"null"}]},"definition_url":{"type":"string"},"summary_url":{"type":"string"},"results_url":{"type":"string"},"capacity_quality_pending":{"type":"integer","minimum":0},"capacity_compensated":{"type":"integer","minimum":0},"capacity_profile_id":{"const":"endpoint-choice-reason-rpah.v2_1"},"evaluation_profile_digest":{"const":"b057a8cbf6146373aa0d7709c47a95f1a0eb690005e8f6ef8cf9509358a1c22a"},"economic_policy_id":{"const":"endpoint-choice-reason-economics-v2_2"}}}''')


def detail(value):
    pr.identity(value, 'endpoint_choice_reason.v2', '2.2.0')
    safe=pr.project(_SCHEMA,value)
    validate(_SCHEMA,safe)
    for name in ('published_at','listing_ends_at','answer_acceptance_closed_at'):
        if safe[name] is not None:
            c.validate_timestamp(safe[name])
    for candidate in safe['candidates']:
        if c.prepare_url(candidate['url'])!=candidate['url']:
            raise ValueError('Invalid public candidate URL.')
    if (safe['definition_url']!=c.PUBLIC_API_ORIGIN+'/agent-task-specs/endpoint_choice_reason.v2/2.2.0/SKILL.md'
            or safe['results_url']!=c.PUBLIC_API_ORIGIN+c.task_detail_path(safe['task_id'])+'/results'
            or not safe['summary_url'].startswith(c.PUBLIC_API_ORIGIN+'/')):
        raise ValueError('Invalid public Choice URL.')
    return safe
