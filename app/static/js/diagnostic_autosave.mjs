// In-memory only. No automatic activation or persistent browser storage.
export class DiagnosticAutosave {
  constructor({assessmentId, revision, fetcher=globalThis.fetch, notify=()=>{}, delay=600}) {
    if (!assessmentId || !Number.isSafeInteger(revision) || revision<1) throw new Error("Invalid assessment");
    this.url="/api/performance-diagnostic/assessments/"+encodeURIComponent(assessmentId)+"/autosave";
    Object.assign(this,{revision,fetcher,notify,delay,queue:[],active:null,timer:null,state:"saved",running:false});
  }
  status(state) {
    this.state=state;
    this.notify({state,pending:this.queue.length+(this.active?1:0),revision:this.revision});
  }
  enqueue(evidence) {
    this.queue.push(JSON.parse(JSON.stringify(evidence)));
    if (["conflict","offline","error","unauthorized"].includes(this.state)) {this.status(this.state);return;}
    if (this.running) {this.status("saving");return;}
    this.status("pending");
    clearTimeout(this.timer);
    this.timer=setTimeout(()=>{void this.flush();},this.delay);
  }
  async flush() {
    clearTimeout(this.timer);
    if (this.running || ["conflict","unauthorized","error"].includes(this.state)) return;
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
  hasUnsavedChanges() {return Boolean(this.active || this.queue.length);}
}
