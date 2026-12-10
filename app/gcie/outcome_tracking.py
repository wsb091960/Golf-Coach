"""Development-only, owner-reviewed longitudinal coaching evidence. No LKM writes."""
from datetime import datetime, date
from statistics import mean
from uuid import uuid4
import math
from sqlalchemy import String, DateTime, JSON, Integer, ForeignKey, UniqueConstraint, select, text
from sqlalchemy.orm import Mapped, mapped_column
from app.database import Base
from app.gcie.api_capture import owner_scope, dev_enabled, CaptureDenied, CaptureError, CaptureConflict, ident, clean_text, digest, now

# Only columns verified in app/models.py at d12417f; units are explicitly attested.
METRICS={'club_path':'deg','club_face':'deg','face_to_path':'deg','launch_direction':'deg','launch_angle':'deg','attack_angle':'deg','spin_axis':'deg','spin_rate':'rpm','ball_speed':'mph','club_speed':'mph','smash_factor':'ratio','carry_distance':'yd','total_distance':'yd','offline_distance':'yd','apex_height':'ft'}
QUALITIES={'measured','estimated','unknown'}
def uid(): return str(uuid4())
class Intervention(Base):
    __tablename__='gcie_interventions'
    __table_args__=(UniqueConstraint('owner_scope','delivery_id'),)
    id:Mapped[str]=mapped_column(String(64),primary_key=True,default=uid)
    owner_scope:Mapped[str]=mapped_column(String(64),index=True)
    delivery_id:Mapped[str]=mapped_column(String(128))
    fingerprint:Mapped[str]=mapped_column(String(64))
    case_id:Mapped[str]=mapped_column(ForeignKey('gcie_coaching_cases.id',ondelete='CASCADE'),index=True)
    student_id:Mapped[str]=mapped_column(ForeignKey('students.id',ondelete='CASCADE'),index=True)
    session_id:Mapped[str]=mapped_column(ForeignKey('sessions.id',ondelete='CASCADE'),index=True)
    transaction_id:Mapped[str|None]=mapped_column(ForeignKey('gcie_api_transactions.id',ondelete='SET NULL'),nullable=True)
    applied_at:Mapped[datetime]=mapped_column(DateTime)
    plan:Mapped[dict]=mapped_column(JSON)
    created_at:Mapped[datetime]=mapped_column(DateTime,default=now)
class SwingGroup(Base):
    __tablename__='gcie_outcome_swing_groups'
    __table_args__=(UniqueConstraint('intervention_id','delivery_id'),)
    id:Mapped[str]=mapped_column(String(64),primary_key=True,default=uid)
    intervention_id:Mapped[str]=mapped_column(ForeignKey('gcie_interventions.id',ondelete='CASCADE'),index=True)
    session_id:Mapped[str]=mapped_column(ForeignKey('sessions.id',ondelete='CASCADE'),index=True)
    delivery_id:Mapped[str]=mapped_column(String(128))
    fingerprint:Mapped[str]=mapped_column(String(64))
    phase:Mapped[str]=mapped_column(String(16))
    observed_at:Mapped[datetime]=mapped_column(DateTime)
    context:Mapped[dict]=mapped_column(JSON)
    samples:Mapped[list]=mapped_column(JSON)
    created_at:Mapped[datetime]=mapped_column(DateTime,default=now)
class OutcomeComparison(Base):
    __tablename__='gcie_outcome_comparisons'
    __table_args__=(UniqueConstraint('intervention_id','baseline_id','followup_id'),)
    id:Mapped[str]=mapped_column(String(64),primary_key=True,default=uid)
    intervention_id:Mapped[str]=mapped_column(ForeignKey('gcie_interventions.id',ondelete='CASCADE'),index=True)
    baseline_id:Mapped[str]=mapped_column(ForeignKey('gcie_outcome_swing_groups.id',ondelete='CASCADE'))
    followup_id:Mapped[str]=mapped_column(ForeignKey('gcie_outcome_swing_groups.id',ondelete='CASCADE'))
    result:Mapped[dict]=mapped_column(JSON)
    status:Mapped[str]=mapped_column(String(24),default='draft')
    review_version:Mapped[int]=mapped_column(Integer,default=0)
    created_at:Mapped[datetime]=mapped_column(DateTime,default=now)
