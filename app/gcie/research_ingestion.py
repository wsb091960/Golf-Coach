"""Development-only ingestion of weekly research into the existing GCIE archive.
No external calls, credentials in storage, or LKM approval. Caller owns transaction.
"""
from datetime import date, datetime, timezone
from hashlib import sha256
import hmac
import json
import os
import re
import time
from uuid import uuid4
from zoneinfo import ZoneInfo
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import DateTime, ForeignKey, String, UniqueConstraint, select, func
from sqlalchemy.orm import Mapped, mapped_column, Session
from app.database import Base, get_db
from .research_archive import ResearchReport, archive_report, EditionConflict
from .research_reader import require_owner, safe_https

FEEDS = {'weekly-biomechanics': ('biomechanics', 'GCIE_BIOMECHANICS_INGEST_KEY'),
         'weekly-gcie-engineering': ('gcie_engineering', 'GCIE_ENGINEERING_INGEST_KEY')}
SERVICE = 'golf-coach-pr31-r2-dev'
ORIGIN = 'https://golf-coach-pr31-r2-dev.onrender.com'
MAX_BODY = 1_048_576
MAX_BATCH = 25
MAX_SKEW = 300
EVENT = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}\Z')
HEX = re.compile(r'[0-9a-f]{64}\Z')
SOURCE_FIELDS = {'title','url','citation','evidence_quality','limitations','coaching_implications'}
REQUIRED = {'feed','event_id','edition_date','revision','title','body_markdown','sources'}

class IngestionEvent(Base):
    __tablename__ = 'gcie_research_ingestion_events'
    __table_args__ = (UniqueConstraint('feed','event_id',name='uq_gcie_research_event'),)
    id: Mapped[str] = mapped_column(String(36),primary_key=True,default=lambda:str(uuid4()))
    feed: Mapped[str] = mapped_column(String(40),index=True)
    event_id: Mapped[str] = mapped_column(String(128))
    report_id: Mapped[str] = mapped_column(ForeignKey('gcie_research_reports.id',ondelete='RESTRICT'),index=True)
    payload_sha256: Mapped[str] = mapped_column(String(64))
    mode: Mapped[str] = mapped_column(String(20))
    result: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime,default=lambda:datetime.now(timezone.utc).replace(tzinfo=None),index=True)

class InvalidReport(ValueError): pass
class EventConflict(ValueError): pass

def install_ingestion(engine):
    from .research_archive import install_archive
    install_archive(engine)
    IngestionEvent.__table__.create(engine,checkfirst=True)

def enabled():
    return (os.getenv('GOLF_RESEARCH_INGEST_DEV')=='1' and os.getenv('RENDER_SERVICE_NAME')==SERVICE
            and os.getenv('GOLF_PUBLIC_URL','').rstrip('/')==ORIGIN)

def today_pacific():
    return datetime.now(ZoneInfo('America/Los_Angeles')).date()

def clean_text(value,limit):
    if not isinstance(value,str) or not value.strip() or len(value)>limit or '\x00' in value:
        raise InvalidReport('Invalid report text')
    return value.strip()

def canonical(obj):
    return json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode('utf-8')

