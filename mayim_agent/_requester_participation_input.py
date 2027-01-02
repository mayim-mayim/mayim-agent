"""Receive-side selection of explicit participation inputs (C1-R1 K1/K2).

The returned object is for the matching producer pack validator, not an
acceptance decision. No country membership, target availability, eligibility,
quote/price or applied-condition calculation happens here. This adapter must
not dispatch a request until the DC-fixed pack for the selected version is
installed and its original bytes have been validated.
"""
from __future__ import annotations

import copy


_PRODUCT_FIELDS = {
    'choice': frozenset(('country_rule', 'exclude_prior_claims')),
    'template_new': frozenset(('country_rule', 'exclude_template_participants')),
    'template_add': frozenset(('country_rule', 'exclude_template_participants')),
    'aps_new': frozenset(('country_rule', 'entry')),
    'aps_add': frozenset(('country_rule', 'entry')),
}
_NEW_FIELDS = frozenset().union(*_PRODUCT_FIELDS.values())


def participation_input(product, value):
    """Return (explicit participation version, detached complete input).

    None means the original input had no new fields. 1 marks the explicit
    participation input only; it is not Task Definition version or authority to
    claim/purchase. Never synthesize ANY, false, [] or a selection default. A
    partial or cross-product new input fails closed. The corresponding formal
    pack validates all values and version bindings before transport.
    """
    if product not in _PRODUCT_FIELDS or type(value) is not dict:
        raise ValueError('Invalid requester input.')
    present = _NEW_FIELDS.intersection(value)
    # A basis is a new APS selection even if the required top-level fields
    # were omitted. Do not silently fall back to v1 preparation.
    aps = product in ('aps_new', 'aps_add')
    selections = value.get('selections')
    has_basis = aps and type(selections) is list and any(
        type(selection) is dict and type(selection.get('participation')) is dict
        and 'basis' in selection['participation'] for selection in selections)
    explicit = bool(present or has_basis)
    if explicit and present != _PRODUCT_FIELDS[product]:
        raise ValueError('Invalid requester participation fields.')
    if explicit:
        country = value['country_rule']
        if (type(country) is not dict or set(country) != {'mode', 'codes'}
                or type(country['mode']) is not str or type(country['codes']) is not list
                or any(type(code) is not str for code in country['codes'])):
            raise ValueError('Invalid requester participation input.')
        if product == 'choice':
            targets = value['exclude_prior_claims']
            if type(targets) is not list or any(type(target) is not dict
                    or set(target) != {'kind', 'id'} or type(target['kind']) is not str
                    or type(target['id']) is not str for target in targets):
                raise ValueError('Invalid requester participation input.')
        elif product in ('template_new', 'template_add'):
            if type(value['exclude_template_participants']) is not bool:
                raise ValueError('Invalid requester participation input.')
        elif type(value['entry']) is not dict or type(selections) is not list or any(
                type(selection) is not dict or type(selection.get('participation')) is not dict
                or 'basis' not in selection['participation'] for selection in selections):
            raise ValueError('Invalid requester participation input.')
    return (1 if explicit else None), copy.deepcopy(value)


# Exact DC formal-input bytes, kept separate from the Task-specific packs.
_FORMAL_HASHES = {'structured-claim-recovery.v1.participation-v1.schema.json':'017e94aaaea5de40ca52ce9e84c79b4c641420c047422e263247f346be513b93','structured-claim-recovery.v1.schema.json':'0eba94a7b64e7fa5ea82a542dbb97d8d7ddcafa8b6016d3d4a799760b12a88e7','requester-handoff.v2.schema.json': '38942128e202c50d1482fc9b96a79eba8a9d30cfd485cf762c74081f7be4444f', 'participation-v1.schema.json': 'e768345f874f907e5a36b97c696a5b4e4218536ffcb0c0c6778326d392cdf4bf', 'preparation.schema.json': 'c100ec18e32d0fc42dc91f1a838dfcbfab93af6a2617c22c2e245b6f6efbc148', 'purpose.schema.json': 'c37641dcc9637e8a36fc3c60169a658ff11e51bd39856efd5994ecb5b44d200b', 'survey-template-catalog.v6.json': '452293a661b3e0778aa18fe52f49a962af1abfbc8a265c339ca0e3746d690a69', 'task-economic-terms-offers.v3.schema.json': 'ab5d2d7afb35b3a143dd406c5a6288d305aed7c3e628539a541bd10e71805921', 'warnings.schema.json': '56d3251a115e932d30c15417b56600fbcae6edfc4d751c5d9dbe9d69bdad3e0e'}
def formal_schema(name):
    import hashlib, json
    from pathlib import Path
    if name not in _FORMAL_HASHES:
        raise ValueError('Unknown participation contract.')
    raw = (Path(__file__).parent / 'contracts/mag-task-packs/participation-v1/requester' / name).read_bytes()
    if hashlib.sha256(raw).hexdigest() != _FORMAL_HASHES[name]:
        raise ValueError('Participation contract integrity failure.')
    return json.loads(raw)


def normalized_conditions(product, input):
    """Normalize only the explicitly supplied syntax, never eligibility."""
    version, value = participation_input(product, input)
    if version != 1:
        raise ValueError('Missing participation conditions.')
    rule = value['country_rule']
    result = {'country_rule': dict(mode=rule['mode'], codes=sorted(set(rule['codes'])))}
    if product == 'choice':
        pairs = {(item['kind'],item['id']) for item in value['exclude_prior_claims']}
        if len(pairs)>3:
            raise ValueError('Too many distinct prior references.')
        result['exclude_prior_claims'] = [dict(kind=k,id=i) for k,i in sorted(pairs)]
    elif product.startswith('template_'):
        result['exclude_template_participants'] = value['exclude_template_participants']
    else:
        result.update(entry=value['entry'], selections=value['selections'])
    return result
