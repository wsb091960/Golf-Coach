(() => {
"use strict";
const $ = id => document.getElementById(id);
const zone = "America/Los_Angeles";
const fmt = new Intl.DateTimeFormat("en-CA",{timeZone:zone,year:"numeric",month:"2-digit",day:"2-digit"});
const parts = value => Object.fromEntries(fmt.formatToParts(new Date(value)).map(p=>[p.type,p.value]));
const dayKey = value => {const p=parts(value);return p.year+"-"+p.month+"-"+p.day;};
const date = key => new Date(key+"T12:00:00Z");
const key = d => d.toISOString().slice(0,10);
const add = (d,n) => {const x=new Date(d);x.setUTCDate(x.getUTCDate()+n);return x;};
const today = () => date(dayKey(Date.now()));
const timeFmt = new Intl.DateTimeFormat("en-US",{timeZone:zone,hour:"numeric",minute:"2-digit"});
const hourFmt = new Intl.DateTimeFormat("en-GB",{timeZone:zone,hour:"2-digit",hourCycle:"h23"});
let cursor=today(),view="month",generation=0,controller;
function node(tag,cls,text){const n=document.createElement(tag);n.className=cls||"";if(text!==undefined)n.textContent=text;return n;}
function range(){
 if(view==="day")return [cursor,add(cursor,1)];
 if(view==="week"){const first=add(cursor,-cursor.getUTCDay());return [first,add(first,7)];}
 const first=new Date(Date.UTC(cursor.getUTCFullYear(),cursor.getUTCMonth(),1,12));
 const start=add(first,-first.getUTCDay());return [start,add(start,42)];
}
function eventButton(e){
 const kind=["lesson","commitment","offer"].includes(e.extendedProps?.kind)?e.extendedProps.kind:"commitment";
 const b=node("button","mc-event mc-"+kind);b.type="button";
 b.append(node("span","mc-time",e.allDay?"All day":timeFmt.format(new Date(e.start))),document.createTextNode(" "+e.title));
 b.onclick=()=>{$("mc-detail-text").textContent=e.title+" · "+(e.allDay?e.start:timeFmt.format(new Date(e.start)))+(kind==="offer"?" · Availability not verified":"");$("mc-detail").hidden=false;};
 return b;
}
function overlaps(e,d){
 const k=key(d),next=key(add(d,1));
 if(e.allDay)return e.start<next&&e.end>k;
 const start=dayKey(e.start),end=dayKey(new Date(new Date(e.end).getTime()-1));
 return start<=k&&end>=k;
}
function render(events){
 const [start,end]=range(),days=[];for(let d=start;d<end;d=add(d,1))days.push(d);
 const grid=$("mc-grid");grid.replaceChildren();grid.className="mc-grid mc-"+view;grid.style.setProperty("--days",view==="day"?1:7);
 const heading=d=>d.toLocaleDateString("en-US",{timeZone:"UTC",weekday:"short",day:"numeric"});
 if(view==="month"){
 for(const name of ["Sun","Mon","Tue","Wed","Thu","Fri","Sat"])grid.append(node("div","mc-heading",name));
 for(const d of days){const cell=node("div","mc-cell"+(d.getUTCMonth()!==cursor.getUTCMonth()?" mc-outside":"")+(key(d)===key(today())?" mc-current":""));
 cell.append(node("strong","",String(d.getUTCDate())));events.filter(e=>overlaps(e,d)).forEach(e=>cell.append(eventButton(e)));grid.append(cell);}
 }else{
 grid.append(node("div","mc-heading","Time"));days.forEach(d=>grid.append(node("div","mc-heading",heading(d))));
 for(let h=-1;h<24;h++){grid.append(node("div","mc-heading",h===-1?"All day":String(h).padStart(2,"0")+":00"));
 for(const d of days){const cell=node("div","mc-cell");events.filter(e=>overlaps(e,d)&&(h===-1?e.allDay:!e.allDay&&(dayKey(e.start)===key(d)?Number(hourFmt.format(new Date(e.start)))===h:h===0))).forEach(e=>cell.append(eventButton(e)));grid.append(cell);}}
 }
}
async function load(){
 const id=++generation;controller?.abort();controller=new AbortController();
 $("mc-detail").hidden=true;
 const [start,end]=range();
 $("mc-title").textContent=cursor.toLocaleDateString("en-US",{timeZone:"UTC",year:"numeric",month:"long",...(view==="day"?{day:"numeric"}:{})})+(view==="week"?" · "+key(start)+" – "+key(add(end,-1)):"");
 document.querySelectorAll("[data-view]").forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.view===view)));
 $("mc-status").textContent="Loading calendar…";$("mc-grid").replaceChildren();
 try{
 const params=new URLSearchParams({start:add(start,-1).toISOString(),end:add(end,1).toISOString()});
 const r=await fetch("/coach-calendar/events?"+params,{credentials:"same-origin",cache:"no-store",signal:controller.signal});
 if(!r.ok)throw Error("Calendar unavailable ("+r.status+").");
 const data=await r.json();if(id!==generation)return;
 render(data.events);$("mc-status").textContent="Primary Google Calendar and existing lesson offers.";
 }catch(e){if(id===generation&&e.name!=="AbortError")$("mc-status").textContent="Unable to load calendar. Use Today or navigation to retry.";}
}
function move(n){if(view==="month")cursor=new Date(Date.UTC(cursor.getUTCFullYear(),cursor.getUTCMonth()+n,1,12));else cursor=add(cursor,n*(view==="week"?7:1));load();}
 $("mc-prev").onclick=()=>move(-1);$("mc-next").onclick=()=>move(1);$("mc-today").onclick=()=>{cursor=today();load();};
 $("mc-close").onclick=()=>{$("mc-detail").hidden=true;};
 document.querySelectorAll("[data-view]").forEach(b=>b.onclick=()=>{view=b.dataset.view;load();});
 load();
})();
