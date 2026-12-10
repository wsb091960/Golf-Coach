"""Real Golf Coach auth, knowledge models and research routes; no live database or login."""
import re
from datetime import date, timedelta
from pathlib import Path
from fastapi import FastAPI, Request, HTTPException
from fastapi.testclient import TestClient
from jinja2 import ChoiceLoader, DictLoader
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session, sessionmaker
import pytest
from app.routers import auth
from app.gcie import research_browser as b, research_reader as rr
from app.gcie.research_archive import archive_report, install_archive
from app.gcie.research_review import ResearchFinding, FindingProvenance, KnowledgeEntry, KnowledgeSource, install_review
from app.gcie.research_ingestion import ORIGIN
from app.gcie.retrieval import retrieve_approved_knowledge


@pytest.fixture
def host(tmp_path, monkeypatch):
    monkeypatch.setenv('GOLF_PUBLIC_URL', ORIGIN)
    monkeypatch.setenv('GOLF_OWNER_EMAIL', 'synthetic-owner@example.org')
    monkeypatch.setenv('GOLF_INTAKE_DEV', '1')
    e=create_engine('sqlite:///'+str(tmp_path/'isolated.db'),connect_args={'check_same_thread':False})
    @event.listens_for(e,'connect')
    def fk(conn,_): conn.execute('PRAGMA foreign_keys=ON')
    auth.GolfSession.__table__.create(e)
    install_archive(e);KnowledgeSource.__table__.create(e);KnowledgeEntry.__table__.create(e);install_review(e)
    factory=sessionmaker(bind=e,expire_on_commit=False)
    monkeypatch.setattr(auth,'SessionLocal',factory)
    def get():
        with factory() as db: yield db
    app=FastAPI();app.state.gcie_research_enabled=True
    app.add_middleware(auth.GolfOwnerAuthMiddleware)
    app.include_router(rr.router);app.include_router(b.router)
    app.dependency_overrides[rr.get_db]=get
    original=rr.templates.env.loader
    monkeypatch.setattr(rr.templates.env,'loader',ChoiceLoader([DictLoader({'base.html':'{% block page_styles %}{% endblock %}{% include "gcie_research_nav.html" %}{% block content %}{% endblock %}'}),original]))
    rr.templates.env.cache.clear()
    @app.get('/test-nav')
    def nav(request: Request):
        return rr.templates.TemplateResponse(request=request,name='gcie_research_nav.html')
    with factory() as db:
        now=auth.now_utc()
        for token,email,expires in [('a'*64,auth.owner_email(),now+timedelta(hours=1)),('b'*64,auth.owner_email(),now+timedelta(hours=1)),('c'*64,auth.owner_email(),now-timedelta(seconds=1)),('d'*64,'wrong@example.org',now+timedelta(hours=1))]:
            db.add(auth.GolfSession(token_hash=auth.digest(token),owner_email=email,expires_at=expires))
        report,_=archive_report(db,category='biomechanics',edition_date=date(2026,12,4),title='Synthetic biomechanics',body_markdown='# Sequencing\n\n<img src=x onerror=alert(1)>\n\n![remote](https://example.org/remote.png)',sources=[{'title':'Synthetic study','url':'https://example.org/study'}],origin='test')
        rid=report.id;db.commit()
    c=TestClient(app,base_url=ORIGIN)
    def login(token='a'*64):
        c.cookies.clear();c.cookies.set(auth.SESSION_COOKIE,token)
    login()
    p=dict(report_id=rid,source_index=0,title='Sequencing study',finding='Sequencing observation',evidence_quality='moderate',limitations='Small synthetic sample',coaching_implications='Test a measured change')
    def token():
        response=c.get('/gcie/research/reports/'+rid);assert response.status_code==200
        return re.search(r'name="csrf" value="([0-9a-f]{64})"',response.text)[1]
    def post(path,values,headers=None):
        return c.post('/gcie/research/review'+path,data=dict(values,csrf=token()),headers={'origin':ORIGIN} if headers is None else headers,follow_redirects=False)
    yield c,app,factory,p,login,token,post
    rr.templates.env.cache.clear();e.dispose()


def test_owner_auth_and_private_headers(host):
    c,app,factory,p,login,token,post=host
    response=c.get('/gcie/research');assert response.status_code==200
    assert response.headers['cache-control']=='no-store' and response.headers['x-frame-options']=='DENY'
    assert 'Research Library' in response.text and 'aria-current="page"' in response.text
    assert '<img src=x' not in response.text and 'https://example.org/remote.png' not in response.text
    for invalid in ('c'*64,'d'*64,'e'*64,'guest-token'):
        login(invalid);assert c.get('/gcie/research').status_code==401
    c.cookies.clear()
    assert c.get('/gcie/research',headers={'x-intake-key':'synthetic-key'}).status_code==401
    assert c.get('/gcie/research/review',headers={'accept':'text/html'},follow_redirects=False).status_code==303
    assert c.post('/gcie/research/review',data=p,headers={'origin':ORIGIN,'x-intake-key':'synthetic-key'}).status_code==401


