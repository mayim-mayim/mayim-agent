"""Private side-effect-free initial APS D preview binding and explicit edit.

For use only after the caller validates its pinned producer schema and
original request/response identity. Active requester paths do not import this
before formal intake. No request, proof, key/token, draft mutation or purchase
authority is created here. The existing edit lifecycle must invalidate the
old generation and cache, issue a fresh preparation, and preserve recovery.
"""
import copy
import re

from ._contract_schema import _equal

_SERVICE_ID = re.compile(r'svc_[a-f0-9]{32}')
_HEX_DIGEST = re.compile(r'[a-f0-9]{64}')
_ANY = {'basis': 'NONE', 'mode': 'ANY'}
_EXCLUDE = {'basis': 'SERVICE_CLAIM', 'mode': 'EXCLUDE'}


def _text(value):
    return type(value) is str and bool(value.strip())


def _digest(value):
    return type(value) is str and _HEX_DIGEST.fullmatch(value) is not None


def _service(value):
    return type(value) is str and _SERVICE_ID.fullmatch(value) is not None


def _initial_input(value):
    # The input is a settings snapshot, never a prepared wire envelope.
    if type(value) is not dict or {'preparation_key', 'preparation_token',
            'preparation_id', 'quote_id', 'quote_token', 'confirmation_key',
            'begin_key', 'confirmed_preview_revision'} & set(value):
        raise ValueError
    entry = value['entry']
    if type(entry) is not dict or entry.get('scope') != 'INITIAL' or set(entry) - {'scope', 'service_id'}:
        raise ValueError
    selections = value['selections']
    if type(selections) is not list or any(type(item) is not dict for item in selections):
        raise ValueError
    if any(item.get('kind') == 'BLIND' for item in selections):
        raise ValueError
    d = [index for index, item in enumerate(selections) if item.get('kind') == 'DISCLOSED']
    if len(d) != 1:
        raise ValueError
    mode = selections[d[0]]['participation']
    if _equal(mode, _ANY) and set(entry) == {'scope'}:
        chosen = False
    elif _equal(mode, _EXCLUDE) and _service(entry.get('service_id')):
        chosen = True
    else:
        raise ValueError
    return d[0], chosen


def ready_service_option(request_input, ready, *, input_digest, response_schema, preparation_profile):
    """Check current initial-without-B READY; return available ID or null.

    Expected digest/schema/profile come from internal caller's original
    request and verified pack, not the returned value. An ID is an option,
    not permission or proof of history completeness. Explicit null differs
    from missing. Explicit exclusion must stay bound to the same ID.
    """
    try:
        _, chosen = _initial_input(request_input)
        if (not _digest(input_digest) or not _text(response_schema) or not _text(preparation_profile)
                or ready['schema_version'] != response_schema or ready['state'] != 'READY'
                or not _text(ready['preparation_id']) or ready['input_digest'] != input_digest
                or ready['warnings']['input_digest'] != input_digest):
            raise ValueError
        preview = ready['preview']
        target = preview['target']
        if (type(target) is not dict or not _text(target['name']) or not _text(target['url'])
                or not _equal(target, request_input['target'])
                or not _text(preview['question_bank_version'])
                or preview['preparation_profile_id'] != preparation_profile
                or preview['preparation_input_digest'] != input_digest
                or not _digest(preview['preview_revision'])
                or not _text(preview['context_id'])
                or not _equal(preview['selections'], request_input['selections'])):
            raise ValueError
        expected = {key: request_input[key] for key in ('country_rule', 'entry', 'selections')}
        if not _equal(preview['applied_conditions'], expected):
            raise ValueError
        existing = preview['existing_public_service_id']
        if existing is not None and not _service(existing):
            raise ValueError
        if chosen and existing != request_input['entry']['service_id']:
            raise ValueError
        return existing
    except (AttributeError, KeyError, TypeError, ValueError):
        raise ValueError('Invalid or stale initial APS preparation.') from None


def explicit_service_edit(request_input, ready, *, selected_service_id, input_digest,
                          response_schema, preparation_profile, purchase_started):
    """Return edited input only on explicit matching choice; no dispatch.

    This is not re-preparation; the draft/recovery owner must invalidate the
    old preview for purchase and use fresh key/token/warnings/quote/consent.
    A started purchase cannot be edited. Direct explicit requests need not
    use this helper and must not be rewritten to ANY.
    """
    try:
        index, chosen = _initial_input(request_input)
        if purchase_started is not False or chosen or not _service(selected_service_id):
            raise ValueError
        candidate = ready_service_option(request_input, ready, input_digest=input_digest,
                                         response_schema=response_schema, preparation_profile=preparation_profile)
        if candidate is None or candidate != selected_service_id:
            raise ValueError
        out = copy.deepcopy(request_input)
        out['entry']['service_id'] = candidate
        out['selections'][index]['participation'] = copy.deepcopy(_EXCLUDE)
        return out
    except (AttributeError, KeyError, TypeError, ValueError):
        raise ValueError('Explicit initial APS service edit unavailable.') from None


def validate_quote_preview_binding(ready, quote):
    """Compare the already verified READY and schema-validated initial quote.

    This is only the preview/condition binding, not quote or economic authority.
    No price equality can excuse a changed preview or changed participation.
    """
    try:
        previous, received = ready['preview'], quote['preview']
        for name in ('target', 'question_bank_version', 'selections', 'applied_conditions',
                     'existing_public_service_id', 'preview_revision', 'preparation_input_digest',
                     'preparation_profile_id', 'context_id'):
            if not _equal(previous[name], received[name]):
                raise ValueError
        if not _equal(quote['applied_conditions'], received['applied_conditions']):
            raise ValueError
    except (KeyError, TypeError, AttributeError, ValueError):
        raise ValueError('Quote does not match the reviewed initial APS preparation.') from None
