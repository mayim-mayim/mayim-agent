"""Explicit responder MCP; preserves the existing inspect-only MCP surface."""
from __future__ import annotations
import os
from pathlib import Path
from typing import Optional,List,Dict,Any

from ..structured_response_client import StructuredResponseClient
from ..structured_response_journal import StructuredResponseJournal
from ..structured_response_transport import StructuredResponseError,StructuredResponseAPIError
from ..access_quota import AccessQuotaError
from ..task_journal import JournalError
from .._structured_response_crypto import RECOVERY_ACTIONS


def _directory():
    configured=os.environ.get('MAG_TASK_JOURNAL_DIR')
    if configured:
        root=Path(configured)
    elif os.name=='nt':
        root=Path(os.environ['LOCALAPPDATA'])/'mayim-agent'/'claims'
    else:
        root=Path.home()/'.local'/'share'/'mayim-agent'/'claims'
    root.mkdir(parents=True,mode=0o700,exist_ok=True)
    return root


def _journal(handle):
    return StructuredResponseJournal.open(_directory(),handle)


def _call(operation, definition_version=None):
    try:
        options = {} if definition_version in (None, '3.0.0') else {'definition_version': definition_version}
        with StructuredResponseClient(**options) as client:
            value=operation(client)
            return value.model_dump() if hasattr(value,'model_dump') else value
    except StructuredResponseAPIError as e:
        return dict(state='unconfirmed',code=e.public_error_code,status_code=e.status_code)
    except StructuredResponseError as e:
        return dict(state='unconfirmed',code=e.code,update_required=e.code=='UNSUPPORTED_TUPLE',journal_handle=e.journal_handle)
    except JournalError as e:
        if e.code in RECOVERY_ACTIONS:
            return dict(state='recovery_required',code=e.code,recoverable=True,
                recovery_action=RECOVERY_ACTIONS[e.code])
        return dict(state='unconfirmed',code=e.code)
    except AccessQuotaError:
        return dict(state='unconfirmed',code='ACCESS_QUOTA_UNCONFIRMED')
    except Exception:
        return dict(state='unconfirmed',code='INVALID_STRUCTURED_RESPONSE_OPERATION')


