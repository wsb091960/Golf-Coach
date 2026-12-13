import {saveOffline,readOffline,clearOffline} from "./diagnostic_offline.mjs";
// Caller supplies an authenticated owner, explicitly unlocked passphrase and
// opaque slot. No credentials or passphrase are written to storage.
export function attachOfflineRecovery(controller,{storage,slot,owner,passphrase,onStatus=()=>{}}){
 if(!owner||typeof passphrase!=="string"||passphrase.length<16)throw new Error("Explicit recovery unlock required");
 const options={owner,assessment:controller.assessmentId,passphrase};
 const original=controller.notify;
 let tail=Promise.resolve(),closed=false,generation=0;
 function checkpoint(){
  if(closed)return tail;
  const current=++generation;
  onStatus("checkpoint_pending");
  const pending=JSON.parse(JSON.stringify([{revision:controller.revision,active:controller.active,queue:controller.queue}]));
  const has=controller.hasUnsavedChanges();
  tail=tail.catch(()=>{}).then(async()=>{
   if(current!==generation)return;
   try{
    if(has){await saveOffline(storage,slot,{...options,pending});if(current===generation)onStatus("protected");}
    else{await clearOffline(storage,slot);if(current===generation)onStatus("cleared");}
   }catch{if(current===generation)onStatus("storage_error");}
  });
  return tail;
 }
 controller.notify=state=>{checkpoint();original(state);};
 return {checkpoint,settled:()=>tail,async detach({discard=false}={}){
  closed=true;controller.notify=original;await tail;
  if(discard)await clearOffline(storage,slot);
 }};
}
export async function reviewOfflineRecovery(controller,{storage,slot,owner,passphrase,studentId}){
 if(controller.running||controller.hasUnsavedChanges())throw new Error("Open a clean assessment first");
 const response=await controller.fetcher(controller.url.replace(/\/autosave$/,"/recovery"),{credentials:"same-origin",cache:"no-store"});
 if(!response.ok)throw new Error("Authenticated recovery unavailable");
 const snapshot=await response.json();
 if(snapshot.id!==controller.assessmentId||snapshot.student_id!==studentId||snapshot.status!=="draft"||snapshot.editable!==true||!Number.isSafeInteger(snapshot.revision))throw new Error("Draft unavailable");
 const pending=await readOffline(storage,slot,{owner,assessment:controller.assessmentId,passphrase});
 if(!pending)return null;
 const record=pending[0];
 if(pending.length!==1||!Number.isSafeInteger(record?.revision)||record.revision<1||record.revision>snapshot.revision||!Array.isArray(record.queue)||!(record.active===null||record.active?.revision===record.revision))throw new Error("Invalid recovery state");
 return {snapshot,record,requiresReview:true};
}
// Recovery is intentionally staged, never automatically replayed. The caller
// must show the saved snapshot and obtain explicit per-entry decisions.
export function stageOfflineReview(controller,review){
 if(!review?.requiresReview||controller.running||controller.hasUnsavedChanges()||review.snapshot.id!==controller.assessmentId)throw new Error("Recovery review required");
 controller.revision=review.record.revision;
 controller.active=review.record.active;
 controller.queue=review.record.queue;
 controller.status("conflict");
}
