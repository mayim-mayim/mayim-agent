"""Closed current-condition input; never a tariff or an execution capability."""
import copy
import json
from ._contract_schema import load_economic_pack, validate, validate_atomic_amount, validate_safe_count
from .task_contract import jcs_canonical_bytes
from ._product_response import fields, project


def validate_economic_terms(family, value):
    bundle = load_economic_pack(family)
    schema = json.loads(bundle['resources']['economic-terms.schema.json'])
    validate(schema, value, root=schema)
    validate_safe_count(value['capacity_total'])
    for key, amount in value.items():
        if key.endswith('_atomic'):
            validate_atomic_amount(amount, allow_zero=key == 'creator_amount_atomic' or family == 'structured' and key == 'base_fee_atomic')
    for key, amount in value['reward'].items():
        if key.endswith('_atomic'):
            validate_atomic_amount(amount, allow_zero=family == 'immediate' and key == 'bonus_amount_atomic')
    return copy.deepcopy(value)


def _offers_envelope(family, value):
    if type(value) is dict and value.get('schema_version') == 'ln_church.task_economic_terms_offers.v3':
        from ._requester_participation_input import formal_schema
        schema = formal_schema('task-economic-terms-offers.v3.schema.json')
        branch = next((x for x in schema['oneOf'] if x['properties']['family']['const']==family),None)
        if branch is None:
            raise ValueError('Invalid participation family.')
        # Validate the envelope and registration contract now. As for v2,
        # selected_offer checks only the chosen row; list readers check all.
        out=fields(value,('schema_version','family','offers','registration_contract'))
        if out['family'] != family or type(out['offers']) is not list or not out['offers']:
            raise ValueError('Invalid economic offers envelope.')
        contract=branch['properties']['registration_contract']
        out['registration_contract']=project(contract,out['registration_contract'],root=schema)
        validate(contract,out['registration_contract'],root=schema)
        return out
    activity = type(value) is dict and value.get('schema_version') == 'ln_church.task_economic_terms_offers.v2'
    result = fields(value, ('schema_version','family','offers'),
                    ('registration_contract',) if activity else ())
    if result['schema_version'] not in ('ln_church.task_economic_terms_offers.v1','ln_church.task_economic_terms_offers.v2') or result['family'] != family or type(result['offers']) is not list:
        raise ValueError('Invalid economic offers envelope.')
    if activity:
        from ._contract_schema import validate_economic_revision
        from .task_activity_conditions import ANSWER_REVIEW_POLICY_ID
        contract = result['registration_contract']
        previous = {'immediate': '3.2.0', 'paid': '3.2.0', 'choice': '2.4.0',
                    'structured': '3.2.0', 'scheduled': '1.2.0'}
        current = {'choice': '2.5.0', 'structured': '3.3.0'}
        if type(contract) is not dict or family not in previous:
            raise ValueError('Invalid registration contract.')
        version = contract.get('task_definition_version')
        required = ('task_definition_version','activity_map_policy_id','activity_map_epoch')
        if family in current and version == current[family]:
            required += ('answer_review_policy_id',)
            if contract.get('answer_review_policy_id') != ANSWER_REVIEW_POLICY_ID:
                raise ValueError('Invalid public review policy.')
        elif version != previous[family]:
            raise ValueError('Invalid registration definition.')
        result['registration_contract'] = fields(contract, required)
        if contract['activity_map_policy_id'] != 'mag.activity-map.public.v1':
            raise ValueError('Invalid Activity Map registration contract.')
        validate_economic_revision(contract['activity_map_epoch'])
    return result


def _offer(family, value):
    schema=json.loads(load_economic_pack(family)['resources']['economic-terms.schema.json'])
    terms=project(schema, value)
    validate_economic_terms(family, terms)  # used scalar/unit/precision only
    digest=value['economic_terms_digest']
    from .task_v2_contract import validate_sha256
    validate_sha256(digest)
    return dict(terms,economic_terms_digest=digest)


def validate_offers(family, value):
    result=_offers_envelope(family,value)
    result['offers']=[_offer(family, row) for row in result['offers']]
    return result


def selected_offer(family,value,terms):
    """Check only the original selection and its digest, never other terms."""
    import hashlib
    expected=hashlib.sha256(jcs_canonical_bytes(terms)).hexdigest()
    result=_offers_envelope(family,value)
    matches=[row for row in result['offers'] if type(row) is dict
             and row.get('economic_terms_digest')==expected]
    if len(matches)!=1 or _offer(family,matches[0])!=dict(terms,economic_terms_digest=expected):
        raise ValueError('Changed or ambiguous selected economic offer.')
    return result.get('registration_contract',{})
