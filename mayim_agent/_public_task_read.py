"""Private boundary for official, successful, versioned Task reads (R4).

No operation or recovery enters this scope. DTO validation outside this scope
continues to use the original conditions/credential checks.
"""
from contextlib import contextmanager
from contextvars import ContextVar
import re

from .task_discovery_models import _TUPLES
from .task_contract import validate_task_id

_READING = ContextVar('official_public_task_read', default=False)
def reading():
    return _READING.get()


@contextmanager
def public_read():
    token = _READING.set(True)
    try:
        yield
    finally:
        _READING.reset(token)


def identity(value, kind, version, *, task_id=None):
    """Compare fixed identity, not a recomputation of economic conditions."""
    if not isinstance(value, dict):
        raise ValueError('Invalid Task response.')
    schema, digest = _TUPLES[kind, version]
    if (value.get('task_type') != kind or value.get('schema_version') != schema
            or value.get('definition_version' if kind.startswith('immediate_http_visit.') else 'task_definition_version') != version
            or (not kind.startswith('immediate_http_visit.') and value.get('task_definition_digest') != digest)
            or (task_id is not None and value.get('task_id') != task_id)):
        raise ValueError('Invalid public Task identity.')
    validate_task_id(value['task_id'])


def page_parts(value, schema, *, limit, cursor=None):
    if (not isinstance(value, dict) or value.get('schema_version') != schema
            or type(value.get('tasks')) is not list or len(value['tasks']) > limit
            or 'next_cursor' not in value
            or (cursor is not None and value['next_cursor'] == cursor)):
        raise ValueError('Invalid public Task page.')
    return {'schema_version': schema, 'tasks': value['tasks'], 'next_cursor': value['next_cursor']}


def project(schema, value, *, root=None):
    """Copy only fields described by a fixed schema; preserve scalar values.

    For a union select the branch by its retained required fields / literals;
    if branches would yield different projections, refuse ambiguity. This is
    not a validator: the caller validates the resulting DTO / fixed Wire.
    """
    root = schema if root is None else root
    if '$ref' in schema:
        ref = schema['$ref']
        if not ref.startswith('#/$defs/'):
            raise ValueError('Unresolved public schema.')
        return project(root['$defs'][ref.split('/')[-1]], value, root=root)
    if 'const' in schema:
        fixed=schema['const']
        if isinstance(fixed,dict):
            if not isinstance(value,dict) or any(k not in value for k in fixed):
                raise ValueError('Invalid public fixed object.')
            return {k:project({'const':v},value[k],root=root) for k,v in fixed.items()}
        if type(fixed) is list:
            if type(value) is not list or len(value) != len(fixed):
                raise ValueError('Invalid public fixed array.')
            return [project({'const': item}, actual, root=root)
                    for item, actual in zip(fixed, value)]
        if type(value) is not type(fixed) or value != fixed:
            raise ValueError('Invalid public literal.')
        return value
    if 'enum' in schema:
        if isinstance(value, dict) and all(type(x) is dict for x in schema['enum']):
            # Fixed question objects are a closed, enumerated projection,
            # not unbounded dictionaries. Match all known fields recursively;
            # retain only the matched fields and refuse ambiguous matches.
            results = []
            for fixed in schema['enum']:
                try:
                    results.append(project({'const': fixed}, value, root=root))
                except (ValueError, KeyError, TypeError):
                    pass
            if not results or any(x != results[0] for x in results):
                raise ValueError('Invalid public object enumeration.')
            return results[0]
        if not any(type(value) is type(x) and value == x for x in schema['enum']):
            raise ValueError('Invalid public enumeration.')
    if 'type' in schema:
        types = schema['type'] if isinstance(schema['type'], list) else [schema['type']]
        actual = 'object' if isinstance(value,dict) else {dict:'object', list:'array', str:'string', int:'integer', float:'number', bool:'boolean', type(None):'null'}.get(type(value))
        if actual not in types and not (actual == 'integer' and 'number' in types):
            raise ValueError('Invalid public field type.')
    alternatives = schema.get('anyOf', schema.get('oneOf'))
    if alternatives:
        results = []
        for branch in alternatives:
            try:
                results.append(project(branch, value, root=root))
            except (ValueError, KeyError, TypeError):
                pass
        if not results or any(x != results[0] for x in results):
            raise ValueError('Ambiguous public field.')
        return results[0]
    if isinstance(value, dict):
        props = schema.get('properties')
        if props is None:
            # The only free-form model field on these Task DTOs is Scheduled
            # reward, which is projected using its fixed Wire before parsing.
            raise ValueError('Unbounded public object.')
        if any(k not in value for k in schema.get('required', ())):
            raise ValueError('Missing public field.')
        return {k: project(s, value[k], root=root) for k, s in props.items() if k in value}
    if type(value) is list:
        if 'items' not in schema:
            if not value and schema.get('maxItems')==0:
                return []
            raise ValueError('Unbounded public array.')
        return [project(schema['items'], x, root=root) for x in value]
    return value


def model_data(model, value, *, dict_fields=None):
    schema = model.model_json_schema()
    for key, spec in (dict_fields or {}).items():
        schema['properties'][key] = spec
    return project(schema, value)


def task_data(model, value, kind, version, *, task_id=None, dict_fields=None):
    identity(value, kind, version, task_id=task_id)
    return model_data(model, value, dict_fields=dict_fields)


def parse(model, value):
    with public_read():
        return model.model_validate(value)


def check_activity(value):
    from ._contract_schema import validate_economic_revision
    if 'activity_map_epoch' in value:
        validate_economic_revision(value['activity_map_epoch'])


def limited_identity(value):
    """Existing unsupported/update-required read path, not an execution DTO."""
    fields = ('task_id', 'task_type', 'task_definition_version', 'schema_version', 'task_definition_digest')
    projected = {k: value[k] for k in fields}
    validate_task_id(projected['task_id'])
    if any(type(projected[k]) is not str or not projected[k] or len(projected[k]) > 256 for k in fields):
        raise ValueError('Invalid unsupported Task identity.')
    if re.fullmatch('[0-9a-f]{64}', projected['task_definition_digest']) is None:
        raise ValueError('Invalid unsupported Task digest.')
    return projected


def discovery_row_data(value, version, *, detail):
    from . import task_models as m
    if version == '1.1.0':
        # Preserve the fixed wire fields required by the V11 model's validator.
        from ._contract_schema import load_economic_pack
        from .task_v2_contract import decode_json_object
        name = 'task-detail' if detail else 'task'
        schema = decode_json_object(load_economic_pack('discovery_mag')['resources'][name+'.schema.json'], 2097152)
        return project(schema, value)
    if version != '1.0.0':
        raise ValueError('Unsupported Discovery definition.')
    return model_data(m.AgentTask if detail else m.AgentTaskListItem, value)


def discovery_transport_data(value, *, detail, version, limit, cursor):
    # This projection precedes the shared operation bearer redactor.
    if detail:
        return discovery_row_data(value, value.get('task_definition_version'), detail=True)
    schema = 'ln_church.agent_task_page.v1_1' if version == '1.1.0' else 'ln_church.agent_task_page.v1'
    data = page_parts(value, schema, limit=limit, cursor=cursor)
    data['tasks'] = [discovery_row_data(row, version, detail=False) for row in data['tasks']]
    return data
