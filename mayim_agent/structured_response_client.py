"""Explicit v3 responder actions and finite recovery of the saved operation."""
from __future__ import annotations
from dataclasses import dataclass
import secrets
import time

from . import structured_response_contract as c
from . import _public_task_read as pr
from .structured_response_models import (
    StructuredResponseTask,StructuredResponseTaskPage,StructuredResponsePublicConditions,
    StructuredResponseClaimCredential,
    StructuredResponseContext,FrozenStructuredResponseReport,StructuredResponseCompletionReceipt,
    StructuredResponseSubmissionStatus,StructuredResponseCompletionResult,
)
from .structured_response_journal import StructuredResponseJournal
from .structured_response_transport import StructuredResponseTransport,StructuredResponseError,StructuredResponseAPIError,public_boundary


def _model(cls,payload):
    invalid=False
    try:
        return cls.model_validate(payload)
    except c.UnsupportedPublicConditionsTuple:
        raise StructuredResponseError('UNSUPPORTED_TUPLE',request_bytes_sent=False) from None
    except Exception:
        invalid=True
    if invalid:
        raise StructuredResponseError('RESPONSE_INVALID',request_bytes_sent=True)


@dataclass(frozen=True)
class StructuredResponseClaim:
    claim: StructuredResponseClaimCredential
    journal: StructuredResponseJournal

    def model_dump(self,**kwargs):
        return dict(claim=self.claim.model_dump(),journal_handle=self.journal.handle)


