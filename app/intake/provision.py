"""Idempotent lesson-bound invitation provisioning."""
import hashlib, hmac, re
from contextlib import closing
from .security import Store, TTL, digest

ORIGIN = 'https://golf-coach-pr31-r2-dev.onrender.com'
class Provisioner(Store):
    def __init__(self,path,key,lesson_exists,clock):
        if not isinstance(key,bytes) or len(key)<32: raise ValueError('Dedicated key required')
        super().__init__(path,clock)
        self.key,self.lesson_exists=key,lesson_exists
        with closing(self.connect()) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS intake_invitation_requests (lesson TEXT NOT NULL, request_id TEXT NOT NULL, grant_hash TEXT NOT NULL REFERENCES intake_grants(hash), PRIMARY KEY(lesson,request_id))')
    def provision(self,lesson,request_id,renew=False):
        if not all(isinstance(x,str) and re.fullmatch(r'[A-Za-z0-9_-]{1,100}',x) for x in (lesson,request_id)): raise ValueError('Invalid identifier')
        if not self.lesson_exists(lesson): raise LookupError('Unknown lesson')
        token=hmac.new(self.key,('golf-upload-v1:'+lesson+':'+request_id).encode(),hashlib.sha256).hexdigest()
        hashed=digest(token); now=self.clock()
        with closing(self.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            prior=db.execute('SELECT g.hash,g.expiry,g.used,g.revoked FROM intake_invitation_requests i JOIN intake_grants g ON g.hash=i.grant_hash WHERE i.lesson=? AND i.request_id=?',(lesson,request_id)).fetchone()
            if prior:
                if prior[0]!=hashed or prior[1]<=now or prior[2] or prior[3]: raise ValueError('Invitation unavailable; explicit renewal required')
                expiry=prior[1]
            else:
                if db.execute('SELECT 1 FROM intake_grants WHERE lesson=?',(lesson,)).fetchone() and not renew: raise ValueError('Explicit renewal required')
                expiry=now+TTL
                db.execute('UPDATE intake_grants SET revoked=1 WHERE lesson=?',(lesson,))
                db.execute('INSERT INTO intake_grants(hash,lesson,expiry) VALUES(?,?,?)',(hashed,lesson,expiry))
                db.execute('INSERT INTO intake_invitation_requests VALUES(?,?,?)',(lesson,request_id,hashed))
        return {'url':ORIGIN+'/learn/upload#token='+token,'expires_at':expiry}
