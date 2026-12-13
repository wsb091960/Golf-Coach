"""Internal service only. No routes or live schema activation."""
from sqlalchemy import select
from app.gcie.diagnostic_models import DiagnosticAssessment, DiagnosticEvidence, DiagnosticAuditEvent
from app.gcie.diagnostic_transactions import create_draft, append_evidence, approve, ensure_outer_transaction
from app.gcie.diagnostic_validation import validate_association

class DiagnosticService:
    def __init__(self, session_factory, owner_email):
        self.session_factory=session_factory
        self.owner_email=owner_email

    def authorize(self, principal):
        if not isinstance(principal,str) or not self.owner_email or principal!=self.owner_email:
            raise PermissionError("Coach authorization required")

    def snapshot(self, db, assessment_id):
        row=db.get(DiagnosticAssessment,assessment_id)
        if row is None:
            raise LookupError("Assessment unavailable")
        validate_association(db,row.student_id,row.session_id)
        evidence=db.scalars(select(DiagnosticEvidence).where(DiagnosticEvidence.assessment_id==row.id).order_by(DiagnosticEvidence.revision)).all()
        return dict(id=row.id,student_id=row.student_id,session_id=row.session_id,status=row.status,revision=row.revision,
                    evidence=[dict(entry_key=e.entry_key,revision=e.revision,kind=e.kind,origin=e.origin,source=e.source,payload=e.payload,protocol_id=e.protocol_id) for e in evidence])

    def read(self, principal, assessment_id):
        self.authorize(principal)
        with self.session_factory() as db, db.begin():
            self.begin_read(db)
            return self.snapshot(db,assessment_id)

    def create(self, principal, assessment_id, student_id, session_id=None):
        self.authorize(principal)
        with self.session_factory() as db, db.begin():
            ensure_outer_transaction(db)
            existing=db.get(DiagnosticAssessment,assessment_id)
            create_draft(db,assessment_id,student_id,session_id)
            if existing is None:
                self.record_event(db,assessment_id,1,"created",principal)
            return self.snapshot(db,assessment_id)

    def save(self, principal, assessment_id, revision, entry_key, kind, origin, source, payload, protocol_id=None):
        self.authorize(principal)
        if type(revision) is not int or revision<1:
            raise ValueError("Invalid revision")
        with self.session_factory() as db, db.begin():
            append_evidence(db,assessment_id,revision,entry_key,kind,origin,source,payload,protocol_id)
            self.record_event(db,assessment_id,revision+1,"evidence_saved",principal)
            db.expire_all()
            return self.snapshot(db,assessment_id)

    def approve_draft(self, principal, assessment_id, revision):
        self.authorize(principal)
        if type(revision) is not int or revision<1:
            raise ValueError("Invalid revision")
        with self.session_factory() as db, db.begin():
            approve(db,assessment_id,revision,principal)
            self.record_event(db,assessment_id,revision+1,"approved",principal)
            db.expire_all()
            return self.snapshot(db,assessment_id)


    def associate_online_lesson(self, principal, assessment_id, revision, lesson_id):
        self.authorize(principal)
        if type(revision) is not int or revision<1:
            raise ValueError("Invalid revision")
        if not isinstance(lesson_id,str) or not 1<=len(lesson_id)<=36:
            raise ValueError("Invalid online lesson identifier")
        from app.gcie.diagnostic_online import link_online_lesson
        with self.session_factory() as db, db.begin():
            ensure_outer_transaction(db)
            from app.gcie.diagnostic_online import DiagnosticOnlineLessonLink
            existing=db.get(DiagnosticOnlineLessonLink,assessment_id)
            link_online_lesson(db,assessment_id,revision,lesson_id)
            if existing is None:
                self.record_event(db,assessment_id,revision+1,"lesson_linked",principal)
            db.expire_all()
            return self.online_snapshot(db,assessment_id)

    def online_snapshot(self, db, assessment_id):
        from app.gcie.diagnostic_online import DiagnosticOnlineLessonLink
        from app.intake.portal import IntakeLesson
        result=self.snapshot(db,assessment_id)
        link=db.get(DiagnosticOnlineLessonLink,assessment_id)
        result["online_lesson"]=None
        if link is not None:
            lesson=db.get(IntakeLesson,link.lesson_id)
            if lesson is None or lesson.session_id!=result["session_id"]:
                raise ValueError("Invalid online lesson association")
            result["online_lesson"]={"id":lesson.id,"submitted":bool(lesson.submitted)}
        return result

    def read_online_lesson(self, principal, assessment_id):
        self.authorize(principal)
        with self.session_factory() as db, db.begin():
            if db.get_bind().dialect.name=="sqlite":
                conn=db.connection()
                if not conn.connection.driver_connection.in_transaction:
                    conn.exec_driver_sql("BEGIN")
            return self.online_snapshot(db,assessment_id)


    @staticmethod
    def begin_read(db):
        if db.get_bind().dialect.name=="sqlite":
            conn=db.connection()
            if not conn.connection.driver_connection.in_transaction:
                conn.exec_driver_sql("BEGIN")

    def list_drafts(self, principal, student_id, limit=50):
        self.authorize(principal)
        if type(limit) is not int or not 1<=limit<=100:
            raise ValueError("Invalid limit")
        with self.session_factory() as db, db.begin():
            self.begin_read(db)
            validate_association(db,student_id)
            rows=db.scalars(select(DiagnosticAssessment).where(
                DiagnosticAssessment.student_id==student_id,
                DiagnosticAssessment.status=="draft"
            ).order_by(DiagnosticAssessment.updated_at.desc(),DiagnosticAssessment.id).limit(limit)).all()
            return [dict(id=r.id,student_id=r.student_id,session_id=r.session_id,revision=r.revision,updated_at=r.updated_at.isoformat()+"Z") for r in rows]

    def recover(self, principal, assessment_id):
        self.authorize(principal)
        with self.session_factory() as db, db.begin():
            self.begin_read(db)
            result=self.snapshot(db,assessment_id)
            latest={}
            for entry in result["evidence"]:
                latest[entry["entry_key"]]=entry
            result["current_evidence"]=list(latest.values())
            result["editable"]=result["status"]=="draft"
            return result


    @staticmethod
    def record_event(db,assessment_id,revision,action,actor):
        db.add(DiagnosticAuditEvent(assessment_id=assessment_id,revision=revision,action=action,actor=actor))
        db.flush()

    def audit_history(self,principal,assessment_id):
        self.authorize(principal)
        with self.session_factory() as db, db.begin():
            self.begin_read(db)
            result=self.snapshot(db,assessment_id)
            events=db.scalars(select(DiagnosticAuditEvent).where(DiagnosticAuditEvent.assessment_id==assessment_id).order_by(DiagnosticAuditEvent.revision)).all()
            return {"id":assessment_id,"revision":result["revision"],"status":result["status"],"events":[dict(revision=e.revision,action=e.action,actor=e.actor,created_at=e.created_at.isoformat()+"Z") for e in events]}


    def autosave(self,principal,assessment_id,revision,entry_key,kind,origin,source,payload,protocol_id=None):
        """Replay identical evidence at the same base revision without duplicating it."""
        self.authorize(principal)
        if type(revision) is not int or revision<1:
            raise ValueError("Invalid revision")
        with self.session_factory() as db, db.begin():
            ensure_outer_transaction(db)
            current=self.snapshot(db,assessment_id)
            expected=dict(entry_key=entry_key,revision=revision+1,kind=kind,origin=origin,source=source,payload=payload,protocol_id=protocol_id)
            if current["revision"]!=revision:
                import json
                canonical=lambda value: json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False)
                if any(canonical(e)==canonical(expected) for e in current["evidence"]):
                    return dict(acknowledged_revision=revision+1,replayed=True,assessment=current)
                raise ValueError("Revision conflict")
            append_evidence(db,assessment_id,revision,entry_key,kind,origin,source,payload,protocol_id)
            self.record_event(db,assessment_id,revision+1,"evidence_saved",principal)
            db.expire_all()
            return dict(acknowledged_revision=revision+1,replayed=False,assessment=self.snapshot(db,assessment_id))
