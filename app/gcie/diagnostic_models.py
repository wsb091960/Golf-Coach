"""Diagnostic foundation; explicitly installed, no live routes or automatic migration."""
from datetime import datetime, timezone
from uuid import uuid4
from sqlalchemy import String, Integer, DateTime, ForeignKey, JSON, CheckConstraint, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.database import Base
from app.gcie.generated_models import SessionLesson

def new_id():
    return uuid4().hex

def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)

class DiagnosticAssessment(Base):
    __tablename__ = "gcie_diagnostic_assessments"
    __table_args__ = (CheckConstraint("status IN ('draft','approved','superseded')"), CheckConstraint("revision >= 1"))
    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    student_id: Mapped[str] = mapped_column(ForeignKey("students.id", ondelete="RESTRICT"), index=True)
    session_id: Mapped[str | None] = mapped_column(ForeignKey("sessions.id", ondelete="RESTRICT"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="draft")
    revision: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime)
    approved_by: Mapped[str | None] = mapped_column(String(255))

class DiagnosticProtocol(Base):
    __tablename__ = "gcie_diagnostic_protocols"
    __table_args__ = (UniqueConstraint("code","version"),)
    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    code: Mapped[str] = mapped_column(String(80))
    version: Mapped[str] = mapped_column(String(40))
    source: Mapped[str] = mapped_column(String(500))
    specification: Mapped[dict] = mapped_column(JSON)
    verified_by: Mapped[str | None] = mapped_column(String(255))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime)

class DiagnosticEvidence(Base):
    __tablename__ = "gcie_diagnostic_evidence"
    __table_args__ = (CheckConstraint("kind IN ('intake','ball_flight','impact','checkpoint','screen','breakout','intervention','outcome')"), CheckConstraint("origin IN ('reported','observed','measured','estimated','calculated','unavailable')"), UniqueConstraint("assessment_id","entry_key","revision"), CheckConstraint("revision >= 1"))
    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    assessment_id: Mapped[str] = mapped_column(ForeignKey("gcie_diagnostic_assessments.id", ondelete="RESTRICT"), index=True)
    protocol_id: Mapped[str | None] = mapped_column(ForeignKey("gcie_diagnostic_protocols.id", ondelete="RESTRICT"))
    entry_key: Mapped[str] = mapped_column(String(100))
    revision: Mapped[int] = mapped_column(Integer, default=1)
    kind: Mapped[str] = mapped_column(String(30))
    origin: Mapped[str] = mapped_column(String(20))
    source: Mapped[str] = mapped_column(String(500))
    payload: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

class DiagnosticLessonLink(Base):
    __tablename__ = "gcie_diagnostic_lesson_links"
    assessment_id: Mapped[str] = mapped_column(ForeignKey("gcie_diagnostic_assessments.id", ondelete="RESTRICT"), primary_key=True)
    lesson_id: Mapped[str] = mapped_column(ForeignKey("gcie_session_lessons.id", ondelete="RESTRICT"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

class DiagnosticAuditEvent(Base):
    __tablename__ = "gcie_diagnostic_audit_events"
    __table_args__ = (UniqueConstraint("assessment_id","revision"),)
    id: Mapped[str] = mapped_column(String(64),primary_key=True,default=new_id)
    assessment_id: Mapped[str] = mapped_column(ForeignKey("gcie_diagnostic_assessments.id",ondelete="RESTRICT"),index=True)
    revision: Mapped[int] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(String(30))
    actor: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime,default=now)

DIAGNOSTIC_TABLES = [DiagnosticAuditEvent.__table__, DiagnosticAssessment.__table__, DiagnosticProtocol.__table__, DiagnosticEvidence.__table__, DiagnosticLessonLink.__table__]

def install_schema(engine):
    """Add only diagnostic tables; caller must verify backup and FK enforcement."""
    Base.metadata.create_all(engine, tables=DIAGNOSTIC_TABLES, checkfirst=True)
