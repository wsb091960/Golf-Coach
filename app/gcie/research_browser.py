"""Owner-only browser review; explicit decisions, no implicit ingestion or learning."""
import hashlib
import hmac
import secrets
from urllib.parse import parse_qs
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from app.database import get_db
from .research_reader import require_owner, templates, safe_https
from .research_review import (ResearchFinding, FindingProvenance, KnowledgeSource, KnowledgeEntry,
    ReviewInvalid, ReviewConflict, ReviewMissing, stage_finding, decide, clean, now, QUALITY, begin_write)
from .research_ingestion import ORIGIN

router = APIRouter(prefix='/gcie/research/review', dependencies=[Depends(require_owner)])
_SECRET = secrets.token_bytes(32)
COOKIE = '__Host-golf_session'


def csrf(request):
    session = request.cookies.get(COOKIE, '')
    if len(session) != 64 or any(c not in '0123456789abcdef' for c in session):
        raise HTTPException(403, 'Owner session required')
    return hmac.new(_SECRET, (session+'\n'+request.state.golf_owner).encode(), hashlib.sha256).hexdigest()


async def form(request):
    origin = request.headers.get('origin', '')
    if origin != ORIGIN and not (origin in ('', 'null') and request.headers.get('sec-fetch-site') == 'same-origin'):
        raise HTTPException(403, 'Origin denied')
    if request.headers.get('content-type','').split(';',1)[0] != 'application/x-www-form-urlencoded':
        raise HTTPException(415, 'Form required')
    raw = bytearray()
    async for part in request.stream():
        raw.extend(part)
        if len(raw)>65536: raise HTTPException(413, 'Form too large')
    try:
        fields = parse_qs(raw.decode('utf-8'), keep_blank_values=True, strict_parsing=True, max_num_fields=12, errors='strict')
        if any(len(v)!=1 for v in fields.values()): raise ValueError()
        values = {k:v[0] for k,v in fields.items()}
    except (UnicodeError, ValueError): raise HTTPException(422, 'Invalid form') from None
    token = values.pop('csrf', '')
    if not token.isascii() or not hmac.compare_digest(token, csrf(request)):
        raise HTTPException(403, 'CSRF denied')
    return values


def _retire(db, row, notes, actor):
    if row.status not in ('pending','approved'): raise ReviewConflict('Finding already closed')
    if row.entry_id:
        entry=db.get(KnowledgeEntry,row.entry_id)
        if not entry or entry.source_id!=row.source_id: raise ReviewConflict('Entry association inconsistent')
        entry.status='rejected'
    row.status='revoked'
    row.review_notes=(row.review_notes+'\nRevocation: '+notes).strip()
    row.reviewed_by=actor; row.reviewed_at=now()


def change_source(db, row, decision, notes, actor):
    source=db.get(KnowledgeSource,row.source_id)
    if not source or source.source_type!='other' or source.evidence_quality!='research':
        raise ReviewConflict('Existing framework source must be managed separately')
    if db.scalar(select(KnowledgeEntry.id).where(KnowledgeEntry.source_id==source.id, KnowledgeEntry.teaching_level!='supporting').limit(1)):
        raise ReviewConflict('Governing or preference source cannot be changed here')
    if decision not in ('approved','rejected'): raise ReviewInvalid('Invalid source decision')
    if decision=='rejected':
        for linked in db.scalars(select(ResearchFinding).where(ResearchFinding.source_id==source.id,ResearchFinding.status.in_(['pending','approved']))):
            _retire(db,linked,notes,actor)
    source.status=decision; source.review_notes=(source.review_notes+'\n'+decision+': '+notes).strip()
    source.reviewed_by=actor; source.reviewed_at=now()


def correct(db,row,values,notes,actor):
    fields=('title','finding','limitations','coaching_implications')
    if set(values)!=set(fields)|{'evidence_quality'}: raise ReviewInvalid('Invalid correction fields')
    data={k:clean(values[k],255 if k=='title' else 2000) for k in fields}
    quality=values['evidence_quality']
    if quality not in QUALITY: raise ReviewInvalid('Invalid evidence grade')
    if all(getattr(row,k)==v for k,v in data.items()) and row.evidence_quality==quality: raise ReviewInvalid('No correction supplied')
    origins=list(db.scalars(select(FindingProvenance).where(FindingProvenance.finding_id==row.id)))
    if not origins: raise ReviewConflict('Provenance missing')
    _retire(db,row,notes,actor)
    identity=hashlib.sha256(('correction:'+row.id).encode()).hexdigest()
    replacement=ResearchFinding(identity=identity,source_id=row.source_id,category=row.category,evidence_quality=quality,review_notes='Correction of '+row.id+': '+notes,**data)
    db.add(replacement);db.flush()
    for o in origins:
        db.add(FindingProvenance(finding_id=replacement.id,report_id=o.report_id,source_index=o.source_index,report_sha256=o.report_sha256,source_snapshot=dict(o.source_snapshot)))
    return replacement