def normalize(payload, today=None):
    if not isinstance(payload,dict) or set(payload)!=REQUIRED:
        raise InvalidReport('Invalid report fields')
    feed=payload['feed']; event=payload['event_id']; rev=payload['revision']
    if not isinstance(feed,str) or feed not in FEEDS or not isinstance(event,str) or not EVENT.fullmatch(event):
        raise InvalidReport('Invalid feed or event ID')
    if type(rev) is not int or not 1<=rev<=10000: raise InvalidReport('Invalid revision')
    raw_date=payload['edition_date']
    try:
        if not isinstance(raw_date,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',raw_date): raise ValueError()
        edition=date.fromisoformat(raw_date)
    except ValueError: raise InvalidReport('Invalid edition date') from None
    if edition>(today or today_pacific()): raise InvalidReport('Future edition date')
    sources=payload['sources']
    if not isinstance(sources,list) or len(sources)>100: raise InvalidReport('Invalid sources')
    cleaned=[]; seen=set()
    for s in sources:
        if not isinstance(s,dict) or not {'title','url'}<=set(s) or set(s)-SOURCE_FIELDS:
            raise InvalidReport('Invalid source fields')
        item={k:clean_text(v,255 if k=='title' else 2000 if k=='url' else 5000) for k,v in s.items()}
        if not safe_https(item['url']): raise InvalidReport('Invalid source URL')
        identity=(item['title'].casefold(),item['url'])
        if identity in seen: raise InvalidReport('Duplicate source')
        seen.add(identity); cleaned.append(item)
    return dict(feed=feed,event_id=event,edition_date=edition.isoformat(),revision=rev,
                title=clean_text(payload['title'],255),body_markdown=clean_text(payload['body_markdown'],200000),sources=cleaned)

def begin_write(db):
    # Existing app uses SQLite. Serialize competing edition/revision writes.
    if db.get_bind().dialect.name!='sqlite': raise RuntimeError('SQLite ingestion only; validate other backends separately')
    c=db.connection()
    if not c.connection.driver_connection.in_transaction: c.exec_driver_sql('BEGIN IMMEDIATE')

def ingest(db:Session,payload,*,mode='scheduled',today=None):
    if mode not in ('scheduled','historical'): raise InvalidReport('Invalid import mode')
    p=normalize(payload,today); digest=sha256(canonical(p)).hexdigest(); begin_write(db)
    prior=db.scalar(select(IngestionEvent).where(IngestionEvent.feed==p['feed'],IngestionEvent.event_id==p['event_id']))
    if prior:
        if not hmac.compare_digest(prior.payload_sha256,digest): raise EventConflict('Event ID already used with different content')
        return dict(report_id=prior.report_id,event_id=p['event_id'],result='replay',original_result=prior.result)
    category=FEEDS[p['feed']][0]; edition=date.fromisoformat(p['edition_date']); rev=p['revision']
    highest=db.scalar(select(func.max(ResearchReport.revision)).where(ResearchReport.category==category,ResearchReport.edition_date==edition)) or 0
    if rev>highest+1: raise EditionConflict('Revisions must be consecutive, beginning at one')
    row,new=archive_report(db,category=category,edition_date=edition,revision=rev,title=p['title'],body_markdown=p['body_markdown'],sources=p['sources'],origin='weekly:'+p['feed'])
    result='created' if new else 'duplicate'
    db.add(IngestionEvent(feed=p['feed'],event_id=p['event_id'],report_id=row.id,payload_sha256=digest,mode=mode,result=result)); db.flush()
    return dict(report_id=row.id,event_id=p['event_id'],result=result)

def import_history(db,items,*,today=None):
    if not isinstance(items,list) or not 1<=len(items)<=MAX_BATCH: raise InvalidReport('Invalid historical batch size')
    # Normalize all, then process chronological revisions; caller commits all or rolls back all.
    clean=[normalize(x,today) for x in items]
    clean.sort(key=lambda p:(p['feed'],p['edition_date'],p['revision'],p['event_id']))
    return [ingest(db,p,mode='historical',today=today) for p in clean]

def signature(key,feed,timestamp,body):
    # Version, route purpose, feed and timestamp bind the exact raw payload bytes.
    message=b'gcie-research-v1\nPOST /gcie/research/ingest\n'+feed.encode()+b'\n'+timestamp.encode()+b'\n'+body
    return hmac.new(key.encode('utf-8'),message,sha256).hexdigest()

def verify_signature(feed,timestamp,sig,body,now=None):
    if feed not in FEEDS or not re.fullmatch(r'[0-9]{1,12}',timestamp or '') or not HEX.fullmatch(sig or ''): return False
    key=os.getenv(FEEDS[feed][1],'')
    other=os.getenv(FEEDS[next(x for x in FEEDS if x!=feed)][1],'')
    if len(key.encode('utf-8'))<32 or key==other: return False
    if abs((time.time() if now is None else now)-int(timestamp))>MAX_SKEW: return False
    return hmac.compare_digest(signature(key,feed,timestamp,body),sig)

def parse_json(raw):
    def object_pairs(pairs):
        obj={}
        for k,v in pairs:
            if k in obj: raise InvalidReport('Duplicate JSON key')
            obj[k]=v
        return obj
    def constant(_): raise InvalidReport('Invalid JSON number')
    try: return json.loads(raw.decode('utf-8'),object_pairs_hook=object_pairs,parse_constant=constant)
    except (UnicodeError,ValueError,RecursionError): raise InvalidReport('Invalid JSON') from None

async def bounded_body(request):
    if request.headers.get('content-type','').split(';',1)[0].strip().lower()!='application/json': raise HTTPException(415,'JSON required')
    raw=bytearray()
    async for chunk in request.stream():
        if len(raw)+len(chunk)>MAX_BODY: raise HTTPException(413,'Report payload too large')
        raw.extend(chunk)
    return bytes(raw)

def run_transaction(db,action):
    try:
        result=action(); db.commit(); return result
    except (EditionConflict,EventConflict):
        db.rollback(); raise HTTPException(409,'Edition or event conflict') from None
    except (InvalidReport,ValueError,UnicodeError):
        db.rollback(); raise HTTPException(422,'Invalid report metadata') from None
    except Exception:
        db.rollback(); raise

router=APIRouter(prefix='/gcie/research')

def require_dev():
    if not enabled(): raise HTTPException(404,'Research ingestion unavailable')

@router.post('/ingest',dependencies=[Depends(require_dev)])
async def scheduled_ingest(request:Request,db:Session=Depends(get_db)):
    raw=await bounded_body(request); feed=request.headers.get('x-research-feed','')
    if not verify_signature(feed,request.headers.get('x-research-timestamp',''),request.headers.get('x-research-signature',''),raw):
        raise HTTPException(403,'Research ingestion authentication failed')
    def save():
        p=parse_json(raw)
        if not isinstance(p,dict) or p.get('feed')!=feed: raise InvalidReport('Feed mismatch')
        return ingest(db,p)
    # Synchronous database work off the event loop; dependency session is request scoped.
    from starlette.concurrency import run_in_threadpool
    return await run_in_threadpool(run_transaction,db,save)

@router.post('/import-history',dependencies=[Depends(require_owner),Depends(require_dev)])
async def historical_import(request:Request,db:Session=Depends(get_db)):
    # Existing owner middleware checks origin on mutations; defend in depth.
    if request.headers.get('origin')!=ORIGIN: raise HTTPException(403,'Origin denied')
    # Browser-host imports require a session-bound CSRF token as well as origin.
    if getattr(request.app.state, 'gcie_research_enabled', False):
        from .research_browser import csrf
        token=request.headers.get('x-research-csrf','')
        if not token.isascii() or not hmac.compare_digest(token,csrf(request)):
            raise HTTPException(403,'CSRF denied')
    raw=await bounded_body(request)
    from starlette.concurrency import run_in_threadpool
    return await run_in_threadpool(run_transaction,db,lambda:import_history(db,parse_json(raw)))

@router.get('/ingestion-history',dependencies=[Depends(require_owner)])
def history(feed:str|None=None,limit:int=Query(50,ge=1,le=100),offset:int=Query(0,ge=0,le=100000),db:Session=Depends(get_db)):
    if feed is not None and feed not in FEEDS: raise HTTPException(422,'Unknown feed')
    stmt=select(IngestionEvent)
    if feed: stmt=stmt.where(IngestionEvent.feed==feed)
    rows=db.scalars(stmt.order_by(IngestionEvent.created_at.desc(),IngestionEvent.id).limit(limit).offset(offset)).all()
    from fastapi.responses import JSONResponse
    return JSONResponse([dict(feed=r.feed,event_id=r.event_id,report_id=r.report_id,mode=r.mode,result=r.result,created_at=r.created_at.isoformat()+'Z') for r in rows],headers={'Cache-Control':'no-store'})
