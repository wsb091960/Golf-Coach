const root="/api/performance-diagnostic";
async function get(path,fetcher){
 const response=await fetcher(root+path,{credentials:"same-origin",cache:"no-store"});
 if(!response.ok)throw new Error("Assessment recovery unavailable");
 return response.json();
}
export async function listDrafts(studentId,fetcher=globalThis.fetch){
 if(!studentId)throw new Error("Student required");
 const rows=await get("/students/"+encodeURIComponent(studentId)+"/drafts",fetcher);
 if(!Array.isArray(rows)||rows.some(r=>r.student_id!==studentId||!r.id||!Number.isSafeInteger(r.revision)))throw new Error("Invalid draft list");
 return rows;
}
export async function recoverDraft(studentId,id,fetcher=globalThis.fetch){
 const row=await get("/assessments/"+encodeURIComponent(id)+"/recovery",fetcher);
 if(row.id!==id||row.student_id!==studentId||row.status!=="draft"||row.editable!==true||!Number.isSafeInteger(row.revision)||!Array.isArray(row.current_evidence))throw new Error("Draft unavailable");
 return row;
}
export function recoveredFields(row,view="down_the_line"){
 const fields={hand:"",handicap:"",goal:"",start:"Unknown",curve:"Unknown",club:"7 Iron",clubSpeed:"",ballSpeed:"",path:"",face:"",aoa:"",loft:"",instruction:"",exercise:"",target:"",view:view==="face_on"?"Face on":"Down the line"};
 const screens=["seated_trunk_rotation","pelvic_rotation","lower_quarter_rotation","overhead_deep_squat","pelvic_tilt","torso_rotation","toe_touch","shoulder_90_90","single_leg_balance","lat_test","bridge_leg_extension"];
 for(let i=1;i<=10;i++)fields["p"+i]="";
 screens.forEach((_,i)=>fields["screen"+i]="Not tested");
 const title=v=>v?v[0].toUpperCase()+v.slice(1):"";
 for(const e of row.current_evidence){
 const p=e.payload||{};
 if(e.entry_key==="intake"){fields.hand=p.handedness==="unknown"?"":title(p.handedness);fields.handicap=p.handicap_index??"";fields.goal=p.goal??"";}
 if(e.entry_key==="ball_flight"){fields.start=title(p.start_direction)||"Unknown";fields.curve=p.curvature==="straight"?"None":title(p.curvature)||"Unknown";}
 if(e.entry_key==="impact"){for(const [k,v] of Object.entries({club:"club",clubSpeed:"club_speed_mph",ballSpeed:"ball_speed_mph",path:"path_deg",face:"face_deg",aoa:"aoa_deg",loft:"dynamic_loft_deg"}))fields[k]=p[v]??(k==="club"?"7 Iron":"");}
 if(e.kind==="checkpoint"&&p.camera_view===view&&/^P([1-9]|10)$/.test(p.position))fields[p.position.toLowerCase()]=p.notes??"";
 if(e.kind==="screen"){const i=screens.indexOf(p.screen_code);if(i>=0)fields["screen"+i]=p.classification==="pain_stop"?"Pain — stop test":p.classification==="pass"?"Pass":p.classification==="minor"?(p.notes==="Motor control concern"?p.notes:"Limited"):"Not tested";}
 if(e.entry_key==="plan"){fields.instruction=p.instruction??"";fields.exercise=p.exercise??"";fields.target=p.notes??"";}
 }
 return fields;
}
export function hydrateForm(form,row,view){
 const fields=recoveredFields(row,view);
 for(const [key,value] of Object.entries(fields)){const field=form.elements.namedItem(key);if(field)field.value=String(value);}
 return fields;
}
