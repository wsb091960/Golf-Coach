"""Unregistered API factory; activation requires migration acceptance."""
from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.routing import APIRoute
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from app.gcie.diagnostic_authorization import authenticated_coach

class StrictBody(BaseModel):
    model_config=ConfigDict(extra="forbid",strict=True)

class CreateBody(StrictBody):
    assessment_id:str=Field(min_length=1,max_length=64)
    student_id:str=Field(min_length=1,max_length=64)
    session_id:str|None=Field(default=None,max_length=64)

class RevisionBody(StrictBody):
    revision:int=Field(ge=1)

class EvidenceBody(RevisionBody):
    entry_key:str=Field(min_length=1,max_length=100)
    kind:str=Field(max_length=30)
    origin:str=Field(max_length=20)
    source:str=Field(min_length=1,max_length=500)
    payload:dict
    protocol_id:str|None=Field(default=None,max_length=64)

class LessonBody(RevisionBody):
    lesson_id:str=Field(min_length=1,max_length=36)

MAX_BODY_BYTES=65536

class PrivateDiagnosticRoute(APIRoute):
    def get_route_handler(self):
        handler=super().get_route_handler()
        async def guarded(request):
            headers={"Cache-Control":"no-store"}
            if request.method not in {"GET","HEAD","OPTIONS"}:
                length=request.headers.get("content-length")
                if length is not None:
                    try:
                        size=int(length)
                        if size<0:
                            raise ValueError()
                    except ValueError:
                        return JSONResponse({"detail":"Invalid request length"},400,headers=headers)
                    if size>MAX_BODY_BYTES:
                        return JSONResponse({"detail":"Request too large"},413,headers=headers)
                chunks=[]
                total=0
                async for chunk in request.stream():
                    total+=len(chunk)
                    if total>MAX_BODY_BYTES:
                        return JSONResponse({"detail":"Request too large"},413,headers=headers)
                    chunks.append(chunk)
                request._body=b"".join(chunks)
            try:
                response=await handler(request)
            except RequestValidationError:
                return JSONResponse({"detail":"Invalid diagnostic request"},422,headers=headers)
            response.headers["Cache-Control"]="no-store"
            return response
        return guarded

def build_router(service, enabled):
    router=APIRouter(prefix="/api/performance-diagnostic",route_class=PrivateDiagnosticRoute)
    def call(request,response,operation,*args,**kwargs):
        response.headers["Cache-Control"]="no-store"
        if not enabled():
            raise HTTPException(404,"Unavailable",headers={"Cache-Control":"no-store"})
        try:
            principal=authenticated_coach(request)
            return operation(principal,*args,**kwargs)
        except PermissionError:
            raise HTTPException(403,"Coach authorization required",headers={"Cache-Control":"no-store"})
        except LookupError:
            raise HTTPException(404,"Assessment unavailable",headers={"Cache-Control":"no-store"})
        except ValueError:
            raise HTTPException(409,"Invalid evidence or conflicting assessment state",headers={"Cache-Control":"no-store"})

    @router.post("/assessments")
    def create(request:Request,response:Response,body:CreateBody):
        return call(request,response,service.create,**body.model_dump())

    @router.get("/assessments/{assessment_id}")
    def read(request:Request,response:Response,assessment_id:str):
        return call(request,response,service.read,assessment_id)

    @router.post("/assessments/{assessment_id}/evidence")
    def save(request:Request,response:Response,assessment_id:str,body:EvidenceBody):
        return call(request,response,service.save,assessment_id,**body.model_dump())

    @router.post("/assessments/{assessment_id}/approve")
    def approve(request:Request,response:Response,assessment_id:str,body:RevisionBody):
        return call(request,response,service.approve_draft,assessment_id,body.revision)

    @router.post("/assessments/{assessment_id}/online-lesson")
    def link(request:Request,response:Response,assessment_id:str,body:LessonBody):
        return call(request,response,service.associate_online_lesson,assessment_id,body.revision,body.lesson_id)

    @router.get("/assessments/{assessment_id}/online-lesson")
    def read_link(request:Request,response:Response,assessment_id:str):
        return call(request,response,service.read_online_lesson,assessment_id)

    @router.get("/students/{student_id}/drafts")
    def drafts(request:Request,response:Response,student_id:str,limit:int=50):
        return call(request,response,service.list_drafts,student_id,limit)

    @router.get("/assessments/{assessment_id}/recovery")
    def recover(request:Request,response:Response,assessment_id:str):
        return call(request,response,service.recover,assessment_id)

    @router.get("/assessments/{assessment_id}/recovery-context")
    def recovery_context(request:Request,response:Response,assessment_id:str):
        row=call(request,response,service.recover,assessment_id)
        if row["status"]!="draft":
            raise HTTPException(409,"Draft required",headers={"Cache-Control":"no-store"})
        return {"owner":authenticated_coach(request),"studentId":row["student_id"],"assessmentId":row["id"]}

    @router.get("/assessments/{assessment_id}/audit")
    def audit(request:Request,response:Response,assessment_id:str):
        return call(request,response,service.audit_history,assessment_id)

    @router.post("/assessments/{assessment_id}/autosave")
    def autosave(request:Request,response:Response,assessment_id:str,body:EvidenceBody):
        return call(request,response,service.autosave,assessment_id,**body.model_dump())

    return router
