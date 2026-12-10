"""Real middleware, ingestion routes and sender with disposable database and simulated network."""
import json, time, re, io
from urllib.error import URLError, HTTPError
from datetime import date
from sqlalchemy import select, func
from app.gcie import research_ingestion as ri, research_delivery as delivery
from app.gcie.research_archive import ResearchReport
from app.gcie.models import KnowledgeEntry
from test_gcie_research_auth import host
from scripts import gcie_deliver_research as sender
import pytest

@pytest.fixture
def live(host,monkeypatch):
    c,app,factory,*_=host
    monkeypatch.setenv('RENDER_SERVICE_NAME',ri.SERVICE)
    monkeypatch.setenv('GOLF_RESEARCH_INGEST_DEV','1')
    monkeypatch.setenv('GCIE_BIOMECHANICS_INGEST_KEY','b'*40)
    monkeypatch.setenv('GCIE_ENGINEERING_INGEST_KEY','e'*40)
    monkeypatch.setattr(ri,'today_pacific',lambda:date(2026,12,10))
    ri.IngestionEvent.__table__.create(factory.kw['bind'])
    app.include_router(ri.router);app.include_router(delivery.router)
    return host

def payload(feed='weekly-biomechanics',**kw):
    p=dict(feed=feed,event_id='synthetic-01',edition_date='2026-12-10',revision=1,title='Synthetic delivery',body_markdown='# Test only',sources=[]);p.update(kw);return p

def signed(c,p,key=None,stamp=None):
    raw=ri.canonical(p);feed=p['feed'];stamp=stamp or str(int(time.time()))
    key=key or ('b'*40 if feed=='weekly-biomechanics' else 'e'*40)
    return c.post('/gcie/research/ingest',content=raw,headers={'content-type':'application/json','x-research-feed':feed,'x-research-timestamp':stamp,'x-research-signature':ri.signature(key,feed,stamp,raw)})

def count(factory):
    with factory() as db:return db.scalar(select(func.count()).select_from(ri.IngestionEvent))

def test_signed_exact_route_and_feed_isolation(live,monkeypatch):
    c,app,factory,*_=live;c.cookies.clear()
    assert signed(c,payload(),key='e'*40).status_code==403
    assert signed(c,payload(),stamp='1').status_code==403
    assert signed(c,payload()).json()['result']=='created'
    assert signed(c,payload()).json()['result']=='replay'
    assert signed(c,payload(event_id='duplicate')).json()['result']=='duplicate'
    assert signed(c,payload(event_id='revision',revision=2,title='Correction')).json()['result']=='created'
    assert signed(c,payload('weekly-gcie-engineering')).json()['result']=='created'
    assert count(factory)==4
    for path in ('/gcie/research/ingest/','/gcie/research/import-history','/gcie/research/delivery'):
        assert c.post(path,json=[]).status_code==401
    assert c.get('/gcie/research/ingestion-history').status_code==401
    app.state.gcie_research_enabled=False
    assert signed(c,payload()).status_code==401
    app.state.gcie_research_enabled=True
    monkeypatch.setenv('GOLF_RESEARCH_INGEST_DEV','0');assert signed(c,payload()).status_code==401

def test_owner_preview_and_explicit_commit(live,monkeypatch):
    c,app,factory,p,login,token,post=live
    monkeypatch.setenv('GOLF_RESEARCH_INGEST_DEV','0') # fallback does not need machine keys or switch
    path='/gcie/research/delivery';t=re.search(r'name="csrf" value="([0-9a-f]{64})"',c.get(path).text)[1]
    data=dict(payload=json.dumps([payload()]),csrf=t,operation='preview')
    assert c.post(path,data=data,headers={'origin':'https://evil.example'}).status_code==403
    login('b'*64);assert c.post(path,data=data,headers={'origin':ri.ORIGIN}).status_code==403
    login();r=c.post(path,data=data,headers={'origin':ri.ORIGIN});assert r.status_code==200 and 'no records saved' in r.text
    assert count(factory)==0
    data['operation']='import';assert c.post(path,data=data,headers={'origin':ri.ORIGIN}).status_code==200
    assert count(factory)==1
    assert 'replay' in c.post(path,data=data,headers={'origin':ri.ORIGIN}).text
    assert c.get('/gcie/research/ingestion-history').json()[0]['mode']=='historical'
    with factory() as db:assert db.scalar(select(func.count()).select_from(KnowledgeEntry))==0

def test_json_import_csrf(live):
    c,app,factory,p,login,token,post=live
    path='/gcie/research/import-history';h={'origin':ri.ORIGIN}
    assert c.post(path,json=[payload()],headers=h).status_code==403
    h['x-research-csrf']=token();assert c.post(path,json=[payload()],headers=h).status_code==200
    assert count(factory)==1

def test_sender_lost_receipt_retry(live):
    c,app,factory,*_=live;c.cookies.clear()
    class Opener:
        calls=[]
        def open(self,request,timeout):
            assert request.full_url==sender.URL and timeout==20
            self.calls.append(request.data)
            r=c.post('/gcie/research/ingest',content=request.data,headers=dict(request.header_items()))
            assert r.status_code==200
            if len(self.calls)==1:raise URLError('lost receipt')
            return io.BytesIO(r.content)
    o=Opener();assert sender.deliver(payload(),opener=o,sleep=lambda _:None)['result']=='replay'
    assert o.calls[0]==o.calls[1] and count(factory)==1

@pytest.mark.parametrize('status',[302,403,409,422])
def test_sender_no_retry_permanent(status,live):
    class Opener:
        calls=0
        def open(self,request,timeout):
            self.calls+=1;raise HTTPError(sender.URL,status,'test',{},None)
    o=Opener()
    with pytest.raises(RuntimeError):sender.deliver(payload(),opener=o,sleep=lambda _:None)
    assert o.calls==1

def test_sender_retry_limit_and_same_body(live):
    class Opener:
        calls=[]
        def open(self,request,timeout):
            self.calls.append(request.data);raise HTTPError(sender.URL,503,'test',{},None)
    o=Opener();delays=[]
    with pytest.raises(RuntimeError,match='unconfirmed'):sender.deliver(payload(),opener=o,sleep=delays.append)
    assert len(o.calls)==4 and len(set(o.calls))==1 and delays==[1,2,4]

def test_conflicting_preview_and_import_are_atomic(live):
    c,app,factory,p,login,token,post=live
    path='/gcie/research/delivery';t=re.search(r'name="csrf" value="([0-9a-f]{64})"',c.get(path).text)[1]
    batch=[payload(),payload(event_id='conflict',title='Different same edition')]
    for op in ('preview','import'):
        r=c.post(path,data=dict(payload=json.dumps(batch),csrf=t,operation=op),headers={'origin':ri.ORIGIN})
        assert r.status_code==409 and count(factory)==0
