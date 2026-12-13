import test from "node:test";
import assert from "node:assert/strict";
import {DiagnosticAutosave} from "../../app/static/js/diagnostic_autosave.mjs";
const ok=(revision,latest=revision)=>({ok:true,json:async()=>({acknowledged_revision:revision,assessment:{revision:latest,status:"draft"}})});
test("serial saves advance revisions",async()=>{
 const calls=[];
 const c=new DiagnosticAutosave({assessmentId:"a",revision:1,fetcher:async(_,opts)=>{const b=JSON.parse(opts.body);calls.push(b);return ok(b.revision+1);}});
 c.enqueue({entry_key:"one"});c.enqueue({entry_key:"two"});
 await c.flush();
 assert.deepEqual(calls.map(x=>x.revision),[1,2]);
 assert.equal(c.state,"saved");assert.equal(c.hasUnsavedChanges(),false);
});
test("lost response retries identical request",async()=>{
 const calls=[];
 const c=new DiagnosticAutosave({assessmentId:"a",revision:1,fetcher:async(_,opts)=>{calls.push(opts.body);if(calls.length===1)throw Error("offline");return ok(2);}});
 c.enqueue({entry_key:"one"});await c.flush();assert.equal(c.state,"offline");
 await c.retry();assert.equal(calls[0],calls[1]);assert.equal(c.state,"saved");
});
test("newer server revision blocks queued writes",async()=>{
 let calls=0;
 const c=new DiagnosticAutosave({assessmentId:"a",revision:1,fetcher:async()=>{calls++;return ok(2,3);}});
 c.enqueue({entry_key:"one"});c.enqueue({entry_key:"two"});await c.flush();
 assert.equal(c.state,"conflict");assert.equal(calls,1);assert.equal(c.hasUnsavedChanges(),true);
});
test("authorization and conflicts preserve pending edits",async()=>{
 for(const [status,state] of [[401,"unauthorized"],[403,"unauthorized"],[409,"conflict"],[422,"error"]]){
 const c=new DiagnosticAutosave({assessmentId:"a",revision:1,fetcher:async()=>({ok:false,status})});
 c.enqueue({entry_key:"one"});await c.flush();assert.equal(c.state,state);assert.equal(c.hasUnsavedChanges(),true);
 }
});

import {evidenceFor} from "../../app/static/js/diagnostic_form_binding.mjs";
test("form mapping preserves evidence categories and zero values",()=>{
 const values={club:"7 Iron",clubSpeed:"85",path:"0",start:"Left",curve:"None",screen0:"Pain — stop test",p5:"Observed",view:"Face on"};
 const read=k=>values[k];
 assert.equal(evidenceFor("path",read).payload.path_deg,0);
 assert.equal(evidenceFor("path",read).origin,"reported");
 assert.equal(evidenceFor("curve",read).payload.curvature,"straight");
 assert.equal(evidenceFor("screen0",read).payload.pain,true);
 assert.equal(evidenceFor("p5",read).entry_key,"p5_face_on");
 assert.equal(evidenceFor("student",read),null);
});

import {attachRecovery} from "../../app/static/js/diagnostic_form_binding.mjs";
test("offline event retains pending edits and reconnect resumes",async()=>{
 const events=new EventTarget();let calls=0;
 const c=new DiagnosticAutosave({assessmentId:"a",revision:1,fetcher:async()=>{calls++;return ok(2);}});
 const detach=attachRecovery(c,events);
 c.enqueue({entry_key:"one"});events.dispatchEvent(new Event("offline"));
 assert.equal(c.state,"offline");assert.equal(calls,0);
 const leave=new Event("beforeunload",{cancelable:true});events.dispatchEvent(leave);assert.equal(leave.defaultPrevented,true);
 events.dispatchEvent(new Event("online"));await new Promise(resolve=>setImmediate(resolve));
 assert.equal(c.state,"saved");assert.equal(calls,1);
 const clean=new Event("beforeunload",{cancelable:true});events.dispatchEvent(clean);assert.equal(clean.defaultPrevented,false);
 detach();
});

