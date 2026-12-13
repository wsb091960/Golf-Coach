"""Internal persistence primitives; caller supplies authenticated coach and transaction."""
from sqlalchemy import update, select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from app.gcie.diagnostic_models import DiagnosticAssessment, DiagnosticEvidence, now
from app.gcie.diagnostic_validation import validate_association, validate_evidence

def create_draft(db, assessment_id, student_id, session_id=None):
    if not isinstance(assessment_id,str) or not 1 <= len(assessment_id) <= 64:
        raise ValueError("Invalid assessment identifier")
    validate_association(db,student_id,session_id)
    existing=db.get(DiagnosticAssessment,assessment_id)
    if existing:
        if (existing.student_id,existing.session_id)!=(student_id,session_id):
            raise ValueError("Identifier already associated")
        return existing
    row=DiagnosticAssessment(id=assessment_id,student_id=student_id,session_id=session_id)
    if db.get_bind().dialect.name == "sqlite":
        db.execute(sqlite_insert(DiagnosticAssessment).values(id=assessment_id,student_id=student_id,session_id=session_id).on_conflict_do_nothing(index_elements=["id"]))
        row=db.get(DiagnosticAssessment,assessment_id)
        if (row.student_id,row.session_id)!=(student_id,session_id):
            raise ValueError("Identifier already associated")
    else:
        db.add(row)
        db.flush()
    return row

def advance(db, assessment_id, expected_revision, **values):
    result=db.execute(update(DiagnosticAssessment).where(
        DiagnosticAssessment.id==assessment_id,
        DiagnosticAssessment.status=="draft",
        DiagnosticAssessment.revision==expected_revision
    ).values(revision=expected_revision+1,updated_at=now(),**values))
    if result.rowcount != 1:
        raise ValueError("Stale revision or non-draft assessment")

def append_evidence(db, assessment_id, expected_revision, entry_key, kind, origin, source, payload, protocol_id=None):
    if not isinstance(entry_key,str) or not 1 <= len(entry_key) <= 100:
        raise ValueError("Invalid entry key")
    ensure_outer_transaction(db)
    with db.begin_nested():
        validate_evidence(db,assessment_id,kind,origin,source,payload,protocol_id)
        advance(db,assessment_id,expected_revision)
        row=DiagnosticEvidence(assessment_id=assessment_id,entry_key=entry_key,revision=expected_revision+1,kind=kind,origin=origin,source=source,payload=payload,protocol_id=protocol_id)
        db.add(row)
        db.flush()
    return row

def approve(db, assessment_id, expected_revision, coach):
    if not isinstance(coach,str) or not coach.strip() or len(coach)>255:
        raise ValueError("Authenticated coach required")
    ensure_outer_transaction(db)
    with db.begin_nested():
        assessment=db.get(DiagnosticAssessment,assessment_id)
        if assessment is None:
            raise ValueError("Unknown assessment")
        validate_association(db,assessment.student_id,assessment.session_id)
        if db.scalar(select(DiagnosticEvidence.id).where(DiagnosticEvidence.assessment_id==assessment_id).limit(1)) is None:
            raise ValueError("Cannot approve empty assessment")
        advance(db,assessment_id,expected_revision,status="approved",approved_by=coach,approved_at=now())


def ensure_outer_transaction(db):
    connection=db.connection()
    if connection.dialect.name=="sqlite":
        raw=connection.connection.driver_connection
        if not raw.in_transaction:
            connection.exec_driver_sql("BEGIN IMMEDIATE")


def link_session_lesson(db, assessment_id, expected_revision, lesson_id):
    from app.gcie.diagnostic_models import DiagnosticLessonLink
    from app.gcie.diagnostic_validation import validate_session_lesson
    ensure_outer_transaction(db)
    with db.begin_nested():
        assessment=db.get(DiagnosticAssessment,assessment_id)
        if assessment is None or assessment.status!="draft":
            raise ValueError("Draft assessment required")
        validate_session_lesson(db,assessment.student_id,assessment.session_id,lesson_id)
        existing=db.get(DiagnosticLessonLink,assessment_id)
        if existing:
            if existing.lesson_id!=lesson_id:
                raise ValueError("Existing lesson link cannot be reassigned")
            return existing
        advance(db,assessment_id,expected_revision)
        link=DiagnosticLessonLink(assessment_id=assessment_id,lesson_id=lesson_id)
        db.add(link)
        db.flush()
        return link
