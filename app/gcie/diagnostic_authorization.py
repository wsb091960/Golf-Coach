"""HTTP boundary adapter; never accept a principal from a request payload."""
from app.routers.auth import owner_email

def authenticated_coach(request):
    principal=getattr(request.state,"golf_owner",None)
    configured=owner_email()
    if not isinstance(principal,str) or not configured or principal!=configured:
        raise PermissionError("Coach authorization required")
    if getattr(request.state,"golf_student",None) is not None:
        raise PermissionError("Student session cannot access coach diagnostics")
    return principal
