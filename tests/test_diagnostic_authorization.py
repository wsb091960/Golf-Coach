import pytest
from types import SimpleNamespace
from app.gcie import diagnostic_authorization as auth

@pytest.mark.parametrize("owner,student,allowed",[
    (None,None,False),
    ("student@example.test",None,False),
    ("coach@example.test","student",False),
    ("coach@example.test",None,True),
    ("",None,False),
])
def test_trusted_principal(monkeypatch,owner,student,allowed):
    monkeypatch.setattr(auth,"owner_email",lambda:"coach@example.test")
    request=SimpleNamespace(state=SimpleNamespace(golf_owner=owner,golf_student=student),headers={"X-Owner":"coach@example.test"})
    if allowed:
        assert auth.authenticated_coach(request)=="coach@example.test"
    else:
        with pytest.raises(PermissionError):
            auth.authenticated_coach(request)

def test_missing_configuration(monkeypatch):
    monkeypatch.setattr(auth,"owner_email",lambda:"")
    with pytest.raises(PermissionError):
        auth.authenticated_coach(SimpleNamespace(state=SimpleNamespace(golf_owner="")))
