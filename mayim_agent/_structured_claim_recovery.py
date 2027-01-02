"""Validate received guidance against its fixed pack and the original Claim."""
from ._requester_participation_input import formal_schema
from ._contract_schema import validate
from . import structured_response_contract as c

def validate_guidance(payload,path,version,headers,*,readonly):
    advice=payload['recovery']['structured_claim']
    schema_name=('structured-claim-recovery.v1.schema.json' if version in ('3.0.0','3.1.0')
                 else 'structured-claim-recovery.v1.participation-v1.schema.json')
    root=formal_schema(schema_name)
    validate(root,advice,root=root)
    url=c.PUBLIC_API_ORIGIN+path
    guide=c.PUBLIC_API_ORIGIN+'/agent-api-guides/'
    expected=f'<{guide}{schema_name}>; rel="describedby"; type="application/schema+json"'
    links=[v for k,v in headers.items() if k.lower()=='link']
    if len(links)!=1 or expected not in [v.strip() for v in links[0].split(',')]:
        raise ValueError('Invalid recovery guide identity.')
    if payload['code'] in ('country_unknown','country_not_eligible','prior_claim_required','prior_claim_excluded') and advice['reason']!='participation_ineligible':
        raise ValueError('Invalid recovery reason.')
    actions=advice['actions']
    seen=set()
    for action in actions:
        rel=action['rel']
        if rel in seen: raise ValueError('Repeated recovery action.')
        seen.add(rel)
        if rel in ('recover_claim','submit_claim'):
            if action['href']!=url or action['request_schema_url']!=f'{c.PUBLIC_API_ORIGIN}/agent-task-specs/structured_response.v3/{version}/claim_request.schema.json':
                raise ValueError('Mixed recovery action identity.')
        if rel=='inspect_task' and action['href']!=url.removesuffix('/claim')+'?task_type=structured_response.v3&task_schema_version='+c.schema('agent_task',version):
            raise ValueError('Mixed recovery Task identity.')
        if rel=='submit_claim' and (readonly or advice['request_outcome']!='not_created' or advice['reason'] in (
                'participation_ineligible','prerequisites_pending','temporarily_unavailable','idempotency_conflict')):
            raise ValueError('Unexpected submission guidance.')
