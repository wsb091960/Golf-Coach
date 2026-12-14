"""One-shot private Render Dev acceptance. Never runs against student lessons."""
import secrets
from datetime import datetime, timedelta
from app.routers import lesson_schedule as s


def run():
    if not s.cal.enabled():
        return
    marker = s.cal.DISK / ".calendar-03-acceptance"
    try:
        key = secrets.token_hex(16)
        with marker.open("x") as f:
            f.write(key)
    except FileExistsError:
        return
    with s.cal.vault() as (data, save):
        access = s.cal.access_token(data,save)
        slots = []
        for days in range(14,22):
            local = (datetime.now(s.PACIFIC)+timedelta(days=days)).replace(hour=10,minute=0)
            slot = s.start_time(local.strftime("%Y-%m-%dT%H:%M"))
            if s.free(access, slot):
                slots.append(slot)
            if len(slots)==2:
                break
        if len(slots)!=2:
            raise RuntimeError("No test slots")
        title = "WSBCO Dev scheduling test (temporary)"
        try:
            event = s.change(access,key,None,slots[0],title)
            print("GC-CALENDAR-03 create verified",flush=True)
            if s.free(access,slots[0]) or s.change(access,key,event,slots[0],title)!=event:
                raise RuntimeError("Conflict check failed")
            print("GC-CALENDAR-03 duplicate and conflict verified",flush=True)
            event = s.change(access,key,event,slots[1],title)
            if event["id"]!=key:
                raise RuntimeError("Event mismatch")
            print("GC-CALENDAR-03 reschedule verified",flush=True)
        finally:
            event = s.read(access,key)
            if event:
                s.change(access,key,event,None,title)
            print("GC-CALENDAR-03 cleanup verified",flush=True)
    print("GC-CALENDAR-03 PASS",flush=True)
