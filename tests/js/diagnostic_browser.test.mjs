import {test} from "node:test";
import assert from "node:assert/strict";
import {chromium,webkit} from "playwright";
import {createServer} from "node:http";
import {readFile} from "node:fs/promises";
const server=createServer(async(req,res)=>{
 try{
  if(req.url==="/"){res.setHeader("Content-Type","text/html");res.end("<html><body>Recovery test</body></html>");return;}
  if(!/^\/diagnostic_[a-z_]+\.mjs$/.test(req.url)){res.writeHead(404);res.end();return;}
  res.setHeader("Content-Type","text/javascript");res.end(await readFile("app/static/js"+req.url));
 }catch{res.writeHead(500);res.end();}
});
await new Promise(resolve=>server.listen(0,"127.0.0.1",resolve));
const url="http://127.0.0.1:"+server.address().port;
for(const [name,engine] of [["Chromium",chromium],["WebKit",webkit]])test(name+" recovery lock and encrypted reopen",async()=>{
 const browser=await engine.launch();
 try{
 const context=await browser.newContext(),a=await context.newPage(),b=await context.newPage();
 await a.goto(url);await b.goto(url);
 await a.evaluate(async()=>{const m=await import("/diagnostic_recovery_lock.mjs");window.release=await m.acquireRecoveryLock();});
 assert.equal(await b.evaluate(async()=>{try{await (await import("/diagnostic_recovery_lock.mjs")).acquireRecoveryLock();return false;}catch{return true;}}),true);
 const slot=await a.evaluate(async()=>{
 const {openOfflineStorage,newOfflineSlot}=await import("/diagnostic_offline_storage.mjs");
 const {saveOffline}=await import("/diagnostic_offline.mjs");
 const storage=await openOfflineStorage(),slot=newOfflineSlot();
 await saveOffline(storage,slot,{owner:"coach",assessment:"a",passphrase:"synthetic browser passphrase",pending:[{entry_key:"goal"}]});
 storage.close();return slot;
 });
 await a.close();
 // Browser process teardown may release the lock asynchronously.
 // Require eventual release within a bounded interval, never bypass contention.
 await b.evaluate(async()=>{
 const {acquireRecoveryLock}=await import("/diagnostic_recovery_lock.mjs");
 const deadline=performance.now()+5000;
 while(true){
  try{window.release=await acquireRecoveryLock();return;}
  catch(error){
   if(error.message!=="Recovery active in another tab"||performance.now()>=deadline)throw error;
   await new Promise(resolve=>setTimeout(resolve,100));
  }
 }
 });
 assert.deepEqual(await b.evaluate(async slot=>{
 const storage=await (await import("/diagnostic_offline_storage.mjs")).openOfflineStorage();
 const result=await (await import("/diagnostic_offline.mjs")).readOffline(storage,slot,{owner:"coach",assessment:"a",passphrase:"synthetic browser passphrase"});
 await storage.clear();storage.close();await window.release();return result;
 },slot),[{entry_key:"goal"}]);
 }finally{await browser.close();}
});
test.after(()=>new Promise(resolve=>server.close(resolve)));
