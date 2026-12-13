"""Optional development intake linkage; no guest routes or media access."""
from sqlalchemy import ForeignKey, DateTime, String
from sqlalchemy.orm import Mapped, mapped_column
from app.database import Base
from app.intake.portal import IntakeLesson
from app.gcie.diagnostic_models import DiagnosticAssessment, now
from app.gcie.diagnostic_transactions import advance, ensure_outer_transaction
from app.gcie.diagnostic_validation import validate_association

class DiagnosticOnlineLessonLink(Base):
    __tablename__ = "gcie_diagnostic_online_lesson_links"
    assessment_id: Mapped[str] = mapped_column(ForeignKey("gcie_diagnostic_assessments.id",ondelete="RESTRICT"),primary_key=True)
    lesson_id: Mapped[str] = mapped_column(ForeignKey("intake_lessons.id",ondelete="RESTRICT"),index=True)
    created_at: Mapped[object] = mapped_column(DateTime,default=now)

def install_online_schema(engine):
    from sqlalchemy import inspect
    if not inspect(engine).has_table("intake_lessons"):
        raise ValueError("Existing intake schema required")
    DiagnosticOnlineLessonLink.__table__.create(engine,checkfirst=True)

def link_online_lesson(db, assessment_id, expected_revision, lesson_id):
    ensure_outer_transaction(db)
    with db.begin_nested():
        assessment=db.get(DiagnosticAssessment,assessment_id)
        if assessment is None or assessment.status!="draft" or not assessment.session_id:
            raise ValueError("Draft with coaching session required")
        validate_association(db,assessment.student_id,assessment.session_id)
        lesson=db.get(IntakeLesson,lesson_id)
        if lesson is None or lesson.session_id!=assessment.session_id:
            raise ValueError("Online lesson does not belong to session")
        existing=db.get(DiagnosticOnlineLessonLink,assessment_id)
        if existing:
            if existing.lesson_id!=lesson_id:
                raise ValueError("Cannot reassign online lesson")
            return existing
        advance(db,assessment_id,expected_revision)
        link=DiagnosticOnlineLessonLink(assessment_id=assessment_id,lesson_id=lesson_id)
        db.add(link)
        db.flush()
        return link
