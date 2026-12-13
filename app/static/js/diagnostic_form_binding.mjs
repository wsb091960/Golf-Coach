import {DiagnosticAutosave} from "./diagnostic_autosave.mjs";
const screens=["seated_trunk_rotation","pelvic_rotation","lower_quarter_rotation","overhead_deep_squat","pelvic_tilt","torso_rotation","toe_touch","shoulder_90_90","single_leg_balance","lat_test","bridge_leg_extension"];
export function evidenceFor(name,read){
 const text=k=>String(read(k)??"").trim();
 const payload={};
 const result=(entry_key,kind,origin,payload)=>({entry_key,kind,origin:Object.keys(payload).length?origin:"unavailable",source:"Coach diagnostic form",payload});
 const put=(key,value)=>{if(value!=="")payload[key]=value;};
 if(["hand","handicap","goal"].includes(name)){
  put("handedness",text("hand").toLowerCase()||"unknown");put("goal",text("goal"));
  if(text("handicap")!=="")payload.handicap_index=Number(text("handicap"));
  return result("intake","intake","reported",payload);
 }
 if(["start","curve"].includes(name)){
  return result("ball_flight","ball_flight","reported",{start_direction:text("start").toLowerCase()||"unknown",curvature:({none:"straight"})[text("curve").toLowerCase()]||text("curve").toLowerCase()||"unknown"});
 }
 const impact={clubSpeed:"club_speed_mph",ballSpeed:"ball_speed_mph",path:"path_deg",face:"face_deg",aoa:"aoa_deg",loft:"dynamic_loft_deg"};
 if(name==="club"||Object.hasOwn(impact,name)){
  put("club",text("club"));for(const [field,key] of Object.entries(impact))if(text(field)!=="")payload[key]=Number(text(field));
  return result("impact","impact","reported",payload);
 }
 if(/^p([1-9]|10)$/.test(name)){
  const view=text("view")==="Face on"?"face_on":"down_the_line";
  return result(name+"_"+view,"checkpoint","observed",{position:name.toUpperCase(),camera_view:view,...(text(name)?{notes:text(name)}:{})});
 }
 if(/^screen\d+$/.test(name)&&screens[Number(name.slice(6))]){
  const code=screens[Number(name.slice(6))],value=text(name);
  const classification={"Not tested":"untested","Pass":"pass","Limited":"minor","Motor control concern":"minor","Pain — stop test":"pain_stop"}[value];
  if(!classification)return null;
  return result("screen_"+code,"screen","observed",{screen_code:code,classification,pain:classification==="pain_stop",notes:value});
 }
 if(["instruction","exercise","target"].includes(name)){
  put("instruction",text("instruction"));put("exercise",text("exercise"));put("notes",text("target"));
  return result("plan","intervention","observed",payload);
 }
 return null;
}
export function attachRecovery(controller,events=globalThis.window){
 if(!events)return ()=>{};
 const online=()=>{void controller.retry();};
 const offline=()=>{if(controller.hasUnsavedChanges()&&!controller.running&&["pending","offline"].includes(controller.state)){clearTimeout(controller.timer);controller.status("offline");}};
 const leave=e=>{if(controller.hasUnsavedChanges()){e.preventDefault();e.returnValue="";}};
 events.addEventListener("online",online);
 events.addEventListener("offline",offline);
 events.addEventListener("beforeunload",leave);
 return ()=>{events.removeEventListener("online",online);events.removeEventListener("offline",offline);events.removeEventListener("beforeunload",leave);};
}
export function bindDiagnosticForm({form,status,assessmentId,revision,fetcher,delay,events=globalThis.window,retryButton}){
 const controller=new DiagnosticAutosave({assessmentId,revision,fetcher,delay,notify:({state,pending})=>{
  if(retryButton)retryButton.hidden=state!=="offline";
  status.textContent=({saved:"All changes saved",pending:"Unsaved changes",saving:"Saving…",offline:"Connection interrupted — changes pending",conflict:"Revision conflict — review required",unauthorized:"Sign-in required — changes pending",error:"Save rejected — review required",reload_required:"Reload saved assessment before editing"})[state]+(pending?" ("+pending+")":"");
 }});
 const change=e=>{const name=e.target?.name;if(!name||!e.target.checkValidity())return;const evidence=evidenceFor(name,k=>form.elements.namedItem(k)?.value);if(evidence)controller.enqueue(evidence);};
 form.addEventListener("change",change);
 const detach=attachRecovery(controller,events);
 const retry=()=>{void controller.retry();};
 retryButton?.addEventListener("click",retry);
 controller.detach=()=>{detach();form.removeEventListener("change",change);retryButton?.removeEventListener("click",retry);};
 return controller;
}
