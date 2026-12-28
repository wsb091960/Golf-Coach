"""Additive report workspace tables. Existing lesson workflow remains unchanged."""
from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint

from app.database import Base


def identifier():
    return str(uuid4())


def utc_now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class ReportWorkspace(Base):
    __tablename__ = "report_workspaces"
    id = Column(String(64), primary_key=True, default=identifier)
    analysis_id = Column(String(64), ForeignKey("swing_analyses.id"), nullable=False, unique=True)
    student_id = Column(String(64), ForeignKey("students.id"), nullable=False, index=True)
    session_id = Column(String(64), ForeignKey("sessions.id"), nullable=False, index=True)
    video_id = Column(String(64), ForeignKey("session_videos.id"), nullable=False)
    revision = Column(Integer, nullable=False, default=0)
    details_json = Column(Text, nullable=False, default="{}")
    approved_asset_id = Column(String(64), nullable=True)
    approved_at = Column(DateTime, nullable=True)
    approved_by = Column(String(255), nullable=True)
    created_at = Column(DateTime, nullable=False, default=utc_now)
    updated_at = Column(DateTime, nullable=False, default=utc_now, onupdate=utc_now)


class ReportAsset(Base):
    __tablename__ = "report_assets"
    __table_args__ = (
        UniqueConstraint("workspace_id", "report_version", name="uq_report_version"),
    )
    id = Column(String(64), primary_key=True, default=identifier)
    workspace_id = Column(String(64), ForeignKey("report_workspaces.id"), nullable=False, index=True)
    kind = Column(String(32), nullable=False)
    position = Column(String(4), nullable=False, default="")
    original_filename = Column(String(255), nullable=False)
    storage_name = Column(String(255), nullable=False)
    storage_backend = Column(String(16), nullable=False)
    content_type = Column(String(100), nullable=False)
    size_bytes = Column(Integer, nullable=False)
    sha256 = Column(String(64), nullable=False)
    source = Column(String(255), nullable=False)
    method = Column(String(100), nullable=False)
    extraction_version = Column(String(100), nullable=False)
    units = Column(String(64), nullable=False, default="")
    confidence = Column(String(16), nullable=False, default="unknown")
    processing_status = Column(String(32), nullable=False, default="pending")
    reference_version = Column(String(100), nullable=False, default="")
    report_version = Column(Integer, nullable=True)
    input_revision = Column(Integer, nullable=True)
    input_fingerprint = Column(String(64), nullable=True)
    uploaded_at = Column(DateTime, nullable=False, default=utc_now)
    approved_at = Column(DateTime, nullable=True)
    approved_by = Column(String(255), nullable=True)
