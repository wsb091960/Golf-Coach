"""Additive research archive; no automatic LKM approval or external delivery."""
from datetime import date, datetime, timezone
from hashlib import sha256
import json
from uuid import uuid4
from urllib.parse import urlsplit
from sqlalchemy import Date, DateTime, String, Text, JSON, UniqueConstraint, select, func
from sqlalchemy.orm import Mapped, mapped_column, Session
from sqlalchemy.exc import IntegrityError
from app.database import Base

CATEGORIES = {'biomechanics', 'gcie_engineering'}

class ResearchReport(Base):
    __tablename__ = 'gcie_research_reports'
    __table_args__ = (UniqueConstraint('category','edition_date','revision',name='uq_gcie_research_edition'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda:str(uuid4()))
    category: Mapped[str] = mapped_column(String(32), index=True)
    edition_date: Mapped[date] = mapped_column(Date, index=True)
    revision: Mapped[int] = mapped_column(default=1)
    title: Mapped[str] = mapped_column(String(255))
    body_markdown: Mapped[str] = mapped_column(Text)
    sources: Mapped[list] = mapped_column(JSON)
    content_sha256: Mapped[str] = mapped_column(String(64))
    origin: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda:datetime.now(timezone.utc).replace(tzinfo=None))

class EditionConflict(ValueError): pass

def install_archive(engine):
    """Explicit additive migration; caller must select development DB."""
    ResearchReport.__table__.create(engine, checkfirst=True)

def _clean(value, name, limit):
    if not isinstance(value,str) or not value.strip() or len(value)>limit:
        raise ValueError(f'Invalid {name}')
    return value.strip()

def archive_report(db: Session, *, category, edition_date, title, body_markdown, sources, origin, revision=1):
    """Caller authorizes ingestion; owns transaction commit/rollback. No network I/O."""
    if category not in CATEGORIES or type(edition_date) is not date or type(revision) is not int or revision<1:
        raise ValueError('Invalid edition identity')
    title=_clean(title,'title',255); body_markdown=_clean(body_markdown,'body',200000); origin=_clean(origin,'origin',255)
    if not isinstance(sources,list) or len(sources)>100: raise ValueError('Invalid sources')
    clean=[]
    for s in sources:
        if not isinstance(s,dict) or set(s)-{'title','url','citation','evidence_quality','limitations','coaching_implications'}: raise ValueError('Invalid source fields')
        item={k:_clean(v,k,5000) for k,v in s.items()}
        if not {'title','url'}<=item.keys(): raise ValueError('Missing source title or URL')
        u=urlsplit(item['url'])
        if u.scheme!='https' or not u.hostname or u.username or u.password: raise ValueError('Invalid source URL')
        clean.append(item)
    payload=dict(title=title,body_markdown=body_markdown,sources=clean,origin=origin)
    digest=sha256(json.dumps(payload,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
    query=select(ResearchReport).where(ResearchReport.category==category,ResearchReport.edition_date==edition_date,ResearchReport.revision==revision)
    def compare(row):
        if row.content_sha256!=digest: raise EditionConflict('Edition already exists; use an explicit new revision')
        return row,False
    # SQLite legacy transaction mode does not begin a transaction for SELECT.
    # Start one before a savepoint so caller rollback remains effective.
    if db.get_bind().dialect.name == "sqlite":
        conn=db.connection()
        if not conn.connection.driver_connection.in_transaction:
            conn.exec_driver_sql("BEGIN IMMEDIATE")
    row=db.scalar(query)
    if row: return compare(row)
    try:
        with db.begin_nested():
            row=ResearchReport(category=category,edition_date=edition_date,revision=revision,content_sha256=digest,**payload)
            db.add(row); db.flush()
    except IntegrityError:
        row=db.scalar(query)
        if row is None: raise
        return compare(row)
    return row,True

def list_reports(db:Session, *, category=None, query='', limit=50, offset=0):
    if category is not None and category not in CATEGORIES: raise ValueError('Invalid category')
    if type(limit) is not int or not 1<=limit<=100 or type(offset) is not int or offset<0: raise ValueError('Invalid pagination')
    stmt=select(ResearchReport)
    if category: stmt=stmt.where(ResearchReport.category==category)
    if query.strip():
        from sqlalchemy import or_
        term=query.strip()
        stmt=stmt.where(or_(ResearchReport.title.icontains(term,autoescape=True),ResearchReport.body_markdown.icontains(term,autoescape=True)))
    return list(db.scalars(stmt.order_by(ResearchReport.edition_date.desc(),ResearchReport.revision.desc(),ResearchReport.id).limit(limit).offset(offset)))

def latest_report(db, category='biomechanics'):
    rows=list_reports(db,category=category,limit=1)
    return rows[0] if rows else None