class StructuredResponseClient:
    def __init__(self,*,transport=None,access_quota=None,definition_version=None,monotonic=time.monotonic,sleep=time.sleep):
        if transport is not None and not isinstance(transport,StructuredResponseTransport):
            raise ValueError('Invalid structured response transport.')
        if definition_version is not None:
            c.validate_version(definition_version)
            if transport is not None and transport.definition_version != definition_version:
                raise ValueError('Structured transport version mismatch.')
        self._transport=transport or StructuredResponseTransport(access_quota=access_quota,definition_version=definition_version or c.TASK_DEFINITION_VERSION)
        self._owns_transport=transport is None
        self._clock=monotonic
        self._sleep=sleep
        self._closed=False

    def __enter__(self):
        self._open();return self

    def __exit__(self,*args):
        self.close()

    def close(self):
        self._closed=True
        if self._owns_transport:
            self._transport.close()

    def _open(self):
        if self._closed:
            raise StructuredResponseError('CLIENT_CLOSED',request_bytes_sent=False)

    def _journal(self,value):
        self._open()
        if not isinstance(value,StructuredResponseJournal):
            raise ValueError('Expected private structured response journal.')
        return value

    @public_boundary
    def list_tasks(self,limit=25,cursor=None,*,timeout_seconds=20.0):
        self._open()
        payload=self._transport.list_tasks(limit=limit,cursor=cursor,timeout_seconds=timeout_seconds)
        version=self._transport.definition_version
        try:
            data=pr.page_parts(payload,c.schema('agent_task_page',version),limit=limit,cursor=cursor)
            data['tasks']=[self._public_row(p,version) for p in data['tasks']]
            with pr.public_read():
                return _model(StructuredResponseTaskPage,data)
        except (ValueError,KeyError,TypeError):
            raise StructuredResponseError('RESPONSE_INVALID',request_bytes_sent=True) from None

    def _public_row(self,payload,version,task_id=None):
        pr.identity(payload,c.TASK_TYPE,version,task_id=task_id)
        # Closed projection from the local, pinned Wire (original Task fields
        # also include the adopted list-only refund unit).
        resources=c.pack_for(version)['resources']
        schema=c.decode_json_object(resources['task.schema.json'],2097152)
        root=schema
        if '$ref' in schema:
            schema=root['$defs'][schema['$ref'].split('/')[-1]]
        reward=schema['properties']['reward']
        if 'properties' not in reward:
            reward.update(properties={
                'normal_amount_atomic':{'type':'string'},
                'compensation_amount_atomic':{'type':'string'},
                'quality_cutoff':{'const':'0.30'},
                'full_reward_boundary':{'const':'0.70'},
                'boundary_behavior':{'const':'REDUCED_AT_EQUAL'},
            })
            reward['required']=list(reward['properties'])
        kind=payload.get('aps_kind')
        if version in ('3.3.0', '3.4.0') and kind=='PROFILE':
            # These fields belong to a different public variant.
            schema['properties'].pop('activity_map_policy_id')
            schema['properties'].pop('activity_map_epoch')
        if kind=='BLIND' and version != '3.4.0':
            # Select only the public mode/visibility. The disclosed source
            # identifier is not part of this variant of the public view.
            participation=schema['properties']['participation']
            participation['properties'].pop('source_task_id')
        context=payload.get('public_context')
        if isinstance(context,dict):
            # The older Task schema leaves public_context open; the pinned
            # requester context plus B4's public-field set supplies its shape.
            defs=c.decode_json_object(resources['requester-contract.json'],2097152)['$defs']
            context_schema=defs['context']
            context_schema['required']=[]
            props=context_schema['properties']
            # The public B4 snapshot is not the requester input DTO:
            # it can carry a textual purpose, empty field_parts and a
            # name-only target. Preserve these known forms without opening
            # the public object to arbitrary fields or changing the pack.
            props['purpose']={'anyOf':[props['purpose'],{'type':'string'}]}
            props['field_parts']={'anyOf':[props['field_parts'],{'type':'array','maxItems':0}]}
            props['purpose_source']={'enum':[*props['purpose_source']['enum'],'given']}
            target=defs['public_study']['properties']['target']
            if kind not in ('BLIND','PROFILE'):
                props['target']={**target,'required':['name']}
                props['comparison_candidates']={'type':'array','items':target}
            schema['properties']['public_context']=context_schema
        if version == '3.4.0':
            from ._participation_public_read import project_public_conditions
            conditions = project_public_conditions(payload, schema, root=root)
            # Project the rest with the established read-only rules; the
            # explicit visibility branch above handles the ambiguous union.
            del schema['properties']['participation_conditions']
            schema['required'].remove('participation_conditions')
            data = pr.project(schema, payload, root=root)
            data['participation_conditions'] = conditions
        else:
            data = pr.project(schema, payload, root=root)
        if version != '3.4.0' and kind=='BLIND' and data['participation'].get('source_visibility')=='withheld_for_blind':
            # The existing public representation of a withheld source is null.
            data['participation']['source_task_id']=None
        return data

    @public_boundary
    def get_task(self,task_id,*,timeout_seconds=20.0):
        self._open();c.validate_task_id(task_id)
        payload=self._transport.get_task(task_id,timeout_seconds=timeout_seconds)
        version=self._transport.definition_version
        try:
            if payload.get('task_id')!=task_id or payload.get('task_type')!=c.TASK_TYPE:
                raise ValueError('Invalid Task binding.')
            if c.supported_tuple(payload):
                data=self._public_row(payload,version,task_id)
            else:
                schema=payload.get('schema_version','')
                if not isinstance(schema,str) or not schema.startswith('ln_church.agent_task.'):
                    raise ValueError('Invalid public Task schema.')
                if payload.get('task_definition_version') in c.STRUCTURED_WIRE_VERSIONS and schema in [
                        c.schema('agent_task',v) for v in c.STRUCTURED_WIRE_VERSIONS] and schema != c.schema('agent_task',version):
                    raise ValueError('Invalid requested Task version.')
                data=pr.limited_identity(payload)
            with pr.public_read():
                return _model(StructuredResponseTask,data)
        except (ValueError,TypeError,KeyError):
            raise StructuredResponseError('RESPONSE_INVALID',request_bytes_sent=True) from None

    def _get_public_conditions(self,task_id,*,timeout_seconds):
        payload=self._transport.get_public_conditions(task_id,timeout_seconds=timeout_seconds)
        conditions=_model(StructuredResponsePublicConditions,payload)
        if conditions.task_id!=task_id or conditions.task_definition_version!=self._transport.definition_version:
            raise StructuredResponseError('RESPONSE_BINDING_INVALID',request_bytes_sent=True)
        return conditions

    @public_boundary
    def claim(self,task_id,agent_id,reward_address,idempotency_key,*,journal_directory,timeout_seconds=20.0):
        self._open()
        journal=StructuredResponseJournal(journal_directory,task_id=task_id,agent_id=agent_id,reward_address=reward_address,idempotency_key=idempotency_key)
        with journal.operation_guard():
            old=journal.load_claim()
            if old is not None:
                return StructuredResponseClaim(old,journal)
            task_id,key,body,started=journal.claim_request()
            task=journal.load_task()
            if not started and task is None:
                conditions=self._get_public_conditions(task_id,timeout_seconds=timeout_seconds)
                journal.save_conditions(conditions)
            elif task is not None:
                if task.task_definition_version != self._transport.definition_version:
                    raise StructuredResponseError('RESPONSE_BINDING_INVALID', request_bytes_sent=False)
                if isinstance(task, StructuredResponseTask):
                    c.require_tuple(task.model_dump())
            journal.begin_claim()
            live_access=self._transport.access_quota.has_operation('POST',c.PUBLIC_API_ORIGIN+c.task_claim_path(task_id),
                {'Content-Type':'application/json','Idempotency-Key':key},body)
            operation=self._transport.recover_claim if started and not live_access else self._transport.claim_task
            try:
                claim=_model(StructuredResponseClaimCredential,operation(task_id,body,idempotency_key=key,timeout_seconds=timeout_seconds))
                return StructuredResponseClaim(journal.save_claim(claim),journal)
            except StructuredResponseAPIError:
                raise
            except StructuredResponseError as e:
                raise StructuredResponseError('CLAIM_OUTCOME_UNKNOWN',request_bytes_sent=e.request_bytes_sent,journal_handle=journal.handle) from None

    @public_boundary
    def recover_claim(self,*,journal,timeout_seconds=20.0):
        journal=self._journal(journal)
        with journal.operation_guard():
            old=journal.load_claim()
            if old is not None:
                return old
            task_id,key,body,_=journal.claim_request()
            journal.begin_claim()
            claim=_model(StructuredResponseClaimCredential,self._transport.recover_claim(task_id,body,idempotency_key=key,timeout_seconds=timeout_seconds))
            return journal.save_claim(claim)

    @public_boundary
    def get_context(self,*,journal,timeout_seconds=20.0):
        journal=self._journal(journal)
        claim=journal.load_claim();task=journal.load_task()
        if claim is None or task is None:
            raise ValueError('Missing saved Claim.')
        result=_model(StructuredResponseContext,self._transport.get_context(claim.task_id,claim._claim_token_value(),timeout_seconds=timeout_seconds))
        if (result.task_id!=claim.task_id or result.execution_id!=claim.execution_id or result.context_id!=task.public_terms.get('context_id')
                or c.version_of(result.model_dump())!=claim.task_definition_version):
            raise StructuredResponseError('RESPONSE_BINDING_INVALID',request_bytes_sent=True)
        return result

    @public_boundary
    def prepare_answer(self,*,journal,shared_assumptions,items,submission_id=None,correction=False):
        journal=self._journal(journal)
        with journal.operation_guard():
            task=journal.load_task();claim=journal.load_claim()
            if task is None or claim is None:
                raise ValueError('Missing saved Claim.')
            terms=task.public_terms
            saved=journal.load_report()
            if (saved is not None and not correction
                    and submission_id in (None, saved.report['submission_id'])
                    and journal.completion_started()
                    and c.canonical_bytes(dict(shared_assumptions=shared_assumptions,items=items))
                    ==c.canonical_bytes({k:saved.report[k] for k in ('shared_assumptions','items')})):
                return journal.prepare_report(saved)
            answer=c.validate_answer(shared_assumptions,items,terms['items'],public_terms=terms)
            # Repeating an identical local preparation retains its original ID.
            if saved is not None and submission_id is None and not correction:
                submission_id=saved.report['submission_id']
            submission_id=submission_id or 'sub_'+secrets.token_hex(16)
            payload={k:getattr(claim,k) for k in ('task_id','task_type','task_definition_version','task_definition_digest','terms_digest','execution_id')}
            payload.update(schema_version=c.schema('task_completion',claim.task_definition_version),submission_id=submission_id,
                context_id=terms.get('context_id'),**answer)
            return journal.prepare_report(FrozenStructuredResponseReport.from_report(payload),correction=correction)

    def _bound(self,cls,payload,claim,report):
        value=_model(cls,payload)
        if (not value.matches(report) or c.parse_timestamp(value.received_at)>=c.parse_timestamp(claim.report_deadline)
                or claim.task_definition_version in c.STRUCTURED_ECONOMIC_PACKS and value.economic_terms_revision!=claim.economic_terms_revision):
            raise StructuredResponseError('RESPONSE_BINDING_INVALID',request_bytes_sent=True)
        if claim.task_definition_version in c.STRUCTURED_ECONOMIC_PACKS and isinstance(value, StructuredResponseSubmissionStatus):
            try:
                c.validate_saved_entitlement(value.model_dump(), claim.terms_snapshot)
            except ValueError:
                raise StructuredResponseError('RESPONSE_BINDING_INVALID',request_bytes_sent=True) from None
        return value

    def _status(self,claim,report,timeout_seconds):
        return self._bound(StructuredResponseSubmissionStatus,self._transport.get_submission_status(claim.task_id,
            report.report['submission_id'],claim._claim_token_value(),timeout_seconds=timeout_seconds),claim,report)

    @public_boundary
    def get_submission_status(self,*,journal,timeout_seconds=20.0):
        journal=self._journal(journal)
        with journal.operation_guard():
            claim=journal.load_claim();report=journal.load_report()
            if claim is None or report is None:
                raise ValueError('Missing saved answer binding.')
            value=self._status(claim,report,timeout_seconds)
            journal.record_result(StructuredResponseCompletionResult('accepted',status=value))
            return value

    @public_boundary
    def submit(self,*,journal,max_post_requests=3,timeout_seconds=90.0):
        return self._complete(journal,False,max_post_requests,timeout_seconds)

    @public_boundary
    def recover_completion(self,*,journal,max_post_requests=3,timeout_seconds=90.0):
        return self._complete(journal,True,max_post_requests,timeout_seconds)

    def _complete(self,journal,status_first,max_posts,timeout):
        journal=self._journal(journal)
        c.positive_bound(max_posts,'max_post_requests',integer=True,maximum=c.MAX_RECOVERY_POSTS)
        c.positive_bound(timeout,'timeout_seconds',maximum=c.MAX_RECOVERY_SECONDS)
        deadline=self._clock()+timeout
        posts=statuses=0
        result=StructuredResponseCompletionResult('unknown')
        def remaining():
            return min(20.0,deadline-self._clock())
        def pause(error):
            delay=error.retry_after_seconds or 0
            if delay>=deadline-self._clock() or delay>60:
                return False
            if delay:
                self._sleep(delay)
            return self._clock()<deadline
        with journal.operation_guard():
            task=journal.load_task();claim=journal.load_claim();report=journal.load_report()
            if task is None or claim is None or report is None:
                raise ValueError('Missing saved answer binding.')
            prior_unknown=journal.completion_started()
            need_status=status_first or prior_unknown
            while self._clock()<deadline:
                if need_status:
                    statuses+=1
                    try:
                        status=self._status(claim,report,remaining())
                        result=StructuredResponseCompletionResult('accepted',status=status,post_requests=posts,status_requests=statuses)
                        break
                    except StructuredResponseAPIError as e:
                        result=StructuredResponseCompletionResult('unknown',error_code=e.public_error_code,post_requests=posts,status_requests=statuses)
                        if journal.accepted() or e.status_code not in (404,429,503) or not pause(e):
                            break
                    except StructuredResponseError as e:
                        result=StructuredResponseCompletionResult('unknown',error_code=e.code,post_requests=posts,status_requests=statuses)
                        if journal.accepted():
                            break
                    need_status=False
                if posts>=max_posts or self._clock()>=deadline:
                    break
                # Mutation requires the fixed pack; read recovery remains possible after expiry.
                journal.record_dispatch();posts+=1
                try:
                    payload=self._transport.post_completion_bytes(claim.task_id,claim._claim_token_value(),report.report['submission_id'],report.canonical_bytes,timeout_seconds=remaining())
                    receipt=self._bound(StructuredResponseCompletionReceipt,payload,claim,report)
                    result=StructuredResponseCompletionResult('accepted',receipt=receipt,post_requests=posts,status_requests=statuses)
                    break
                except StructuredResponseAPIError as e:
                    result=StructuredResponseCompletionResult('unknown' if prior_unknown else 'rejected',error_code=e.public_error_code,post_requests=posts,status_requests=statuses)
                    if e.status_code in (429,503):
                        prior_unknown=True
                        result=StructuredResponseCompletionResult('unknown',error_code=e.public_error_code,post_requests=posts,status_requests=statuses)
                        if pause(e):
                            need_status=True;continue
                    break
                except StructuredResponseError as e:
                    prior_unknown=prior_unknown or e.request_bytes_sent is not False
                    result=StructuredResponseCompletionResult('unknown',error_code=e.code,post_requests=posts,status_requests=statuses)
                    need_status=True
            journal.record_result(result,first_definite=not prior_unknown)
        return result

    @public_boundary
    def abandon(self,*,journal,idempotency_key,timeout_seconds=20.0):
        journal=self._journal(journal)
        with journal.operation_guard():
            claim=journal.load_claim()
            if claim is None:
                raise ValueError('Missing saved Claim.')
            key=journal.abandon_key(idempotency_key)
            body=c.canonical_bytes(dict(schema_version=c.schema('agent_task_abandon_request',claim.task_definition_version),execution_id=claim.execution_id))
            value=self._transport.abandon_claim(claim.task_id,claim._claim_token_value(),body,idempotency_key=key,timeout_seconds=timeout_seconds)
            c.validate_wire('abandon_response', value)
            if (value.get('schema_version')!=c.schema('agent_task_abandon_response',claim.task_definition_version)
                    or value.get('task_id')!=claim.task_id or value.get('execution_id')!=claim.execution_id):
                raise StructuredResponseError('RESPONSE_BINDING_INVALID',request_bytes_sent=True)
            journal.record_abandoned()
            return value
