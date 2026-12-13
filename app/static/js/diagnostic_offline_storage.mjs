// Only encrypted envelopes; opaque random slots, never student identifiers.
export async function openOfflineStorage(indexedDB=globalThis.indexedDB,now=()=>Date.now()){
 if(!indexedDB)throw new Error("Offline storage unavailable");
 const db=await new Promise((resolve,reject)=>{
  const request=indexedDB.open("gcie-offline-v1",1);
  request.onupgradeneeded=()=>request.result.createObjectStore("encrypted");
  request.onerror=()=>reject(request.error);
  request.onblocked=()=>reject(new Error("Offline storage blocked"));
  request.onsuccess=()=>resolve(request.result);
 });
 db.onversionchange=()=>db.close();
 function transact(mode,operation){
  return new Promise((resolve,reject)=>{
   const tx=db.transaction("encrypted",mode),store=tx.objectStore("encrypted");
   let result;
   tx.oncomplete=()=>resolve(result);
   tx.onabort=()=>reject(tx.error||new Error("Offline transaction aborted"));
   tx.onerror=()=>reject(tx.error||new Error("Offline transaction failed"));
   try{const request=operation(store);if(request)request.onsuccess=()=>{result=request.result;};}
   catch(error){tx.abort();reject(error);}
  });
 }
 const validateSlot=slot=>{if(typeof slot!=="string"||!/^[a-f0-9]{32}$/.test(slot))throw new Error("Invalid opaque slot");};
 const validateEnvelope=e=>{
  if(!e||Object.keys(e).sort().join(",")!=="cipher,iv,salt,version"||e.version!==1)throw new Error("Encrypted envelope required");
  for(const [key,min,max] of [["salt",16,16],["iv",12,12],["cipher",16,262160]])if(!Array.isArray(e[key])||e[key].length<min||e[key].length>max||e[key].some(x=>!Number.isInteger(x)||x<0||x>255))throw new Error("Invalid encrypted envelope");
 };
 return {
  async put(slot,envelope){validateSlot(slot);validateEnvelope(envelope);await transact("readwrite",s=>s.put({envelope,expires:now()+86400000},slot));},
  async get(slot){validateSlot(slot);const record=await transact("readonly",s=>s.get(slot));return record&&record.expires>now()?record.envelope:null;},
  async listSlots(){await this.purgeExpired();return transact("readonly",s=>s.getAllKeys());},
  async delete(slot){validateSlot(slot);await transact("readwrite",s=>s.delete(slot));},
  async purgeExpired(){await transact("readwrite",s=>{const cursor=s.openCursor();cursor.onsuccess=()=>{const c=cursor.result;if(c){if(!Number.isFinite(c.value.expires)||c.value.expires<=now())c.delete();c.continue();}};});},
  async clear(){await transact("readwrite",s=>s.clear());},
  close(){db.close();}
 };
}
export function newOfflineSlot(crypto=globalThis.crypto){return Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,"0")).join("");}