test("explicit conflict review and rebase",async()=>{
 const calls=[];
 const c=new DiagnosticAutosave({assessmentId:"a",revision:1,fetcher:async(url,opts)=>{
 if(url.endsWith("/recovery"))return {ok:true,json:async()=>({id:"a",revision:3,status:"draft",current_evidence:[]})};
 const body=JSON.parse(opts.body);calls.push(body);return calls.length===1?{ok:false,status:409}:ok(body.revision+1);
 }});
 c.enqueue({entry_key:"one"});c.enqueue({entry_key:"two"});await c.flush();
 await assert.rejects(c.resolveConflict(3,["keep_local","keep_server"]));
 await c.reviewConflict();await c.resolveConflict(3,["keep_local","keep_server"]);
 assert.equal(calls.length,2);assert.equal(calls[1].revision,3);assert.equal(calls[1].entry_key,"one");
 assert.equal(c.state,"reload_required");assert.throws(()=>c.enqueue({entry_key:"three"}));
});
test("approved recovery cannot be overwritten",async()=>{
 const c=new DiagnosticAutosave({assessmentId:"a",revision:1,fetcher:async(url)=>url.endsWith("/recovery")?{ok:true,json:async()=>({id:"a",revision:2,status:"approved",current_evidence:[]})}:{ok:false,status:409}});
 c.enqueue({entry_key:"one"});await c.flush();await c.reviewConflict();
 await assert.rejects(c.resolveConflict(2,["keep_local"]));assert.equal(c.hasUnsavedChanges(),true);
 await c.resolveConflict(2,["keep_server"]);assert.equal(c.state,"reload_required");
});

import {listDrafts,recoverDraft,recoveredFields} from "../../app/static/js/diagnostic_recovery.mjs";
test("student-scoped recovery restores zero and camera-specific evidence",async()=>{
 const row={id:"a",student_id:"s",revision:4,status:"draft",editable:true,current_evidence:[{entry_key:"impact",payload:{path_deg:0,club_speed_mph:85}},{kind:"checkpoint",payload:{position:"P5",camera_view:"face_on",notes:"FO"}},{kind:"screen",payload:{screen_code:"pelvic_rotation",classification:"pain_stop"}}]};
 const fetcher=async(url)=>({ok:true,json:async()=>url.endsWith("/drafts")?[row]:row});
 assert.equal((await listDrafts("s",fetcher)).length,1);
 await assert.rejects(listDrafts("other",fetcher));
 const recovered=await recoverDraft("s","a",fetcher);
 assert.equal(recoveredFields(recovered).path,0);
 assert.equal(recoveredFields(recovered).p5,"");
 assert.equal(recoveredFields(recovered,"face_on").p5,"FO");
 assert.equal(recoveredFields(recovered).screen1,"Pain — stop test");
 await assert.rejects(recoverDraft("other","a",fetcher));
 await assert.rejects(recoverDraft("s","a",async()=>({ok:true,json:async()=>({...row,status:"approved",editable:false})})));
});

import {sealOffline,openOffline,saveOffline,readOffline,clearOffline} from "../../app/static/js/diagnostic_offline.mjs";
test("encrypted recovery rejects wrong scope, passphrase, tampering and expiry",async()=>{
 const options={owner:"coach",assessment:"a",passphrase:"synthetic test passphrase",pending:[{entry_key:"goal",payload:{goal:"private synthetic note"}}],now:1000};
 const envelope=await sealOffline(options);
 assert.equal(JSON.stringify(envelope).includes("private synthetic note"),false);
 assert.deepEqual(await openOffline({...options,envelope}),options.pending);
 await assert.rejects(openOffline({...options,envelope,assessment:"b"}));
 await assert.rejects(openOffline({...options,envelope,passphrase:"different test passphrase"}));
 await assert.rejects(openOffline({...options,envelope,now:1000+86400001}));
 const changed=structuredClone(envelope);changed.cipher[0]^=1;
 await assert.rejects(openOffline({...options,envelope:changed}));
 const map=new Map(),storage={put:(k,v)=>map.set(k,v),get:k=>map.get(k),delete:k=>map.delete(k)};
 await saveOffline(storage,"opaque-slot",options);
 assert.deepEqual(await readOffline(storage,"opaque-slot",options),options.pending);
 await clearOffline(storage,"opaque-slot");
 assert.equal(await readOffline(storage,"opaque-slot",options),null);
});

import {IDBFactory} from "fake-indexeddb";
import {openOfflineStorage,newOfflineSlot} from "../../app/static/js/diagnostic_offline_storage.mjs";
test("encrypted IndexedDB persists across reopen and purges expired records",async()=>{
 const factory=new IDBFactory();let now=1000;
 const slot=newOfflineSlot(),options={owner:"coach",assessment:"a",passphrase:"synthetic test passphrase",pending:[{entry_key:"goal",payload:{goal:"synthetic"}}],now};
 let store=await openOfflineStorage(factory,()=>now);
 await assert.rejects(store.put(slot,{plaintext:"private"}));
 await saveOffline(store,slot,options);store.close();
 store=await openOfflineStorage(factory,()=>now);
 assert.deepEqual(await readOffline(store,slot,options),options.pending);
 now+=86400001;await store.purgeExpired();
 now=1000;assert.equal(await store.get(slot),null);
 await saveOffline(store,slot,options);await store.clear();assert.equal(await store.get(slot),null);store.close();
});

