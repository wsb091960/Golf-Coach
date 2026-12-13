// Fail closed when Web Locks are unavailable. One recovery panel per origin.
export async function acquireRecoveryLock(locks=globalThis.navigator?.locks){
 if(!locks?.request)throw new Error("Exclusive recovery unavailable");
 let release,ready,failed;
 const held=new Promise(resolve=>{release=resolve;});
 const acquired=new Promise((resolve,reject)=>{ready=resolve;failed=reject;});
 const task=locks.request("gcie-offline-recovery-v1",{mode:"exclusive",ifAvailable:true},async lock=>{
  if(!lock){failed(new Error("Recovery active in another tab"));return;}
  ready();await held;
 });
 task.catch(failed);
 await acquired;
 return async()=>{release();await task;};
}
