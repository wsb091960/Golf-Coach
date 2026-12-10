"""Individual research findings: explicit owner review, existing LKM tables, no auto-learning."""
from datetime import datetime, timezone
from hashlib import sha256
import json
import re
from uuid import uuid4
from fastapi import APIRouter, Depends, HTTPException, Request, Query
from sqlalchemy import ForeignKey, String, Text, DateTime, Integer, JSON, UniqueConstraint, select
from sqlalchemy.orm import Mapped, mapped_column, Session
from app.database import Base, get_db
from .models import KnowledgeSource, KnowledgeEntry
from .research_archive import ResearchReport
from .research_reader import require_owner, safe_https
from .research_ingestion import begin_write, bounded_body, parse_json, InvalidReport, ORIGIN
from starlette.concurrency import run_in_threadpool


def uid(): return str(uuid4())
def now(): return datetime.now(timezone.utc).replace(tzinfo=None)

class ResearchFinding(Base):
    __tablename__ = 'gcie_research_findings'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    identity: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    source_id: Mapped[str] = mapped_column(ForeignKey('gcie_knowledge_sources.id', ondelete='RESTRICT'), index=True)
    entry_id: Mapped[str | None] = mapped_column(ForeignKey('gcie_knowledge_entries.id', ondelete='RESTRICT'), unique=True, nullable=True)
    title: Mapped[str] = mapped_column(String(255))
    finding: Mapped[str] = mapped_column(Text)
    evidence_quality: Mapped[str] = mapped_column(String(24))
    limitations: Mapped[str] = mapped_column(Text)
    coaching_implications: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(24), default='pending', index=True)
    review_notes: Mapped[str] = mapped_column(Text, default='')
    reviewed_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

