"""Private GCIE transaction capture. Explicit domain hooks; no HTTP body logging."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import json, math, os, re
from uuid import uuid4
from sqlalchemy import String, Integer, DateTime, JSON, ForeignKey, UniqueConstraint, select, text, update, delete
from sqlalchemy.orm import Mapped, mapped_column, Session
from app.database import Base

# 01A priority operations, not all HTTP traffic. No public MCP operations.
OPERATIONS = frozenset(('assistant.analyze','assistant.refine','assistant.retry',
    'biomechanics.analyze','biomechanics.lesson','psheet.analyze','assist.checkpoints',
    'assist.xfactor','workspace.position_metrics','workspace.screenshot','lesson.generate'))
SESSION_OPS = frozenset(('assistant.analyze','assistant.refine','assistant.retry','biomechanics.lesson','psheet.analyze'))
ANALYSIS_OPS = frozenset(('assist.checkpoints','assist.xfactor','workspace.position_metrics','workspace.screenshot'))
AI_OPS = frozenset(('assistant.analyze','assistant.refine','assistant.retry','biomechanics.lesson','psheet.analyze'))
ERRORS = frozenset(('provider_error','timeout','invalid_output','persistence_error','interrupted','validation_error','unknown'))
FINALS = frozenset(('succeeded','failed','skipped','uncertain'))
# Explicit permitted fields at every JSON nesting level; raw bodies, files, headers,
# OCR dumps, filenames, URLs, student names and arbitrary metadata are not accepted.
TEXT_FIELDS = frozenset(('goal','analysis','practice_plan','student_notes','coach_notes','observations','swing_characteristics','mobility','stability','balance','sequencing','p_positions','coaching_question','coach_followup','garmin','onform','explanation_for_student','priority','name','setup','action','feel','dosage','success_check','ball_flight_cue','pass_fail_test','reassessment','note','status','position','measurement_source','club','pattern','handedness','plan_text','source','units','origin','evidence_quality','limitations','coaching_implications','observed_pattern','title'))
NUM_FIELDS = frozenset(('ball_speed','club_speed','club_speed_estimate','smash_factor','launch_angle','launch_direction','club_face','club_path','face_to_path','spin_rate','spin_axis','spin_axis_estimate','carry_distance','total_distance','apex_height','offline_distance','pelvis_rotation','torso_rotation','x_factor','sway','pelvis_sway','torso_sway','p1_time','p10_time','fps','duration','time_seconds','frame_number','position_order','value','sample_count','angle','count','distance'))
CONTAINERS = frozenset(('measurements','metrics','before','after','checkpoints','updated','results','evidence','drills','observations','practice_plan','shot','positions','P1','P2','P3','P4','P5','P6','P7','P8','P9','P10'))
BOOL_FIELDS = frozenset(('overwrite','estimated','measured','verified','included','missing'))
ID = re.compile(r'^[A-Za-z0-9_.:-]{1,128}$')
HEX = re.compile(r'^[a-f0-9]{64}$')
# Reject obvious credentials/media and redact obvious contact details. Free text
# cannot be guaranteed anonymous; callers must select coach-safe text first.
SECRET = re.compile(r'(?i)(?:\b(?:sk|rk)-[a-z0-9_-]{12,}|\bbearer\s+\S+|(?:api[_ -]?key|password|secret|authorization|cookie|token)\s*[:=]\s*\S+|data:[^\s]+;base64,|[?&](?:token|signature|x-amz-signature|key)=|-----BEGIN [A-Z ]*PRIVATE KEY-----)')
CONTACT = re.compile(r'(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b|(?<!\d)(?:\+?1[-. ]?)?\(?\d{3}\)?[-. ]\d{3}[-. ]\d{4}(?!\d)')

class CaptureError(ValueError): pass
class CaptureDenied(CaptureError): pass
class CaptureConflict(CaptureError): pass

def now(): return datetime.now(timezone.utc).replace(tzinfo=None)
def ident(value):
    if not isinstance(value,str) or not ID.fullmatch(value) or SECRET.search(value): raise CaptureError('Invalid identifier')
    return value

def digest(value): return sha256(json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()).hexdigest()

def clean_text(value):
    if not isinstance(value,str) or len(value)>16000 or SECRET.search(value): raise CaptureError('Unsafe or oversized coaching text')
    # Block all absolute URLs and long opaque base64-like chunks from snapshots.
    if re.search(r'(?i)https?://|[A-Za-z0-9+/]{256,}={0,2}',value): raise CaptureError('External URL or opaque payload not allowed')
    return CONTACT.sub('[redacted contact]',value)

def sanitize(payload):
    def walk(value,depth=0):
        if depth>8 or not isinstance(value,dict) or len(value)>100: raise CaptureError('Invalid coaching snapshot')
        out={}
        for key,v in value.items():
            if key in CONTAINERS and isinstance(v,dict): out[key]=walk(v,depth+1)
            elif key in CONTAINERS and isinstance(v,list):
                if len(v)>100: raise CaptureError('Too many items')
                out[key]=[walk(item,depth+1) for item in v]
            elif key in TEXT_FIELDS: out[key]=clean_text(v)
            elif key in NUM_FIELDS and (v is None or type(v) in (int,float) and math.isfinite(v) and abs(v)<=1e9): out[key]=v
            elif key in BOOL_FIELDS and type(v) is bool: out[key]=v
            else: raise CaptureError('Unapproved snapshot field or type')
        return out
    result=walk(payload)
    if len(json.dumps(result,ensure_ascii=False).encode())>64000: raise CaptureError('Snapshot too large')
    return result

@dataclass(frozen=True)
class Scope:
    student_id: str|None=None
    session_id: str|None=None
    analysis_id: str|None=None
    case_id: str|None=None

class ApiTransaction(Base):
    __tablename__='gcie_api_transactions'
    __table_args__=(UniqueConstraint('owner_scope','operation','delivery_id',name='uq_gcie_api_delivery'),)
    id: Mapped[str]=mapped_column(String(64),primary_key=True,default=lambda:str(uuid4()))
    owner_scope: Mapped[str]=mapped_column(String(64),nullable=False,index=True)
    operation: Mapped[str]=mapped_column(String(64),nullable=False,index=True)
    delivery_id: Mapped[str]=mapped_column(String(128),nullable=False)
    input_hash: Mapped[str]=mapped_column(String(64),nullable=False)
    parent_id: Mapped[str|None]=mapped_column(ForeignKey('gcie_api_transactions.id',ondelete='CASCADE'),nullable=True,index=True)
    attempt: Mapped[int]=mapped_column(Integer,nullable=False)
    student_id: Mapped[str|None]=mapped_column(ForeignKey('students.id',ondelete='CASCADE'),nullable=True,index=True)
    session_id: Mapped[str|None]=mapped_column(ForeignKey('sessions.id',ondelete='CASCADE'),nullable=True,index=True)
    analysis_id: Mapped[str|None]=mapped_column(String(64),nullable=True,index=True)
    case_id: Mapped[str|None]=mapped_column(String(64),nullable=True,index=True)
    request_snapshot: Mapped[dict]=mapped_column(JSON,nullable=False)
    response_snapshot: Mapped[dict|None]=mapped_column(JSON,nullable=True)
    evidence_refs: Mapped[list]=mapped_column(JSON,nullable=False)
    knowledge_refs: Mapped[list]=mapped_column(JSON,nullable=False)
    result_refs: Mapped[list]=mapped_column(JSON,default=list)
    schema_version: Mapped[str]=mapped_column(String(32),default='1')
    code_version: Mapped[str]=mapped_column(String(128),nullable=False)
    provider: Mapped[str]=mapped_column(String(32),nullable=False)
    requested_model: Mapped[str|None]=mapped_column(String(128),nullable=True)
    returned_model: Mapped[str|None]=mapped_column(String(128),nullable=True)
    provider_response_id: Mapped[str|None]=mapped_column(String(128),nullable=True)
    prompt_hash: Mapped[str|None]=mapped_column(String(64),nullable=True)
    status: Mapped[str]=mapped_column(String(24),default='pending',index=True)
    error_category: Mapped[str|None]=mapped_column(String(32),nullable=True)
    created_at: Mapped[datetime]=mapped_column(DateTime,default=now,index=True)
    finished_at: Mapped[datetime|None]=mapped_column(DateTime,nullable=True)
    duration_ms: Mapped[int|None]=mapped_column(Integer,nullable=True)

# Actual existing Golf Coach table names from 01A source audit. SQL parameterized;
# table identifiers chosen only from hardcoded literals, never caller input.
EVIDENCE_TABLES={'shot':'shots','screenshot':'session_screenshots','p_sheet':'session_p_sheets','video':'session_videos'}
RESULT_TABLES={'p_sheet_analysis':'session_p_sheet_analyses','session_lesson':'gcie_session_lessons','swing_analysis':'swing_analyses','coaching_case':'coaching_assistant_cases','generated_lesson':'gcie_generated_lesson_plans'}

TABLE_COLUMNS={
    'students':'id', 'sessions':'id,student_id', 'swing_analyses':'id,student_id,session_id',
    'coaching_assistant_cases':'id,student_id,session_id', 'shots':'id,student_id,session_id',
    'session_screenshots':'id,session_id', 'session_p_sheets':'id,session_id',
    'session_videos':'id,student_id,session_id', 'session_p_sheet_analyses':'id,session_id',
    'gcie_session_lessons':'id,session_id', 'gcie_generated_lesson_plans':'id',
    'gcie_knowledge_entries':'id,source_id,status,version,teaching_level,title,knowledge_text',
    'gcie_knowledge_sources':'id,status,citation,source_url',
}
def _row(db,table,key):
    # Never even load video or screenshot BLOB columns.
    return db.execute(text(f'SELECT {TABLE_COLUMNS[table]} FROM {table} WHERE id=:id'),{'id':key}).mappings().first()

def owner_scope(request):
    # Identity comes from existing verified middleware, never JSON or headers.
    actor=getattr(request.state,'golf_owner',None)
    expected=os.getenv('GOLF_OWNER_EMAIL','').strip().lower()
    # Development requires explicit owner configuration (fail closed).
    if not isinstance(actor,str) or not expected or actor.strip().lower()!=expected: raise CaptureDenied('Owner required')
    return sha256(('gcie-owner:'+expected).encode()).hexdigest()

def dev_enabled():
    return os.getenv('GCIE_API_CAPTURE_DEV')=='1' and os.getenv('RENDER_SERVICE_NAME')=='golf-coach-pr31-r2-dev'

def verify_scope(db,op,scope):
    if not isinstance(scope,Scope): raise CaptureDenied('Scope required')
    for value in (scope.student_id,scope.session_id,scope.analysis_id,scope.case_id):
        if value is not None: ident(value)
    if op in SESSION_OPS and not scope.session_id or op in ANALYSIS_OPS and not scope.analysis_id: raise CaptureDenied('Associated record required')
    if op in ('assistant.refine','assistant.retry') and not scope.case_id: raise CaptureDenied('Case required')
    if op=='lesson.generate' and any(vars(scope).values()): raise CaptureDenied('Standalone operation')
    if scope.session_id:
        row=_row(db,'sessions',scope.session_id)
        if not row or row['student_id']!=scope.student_id: raise CaptureDenied('Session scope mismatch')
    elif any((scope.student_id,scope.analysis_id,scope.case_id)): raise CaptureDenied('Session required')
    if scope.student_id and not _row(db,'students',scope.student_id): raise CaptureDenied('Student missing')
    for table,key in (('swing_analyses',scope.analysis_id),('coaching_assistant_cases',scope.case_id)):
        if key:
            row=_row(db,table,key)
            if not row or row['session_id']!=scope.session_id or row['student_id']!=scope.student_id: raise CaptureDenied('Record scope mismatch')

def references(db,refs,scope,tables):
    if not isinstance(refs,(list,tuple)) or len(refs)>100: raise CaptureError('Invalid references')
    out=[]; seen=set()
    for ref in refs:
        if not isinstance(ref,dict) or set(ref)!={'kind','id'} or ref['kind'] not in tables: raise CaptureError('Invalid reference')
        kind,key=ref['kind'],ident(ref['id']); row=_row(db,tables[kind],key)
        if not row: raise CaptureDenied('Reference missing')
        if kind=='generated_lesson':
            if scope.session_id: raise CaptureDenied('Standalone result mismatch')
        elif not scope.session_id or row.get('session_id')!=scope.session_id or ('student_id' in row and row['student_id']!=scope.student_id): raise CaptureDenied('Reference scope mismatch')
        if kind=='swing_analysis' and scope.analysis_id and key!=scope.analysis_id: raise CaptureDenied('Analysis result mismatch')
        if kind=='coaching_case' and scope.case_id and key!=scope.case_id: raise CaptureDenied('Case result mismatch')
        if (kind,key) not in seen: out.append({'kind':kind,'id':key});seen.add((kind,key))
    return out

def knowledge_snapshot(db,ids):
    if not isinstance(ids,(list,tuple)) or len(ids)>20: raise CaptureError('Invalid knowledge IDs')
    out=[]
    for key in dict.fromkeys(ident(x) for x in ids):
        entry=_row(db,'gcie_knowledge_entries',key)
        source=_row(db,'gcie_knowledge_sources',entry['source_id']) if entry else None
        if not entry or not source or entry['status']!='approved' or source['status']!='approved': raise CaptureDenied('Unapproved knowledge')
        out.append({'entry_id':key,'source_id':source['id'],'version':entry['version'], 'teaching_level':entry['teaching_level'],'content_hash':digest({'title':entry['title'],'knowledge_text':entry['knowledge_text'],'citation':source['citation'],'source_url':source['source_url']})})
    return out

def install_capture(engine):
    # Call only during authorized dev integration after existing model registration.
    ApiTransaction.__table__.create(engine,checkfirst=True)

@dataclass(frozen=True)
class Receipt:
    id:str
    status:str
    created:bool
    attempt:int

class CaptureHooks:
    """Explicit hooks at domain boundary, not middleware; never auto-reissue work."""
    def __init__(self,session_factory): self.sessions=session_factory
    def begin(self,request,operation,delivery_id,scope,inputs,*,code_version,provider='local',requested_model=None,prompt_hash=None,knowledge_ids=(),evidence_refs=(),parent_id=None):
        owner=owner_scope(request)
        if not dev_enabled() or operation not in OPERATIONS: raise CaptureDenied('Capture disabled or operation excluded')
        delivery_id=ident(delivery_id); code_version=ident(code_version)
        if operation in AI_OPS:
            if provider!='openai' or not requested_model or not isinstance(prompt_hash,str) or not HEX.fullmatch(prompt_hash): raise CaptureError('AI provenance required')
            requested_model=ident(requested_model)
        elif provider!='local' or requested_model is not None or prompt_hash is not None or knowledge_ids: raise CaptureError('Local operation provenance mismatch')
        clean=sanitize(inputs)
        with self.sessions() as db:
            # Serialize idempotency check on existing SQLite. No provider call held under lock.
            if db.get_bind().dialect.name!='sqlite': raise CaptureError('Only SQLite verified')
            db.execute(text('BEGIN IMMEDIATE'))
            verify_scope(db,operation,scope)
            ev=references(db,evidence_refs,scope,EVIDENCE_TABLES)
            # Hash stable request identity, not mutable knowledge content, for replay.
            fingerprint=digest({'scope':vars(scope),'request':clean,'evidence':ev,'knowledge_ids':list(knowledge_ids),'parent':parent_id,'provider':provider,'model':requested_model,'prompt':prompt_hash,'code':code_version})
            row=db.scalar(select(ApiTransaction).where(ApiTransaction.owner_scope==owner,ApiTransaction.operation==operation,ApiTransaction.delivery_id==delivery_id))
            if row:
                if row.input_hash!=fingerprint: raise CaptureConflict('Delivery already used for another request')
                return Receipt(row.id,row.status,False,row.attempt)
            knowledge=knowledge_snapshot(db,knowledge_ids)
            attempt=1
            if parent_id:
                parent=db.get(ApiTransaction,ident(parent_id))
                if not parent or parent.owner_scope!=owner or parent.status not in FINALS or parent.status=='uncertain': raise CaptureDenied('Parent unavailable or unresolved')
                if any(getattr(parent,k)!=getattr(scope,k) for k in ('student_id','session_id','analysis_id')): raise CaptureDenied('Parent scope mismatch')
                if parent.case_id!=scope.case_id and not (parent.case_id is None and scope.case_id and {'kind':'coaching_case','id':scope.case_id} in parent.result_refs): raise CaptureDenied('Parent case mismatch')
                if parent.operation!=operation and not (operation in ('assistant.refine','assistant.retry') and parent.operation.startswith('assistant.')): raise CaptureDenied('Parent operation mismatch')
                attempt=parent.attempt+1
            row=ApiTransaction(owner_scope=owner,operation=operation,delivery_id=delivery_id,input_hash=fingerprint,parent_id=parent_id,attempt=attempt,**vars(scope),request_snapshot=clean,evidence_refs=ev,knowledge_refs=knowledge,code_version=code_version,provider=provider,requested_model=requested_model,prompt_hash=prompt_hash,status='pending')
            db.add(row);db.flush(); receipt=Receipt(row.id,'pending',True,attempt);db.commit();return receipt
    def finish(self,request,tx_id,*,status,response=None,error_category=None,returned_model=None,provider_response_id=None,result_refs=(),db=None):
        owner=owner_scope(request)
        if not dev_enabled(): raise CaptureDenied('Capture disabled')
        if status not in FINALS or (status in ('failed','uncertain') and error_category not in ERRORS) or (status in ('succeeded','skipped') and error_category is not None): raise CaptureError('Invalid terminal status')
        if status=='succeeded' and response is None and not result_refs: raise CaptureError('Successful transaction needs a result')
        if status!='succeeded' and (response is not None or result_refs): raise CaptureError('Non-success cannot contain a result')
        safe=sanitize(response) if response is not None else None
        def write(s):
            row=s.get(ApiTransaction,ident(tx_id))
            if not row or row.owner_scope!=owner: raise CaptureDenied('Transaction not found')
            if row.status!='pending': raise CaptureConflict('Transaction already finalized')
            scope=Scope(row.student_id,row.session_id,row.analysis_id,row.case_id);verify_scope(s,row.operation,scope)
            if row.provider!='openai' and (returned_model or provider_response_id): raise CaptureError('Unexpected provider metadata')
            refs=references(s,result_refs,scope,RESULT_TABLES)
            finished=now(); values=dict(status=status,response_snapshot=safe,error_category=error_category,returned_model=ident(returned_model) if returned_model is not None else None,provider_response_id=ident(provider_response_id) if provider_response_id is not None else None,result_refs=refs,finished_at=finished,duration_ms=max(0,int((finished-row.created_at).total_seconds()*1000)))
            changed=s.execute(update(ApiTransaction).where(ApiTransaction.id==row.id,ApiTransaction.status=='pending').values(**values))
            if changed.rowcount!=1: raise CaptureConflict('Transaction already finalized')
            return Receipt(row.id,status,False,row.attempt)
        if db is not None: return write(db) # caller commits alongside legacy result; rollback leaves pending
        with self.sessions() as s:
            s.execute(text('BEGIN IMMEDIATE')); receipt=write(s);s.commit();return receipt


@dataclass(frozen=True)
class CaptureOutput:
    """Return only caller-selected fields and explicit provider metadata."""
    legacy_result: object
    snapshot: dict|None
    returned_model: str|None=None
    provider_response_id: str|None=None

@dataclass(frozen=True)
class Execution:
    receipt: Receipt
    result: object=None


def execute_captured(hooks, request, operation, delivery_id, scope, inputs, *, invoke, persist, **provenance):
    """Call the selected domain operation once. Persist legacy and capture result atomically.

    invoke() performs calculation/provider call, returning CaptureOutput.
    persist(db, output) writes existing authoritative records in supplied db, flushes,
    returns validated result references. It MUST NOT commit. No network inside persist.
    Duplicate deliveries return the prior receipt, not a fabricated legacy response.
    Caller resolves original saved results or reports pending; never automatically retries.
    """
    receipt=hooks.begin(request,operation,delivery_id,scope,inputs,**provenance)
    if not receipt.created:return Execution(receipt)
    try:
        output=invoke()
        if not isinstance(output,CaptureOutput):raise CaptureError('Invalid output adapter')
    except TimeoutError:
        return Execution(hooks.finish(request,receipt.id,status='uncertain',error_category='timeout'))
    except Exception:
        # An arbitrary exception cannot establish whether an external request was accepted.
        # Do not retain exception strings, tracebacks or headers.
        return Execution(hooks.finish(request,receipt.id,status='uncertain',error_category='unknown'))
    try:
        with hooks.sessions() as db:
            refs=persist(db,output); db.flush()
            terminal=hooks.finish(request,receipt.id,status='succeeded',response=output.snapshot,returned_model=output.returned_model,provider_response_id=output.provider_response_id,result_refs=refs,db=db)
            db.commit()
        return Execution(terminal,output.legacy_result)
    except Exception:
        # No replay if persistence fails after an external provider response. If this
        # status update also fails, leave durable pending for manual reconciliation.
        return Execution(hooks.finish(request,receipt.id,status='uncertain',error_category='persistence_error'))


def purge_session_transactions(db,request,scope):
    """Explicit pre-delete hook; caller commits together with existing session deletion.

    Required even on SQLite connections where foreign key enforcement is off.
    No changes to knowledge or other students. Backups/other evidence deletion need
    separate retention and reconciliation policy before live enablement.
    """
    owner=owner_scope(request)
    if not dev_enabled() or not scope.session_id:raise CaptureDenied('Development session scope required')
    verify_scope(db,'biomechanics.lesson',scope)
    return db.execute(delete(ApiTransaction).where(ApiTransaction.owner_scope==owner,ApiTransaction.student_id==scope.student_id,ApiTransaction.session_id==scope.session_id)).rowcount
