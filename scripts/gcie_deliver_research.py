"""Explicit sender for an authorized external runner; no scheduled task installation."""
import argparse, hashlib, hmac, json, os, time
from pathlib import Path
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError, URLError

URL='https://golf-coach-pr31-r2-dev.onrender.com/gcie/research/ingest'
KEYS={'weekly-biomechanics':'GCIE_BIOMECHANICS_INGEST_KEY','weekly-gcie-engineering':'GCIE_ENGINEERING_INGEST_KEY'}
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None

def deliver(payload, *, opener=None, sleep=time.sleep, clock=time.time):
    feed=payload['feed']; key=os.environ.get(KEYS[feed],'')
    if len(key.encode())<32 or key==os.environ.get(KEYS[next(x for x in KEYS if x!=feed)],''):
        raise ValueError('Missing or shared delivery key')
    if not isinstance(payload.get('event_id'),str) or not payload['event_id']:
        raise ValueError('Stable event ID required')
    raw=json.dumps(payload,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()
    if len(raw)>1048576: raise ValueError('Report too large')
    opener=opener or build_opener(NoRedirect())
    for attempt in range(4):
        timestamp=str(int(clock()))
        sig=hmac.new(key.encode(),b'gcie-research-v1\nPOST /gcie/research/ingest\n'+feed.encode()+b'\n'+timestamp.encode()+b'\n'+raw,hashlib.sha256).hexdigest()
        request=Request(URL,data=raw,method='POST',headers={'Content-Type':'application/json','X-Research-Feed':feed,'X-Research-Timestamp':timestamp,'X-Research-Signature':sig})
        try:
            with opener.open(request,timeout=20) as response:
                result=json.loads(response.read(16384))
            if result.get('event_id')!=payload['event_id'] or result.get('result') not in ('created','duplicate','replay'):
                raise ValueError('Unexpected delivery receipt')
            return result
        except HTTPError as e:
            if e.code not in (408,429,500,502,503,504): raise RuntimeError(f'Delivery rejected (HTTP {e.code})') from None
        except (URLError,TimeoutError): pass
        if attempt<3: sleep(2**attempt)
    raise RuntimeError('Delivery unconfirmed; retry the same saved envelope and event ID')

def main():
    p=argparse.ArgumentParser();p.add_argument('envelope',type=Path);a=p.parse_args()
    result=deliver(json.loads(a.envelope.read_text(encoding='utf-8')))
    print(json.dumps({'event_id':result['event_id'],'result':result['result']}))
if __name__=='__main__': main()
