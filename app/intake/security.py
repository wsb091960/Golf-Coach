"""Guest invitation and session storage scoped to the intake tables."""
import hashlib, secrets, re, sqlite3, time
from contextlib import closing
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel
COOKIE='__Host-golf_upload'
TTL=7*86400

def digest(token): return hashlib.sha256(token.encode()).hexdigest()
def valid(token): return isinstance(token,str) and re.fullmatch('[a-f0-9]{64}',token) is not None
class Store:
    def __init__(self,path,clock=time.time):
        self.path,self.clock=path,clock
        with closing(self.connect()) as db:
            db.executescript('''CREATE TABLE IF NOT EXISTS intake_grants(hash TEXT PRIMARY KEY, lesson TEXT NOT NULL, expiry REAL NOT NULL, used INTEGER NOT NULL DEFAULT 0, revoked INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS intake_sessions(hash TEXT PRIMARY KEY, grant_hash TEXT NOT NULL REFERENCES intake_grants(hash), expiry REAL NOT NULL);''')
    def connect(self):
        db=sqlite3.connect(self.path,timeout=10); db.execute('PRAGMA foreign_keys=ON'); return db
    def issue(self,lesson):
        # Trusted service only. Caller must verify lesson ownership/existence.
        token=secrets.token_hex(32)
        with closing(self.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('UPDATE intake_grants SET revoked=1 WHERE lesson=?',(lesson,))
            db.execute('INSERT INTO intake_grants(hash,lesson,expiry) VALUES(?,?,?)',(digest(token),lesson,self.clock()+TTL))
        return token
    def redeem(self,token):
        if not valid(token): return None
        session=secrets.token_hex(32); now=self.clock()
        with closing(self.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT expiry FROM intake_grants WHERE hash=? AND used=0 AND revoked=0 AND expiry>?',(digest(token),now)).fetchone()
            if not row: return None
            db.execute('UPDATE intake_grants SET used=1 WHERE hash=?',(digest(token),))
            db.execute('INSERT INTO intake_sessions VALUES(?,?,?)',(digest(session),digest(token),row[0]))
        return session,int(row[0]-now)
    def authorize(self,token,lesson):
        if not valid(token): return False
        with closing(self.connect()) as db:
            return bool(db.execute('SELECT 1 FROM intake_sessions s JOIN intake_grants g ON g.hash=s.grant_hash WHERE s.hash=? AND g.lesson=? AND g.revoked=0 AND g.expiry>? AND s.expiry>?',(digest(token),lesson,self.clock(),self.clock())).fetchone())
    def revoke(self,lesson):
        with closing(self.connect()) as db, db: db.execute('UPDATE intake_grants SET revoked=1 WHERE lesson=?',(lesson,))
    def logout(self,token):
        if valid(token):
            with closing(self.connect()) as db, db: db.execute('DELETE FROM intake_sessions WHERE hash=?',(digest(token),))
class Redeem(BaseModel):
    token:str

