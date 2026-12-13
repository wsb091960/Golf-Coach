// In-memory only. No automatic activation or persistent browser storage.
export class DiagnosticAutosave {
  constructor({assessmentId, revision, fetcher=globalThis.fetch, notify=()=>{}, delay=600}) {
    if (!assessmentId || !Number.isSafeInteger(revision) || revision<1) throw new Error("Invalid assessment");
    this.assessmentId=assessmentId;
    this.url="/api/performance-diagnostic/assessments/"+encodeURIComponent(assessmentId)+"/autosave";
    Object.assign(this,{revision,fetcher,notify,delay,queue:[],active:null,timer:null,state:"saved",running:false});
  }
  status(state) {
    this.state=state;
    this.notify({state,pending:this.queue.length+(this.active?1:0),revision:this.revision});
  }
  enqueue(evidence) {
    if(this.state==="reload_required")throw new Error("Reload saved assessment before editing");
    this.queue.push(JSON.parse(JSON.stringify(evidence)));
    if (["conflict","offline","error","unauthorized"].includes(this.state)) {this.status(this.state);return;}
    if (this.running) {this.status("saving");return;}
    this.status("pending");
    clearTimeout(this.timer);
    this.timer=setTimeout(()=>{void this.flush();},this.delay);
  }
  async flush() {
    clearTimeout(this.timer);
    if (this.running || ["conflict","unauthorized","error","reload_required"].includes(this.state)) return;
    this.running=true;
    try {
      while(this.active || this.queue.length) {
        if (!this.active) this.active={...this.queue.shift(),revision:this.revision};
        this.status("saving");
        let response;
        try {
          response=await this.fetcher(this.url,{method:"POST",credentials:"same-origin",cache:"no-store",headers:{"Content-Type":"application/json"},body:JSON.stringify(this.active)});
        } catch {this.status("offline");return;}
        if (response.status===409) {this.status("conflict");return;}
        if ([401,403].includes(response.status)) {this.status("unauthorized");return;}
        if (!response.ok) {this.status(response.status>=500?"offline":"error");return;}
        let result;
        try {result=await response.json();} catch {this.status("offline");return;}
        const expected=this.active.revision+1;
        if (result.acknowledged_revision!==expected || !Number.isSafeInteger(result.assessment?.revision) || result.assessment.revision<expected) {this.status("error");return;}
        this.active=null;
        this.revision=expected;
        if (result.assessment.revision!==expected || result.assessment.status!=="draft") {this.status("conflict");return;}
      }
      this.status("saved");
    } finally {this.running=false;}
  }
  retry() {
    if (this.state==="offline") return this.flush();
  }
  async reviewConflict() {
    if(this.state!=="conflict"||this.running)throw new Error("No reviewable conflict");
    const response=await this.fetcher(this.url.replace(/\/autosave$/,"/recovery"),{credentials:"same-origin",cache:"no-store"});
    if(!response.ok)throw new Error("Recovery unavailable");
    const snapshot=await response.json();
    if(snapshot.id!==this.assessmentId||!Number.isSafeInteger(snapshot.revision)||snapshot.revision<this.revision||!Array.isArray(snapshot.current_evidence))throw new Error("Invalid recovery");
    this.review={snapshot,pending:JSON.parse(JSON.stringify([...(this.active?[this.active]:[]),...this.queue]))};
    return JSON.parse(JSON.stringify(this.review));
  }
  async resolveConflict(reviewedRevision,choices) {
    if(this.state!=="conflict"||this.running||!this.review||this.review.snapshot.revision!==reviewedRevision)throw new Error("Review required");
    const pending=[...(this.active?[this.active]:[]),...this.queue];
    if(JSON.stringify(pending)!==JSON.stringify(this.review.pending))throw new Error("Pending edits changed; review again");
    if(!Array.isArray(choices)||choices.length!==pending.length||choices.some(c=>!["keep_server","keep_local"].includes(c)))throw new Error("Explicit choice required for every edit");
    if(this.review.snapshot.status!=="draft"&&choices.includes("keep_local"))throw new Error("Approved assessment cannot be edited");
    this.queue=pending.filter((_,i)=>choices[i]==="keep_local").map(({revision,...evidence})=>evidence);
    this.active=null;
    this.revision=reviewedRevision;
    this.review=null;
    this.status(this.queue.length?"pending":"reload_required");
    if(this.queue.length){await this.flush();if(this.state==="saved")this.status("reload_required");}
  }
  hasUnsavedChanges() {return Boolean(this.active || this.queue.length);}
}
