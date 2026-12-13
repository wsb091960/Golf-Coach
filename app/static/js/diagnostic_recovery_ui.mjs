import {openOfflineStorage} from "./diagnostic_offline_storage.mjs";
import {recoveryControls} from "./diagnostic_recovery_controls.mjs";
import {acquireRecoveryLock} from "./diagnostic_recovery_lock.mjs";
export async function bindRecoveryPanel({panel,controller,studentId}){
 const release=await acquireRecoveryLock();
 let storage;
 try{storage=await openOfflineStorage();}catch(error){await release();throw error;}
 const find=name=>panel.querySelector('[data-recovery="'+name+'"]');
 const status=find("status"),pass=find("pass"),slot=find("slot"),review=find("review");
 const say=message=>{status.textContent=message;};
 const authenticate=async()=>{
  const response=await controller.fetcher(controller.url.replace(/\/autosave$/,"/recovery-context"),{credentials:"same-origin",cache:"no-store"});
  if(!response.ok)throw new Error("Authentication unavailable");
  return response.json();
 };
 const controls=recoveryControls({controller,storage,studentId,authenticate,onStatus:state=>say(state==="protected"?"Encrypted checkpoint confirmed.":state==="storage_error"?"Offline checkpoint failed; keep this page open.":state)});
 let busy=false;
 function action(name,fn){find(name).addEventListener("click",async()=>{
  if(busy)return;busy=true;
  try{await fn();}catch{say("Recovery operation unavailable. Review your connection and credentials.");}
  finally{pass.value="";busy=false;}
 });}
 action("discover",async()=>{
  const context=await authenticate();
  if(!context.owner||context.studentId!==studentId||context.assessmentId!==controller.assessmentId)throw new Error("Invalid scope");
  const list=find("records");list.replaceChildren();
  for(const code of await storage.listSlots()){
   const option=document.createElement("option");option.value=code;option.textContent=code;list.append(option);
  }
  say("Device recovery codes listed. Only matching encrypted records can be unlocked.");
 });
 find("records").addEventListener("change",()=>{slot.value=find("records").value;});
 action("cleanup",async()=>{
  await authenticate();
  if(!find("confirm").checked)throw new Error("Confirmation required");
  if(controller.running||controller.hasUnsavedChanges())throw new Error("Resolve pending edits first");
  await controls.logout(true);slot.value="";pass.value="";review.replaceChildren();find("records").replaceChildren();
  say("Device recovery records removed. Sign out using the normal account controls.");
 });
 action("logout",async()=>{
  await authenticate();
  if(!find("confirm").checked)throw new Error("Confirmation required");
  if(controller.running||controller.hasUnsavedChanges())throw new Error("Save or resolve pending edits before sign out");
  await controls.logout(true);
  const form=document.createElement("form");form.method="POST";form.action="/logout";
  storage.close();await release();
  document.body.append(form);form.submit();
 });
 action("enable",async()=>{slot.value=await controls.enable(pass.value);say("Recovery enabled. Check checkpoint status before closing.");});
 action("unlock",async()=>{
  const recovered=await controls.unlock(slot.value,pass.value);
  if(!recovered){say("No recovery record available.");return;}
  const comparison=await controller.reviewConflict();
  review.replaceChildren();
  const choices=[];
  for(const entry of comparison.pending){
   const label=document.createElement("label"),detail=document.createElement("pre"),select=document.createElement("select");
   detail.textContent=JSON.stringify({pending:entry,saved:comparison.snapshot.current_evidence.filter(e=>e.entry_key===entry.entry_key)},null,2);
   for(const [value,title] of [["","Choose explicitly"],["keep_server","Keep saved"],["keep_local","Keep pending"]])select.add(new Option(title,value));
   label.append(detail,select);review.append(label);choices.push(select);
  }
  const submit=document.createElement("button");submit.type="button";submit.textContent="Confirm reviewed entries";
  submit.onclick=async()=>{if(busy)return;busy=true;try{await controller.resolveConflict(comparison.snapshot.revision,choices.map(c=>c.value));review.replaceChildren();say("Review submitted. Check save status and reload assessment.");}catch{say("Review required again.");}finally{busy=false;}};
  review.append(submit);
 });
 action("discard",async()=>{if(!find("confirm").checked)throw new Error("Confirmation required");await controls.discard(slot.value,true);slot.value="";review.replaceChildren();say("Local recovery record removed.");});
 panel.hidden=false;
 return controls;
}