class OutcomeReview(Base):
    __tablename__='gcie_outcome_reviews'
    __table_args__=(UniqueConstraint('comparison_id','version'),)
    id:Mapped[str]=mapped_column(String(64),primary_key=True,default=uid)
    comparison_id:Mapped[str]=mapped_column(ForeignKey('gcie_outcome_comparisons.id',ondelete='CASCADE'),index=True)
    version:Mapped[int]=mapped_column(Integer)
    actor:Mapped[str]=mapped_column(String(64))
    decision:Mapped[str]=mapped_column(String(24))
    notes:Mapped[str]=mapped_column(String(4000))
    created_at:Mapped[datetime]=mapped_column(DateTime,default=now)

def install_outcomes(engine):
    for cls in (Intervention,SwingGroup,OutcomeComparison,OutcomeReview): cls.__table__.create(engine,checkfirst=True)

def gate(request):
    if not dev_enabled(): raise CaptureDenied('Development only')
    return owner_scope(request)
def lock(db):
    if db.get_bind().dialect.name!='sqlite': raise CaptureError('Only SQLite verified')
    db.execute(text('BEGIN IMMEDIATE'))
def row(db,sql,**params): return db.execute(text(sql),params).mappings().first()
def timepoint(v):
    if not isinstance(v,datetime) or v.tzinfo is not None: raise CaptureError('Use explicit naive local session timestamp')
    return v

def required(v):
    v=clean_text(v).strip()
    if not v or len(v)>4000: raise CaptureError('Required bounded text')
    return v

def finite(v):
    if type(v) not in (float,int) or not math.isfinite(v) or abs(v)>1e9: raise CaptureError('Invalid measurement')
    return float(v)

def session(db,sid,student):
    s=row(db,'SELECT id,student_id,session_date FROM sessions WHERE id=:id',id=ident(sid))
    if not s or s['student_id']!=student or not row(db,'SELECT id FROM students WHERE id=:id',id=student): raise CaptureDenied('Session scope mismatch')
    return s

def scoped(db,owner,iid):
    i=db.get(Intervention,ident(iid))
    if not i or i.owner_scope!=owner: raise CaptureDenied('Intervention not available')
    session(db,i.session_id,i.student_id)
    c=row(db,'SELECT student_id,session_id FROM gcie_coaching_cases WHERE id=:id',id=i.case_id)
    if not c or (c['student_id'],c['session_id'])!=(i.student_id,i.session_id): raise CaptureDenied('Case scope mismatch')
    return i

