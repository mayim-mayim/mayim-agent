"""Immutable responder views; credentials and original bytes remain private."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta
import hashlib
import json
import math

from . import structured_response_contract as c
from . import _public_task_read as pr


def _public(value):
    if isinstance(value, dict):
        return {k: ('<redacted>' if any(s in k.lower() for s in
                ('token','authorization','secret','credential','private_key')) else _public(v))
                for k,v in value.items()}
    if isinstance(value, list):
        return [_public(v) for v in value]
    return value


class _View:
    __slots__ = ('_bytes', '_official_public_read')

    def __init__(self, payload):
        failure = None
        try:
            owned = c.decode_json_object(self._encode(payload),4194304)
            self._validate(owned)
            object.__setattr__(self, '_bytes', self._encode(owned))
            object.__setattr__(self, '_official_public_read', pr.reading())
        except c.UnsupportedPublicConditionsTuple as exc:
            failure = c.UnsupportedPublicConditionsTuple(str(exc))
        except Exception:
            failure = ValueError('Invalid structured response wire value.')
        if failure is not None:
            raise failure

    def __setattr__(self, key, value):
        raise TypeError('Immutable structured response view.')

    def __repr__(self):
        return type(self).__name__ + '(<redacted>)'

    @staticmethod
    def _encode(payload):
        return c.canonical_bytes(payload, 4194304)

    def _validate(self, payload):
        pass

    @classmethod
    def model_validate(cls, payload):
        if isinstance(payload, cls):
            payload = payload._private_payload()
        return cls(payload)

    def _private_payload(self):
        return c.decode_json_object(self._bytes,4194304)

    def model_dump(self, **kwargs):
        payload = self._private_payload()
        if self._official_public_read:
            return payload
        return _public(payload)

    def model_dump_json(self, **kwargs):
        return json.dumps(self.model_dump(), ensure_ascii=False)

    def __getattr__(self, key):
        if key.startswith('_'):
            raise AttributeError(key)
        payload = self.model_dump()
        if key not in payload:
            raise AttributeError(key)
        return payload[key]


class StructuredResponseTask(_View):
    def _validate(self, p):
        c.validate_task_id(p['task_id'])
        for key in ('schema_version','task_type','task_definition_version'):
            c.text(p[key], 256, nonempty=True)
        c.validate_sha256(p['task_definition_digest'])
        if pr.reading():
            if not c.supported_tuple(p):
                safe = pr.limited_identity(p)
                p.clear()
                p.update(safe)
                return
            c.validate_wire('task', p)
            c.validate_sha256(p['terms_digest'])
            pr.check_activity(p)
            from ._contract_schema import validate_atomic_amount
            validate_atomic_amount(p['registration_amount_atomic'])
            for key in ('normal_amount_atomic','compensation_amount_atomic'):
                validate_atomic_amount(p['reward'][key])
            if c.version_of(p) in c.STRUCTURED_ECONOMIC_PACKS:
                c.validate_economics(c.terms_snapshot(p))
            if p.get('context_id') is not None:
                c.validate_opaque_id(p['context_id'], 'context_id')
            if c.version_of(p) != '3.4.0':
                c.validate_participation(p['participation'])
            return
        if c.supported_tuple(p):
            c.validate_wire('task', p)
            c.validate_sha256(p['terms_digest'])
            c.validate_terms(p)
            c.validate_definition_items(p['items'])
            if p.get('context_id') is not None:
                c.validate_opaque_id(p['context_id'], 'context_id')
            if c.version_of(p) != '3.4.0':
                c.validate_participation(p['participation'])
            if (p['capacity_total'] != p['capacity_reserved'] + p['capacity_quality_pending']
                    + p['capacity_consumed'] + p['capacity_available']
                    or p['capacity_compensated'] > p['capacity_consumed']):
                raise ValueError('Invalid structured response capacity snapshot.')

    @property
    def supported(self):
        return c.supported_tuple(self._private_payload())

    @property
    def update_required(self):
        return not self.supported

    @property
    def public_terms(self):
        payload = self.model_dump()
        c.require_tuple(payload)
        c.validate_terms(payload)
        return c.terms_snapshot(payload)

    def model_dump(self, **kwargs):
        # Preserve the read-only wire view; do not synthesize old-family fields.
        return super().model_dump(**kwargs)


class StructuredResponsePublicConditions(_View):
    """Pinned Task conditions with no recruitment or capacity snapshot."""

    def _validate(self, payload):
        c.validate_public_conditions(payload)
        if _public(payload) != payload:
            raise ValueError('Non-public data in public conditions.')

    @property
    def public_terms(self):
        return self._private_payload()['public_terms']

    @property
    def context_id(self):
        return self.public_terms['context_id']


class StructuredResponseTaskPage(_View):
    def _validate(self, p):
        version = c.version_of(p)
        if set(p) != {'schema_version', 'tasks', 'next_cursor'} or p['schema_version'] != c.schema('agent_task_page', version):
            raise ValueError('Invalid discovery envelope.')
        if type(p.get('tasks')) is not list or len(p['tasks']) > 100:
            raise ValueError('Invalid discovery page.')
        for item in p['tasks']:
            StructuredResponseTask(item)
        c.cursor(p.get('next_cursor'))

    @property
    def tasks(self):
        if self._official_public_read:
            with pr.public_read():
                return tuple(StructuredResponseTask(p) for p in self._private_payload()['tasks'])
        return tuple(StructuredResponseTask(p) for p in self._private_payload()['tasks'])


class StructuredResponseClaimCredential(_View):
    def _validate(self, p):
        c.validate_wire('claim', p)
        version = c.version_of(p)
        if p['schema_version'] != c.schema('agent_task_claim_response', version):
            raise ValueError('Invalid Claim tuple.')
        c.require_identity(p)
        if version in c.STRUCTURED_ECONOMIC_PACKS:
            terms = p['terms_snapshot']
            c.validate_economics(terms)
            if (c.digest(terms) != p['terms_digest']
                    or terms['economic_terms_revision'] != p['economic_terms_revision']
                    or any(terms[k] != p[k] for k in ('task_type','task_definition_version','task_definition_digest','context_id'))):
                raise ValueError('Invalid Claim economic authority.')
        c.validate_task_id(p['task_id']); c.execution_id(p['execution_id'])
        c.validate_sha256(p['task_definition_digest']); c.validate_sha256(p['terms_digest'])
        c.address(p['reward_address']); c.validate_claim_token(p['claim_token'])
        if p.get('context_id') is not None:
            c.validate_opaque_id(p['context_id'], 'context_id')
        if c.parse_timestamp(p['report_deadline']) - c.parse_timestamp(p['claim_accepted_at']) != timedelta(minutes=10):
            raise ValueError('Invalid Claim window.')
        if p.get('reward_address_control_verified') not in (None, False):
            raise ValueError('Claim is not wallet control authentication.')

    def model_dump(self, **kwargs):
        p = super().model_dump(**kwargs)
        p.pop('claim_token', None)
        return p

    def _claim_token_value(self):
        return self._private_payload()['claim_token']

    def __reduce_ex__(self, protocol):
        raise TypeError('Private credentials cannot be pickled.')

    def __getstate__(self):
        raise TypeError('Private credentials cannot be pickled.')


@dataclass(frozen=True, repr=False)
class FrozenStructuredResponseReport:
    canonical_bytes: bytes = field(repr=False)
    report_sha256: str

    def __repr__(self):
        return 'FrozenStructuredResponseReport(<private>, sha256=' + self.report_sha256 + ')'

    @property
    def report(self):
        return c.decode_json_object(self.canonical_bytes, c.MAX_REPORT_BYTES)

    @classmethod
    def from_report(cls, report):
        raw = c.canonical_bytes(report)
        return cls.from_bytes(raw)

    @classmethod
    def from_bytes(cls, raw):
        p = c.decode_json_object(raw, c.MAX_REPORT_BYTES)
        c.validate_wire('completion', p)
        fields = {'schema_version','task_id','task_type','task_definition_version','task_definition_digest',
                  'terms_digest','execution_id','submission_id','context_id','shared_assumptions','items'}
        if (set(p) != fields or p['schema_version'] != c.schema('task_completion', c.version_of(p))
                or p['task_type'] != c.TASK_TYPE):
            raise ValueError('Invalid completion fields.')
        c.require_identity(p)
        c.validate_task_id(p['task_id']); c.execution_id(p['execution_id'])
        c.validate_submission_id(p['submission_id'])
        c.validate_sha256(p['task_definition_digest']); c.validate_sha256(p['terms_digest'])
        if p['context_id'] is not None:
            c.validate_opaque_id(p['context_id'], 'context_id')
        canonical = c.canonical_bytes(p)
        if canonical != raw:
            raise ValueError('Expected canonical completion bytes.')
        return cls(canonical, hashlib.sha256(canonical).hexdigest())

    def validate_binding(self, task, claim, *, validate_answer=True):
        terms = task.public_terms
        p = self.report
        for key in ('task_id','task_type','task_definition_version','task_definition_digest','terms_digest'):
            if p[key] != getattr(task,key) or p[key] != getattr(claim,key):
                raise ValueError('Answer binding mismatch.')
        if p['execution_id'] != claim.execution_id or p['context_id'] != terms.get('context_id'):
            raise ValueError('Answer context binding mismatch.')
        claim_wire = claim.model_dump()
        if 'context_id' in claim_wire and claim_wire['context_id'] != p['context_id']:
            raise ValueError('Answer Claim context binding mismatch.')
        if validate_answer:
            answer = c.validate_answer(p['shared_assumptions'], p['items'], terms['items'],
                                       public_terms=terms)
            if answer['items'] != p['items']:
                raise ValueError('Answer item order mismatch.')
        return self


class StructuredResponseCompletionReceipt(_View):
    def _validate(self, p):
        c.validate_wire('receipt', p)
        fields = {'schema_version','task_id','execution_id','submission_id','report_sha256',
                  'received_at','evaluation_deadline','state'}
        version = c.version_of(p)
        if version in c.STRUCTURED_ECONOMIC_PACKS:
            from ._contract_schema import validate_economic_revision
            fields |= {'economic_terms_revision','terms_digest'}
            validate_economic_revision(p['economic_terms_revision'])
            c.validate_sha256(p['terms_digest'])
        if set(p) != fields or p['schema_version'] != c.schema('task_completion_receipt', version) or p['state'] != 'accepted':
            raise ValueError('Invalid completion receipt.')
        c.validate_task_id(p['task_id']); c.execution_id(p['execution_id'])
        c.validate_submission_id(p['submission_id']); c.validate_sha256(p['report_sha256'])
        if c.parse_timestamp(p['evaluation_deadline']) - c.parse_timestamp(p['received_at']) != timedelta(minutes=30):
            raise ValueError('Invalid evaluation deadline.')

    def matches(self, report):
        p = report.report
        return (all(getattr(self,k) == p[k] for k in ('task_id','execution_id','submission_id'))
                and c.version_of(self._private_payload()) == c.version_of(p)
                and (c.version_of(p) == '3.0.0' or self.terms_digest == p['terms_digest'])
                and self.report_sha256 == report.report_sha256)


class StructuredResponseSubmissionStatus(StructuredResponseCompletionReceipt):
    def model_dump(self, **kwargs):
        value = super().model_dump(**kwargs)
        if c.version_of(value) in ('3.3.0', '3.4.0'):
            for section, fields in {
                'quality': ('state', 'required_values', 'Q', 'Q_fraction', 'amount_atomic'),
                'content': ('state', 'items'),
                'entitlement': ('state', 'kind', 'amount_atomic', 'entitlement_id', 'terminal_revision', 'approved_at'),
                'payout': ('state', 'transaction_hash', 'paid_confirmed_at'),
            }.items():
                value[section] = {key: value[section][key] for key in fields if key in value[section]}
            value['content']['items'] = [
                {key: item[key] for key in ('item_id', 'propositions', 'quality', 'reason', 'state', 'value')
                 if key in item}
                for item in value['content'].get('items', [])
            ]
        return value

    def _validate(self, p):
        c.validate_wire('status', p)
        version = c.version_of(p)
        receipt = {k:p[k] for k in ('task_id','execution_id','submission_id','report_sha256',
                                   'received_at','evaluation_deadline')}
        receipt['state'] = 'accepted'
        receipt['schema_version'] = c.schema('task_completion_receipt', version)
        if version in c.STRUCTURED_ECONOMIC_PACKS:
            receipt.update({k:p[k] for k in ('economic_terms_revision','terms_digest')})
        super()._validate(receipt)
        if p['schema_version'] != c.schema('task_submission_status', version):
            raise ValueError('Invalid status schema.')
        for field in ('quality','content','entitlement','payout'):
            if type(p[field]) is not dict or type(p[field].get('state')) is not str:
                raise ValueError('Missing independent status.')
        if type(p['analysis_eligible']) is not bool or p['analysis_exclusion_reason'] is not None and type(p['analysis_exclusion_reason']) is not str:
            raise ValueError('Invalid analysis eligibility.')
        amount = p['entitlement']['amount_atomic']
        if amount is not None and (type(amount) is not str or not amount.isascii() or not amount.isdecimal()):
            raise ValueError('Invalid atomic entitlement amount.')
        if version in ('3.3.0', '3.4.0'):
            from .task_activity_conditions import validate_reward_eligibility
            validate_reward_eligibility(p, p['entitlement']['state'] == 'FINAL', amount)
        original = FrozenStructuredResponseReport.from_report(p['report'])
        if (original.report_sha256 != p['report_sha256']
                or c.version_of(original.report) != version
                or any(original.report[k] != p[k] for k in ('task_id','execution_id','submission_id','context_id'))
                or version in c.STRUCTURED_ECONOMIC_PACKS and original.report['terms_digest'] != p['terms_digest']):
            raise ValueError('Invalid original submission binding.')

    @property
    def state(self):
        # A bound status proves receipt; this is not an added wire field.
        return 'accepted'


class StructuredResponseContext(_View):
    @staticmethod
    def _encode(payload):
        # Context is an authenticated, read-only server projection, not a
        # signed or submitted JCS report. Its open prior/context objects may
        # contain finite fractional aggregate values. Keep the existing JSON
        # domain and byte bound, except for these receive-only numbers.
        def check(value):
            kind = type(value)
            if kind is float:
                if not math.isfinite(value):
                    raise ValueError('Invalid context number.')
            elif kind is int:
                if abs(value) > 9007199254740991:
                    raise ValueError('Invalid context integer.')
            elif kind is dict:
                if any(type(key) is not str for key in value):
                    raise ValueError('Invalid context field.')
                for child in value.values():
                    check(child)
            elif kind in (list, tuple):
                for child in value:
                    check(child)
            elif kind not in (str, bool, type(None)):
                raise ValueError('Invalid context value.')

        check(payload)
        raw = json.dumps(payload, ensure_ascii=False, allow_nan=False,
                         separators=(',', ':')).encode('utf-8')
        if len(raw) > 4194304:
            raise ValueError('Structured response exceeds byte limit.')
        return raw

    def _validate(self, p):
        c.validate_wire('context', p)
        if p['schema_version'] != c.schema('task_context', c.version_of(p)):
            raise ValueError('Invalid context schema.')
        c.validate_task_id(p['task_id']); c.execution_id(p['execution_id'])
        if p['context_id'] is not None:
            c.validate_opaque_id(p['context_id'], 'context_id')


@dataclass(frozen=True)
class StructuredResponseCompletionResult:
    state: str
    receipt: object = None
    status: object = None
    error_code: str = None
    post_requests: int = 0
    status_requests: int = 0

    def model_dump(self, **kwargs):
        return dict(state=self.state, receipt=self.receipt.model_dump() if self.receipt else None,
                    status=self.status.model_dump() if self.status else None, error_code=self.error_code,
                    post_requests=self.post_requests,status_requests=self.status_requests)
