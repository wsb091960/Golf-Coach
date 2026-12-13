import {attachOfflineRecovery,reviewOfflineRecovery,stageOfflineReview} from "./diagnostic_offline_binding.mjs";
import {newOfflineSlot} from "./diagnostic_offline_storage.mjs";
// Server-authenticated context provider must be supplied by the host.
// No local identity or passphrase is accepted as proof of authentication.
export function recoveryControls({controller,storage,authenticate,studentId,onStatus=()=>{}}){
 let binding=null,slot=null,busy=false;
 async function authorized(){
  const context=await authenticate();
  if(!context?.owner||context.studentId!==studentId||context.assessmentId!==controller.assessmentId)throw new Error("Coach authentication required");
  return context.owner;
 }
 async function exclusive(fn){if(busy)throw new Error("Recovery operation in progress");busy=true;try{return await fn();}finally{busy=false;}}
 return {
  enable(passphrase){return exclusive(async()=>{
   if(binding)throw new Error("Recovery already enabled");
   const owner=await authorized();await storage.purgeExpired();
   slot=newOfflineSlot();
   binding=attachOfflineRecovery(controller,{storage,slot,owner,passphrase,onStatus});
   await binding.checkpoint();return slot;
  });},
  unlock(recoverySlot,passphrase){return exclusive(async()=>{
   if(binding)throw new Error("Disable current recovery first");
   const owner=await authorized();await storage.purgeExpired();
   const review=await reviewOfflineRecovery(controller,{storage,slot:recoverySlot,owner,passphrase,studentId});
   if(!review)return null;
   stageOfflineReview(controller,review);
   slot=recoverySlot;
   binding=attachOfflineRecovery(controller,{storage,slot,owner,passphrase,onStatus});
   return review;
  });},
  discard(recoverySlot,confirmed){return exclusive(async()=>{
   if(confirmed!==true)throw new Error("Explicit discard confirmation required");
   await authorized();
   if(binding&&slot===recoverySlot){await binding.detach({discard:true});binding=null;slot=null;}
   else await storage.delete(recoverySlot);
   onStatus("discarded");
  });},
  logout(confirmed){return exclusive(async()=>{
   if(confirmed!==true)throw new Error("Confirm removal of device recovery records");
   if(binding){await binding.detach({discard:true});binding=null;slot=null;}
   await storage.clear();onStatus("cleared");
  });}
 };
}
