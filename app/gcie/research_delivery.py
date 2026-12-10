"""Owner import fallback; no automation keys in the browser or approval side effects."""
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from app.database import get_db
from .research_browser import csrf, form
from .research_reader import templates, require_owner
from .research_ingestion import (parse_json, import_history, run_transaction, InvalidReport,
                                 ORIGIN, SERVICE)
import os

router = APIRouter(prefix='/gcie/research/delivery', dependencies=[Depends(require_owner)])

def require_delivery(request):
    if (not getattr(request.app.state, 'gcie_research_enabled', False)
        or os.getenv('RENDER_SERVICE_NAME') != SERVICE
        or os.getenv('GOLF_PUBLIC_URL','').rstrip('/') != ORIGIN):
        raise HTTPException(404, 'Research delivery unavailable')

@router.get('')
def page(request: Request):
    require_delivery(request)
    return templates.TemplateResponse(request=request, name='gcie_research_delivery.html',
        context={'page_title':'Research delivery','csrf':csrf(request),'results':None,'preview':False},
        headers={'Cache-Control':'no-store'})

@router.post('')
async def owner_import(request: Request, db: Session=Depends(get_db)):
    require_delivery(request)
    values=await form(request)
    if set(values)!= {'payload','operation'} or values['operation'] not in ('preview','import'):
        raise HTTPException(422,'Invalid import fields')
    preview=values['operation']=='preview'
    def save():
        if not preview:
            return run_transaction(db,lambda:import_history(db,parse_json(values['payload'].encode('utf-8'))))
        try:
            # Exercise real constraints, then always roll back. Preview IDs are temporary.
            rows=import_history(db,parse_json(values['payload'].encode('utf-8')))
            return [{'event_id':r['event_id'],'result':r['result']} for r in rows]
        except InvalidReport: raise HTTPException(422,'Invalid report metadata') from None
        except ValueError: raise HTTPException(409,'Edition or event conflict') from None
        finally: db.rollback()
    results=await run_in_threadpool(save)
    return templates.TemplateResponse(request=request,name='gcie_research_delivery.html',
        context={'page_title':'Research delivery','csrf':csrf(request),'results':results,'preview':preview},
        headers={'Cache-Control':'no-store'})