class OutcomeService:
    def __init__(self,sessions): self.sessions=sessions
    def create(self,request,delivery_id,case_id,applied_at,*,priority,intervention,success_test,metric,target,tolerance,transaction_id=None):
        owner=gate(request); delivery_id=ident(delivery_id); case_id=ident(case_id); applied_at=timepoint(applied_at)
        if metric not in METRICS: raise CaptureError('Unknown metric')
        target=finite(target); tolerance=finite(tolerance)
        if tolerance<=0: raise CaptureError('Positive tolerance required')
        plan=dict(priority=required(priority),intervention=required(intervention),success_test=required(success_test),metric=metric,target=target,tolerance=tolerance,unit=METRICS[metric],teaching_level='supporting')
        fingerprint=digest([case_id,applied_at.isoformat(),plan,transaction_id])
        with self.sessions() as db:
            lock(db); c=row(db,'SELECT student_id,session_id FROM gcie_coaching_cases WHERE id=:id',id=case_id)
            if not c: raise CaptureDenied('Case missing')
            s=session(db,c['session_id'],c['student_id'])
            if str(s['session_date'])[:10]!=applied_at.date().isoformat(): raise CaptureError('Intervention date must match case session')
            if transaction_id:
                t=row(db,'SELECT owner_scope,student_id,session_id,status FROM gcie_api_transactions WHERE id=:id',id=ident(transaction_id))
                if not t or (t['owner_scope'],t['student_id'],t['session_id'],t['status'])!=(owner,c['student_id'],c['session_id'],'succeeded'): raise CaptureDenied('Transaction scope/status mismatch')
            old=db.scalar(select(Intervention).where(Intervention.owner_scope==owner,Intervention.delivery_id==delivery_id))
            if old:
                if old.fingerprint!=fingerprint: raise CaptureConflict('Delivery conflict')
                return old.id
            i=Intervention(owner_scope=owner,delivery_id=delivery_id,fingerprint=fingerprint,case_id=case_id,student_id=c['student_id'],session_id=c['session_id'],transaction_id=transaction_id,applied_at=applied_at,plan=plan)
            db.add(i); db.flush(); key=i.id; db.commit(); return key
    def add_group(self,request,iid,delivery_id,session_id,phase,observed_at,*,context,shots):
        owner=gate(request); delivery_id=ident(delivery_id); observed_at=timepoint(observed_at)
        if phase not in {'baseline','post','followup'}: raise CaptureError('Invalid phase')
        if not isinstance(context,dict) or set(context)!={'club','device','condition','protocol','handedness','unit'}: raise CaptureError('Complete comparable context required')
        context={k:required(v).casefold() for k,v in context.items()}
        if context['handedness'] not in {'left','right'}: raise CaptureError('Invalid handedness')
        if not isinstance(shots,list) or not 1<=len(shots)<=100: raise CaptureError('Group size 1–100')
        with self.sessions() as db:
            lock(db); i=scoped(db,owner,iid); s=session(db,session_id,i.student_id)
            if str(s['session_date'])[:10]!=observed_at.date().isoformat(): raise CaptureError('Observation date must match session')
            if (phase=='baseline' and (observed_at>=i.applied_at or session_id!=i.session_id)) or (phase!='baseline' and observed_at<=i.applied_at) or (phase=='followup' and observed_at.date()<=i.applied_at.date()): raise CaptureError('Invalid chronology')
            metric=i.plan['metric']; unit=i.plan['unit']
            if context['unit']!=unit: raise CaptureError('Unit mismatch')
            samples=[]; seen=set()
            for item in shots:
                if not isinstance(item,dict) or set(item)!={'shot_id','kind','basis'} or item['kind'] not in QUALITIES: raise CaptureError('Explicit measurement provenance required')
                key=ident(item['shot_id']); basis=required(item['basis'])
                if key in seen: raise CaptureError('Duplicate shot');
                seen.add(key)
                r=row(db,f'SELECT id,student_id,session_id,club,source,included,{metric} AS value FROM shots WHERE id=:id',id=key)
                if not r or (r['student_id'],r['session_id'])!=(i.student_id,session_id): raise CaptureDenied('Shot scope mismatch')
                if not r['included'] or (r['club'] or '').strip().casefold()!=context['club']: raise CaptureError('Excluded or mismatched club')
                val=finite(r['value']); samples.append({'shot_id':key,'value':val,'kind':item['kind'],'basis':basis,'source':required(r['source'])})
            samples.sort(key=lambda x:x['shot_id']); fp=digest([session_id,phase,observed_at.isoformat(),context,samples])
            old=db.scalar(select(SwingGroup).where(SwingGroup.intervention_id==iid,SwingGroup.delivery_id==delivery_id))
            if old:
                if old.fingerprint!=fp: raise CaptureConflict('Group delivery conflict')
                return old.id
            for g in db.scalars(select(SwingGroup).where(SwingGroup.intervention_id==iid)):
                if seen.intersection(x['shot_id'] for x in g.samples): raise CaptureConflict('Shot already used in intervention')
            g=SwingGroup(intervention_id=iid,session_id=session_id,delivery_id=delivery_id,fingerprint=fp,phase=phase,observed_at=observed_at,context=context,samples=samples);db.add(g);db.flush();key=g.id;db.commit();return key
    def compare(self,request,iid,baseline_id,followup_id):
        owner=gate(request)
        with self.sessions() as db:
            lock(db); i=scoped(db,owner,iid); b=db.get(SwingGroup,ident(baseline_id)); f=db.get(SwingGroup,ident(followup_id))
            if not b or not f or b.intervention_id!=iid or f.intervention_id!=iid: raise CaptureDenied('Group scope mismatch')
            if b.phase!='baseline' or f.phase not in {'post','followup'} or b.observed_at>=f.observed_at or b.context!=f.context: raise CaptureError('Groups not comparable')
            session(db,b.session_id,i.student_id);session(db,f.session_id,i.student_id)
            old=db.scalar(select(OutcomeComparison).where(OutcomeComparison.intervention_id==iid,OutcomeComparison.baseline_id==b.id,OutcomeComparison.followup_id==f.id))
            if old:return old.id
            before=[x['value'] for x in b.samples];after=[x['value'] for x in f.samples];target=i.plan['target'];tol=i.plan['tolerance']
            all_measured=all(x['kind']=='measured' for x in b.samples+f.samples)
            # Descriptive only, coach-attested data, not causal evidence. Conservative minimum.
            eligible=all_measured and min(len(before),len(after))>=5
            err_b=mean(abs(x-target) for x in before);err_f=mean(abs(x-target) for x in after)
            result={'metric':i.plan['metric'],'unit':i.plan['unit'],'n_before':len(before),'n_after':len(after),'mean_before':mean(before),'mean_after':mean(after),'mean_absolute_error_before':err_b,'mean_absolute_error_after':err_f,'error_reduction':err_b-err_f,'target_hit_rate_before':sum(abs(x-target)<=tol for x in before)/len(before),'target_hit_rate_after':sum(abs(x-target)<=tol for x in after)/len(after),'evidence_quality':'coach_attested_measured_observational' if eligible else 'limited_unverified_or_small_sample','eligible_for_review':eligible,'causal_claim':False,'limitations':'Uncontrolled within-student comparison; measurement provenance and group context coach-attested, not instrument-verified.'}
            c=OutcomeComparison(intervention_id=iid,baseline_id=b.id,followup_id=f.id,result=result,status='draft');db.add(c);db.flush();key=c.id;db.commit();return key
    def review(self,request,iid,comparison_id,decision,notes,expected_version):
        owner=gate(request);notes=required(notes)
        if decision not in {'approved','rejected','correction'} or type(expected_version)!=int: raise CaptureError('Invalid review')
        with self.sessions() as db:
            lock(db);i=scoped(db,owner,iid);c=db.get(OutcomeComparison,ident(comparison_id))
            if not c or c.intervention_id!=iid: raise CaptureDenied('Comparison scope mismatch')
            if c.review_version!=expected_version: raise CaptureConflict('Stale review')
            # Correction invalidates this immutable comparison; replacement requires new groups/intervention.
            if c.status=='corrected' or (c.status in {'approved','rejected'} and decision!='correction'): raise CaptureConflict('Final review; record correction instead')
            if decision=='approved':
                if not c.result['eligible_for_review']: raise CaptureError('Insufficient measured evidence')
                # Preserve original snapshots, but do not approve a stale or deleted source.
                # Corrections invalidate this comparison; re-capture under a replacement intervention.
                metric=i.plan['metric']
                for gid in (c.baseline_id,c.followup_id):
                    g=db.get(SwingGroup,gid)
                    if not g or g.intervention_id!=iid: raise CaptureDenied('Group scope mismatch')
                    session(db,g.session_id,i.student_id)
                    for sample in g.samples:
                        current=row(db,f'SELECT student_id,session_id,club,source,included,{metric} AS value FROM shots WHERE id=:id',id=sample['shot_id'])
                        if not current or (current['student_id'],current['session_id'])!=(i.student_id,g.session_id) or not current['included'] or (current['club'] or '').strip().casefold()!=g.context['club'] or current['value']!=sample['value'] or current['source'] is None or required(current['source'])!=sample['source']:
                            raise CaptureConflict('Evidence changed; correction and new comparison required')
            c.review_version+=1;c.status='corrected' if decision=='correction' else decision
            db.add(OutcomeReview(comparison_id=c.id,version=c.review_version,actor=owner,decision=decision,notes=notes));db.commit();return c.status
    def timeline(self,request,iid):
        owner=gate(request)
        with self.sessions() as db:
            scoped(db,owner,iid)
            groups=db.scalars(select(SwingGroup).where(SwingGroup.intervention_id==iid).order_by(SwingGroup.observed_at,SwingGroup.id)).all()
            comps=db.scalars(select(OutcomeComparison).where(OutcomeComparison.intervention_id==iid)).all()
            return [{'group_id':g.id,'phase':g.phase,'observed_at':g.observed_at.isoformat(),'comparisons':[{'id':c.id,'status':c.status,'result':c.result,'review_version':c.review_version} for c in comps if c.followup_id==g.id]} for g in groups]
