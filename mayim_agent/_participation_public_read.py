"""Narrow post-identity projection for the participation-condition field.

The caller must already have verified Task identity/digest against the
DC-fixed supported tuple and selected its Task schema. No tuple or pack is
registered here. Other fields' and versions' generic projection is unchanged.
"""
from ._contract_schema import validate
from ._public_task_read import project


def project_public_conditions(payload, task_schema, *, root):
    """Return only the producer-defined, explicitly selected public branch.

    The schema/root come from the same verified pack, not the response.
    A standalone Structured task has the fixed custom evaluation profile and
    no aps_kind. Never infer visibility from rules/target presence.
    """
    try:
        props = task_schema['properties']
        for key in ('task_type', 'task_definition_version', 'schema_version'):
            fixed = props[key]['const']
            if type(fixed) is not str or payload[key] != fixed:
                raise ValueError
        kind = payload['task_type']
        raw = payload['participation_conditions']
        if type(raw) is not dict:
            raise ValueError
        if kind == 'endpoint_choice_reason.v2':
            if 'aps_kind' in payload:
                raise ValueError
            branch = props['participation_conditions']
            blind = False
        elif kind == 'structured_response.v3':
            profile = payload['evaluation_profile_id']
            if type(profile) is not str or not profile:
                raise ValueError
            if 'aps_kind' not in payload:
                if profile != 'structured-response-custom.v1':
                    raise ValueError
                blind = False
            else:
                aps_kind = payload['aps_kind']
                validate(props['aps_kind'], aps_kind, root=root)
                if profile == 'structured-response-custom.v1':
                    raise ValueError
                blind = aps_kind == 'BLIND'
                if blind != (profile == 'aps-blind.v1'):
                    raise ValueError
            # Select the producer's explicit if/then/else visibility branch,
            # not the ambiguous generic oneOf.
            rules = [rule for rule in task_schema.get('allOf', ())
                     if rule.get('if', {}).get('properties', {}).get('aps_kind', {}).get('const') == 'BLIND'
                     and 'aps_kind' in rule.get('if', {}).get('required', ())
                     and 'participation_conditions' in rule.get('then', {}).get('properties', {})
                     and 'participation_conditions' in rule.get('else', {}).get('properties', {})]
            if len(rules) != 1:
                raise ValueError
            branch = rules[0]['then' if blind else 'else']['properties']['participation_conditions']
        else:
            raise ValueError
        names = {'country_rule', 'prior_restricted'}
        if not blind:
            names |= {'rules', 'retry_policy'}
        if set(branch.get('properties', {})) != names or not names <= set(branch.get('required', ())):
            raise ValueError
        # A BLIND Task with open condition keys is inconsistent. Unknown
        # extension fields are not copied by the existing closed projector.
        if blind and {'rules', 'retry_policy'} & set(raw):
            raise ValueError
        result = project(branch, raw, root=root)
        validate(branch, result, root=root)
        if set(result) != names:
            raise ValueError
        return result
    except (KeyError, TypeError, AttributeError, ValueError):
        raise ValueError('Invalid public participation conditions.') from None