import {attachOfflineRecovery,reviewOfflineRecovery,stageOfflineReview} from "../../app/static/js/diagnostic_offline_binding.mjs";
test("offline controller checkpoint survives reopen and requires explicit review",async()=>{
 const factory=new IDBFactory(),slot=newOfflineSlot();
 let storage=await openOfflineStorage(factory);
 const options={storage,slot,owner:"coach",passphrase:"synthetic recovery passphrase",studentId:"s"};
 const c=new DiagnosticAutosave({assessmentId:"a",revision:1,fetcher:async()=>{throw Error("offline");}});
 const binding=attachOfflineRecovery(c,options);
 c.enqueue({entry_key:"goal",payload:{goal:"synthetic"}});await c.flush();await binding.settled();
 await binding.detach();storage.close();
 storage=await openOfflineStorage(factory);options.storage=storage;
 let writes=0;
 const recovered=new DiagnosticAutosave({assessmentId:"a",revision:1,fetcher:async(url,opts)=>{
 if(url.endsWith("/recovery"))return {ok:true,json:async()=>({id:"a",student_id:"s",revision:1,status:"draft",editable:true,current_evidence:[]})};
 writes++;return ok(2);
 }});
 const review=await reviewOfflineRecovery(recovered,options);
 assert.equal(writes,0);stageOfflineReview(recovered,review);
 assert.equal(recovered.state,"conflict");assert.equal(writes,0);
 const next=attachOfflineRecovery(recovered,options);
 await recovered.reviewConflict();await recovered.resolveConflict(1,["keep_local"]);await next.settled();
 assert.equal(writes,1);assert.equal(await storage.get(slot),null);
 await next.detach();storage.close();
});

import {recoveryControls} from "../../app/static/js/diagnostic_recovery_controls.mjs";
test("recovery lifecycle requires authenticated scope and explicit deletion",async()=>{
 const storage=await openOfflineStorage(new IDBFactory());
 const controller=new DiagnosticAutosave({assessmentId:"a",revision:1,fetcher:async()=>{throw Error("offline");}});
 let context=null;
 const controls=recoveryControls({controller,storage,studentId:"s",authenticate:async()=>context});
 await assert.rejects(controls.enable("synthetic recovery passphrase"));
 context={owner:"coach",studentId:"other",assessmentId:"a"};
 await assert.rejects(controls.enable("synthetic recovery passphrase"));
 context.studentId="s";
 controller.enqueue({entry_key:"goal"});await controller.flush();
 const slot=await controls.enable("synthetic recovery passphrase");
 assert.ok(await storage.get(slot));
 await assert.rejects(controls.discard(slot,false));
 assert.ok(await storage.get(slot));
 await controls.discard(slot,true);assert.equal(await storage.get(slot),null);
 const second=await controls.enable("synthetic recovery passphrase");
 await assert.rejects(controls.logout(false));
 await controls.logout(true);assert.equal(await storage.get(second),null);
 storage.close();
});

test("opaque recovery discovery excludes expired records",async()=>{
 let now=1000;const storage=await openOfflineStorage(new IDBFactory(),()=>now);
 const slot=newOfflineSlot();
 await saveOffline(storage,slot,{owner:"coach",assessment:"a",passphrase:"synthetic recovery passphrase",pending:[{entry_key:"goal"}],now});
 assert.deepEqual(await storage.listSlots(),[slot]);
 now+=86400001;assert.deepEqual(await storage.listSlots(),[]);
 now=1000;assert.equal(await storage.get(slot),null);storage.close();
});

import {acquireRecoveryLock} from "../../app/static/js/diagnostic_recovery_lock.mjs";
test("exclusive recovery lock rejects competing tab and unsupported browser",async()=>{
 let held=false;
 const locks={request:async(name,options,fn)=>{
  if(held)return fn(null);
  held=true;try{return await fn({name});}finally{held=false;}
 }};
 const release=await acquireRecoveryLock(locks);
 await assert.rejects(acquireRecoveryLock(locks));
 await assert.rejects(acquireRecoveryLock({}));
 await release();
 const next=await acquireRecoveryLock(locks);await next();
});