class FindingProvenance(Base):
    __tablename__ = 'gcie_research_finding_provenance'
    __table_args__ = (UniqueConstraint('finding_id','report_id','source_index',name='uq_gcie_finding_origin'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    finding_id: Mapped[str] = mapped_column(ForeignKey('gcie_research_findings.id',ondelete='RESTRICT'), index=True)
    report_id: Mapped[str] = mapped_column(ForeignKey('gcie_research_reports.id',ondelete='RESTRICT'), index=True)
    source_index: Mapped[int] = mapped_column(Integer)
    report_sha256: Mapped[str] = mapped_column(String(64))
    source_snapshot: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

class ReviewConflict(ValueError): pass
class ReviewInvalid(ValueError): pass
class ReviewMissing(LookupError): pass

QUALITY={'unrated','low','moderate','high'}
FIELDS={'report_id','source_index','title','finding','evidence_quality','limitations','coaching_implications'}

def clean(v,n):
    if not isinstance(v,str) or not v.strip() or len(v)>n or '\x00' in v: raise ReviewInvalid('Invalid finding text')
    return v.strip()

def require_actor(actor):
    return clean(actor,128)

def install_review(engine):
    # Existing archive/source/entry tables must already be installed.
    ResearchFinding.__table__.create(engine,checkfirst=True)
    FindingProvenance.__table__.create(engine,checkfirst=True)

def stage_finding(db:Session,payload,*,actor):
    require_actor(actor)
    if not isinstance(payload,dict) or set(payload)!=FIELDS: raise ReviewInvalid('Invalid finding fields')
    rid=clean(payload['report_id'],36); idx=payload['source_index']; quality=payload['evidence_quality']
    if type(idx) is not int or idx<0 or not isinstance(quality,str) or quality not in QUALITY: raise ReviewInvalid('Invalid source index or evidence grade')
    values={k:clean(payload[k],255 if k=='title' else 2000) for k in ('title','finding','limitations','coaching_implications')}
    begin_write(db)
    report=db.get(ResearchReport,rid)
    if not report: raise ReviewMissing('Report not found')
    if idx>=len(report.sources): raise ReviewInvalid('Source index unavailable')
    source=report.sources[idx]; url=source.get('url','')
    if not safe_https(url): raise ReviewInvalid('Invalid archived source URL')
    category='Biomechanics' if report.category=='biomechanics' else 'Other'
    # Preserve distinct evidence provenance while deduping identical claims from the same URL.
    identity=sha256(json.dumps([url,' '.join(values['finding'].casefold().split())],ensure_ascii=False).encode()).hexdigest()
    row=db.scalar(select(ResearchFinding).where(ResearchFinding.identity==identity))
    if row:
        if any(getattr(row,k)!=v for k,v in values.items()) or row.evidence_quality!=quality or row.category!=category:
            raise ReviewConflict('Existing finding differs; review existing record rather than overwrite')
    else:
        matches=list(db.scalars(select(KnowledgeSource).where(KnowledgeSource.source_url==url)))
        if len(matches)>1: raise ReviewConflict('Ambiguous existing source; reconcile first')
        if matches: ks=matches[0]
        else:
            ks=KnowledgeSource(title=clean(source['title'],255),source_type='other',citation=source.get('citation',''),source_url=url,summary='',evidence_quality='research',status='candidate')
            db.add(ks); db.flush()
        row=ResearchFinding(identity=identity,source_id=ks.id,evidence_quality=quality,category=category,**values)
        db.add(row); db.flush()
    origin=db.scalar(select(FindingProvenance).where(FindingProvenance.finding_id==row.id,FindingProvenance.report_id==rid,FindingProvenance.source_index==idx))
    if not origin:
        db.add(FindingProvenance(finding_id=row.id,report_id=rid,source_index=idx,report_sha256=report.content_sha256,source_snapshot=dict(source))); db.flush()
    return row

def decide(db:Session,finding_id,decision,notes,*,actor):
    actor=require_actor(actor); notes=clean(notes,2000)
    if decision not in ('approved','rejected'): raise ReviewInvalid('Invalid review decision')
    begin_write(db); row=db.get(ResearchFinding,finding_id)
    if not row: raise ReviewMissing('Finding not found')
    if row.status!='pending':
        if row.status==decision and (row.review_notes==notes or (row.review_notes.startswith('Correction of ') and row.review_notes.endswith('\nDecision: '+notes))) and row.reviewed_by==actor: return row
        raise ReviewConflict('Reviewed finding is immutable; reconcile explicitly')
    if decision=='approved':
        source=db.get(KnowledgeSource,row.source_id)
        if not source or source.status!='approved': raise ReviewConflict('Approve source separately in GCIE Knowledge first')
        origins=list(db.scalars(select(FindingProvenance).where(FindingProvenance.finding_id==row.id)))
        if not origins or any(o.source_snapshot.get('url')!=source.source_url for o in origins):
            raise ReviewConflict('Source provenance changed; reconcile first')
        if row.evidence_quality=='unrated': raise ReviewInvalid('Rate evidence before approval')
        body=(f'Research finding: {row.finding}\nEvidence strength: {row.evidence_quality}\nLimitations: {row.limitations}\nPractical coaching implications: {row.coaching_implications}\nSupporting research only; PGA teaching framework governs.')
        existing=list(db.scalars(select(KnowledgeEntry).where(KnowledgeEntry.source_id==source.id,KnowledgeEntry.knowledge_text==body,KnowledgeEntry.status!='rejected')))
        if existing: raise ReviewConflict('Equivalent LKM entry exists; reconcile rather than duplicate')
        entry=KnowledgeEntry(source_id=source.id,title=row.title,category=row.category,teaching_level='supporting',knowledge_text=body,tags=['research'],evidence_quality='research',status='approved',reviewed_by=actor,reviewed_at=now())
        db.add(entry); db.flush(); row.entry_id=entry.id
    row.status=decision; row.review_notes=(row.review_notes+'\nDecision: '+notes if row.review_notes.startswith('Correction of ') else notes); row.reviewed_by=actor; row.reviewed_at=now(); db.flush()
    return row

def serialize(db,row):
    origins=list(db.scalars(select(FindingProvenance).where(FindingProvenance.finding_id==row.id).order_by(FindingProvenance.created_at)))
    return {k:getattr(row,k) for k in ('id','source_id','entry_id','title','finding','evidence_quality','limitations','coaching_implications','category','status','review_notes','reviewed_by','reviewed_at')} | {'provenance':[{'report_id':o.report_id,'source_index':o.source_index,'report_sha256':o.report_sha256,'source':o.source_snapshot} for o in origins]}

router=APIRouter(prefix='/gcie/research/findings',dependencies=[Depends(require_owner)])

def handle(db,fn):
    try:
        row=fn(); result=serialize(db,row); db.commit(); return result
    except (ReviewInvalid,InvalidReport): db.rollback(); raise HTTPException(422,'Invalid research finding or decision') from None
    except ReviewConflict as e: db.rollback(); raise HTTPException(409,str(e)) from None
    except ReviewMissing: db.rollback(); raise HTTPException(404,'Research record not found') from None
    except Exception: db.rollback(); raise

@router.post('')
async def stage(request:Request,db:Session=Depends(get_db)):
    if request.headers.get('origin')!=ORIGIN: raise HTTPException(403,'Origin denied')
    raw=await bounded_body(request)
    return await run_in_threadpool(handle,db,lambda:stage_finding(db,parse_json(raw),actor=request.state.golf_owner))

@router.post('/{finding_id}/decision')
async def review(finding_id:str,request:Request,db:Session=Depends(get_db)):
    if request.headers.get('origin')!=ORIGIN: raise HTTPException(403,'Origin denied')
    raw=await bounded_body(request)
    def act():
        p=parse_json(raw)
        if not isinstance(p,dict) or set(p)!={'decision','notes'}: raise ReviewInvalid('Invalid decision')
        return decide(db,finding_id,p['decision'],p['notes'],actor=request.state.golf_owner)
    return await run_in_threadpool(handle,db,act)

@router.get('')
def list_findings(status:str='pending',limit:int=Query(50,ge=1,le=100),offset:int=Query(0,ge=0,le=100000),db:Session=Depends(get_db)):
    if status not in {'pending','approved','rejected'}: raise HTTPException(422,'Unknown review status')
    rows=db.scalars(select(ResearchFinding).where(ResearchFinding.status==status).order_by(ResearchFinding.created_at.desc(),ResearchFinding.id).limit(limit).offset(offset)).all()
    return [serialize(db,row) for row in rows]

@router.get('/{finding_id}')
def read(finding_id:str,db:Session=Depends(get_db)):
    row=db.get(ResearchFinding,finding_id)
    if not row: raise HTTPException(404,'Research finding not found')
    return serialize(db,row)