def test_session_bound_csrf_and_revoked_session(host):
    c,app,factory,p,login,token,post=host
    t=token();path='/gcie/research/review'
    assert c.post(path,data=p,headers={'origin':ORIGIN}).status_code==403
    assert c.post(path,data=dict(p,csrf=t),headers={'origin':'https://evil.example'}).status_code==403
    login('b'*64);assert c.post(path,data=dict(p,csrf=t),headers={'origin':ORIGIN}).status_code==403
    login();assert post('',p,{'origin':'null','sec-fetch-site':'same-origin'}).status_code==303
    with factory() as db:
        db.delete(db.get(auth.GolfSession,auth.digest('a'*64)));db.commit()
    assert c.get('/gcie/research').status_code==401
    assert c.post(path,data=dict(p,csrf=t),headers={'origin':ORIGIN}).status_code==401


def test_real_knowledge_approval_correction_revocation(host):
    c,app,factory,p,login,token,post=host
    first=post('',p);assert first.status_code==303
    path=first.headers['location'].split('/review')[1]
    def action(operation,**values):return post(path,dict(action=operation,notes='Reviewed by synthetic coach',**values))
    assert post('',p).headers['location']==first.headers['location']
    assert action('approved').status_code==409
    assert action('source_approve').status_code==303
    with factory() as db:assert retrieve_approved_knowledge(db,'sequencing')==[]
    assert action('approved').status_code==303
    with factory() as db:
        result=retrieve_approved_knowledge(db,'sequencing');assert len(result)==1 and result[0]['teaching_level']=='supporting'
        finding=db.scalar(select(ResearchFinding));entry=db.get(KnowledgeEntry,finding.entry_id)
        assert 'PGA teaching framework governs' in entry.knowledge_text
        with pytest.raises(HTTPException):b.guard_legacy_research_source(db,finding.source_id)
        db.rollback()
        with pytest.raises(HTTPException):b.guard_legacy_research_entry(db,finding.entry_id)
        db.rollback()
    response=action('correct',title=p['title'],finding=p['finding'],limitations='Updated synthetic limitation',coaching_implications=p['coaching_implications'],evidence_quality='moderate')
    assert response.status_code==303;new=response.headers['location'].split('/review')[1]
    with factory() as db:
        assert retrieve_approved_knowledge(db,'sequencing')==[]
        assert db.query(FindingProvenance).count()==2
    assert post(new,{'action':'approved','notes':'Rechecked'}).status_code==303
    assert post(new,{'action':'source_reject','notes':'Withdraw source'}).status_code==303
    assert post(new,{'action':'source_approve','notes':'Review source again'}).status_code==303
    assert post(new,{'action':'approved','notes':'Attempt revival'}).status_code==409
    with factory() as db:
        assert retrieve_approved_knowledge(db,'sequencing')==[]
        assert db.query(KnowledgeEntry).count()==2
        assert all(x.status=='rejected' for x in db.query(KnowledgeEntry))
        assert all(x.status=='revoked' for x in db.query(ResearchFinding))


def test_navigation_hidden_when_disabled(host):
    c,app,factory,p,login,token,post=host
    assert 'Research Library' in c.get('/test-nav').text
    app.state.gcie_research_enabled=False
    assert 'Research Library' not in c.get('/test-nav').text


def test_main_conditional_registration():
    """Check actual committed main syntax and evaluate only the guarded wiring block."""
    import ast
    from app.gcie.foundation_gate import foundation_enabled
    path=Path(__file__).resolve().parents[1]/'app/main.py'
    tree=ast.parse(path.read_text());guarded=[n for n in tree.body if isinstance(n,ast.If) and isinstance(n.test,ast.Name) and n.test.id=='GCIE_FOUNDATION_ENABLED']
    matches=[n for n in guarded if any(isinstance(i,ast.ImportFrom) and i.module=='app.gcie.research_reader' for i in n.body)]
    assert len(matches)==1
    block=ast.Module(body=matches,type_ignores=[])
    for enabled in (False,True):
        a=FastAPI();exec(compile(block,str(path),'exec'),dict(app=a,GCIE_FOUNDATION_ENABLED=enabled))
        paths={r.path for r in a.routes}
        assert ('/gcie/research' in paths)==enabled
        assert ('/gcie/research/review' in paths)==enabled
        assert '/gcie/research/findings' not in paths
