// Explicit opt-in only; never persist the passphrase or plaintext.
const encoder=new TextEncoder(),decoder=new TextDecoder();
const iterations=600000;
const maxAge=24*60*60*1000;
const bytes=v=>Uint8Array.from(v);
async function key(passphrase,salt,crypto){
 if(typeof passphrase!=="string"||passphrase.length<16)throw new Error("Recovery passphrase must have at least 16 characters");
 const material=await crypto.subtle.importKey("raw",encoder.encode(passphrase),"PBKDF2",false,["deriveKey"]);
 return crypto.subtle.deriveKey({name:"PBKDF2",salt,iterations,hash:"SHA-256"},material,{name:"AES-GCM",length:256},false,["encrypt","decrypt"]);
}
function context(owner,assessment){
 if(typeof owner!=="string"||!owner||typeof assessment!=="string"||!assessment)throw new Error("Recovery scope required");
 return encoder.encode(JSON.stringify(["diagnostic-offline-v1",owner,assessment]));
}
export async function sealOffline({owner,assessment,passphrase,pending,crypto=globalThis.crypto,now=Date.now()}){
 if(!Array.isArray(pending)||!pending.length)throw new Error("Pending edits required");
 const plaintext=encoder.encode(JSON.stringify({created:now,pending}));
 if(plaintext.length>262144)throw new Error("Recovery exceeds size limit");
 const salt=crypto.getRandomValues(new Uint8Array(16)),iv=crypto.getRandomValues(new Uint8Array(12));
 const secret=await key(passphrase,salt,crypto);
 const cipher=await crypto.subtle.encrypt({name:"AES-GCM",iv,additionalData:context(owner,assessment)},secret,plaintext);
 return {version:1,salt:Array.from(salt),iv:Array.from(iv),cipher:Array.from(new Uint8Array(cipher))};
}
export async function openOffline({owner,assessment,passphrase,envelope,crypto=globalThis.crypto,now=Date.now()}){
 if(envelope?.version!==1||envelope.salt?.length!==16||envelope.iv?.length!==12||!Array.isArray(envelope.cipher)||envelope.cipher.length>262160)throw new Error("Invalid recovery envelope");
 const secret=await key(passphrase,bytes(envelope.salt),crypto);
 const plaintext=await crypto.subtle.decrypt({name:"AES-GCM",iv:bytes(envelope.iv),additionalData:context(owner,assessment)},secret,bytes(envelope.cipher));
 const result=JSON.parse(decoder.decode(plaintext));
 if(!Number.isFinite(result.created)||result.created>now||now-result.created>maxAge||!Array.isArray(result.pending))throw new Error("Expired or invalid recovery");
 return result.pending;
}
// Storage adapter is injected; caller must explicitly opt in and authenticate
// before recovery. Never automatically replay recovered edits.
export async function saveOffline(storage,slot,options){
 const envelope=await sealOffline(options);
 await storage.put(slot,envelope);
}
export async function readOffline(storage,slot,options){
 const envelope=await storage.get(slot);
 return envelope?openOffline({...options,envelope}):null;
}
export async function clearOffline(storage,slot){await storage.delete(slot);}