def page(request, db, finding_id=None, status='pending'):
    if status not in ('pending','approved','rejected','revoked'): raise HTTPException(422,'Invalid status')
    row=db.get(ResearchFinding,finding_id) if finding_id else None
    if finding_id and not row: raise HTTPException(404,'Finding not found')
    rows=list(db.scalars(select(ResearchFinding).where(ResearchFinding.status==status).order_by(ResearchFinding.created_at.desc()).limit(100))) if not row else []
    source=db.get(KnowledgeSource,row.source_id) if row else None
    origins=list(db.scalars(select(FindingProvenance).where(FindingProvenance.finding_id==row.id))) if row else []
    return templates.TemplateResponse(request=request,name='gcie_research_review.html',context=dict(page_title='Research review',row=row,rows=rows,source=source,origins=origins,status=status,csrf=csrf(request),qualities=sorted(QUALITY)),headers={'Cache-Control':'no-store','Referrer-Policy':'no-referrer'})

@router.get('')
def queue(request:Request,status:str='pending',db:Session=Depends(get_db)):
    return page(request,db,status=status)

@router.get('/{finding_id}')
def detail(finding_id:str,request:Request,db:Session=Depends(get_db)):
    return page(request,db,finding_id)


def transaction(db, action):
    try:
        result=action(); target=result.id; db.commit()
        return RedirectResponse('/gcie/research/review/'+target,status_code=303)
    except ReviewInvalid: db.rollback(); raise HTTPException(422,'Invalid review fields') from None
    except ReviewConflict as e: db.rollback(); raise HTTPException(409,str(e)) from None
    except ReviewMissing: db.rollback(); raise HTTPException(404,'Research record not found') from None
    except Exception: db.rollback(); raise

@router.post('')
async def stage(request:Request,db:Session=Depends(get_db)):
    values=await form(request)
    try: values['source_index']=int(values['source_index'])
    except (KeyError, ValueError): raise HTTPException(422,'Invalid source index') from None
    return await run_in_threadpool(transaction,db,lambda:stage_finding(db,values,actor=request.state.golf_owner))

@router.post('/{finding_id}')
async def action(finding_id:str,request:Request,db:Session=Depends(get_db)):
    values=await form(request); actor=request.state.golf_owner
    def apply():
        begin_write(db); row=db.get(ResearchFinding,finding_id)
        if not row: raise ReviewMissing()
        operation=values.pop('action',''); notes=clean(values.pop('notes',''),2000)
        if operation=='correct': return correct(db,row,values,notes,actor)
        if values: raise ReviewInvalid('Unexpected fields')
        if operation in ('approved','rejected'): return decide(db,row.id,operation,notes,actor=actor)
        if operation=='revoke': _retire(db,row,notes,actor)
        elif operation in ('source_approve','source_reject'): change_source(db,row,'approved' if operation=='source_approve' else 'rejected',notes,actor)
        else: raise ReviewInvalid('Unknown action')
        return row
    return await run_in_threadpool(transaction,db,apply)


def guard_legacy_research_source(db, source_id):
    """Caller only when foundation enabled; serialize against browser staging."""
    begin_write(db)
    source=db.get(KnowledgeSource,source_id)
    if source and source.source_type=='other' and source.evidence_quality=='research' and db.scalar(select(ResearchFinding.id).where(ResearchFinding.source_id==source_id).limit(1)):
        raise HTTPException(409,'Use the research finding review workflow for this source')


def guard_legacy_research_entry(db, entry_id):
    begin_write(db)
    if db.scalar(select(ResearchFinding.id).where(ResearchFinding.entry_id==entry_id).limit(1)):
        raise HTTPException(409,'Use the research finding review workflow for this entry')
