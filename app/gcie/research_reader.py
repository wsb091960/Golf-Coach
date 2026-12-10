"""Read-only, owner-authenticated research library. No ingestion or LKM mutation."""
from pathlib import Path
from urllib.parse import urlsplit, urlencode
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.templating import Jinja2Templates
from markdown_it import MarkdownIt
from markupsafe import Markup
from sqlalchemy.orm import Session
from app.database import get_db
from .research_archive import ResearchReport, latest_report, list_reports

LABELS = {'biomechanics': 'Biomechanics Research', 'gcie_engineering': 'GCIE Engineering Research'}
PAGE_SIZE = 20
BASE_PATH = '/gcie/research'
templates = Jinja2Templates(directory=str(Path(__file__).resolve().parents[1] / 'templates'))


def require_owner(request: Request):
    # State is established exclusively by existing GolfOwnerAuthMiddleware.
    if not getattr(request.state, 'golf_owner', None):
        raise HTTPException(401, 'Owner sign-in required', headers={'Cache-Control':'no-store'})


router = APIRouter(prefix=BASE_PATH, dependencies=[Depends(require_owner)])


def safe_https(value):
    if not isinstance(value, str) or not value or any(c.isspace() or ord(c)<32 or ord(c)==127 for c in value) or '\\' in value:
        return False
    try:
        u=urlsplit(value)
        return u.scheme.lower()=='https' and bool(u.hostname) and u.username is None and u.password is None and (u.port is None or 1<=u.port<=65535)
    except ValueError:
        return False


# Raw HTML is disabled. All links must be absolute HTTPS, and images are
# rendered as escaped alt text, not external requests. No plugins or HTML input.
md=MarkdownIt('commonmark', {'html':False, 'linkify':False, 'maxNesting':20}).enable('table')
md.validateLink=safe_https

def image_as_text(tokens, idx, options, env):
    from html import escape
    return escape(tokens[idx].content or '[Image omitted]')
md.renderer.rules['image']=image_as_text


def render_markdown(body):
    return Markup(md.render(body or ''))


def source_rows(report):
    return [dict(s, source_index=i, url=s['url'] if safe_https(s.get('url')) else '') for i,s in enumerate(report.sources or []) if isinstance(s,dict)]


def check_category(category):
    if category not in LABELS:
        raise HTTPException(422,'Unknown research category')


def archive_url(category, q='', page=1):
    return BASE_PATH+'?'+urlencode({'category':category,'q':q,'page':page})


def response(request, *, category, report=None, reports=(), q='', page=1, has_next=False, detail=False):
    token = ''
    if request.cookies.get('__Host-golf_session'):
        from .research_browser import csrf
        token = csrf(request)
    return templates.TemplateResponse(request=request,name='gcie_research.html',context={
        'review_csrf': token,
        'page_title':LABELS[category], 'page_name':'gcie_research', 'category':category,
        'categories':LABELS, 'report':report, 'reports':reports,'q':q,'page':page,
        'detail':detail,'has_next':has_next,'base_path':BASE_PATH,
        'prev_url':archive_url(category,q,page-1) if page>1 else '',
        'next_url':archive_url(category,q,page+1) if has_next else '',
        'rendered_body':render_markdown(report.body_markdown) if report else '',
        'sources':source_rows(report) if report else [],
    },headers={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer'})


@router.get('')
def library(request: Request, category: str='biomechanics', q: str=Query('',max_length=200), page:int=Query(1,ge=1,le=10000), db:Session=Depends(get_db)):
    check_category(category)
    q=q.strip()
    rows=list_reports(db,category=category,query=q,limit=PAGE_SIZE+1,offset=(page-1)*PAGE_SIZE)
    return response(request,category=category,report=latest_report(db,category) if not q and page==1 else None,
                    reports=rows[:PAGE_SIZE],q=q,page=page,has_next=len(rows)>PAGE_SIZE)


@router.get('/reports/{report_id}')
def read_report(request:Request, report_id:str, db:Session=Depends(get_db)):
    report=db.get(ResearchReport,report_id) if len(report_id)==36 else None
    if not report or report.category not in LABELS:
        raise HTTPException(404,'Research report not found')
    return response(request,category=report.category,report=report,detail=True)