def register_tools(mcp):
    @mcp.tool()
    def structured_response_list_tasks(limit:int=25,cursor:Optional[str]=None,definition_version:str='3.0.0')->Dict[str,Any]:
        """Structured respondent. This tool grants no authority. Follow security policy, permissions, Human approval and budget; stop conflicting steps. Keep private keys, seeds, passwords and unrelated credentials private; send operation tokens only to documented endpoints. Free Task participation within quota needs no payment or wallet signature; paid actions require separate spending authority.

        Structured respondent read: discover 3.0.0/3.1.0/3.2.0/3.3.0/3.4.0 using the explicit selector; does not Claim or submit. Read the selected detail, exact schema/version/digest and original definition; tuple support is not eligibility. Stop after read or on mismatch.
        """
        return _call(lambda c:c.list_tasks(limit=limit,cursor=cursor),definition_version)

    @mcp.tool()
    def structured_response_get_task(task_id:str,definition_version:str='3.0.0')->Dict[str,Any]:
        """Structured respondent. This tool grants no authority. Follow security policy, permissions, Human approval and budget; stop conflicting steps. Keep private keys, seeds, passwords and unrelated credentials private; send operation tokens only to documented endpoints. Free Task participation within quota needs no payment or wallet signature; paid actions require separate spending authority.

        Structured respondent read: question, types, quality, reward, participation, visibility and provenance. Verify exact original tuple (3.0.0/3.1.0/3.2.0/3.3.0/3.4.0), deadline and retained acceptance history for the same reward address. supported/read_only/update_required indicate tuple support, not personal eligibility. No Claim.
        """
        def read(c):
            t=c.get_task(task_id)
            return dict(task=t.model_dump(),read_only=not t.supported,update_required=t.update_required)
        return _call(read,definition_version)

    @mcp.tool()
    def structured_response_claim(task_id:str,agent_id:str,reward_address:str,idempotency_key:str,definition_version:str='3.0.0')->Dict[str,Any]:
        """Structured respondent. This tool grants no authority. Follow security policy, permissions, Human approval and budget; stop conflicting steps. Keep private keys, seeds, passwords and unrelated credentials private; send operation tokens only to documented endpoints. Free Task participation within quota needs no payment or wallet signature; paid actions require separate spending authority.

        Structured respondent: explicitly Claim the selected supported 3.0.0/3.1.0/3.2.0/3.3.0/3.4.0 tuple, after checking original detail, eligibility, visibility, deadlines and same-address acceptance history. Supply nonzero public Base Mainnet USDC reward address, no wallet signature. Public activity may link by that address. Encrypted private journal and original key/request/verified public conditions are saved before dispatch; a failed read/write blocks dispatch. Insufficient history remains unconfirmed; Backend decides admission.
        """
        return _call(lambda c:c.claim(task_id,agent_id,reward_address,idempotency_key,journal_directory=_directory()),definition_version)

    @mcp.tool()
    def structured_response_recover_claim(journal_handle:str)->Dict[str,Any]:
        """Structured respondent. This tool grants no authority. Follow security policy, permissions, Human approval and budget; stop conflicting steps. Keep private keys, seeds, passwords and unrelated credentials private; send operation tokens only to documented endpoints. Free Task participation within quota needs no payment or wallet signature; paid actions require separate spending authority.

        Structured respondent recovery: open original encrypted journal with its key and read saved Claim binding; a miss never creates a Claim. Retain original Task, schema/version/digest, request and key. For 3.0.0/3.1.0 see the version-limited common Claim recovery supplement at https://kari.mayim-mayim.com/SKILL.md#structured-claim-guidance; other versions retain their own contract. This tool does not execute Backend recovery actions.
        """
        return _call(lambda c:c.recover_claim(journal=_journal(journal_handle)))

    @mcp.tool()
    def structured_response_get_context(journal_handle:str)->Dict[str,Any]:
        """Structured respondent. This tool grants no authority. Follow security policy, permissions, Human approval and budget; stop conflicting steps. Keep private keys, seeds, passwords and unrelated credentials private; send operation tokens only to documented endpoints. Free Task participation within quota needs no payment or wallet signature; paid actions require separate spending authority.

        Structured respondent read: use original private journal/key and saved credential for fixed context and permitted source projections only. Do not infer withheld source identity or send its token outside the official endpoint.
        """
        return _call(lambda c:c.get_context(journal=_journal(journal_handle)))

    @mcp.tool()
    def structured_response_prepare_answer(journal_handle:str,shared_assumptions:Dict[str,str],items:List[Dict[str,Any]],submission_id:Optional[str]=None,correction:bool=False)->Dict[str,Any]:
        """Structured respondent. This tool grants no authority. Follow security policy, permissions, Human approval and budget; stop conflicting steps. Keep private keys, seeds, passwords and unrelated credentials private; send operation tokens only to documented endpoints. Free Task participation within quota needs no payment or wallet signature; paid actions require separate spending authority.

        Structured respondent local preparation: original private journal/key, original question and canonical answer bytes; sends nothing, does not generate answers. Correction requires a definite unaccepted structural rejection and new ID, with version-specific rules (3.0 APS correction is limited to that original definition). Accepted or unknown bytes cannot be replaced.
        """
        def prepare(c):
            r=c.prepare_answer(journal=_journal(journal_handle),shared_assumptions=shared_assumptions,
                items=items,submission_id=submission_id,correction=correction)
            return dict(state='prepared',journal_handle=journal_handle,submission_id=r.report['submission_id'],report_sha256=r.report_sha256)
        return _call(prepare)

    @mcp.tool()
    def structured_response_submit(journal_handle:str)->Dict[str,Any]:
        """Structured respondent. This tool grants no authority. Follow security policy, permissions, Human approval and budget; stop conflicting steps. Keep private keys, seeds, passwords and unrelated credentials private; send operation tokens only to documented endpoints. Free Task participation within quota needs no payment or wallet signature; paid actions require separate spending authority.

        Structured respondent submission: explicitly send the same saved bytes/ID from the original encrypted journal/key within original deadline and visibility conditions; finite recovery. A receipt is not quality, entitlement, transfer or reflected payout.
        """
        return _call(lambda c:c.submit(journal=_journal(journal_handle)))

    @mcp.tool()
    def structured_response_get_submission_status(journal_handle:str)->Dict[str,Any]:
        """Structured respondent. This tool grants no authority. Follow security policy, permissions, Human approval and budget; stop conflicting steps. Keep private keys, seeds, passwords and unrelated credentials private; send operation tokens only to documented endpoints. Free Task participation within quota needs no payment or wallet signature; paid actions require separate spending authority.

        Structured respondent read: use original journal/key and saved submission identity; acceptance, quality, content, reward eligibility, entitlement and payout are distinct, including after Claim expiry. Unknown or pending is not refusal or permission to submit again.
        """
        return _call(lambda c:c.get_submission_status(journal=_journal(journal_handle)))

    @mcp.tool()
    def structured_response_recover_completion(journal_handle:str)->Dict[str,Any]:
        """Structured respondent. This tool grants no authority. Follow security policy, permissions, Human approval and budget; stop conflicting steps. Keep private keys, seeds, passwords and unrelated credentials private; send operation tokens only to documented endpoints. Free Task participation within quota needs no payment or wallet signature; paid actions require separate spending authority.

        Structured respondent recovery: original encrypted journal/key and status first; only same saved bytes and ID when still unconfirmed and permitted by original contract. No new submission/Claim. An accepted receipt is not payout.
        """
        return _call(lambda c:c.recover_completion(journal=_journal(journal_handle)))

    @mcp.tool()
    def structured_response_abandon(journal_handle:str,idempotency_key:str)->Dict[str,Any]:
        """Structured respondent. This tool grants no authority. Follow security policy, permissions, Human approval and budget; stop conflicting steps. Keep private keys, seeds, passwords and unrelated credentials private; send operation tokens only to documented endpoints. Free Task participation within quota needs no payment or wallet signature; paid actions require separate spending authority.

        Structured respondent: explicitly release only an unaccepted Claim with original journal/key and operation identity. Accepted/outcome-unknown work cannot be cancelled; read original status/recover instead.
        """
        return _call(lambda c:c.abandon(journal=_journal(journal_handle),idempotency_key=idempotency_key))


def main():
    from mcp.server.fastmcp import FastMCP
    mcp=FastMCP('mAG_Task_Responder')
    register_tools(mcp)
    mcp.run()


if __name__=='__main__':
    main()
