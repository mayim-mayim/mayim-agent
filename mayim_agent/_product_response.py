"""Projection of official *product* responses, not Task discovery or execution.

Walk only the fields that the consumer uses. Closed producer schemas describe
those fields; additional response members are never inspected or copied.
Request, signature, proof and Claim validators continue to use their original
strict contracts.
"""
from ._contract_schema import validate

def fields(value, required, optional=()):
    if type(value) is not dict:
        raise ValueError('Invalid product response object.')
    if any(key not in value for key in required):
        raise ValueError('Missing product response field.')
    return {key: value[key] for key in (*required, *optional) if key in value}


def project(schema, value, *, root=None):
    """Select the used shape; validate only selected scalar types/precision.

    Open dictionaries/arrays require an explicit consumer value schema.
    Dictionary maps with a value schema are themselves product data (e.g.
    item statistics keyed by question ID), not response extensions.
    """
    root = schema if root is None else root
    if '$ref' in schema:
        ref = schema['$ref']
        if not ref.startswith('#/$defs/'):
            raise ValueError('Unknown product response schema.')
        return project(root['$defs'][ref.split('/')[-1]], value, root=root)
    if 'const' in schema:
        fixed = schema['const']
        if type(fixed) is dict:
            return project({'type':'object','properties':{k:{'const':v} for k,v in fixed.items()},
                            'required':list(fixed)}, value, root=root)
        if type(fixed) is list:
            if type(value) is not list or len(value) != len(fixed):
                raise ValueError('Invalid fixed response value.')
            return [project({'const':f},v,root=root) for f,v in zip(fixed,value)]
        validate({'const':fixed}, value)
        return value
    if 'enum' in schema and any(type(x) in (dict,list) for x in schema['enum']):
        choices = [{'const':x} for x in schema['enum']]
    else:
        choices = schema.get('oneOf', schema.get('anyOf'))
    if choices:
        results=[]
        for choice in choices:
            try:
                results.append(project(choice,value,root=root))
            except (ValueError,KeyError,TypeError):
                continue
        if not results or any(result != results[0] for result in results):
            raise ValueError('Invalid product response variant.')
        return results[0]
    if type(value) is dict:
        types=schema.get('type')
        if types is not None and 'object' not in ([types] if type(types) is str else types):
            raise ValueError('Invalid product response type.')
        props=schema.get('properties',{})
        selected=fields(value,schema.get('required',()),props)
        result={k:project(props[k],v,root=root) for k,v in selected.items() if k in props}
        entries=schema.get('additionalProperties')
        if type(entries) is dict:
            # This dictionary is an actual set of named data values, not a
            # record with unknown extension fields.
            for k,v in value.items():
                if k not in props:
                    result[k]=project(entries,v,root=root)
        elif not props and schema.get('additionalProperties') is not False:
            raise ValueError('Unbounded product response object.')
        return result
    if type(value) is list:
        types=schema.get('type')
        if types is not None and 'array' not in ([types] if type(types) is str else types):
            raise ValueError('Invalid product response type.')
        if 'items' not in schema:
            if not value and schema.get('maxItems')==0:
                return []
            raise ValueError('Unbounded product response array.')
        return [project(schema['items'],item,root=root) for item in value]
    scalar={k:schema[k] for k in ('type','enum','pattern','format','minLength','maxLength','minimum','maximum') if k in schema}
    if not scalar:
        raise ValueError('Unbounded product response scalar.')
    validate(scalar,value)
    return value


def economic_wire(family, kind, value):
    """Use the original pack to select output values without full-wire checks."""
    import json
    from ._contract_schema import load_economic_pack
    if family in ('choice', 'structured') and value.get('schema_version','').endswith(
            '.v2_6' if family == 'choice' else '.v3_4'):
        family += '_participation'
    if family in ('choice','structured'):
        suffix='.v2_5' if family=='choice' else '.v3_3'
        if value.get('schema_version','').endswith(suffix):
            family += '_review'
    if family in ('immediate','paid','choice','structured') and value.get('schema_version','').endswith(('.v2_4','.v3_2')):
        family += '_mag'
    resources=load_economic_pack(family)['resources']
    if family in ('paid','paid_mag','choice','choice_mag','choice_review','choice_participation'):
        root=json.loads(resources['wire-contract.json'])
        schema=root['$defs'][kind]
    else:
        root=schema=json.loads(resources[kind+'.schema.json'])
    return project(schema,value,root=root)
