"""Internal service only. No routes or live schema activation."""
from sqlalchemy import select
from app.gcie.diagnostic_models import DiagnosticAssessment, DiagnosticEvidence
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
        with self.session_factory() as db:
            return self.snapshot(db,assessment_id)

    def create(self, principal, assessment_id, student_id, session_id=None):
        self.authorize(principal)
        with self.session_factory() as db, db.begin():
            ensure_outer_transaction(db)
            create_draft(db,assessment_id,student_id,session_id)
            return self.snapshot(db,assessment_id)

    def save(self, principal, assessment_id, revision, entry_key, kind, origin, source, payload, protocol_id=None):
        self.authorize(principal)
        if type(revision) is not int or revision<1:
            raise ValueError("Invalid revision")
        with self.session_factory() as db, db.begin():
            append_evidence(db,assessment_id,revision,entry_key,kind,origin,source,payload,protocol_id)
            db.expire_all()
            return self.snapshot(db,assessment_id)

    def approve_draft(self, principal, assessment_id, revision):
        self.authorize(principal)
        if type(revision) is not int or revision<1:
            raise ValueError("Invalid revision")
        with self.session_factory() as db, db.begin():
            approve(db,assessment_id,revision,principal)
            db.expire_all()
            return self.snapshot(db,assessment_id)
