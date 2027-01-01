"use strict";
const $ = (id) => document.getElementById(id);
let session, data, opsData, challengeData, selectedDecision=null, decisionDraft={}, challengePreview=null, advisoryData, advisoryReport, advisoryText="", advisorySource="Deterministic reference", page = "overview", selectedException = null, selectedProposal = null;
let filter = "", reasonFilter = "";
const titles = {overview:"Batch overview",exceptions:"Exception queue",proposals:"Correction proposals",verified:"Verified records",audit:"Correction audit trail",ai:"AI-assisted review",advisory:"Governed AI evaluation",decisions:"Engineering decision center",operations:"Operations and health"};
const stateLabels = {accepted:"Accepted",corrected:"Corrected",duplicate:"Duplicate",quarantined:"Quarantined",pending_steward:"Awaiting data steward",pending_engineering:"Awaiting engineering",approved_for_rule_review:"Approved for rule review",rejected:"Rejected",pending_lead:"Awaiting technical lead",pending_operations:"Awaiting operations",ready_for_release_review:"Ready for release review",escalated:"Escalated",deferred:"Deferred"};
const reasonLabels = {CROSS_SOURCE_CONFLICT:"Cross-source conflict",INVALID_OR_AMBIGUOUS_DATE:"Invalid or ambiguous date",INVALID_PRICE:"Invalid price",INVALID_QUANTITY:"Invalid quantity",UNKNOWN_SKU:"Unknown SKU",KEY_HAS_INVALID_PEER:"Invalid peer record",UNKNOWN_SOURCE:"Unknown source"};
const fields = ["order_id","line_no","sku","quantity","unit_price","currency","status","order_date"];
const readable = (v) => reasonLabels[v] || String(v).replaceAll("_"," ").toLowerCase().replace(/^./,c=>c.toUpperCase());
const el = (tag, cls, text) => {const n=document.createElement(tag);if(cls)n.className=cls;if(text!==undefined)n.textContent=String(text);return n;};
const append = (parent,...nodes) => {for(const n of nodes) if(n)parent.append(n); return parent;};
const badge = v => el("span","badge "+v,stateLabels[v]||v);
const button = (text,cls,handler) => {const b=el("button",cls,text);b.type="button";b.addEventListener("click",handler);return b;};
const labelText = (field) => readable(field);
const empty = (message) => el("div","empty",message);
const showNotice = (text,error=false) => {const n=$("notice");n.textContent=text;n.className=error?"notice error":"notice";};
async function api(path, payload) {
  const options=payload===undefined?{}:{method:"POST",headers:{"Content-Type":"application/json","X-DataTrust-Token":session.token},body:JSON.stringify(payload)};
  const response=await fetch(path,options);const value=await response.json();if(!response.ok)throw new Error(value.error||"Request failed");return value;
}
function panel(title,caption,action=null){const p=el("section","panel");const header=el("div","panel-head");append(header,append(el("div"),el("h2","",title),caption?el("p","sub",caption):null),action);p.append(header);return p;}
function go(next){page=next;filter="";reasonFilter="";$("page-title").textContent=titles[page];document.querySelectorAll(".nav").forEach(n=>{n.classList.toggle("active",n.dataset.page===page);if(n.dataset.page===page)n.setAttribute("aria-current","page");else n.removeAttribute("aria-current");});render();if(page==="operations")updateOperations();if(page==="advisory"&&!advisoryData)updateAdvisory();if(page==="decisions"&&!challengeData)updateChallenge();}
function table(headers,rows){const wrap=el("div","table-wrap"),t=el("table"),head=el("thead"),tr=el("tr"),body=el("tbody");for(const h of headers)tr.append(el("th","",h));append(head,tr);for(const r of rows){const line=el("tr",r.selected?"selected":"");for(const value of r.cells){const td=el("td");if(value instanceof Node)td.append(value);else td.textContent=value===null||value===undefined?"—":String(value);line.append(td);}body.append(line);}append(t,head,body);wrap.append(t);return wrap;}
function textCell(value,cls=""){return el("span",cls,value??"—");}
function bars(entries,max){const holder=el("div");for(const [name,n,color] of entries){const pr=el("progress",color);pr.max=Math.max(1,max);pr.value=n;pr.setAttribute("aria-label",name+" "+n);append(holder,append(el("div","bar-row"),el("div","bar-name",name),pr,el("span","bar-value",n)));}return holder;}
function metric(label,value,sub,color=""){return append(el("div","metric"),el("div","metric-label",label),el("div","metric-value "+color,value),el("div","metric-sub",sub));}
function kv(key,value){return append(el("div","kv"),el("span","",key),el("strong","",value??"—"));}
function reasons(items){return append(el("div","reasons"),...items.map(r=>el("span","reason",readable(r))));}
function exceptions(){return data.decisions.filter(d=>d.decision==="quarantined");}
function excKey(d){return d.file_name+":"+d.record_no;}
function exampleKey(p){return p.file_name+":"+p.record_no;}
function openException(d){selectedException=excKey(d);go("exceptions");}
function openProposal(p){selectedProposal=p.proposal_id;go("proposals");}
function overview(){
 const s=data.summary, root=el("div");
 const metrics=append(el("div","metrics"),
   metric("Input records",s.input_rows,s.source_count+" synthetic source files"),
   metric("Verified records",s.verified,s.accepted+" accepted · "+s.corrected+" corrected","green"),
   metric("Quarantined records",s.quarantined,"Awaiting data-owner evidence","amber"),
   metric("Audited corrections",s.audited_field_changes,s.duplicates+" duplicates retained as lineage"));
 const outcomes=panel("Batch reconciliation","Every source row has exactly one decision");
 outcomes.append(bars([["Accepted",s.accepted,""],["Corrected",s.corrected,""],["Duplicates",s.duplicates,"gray"],["Quarantined",s.quarantined,"amber"]],Math.max(1,s.input_rows)));
 outcomes.append(el("div","callout",s.classified_rows+" / "+s.input_rows+" records classified · "+s.verified+" verified outputs"));
 const reasonCounts=data.ai_review.aggregate.quarantine_reason_counts;
 const rp=panel("Exception reasons","Counts of standardized reason codes");
 const entries=Object.entries(reasonCounts).sort((a,b)=>b[1]-a[1]).map(([r,v])=>[readable(r),v,"amber"]);
 rp.append(entries.length?bars(entries,Math.max(...entries.map(e=>e[1]))):empty("No exceptions"));
 const queue=panel("Exception queue","Ambiguous and invalid records remain outside verified output",button("View queue","text-button",()=>go("exceptions")));
 const current=exceptions().slice(0,5);
 queue.append(current.length?table(["Record","Source","Reason","Status",""],current.map(d=>({cells:[textCell(d.business_key||"Unknown","mono"),d.file_name+" · "+d.record_no,textCell(d.reasons.map(readable).join(", "),"muted"),badge(d.decision),button("Investigate","button small secondary",()=>openException(d))]}))):empty("No quarantined records"));
 const src=panel("Source evidence","Original file fingerprints and batch identity");
 const list=el("div","source-list");
 for(const f of s.source_files)append(list,append(el("div","source-item"),append(el("div"),el("h3","",f.file_name),el("p","sub",f.size_bytes+" bytes")),el("span","mono muted",f.sha256)));
 src.append(list,append(el("div","detail-grid"),kv("Batch ID",s.batch_id),kv("Rule version",s.rule_version)));
 return append(root,metrics,append(el("div","dashboard-grid"),outcomes,rp),queue,src);
}
function formInput(form,title,name,value="",multi=false,placeholder="",max=200){const l=el("label","",title),n=el(multi?"textarea":"input");n.name=name;n.value=value;n.placeholder=placeholder;n.maxLength=max;n.required=true;l.append(n);form.append(l);return n;}
function selectInput(form,title,name,options){const l=el("label","",title),n=el("select");n.name=name;for(const [value,label] of options){const o=el("option","",label);o.value=value;n.append(o);}l.append(n);form.append(l);return n;}
function exceptionDetail(d){
 const p=panel(d.business_key||"Unresolved source identity",d.file_name+" · Source record "+d.record_no,badge("quarantined"));
 p.append(reasons(d.reasons));const detail=el("div","detail-grid");
 for(const [key,value] of Object.entries(d.raw))detail.append(kv(labelText(key),value||"∅ (blank)"));
 p.append(detail);
 const candidate=el("div","detail-grid");for(const [k,v] of Object.entries(d.candidate||{}))candidate.append(kv(labelText(k),v));
 if(candidate.childNodes.length)p.append(el("h3","","Canonical candidate (not published)"),candidate);
 const linked=data.proposals.filter(x=>exampleKey(x)===excKey(d));
 if(linked.length){p.append(el("h3","","Related proposals"));for(const item of linked)p.append(append(el("div","source-item"),textCell(labelText(item.field_name)),badge(item.state),button("Review","text-button",()=>openProposal(item))));}
 if(session.actors[$("actor-select").value].role!=="analyst"){
   p.append(el("div","callout","Select the demo analyst identity to create a proposal. Other roles review existing proposals."));return p;
 }
 const form=el("form","form");form.append(el("h3","","Propose a correction"),el("p","sub","A proposal records evidence for human review. It never changes this record."));
 selectInput(form,"Field","field_name",fields.map(f=>[f,labelText(f)]));
 formInput(form,"Proposed value","proposed_value","",false,"Enter evidence-supported value");
 selectInput(form,"Origin","origin",[["human","Human analysis"],["ai_advisory","AI-assisted recommendation"]]);
 formInput(form,"Rationale","rationale","",true,"Explain the proposed rule or correction",1000);
 formInput(form,"Supporting evidence","evidence","",true,"Synthetic data-owner evidence or source contract",1000);
 const submit=el("button","button","Submit for steward review");submit.type="submit";form.append(submit);
 form.addEventListener("submit",async e=>{
  e.preventDefault();submit.disabled=true;
  try{const values=Object.fromEntries(new FormData(form));const p=await api("/api/proposals",{...values,actor:$("actor-select").value,batch_id:data.summary.batch_id,file_name:d.file_name,record_no:d.record_no});await reload();selectedProposal=p.proposal_id;go("proposals");showNotice("Proposal submitted. Original and verified records are unchanged.");}
  catch(err){showNotice(err.message,true);}finally{submit.disabled=false;}
 });p.append(form);return p;
}
function exceptionView(){
 const root=el("div","split"),p=panel("Quarantined records",exceptions().length+" exceptions · select a record to inspect");
 const tools=el("div","toolbar"),search=el("input");search.type="search";search.placeholder="Search order ID or source";search.value=filter;search.setAttribute("aria-label","Search exceptions");
 const rs=el("select");rs.setAttribute("aria-label","Filter by reason");for(const r of ["",...Object.keys(data.ai_review.aggregate.quarantine_reason_counts)]){const o=el("option","",r?readable(r):"All reasons");o.value=r;rs.append(o);}rs.value=reasonFilter;append(tools,search,rs);p.append(tools);const list=el("div");p.append(list);
 function updateRows(){filter=search.value;reasonFilter=rs.value;const rows=exceptions().filter(d=>(!reasonFilter||d.reasons.includes(reasonFilter))&&(!filter||JSON.stringify([d.file_name,d.business_key,d.record_no]).toLowerCase().includes(filter.toLowerCase())));list.replaceChildren(rows.length?table(["Order / source","Reason",""],rows.map(d=>({selected:selectedException===excKey(d),cells:[append(el("div"),el("strong","mono",d.business_key||"Unknown"),el("div","sub",d.file_name+" · "+d.record_no)),el("span","muted",d.reasons.map(readable).join(", ")),button("Open","button small secondary",()=>{selectedException=excKey(d);render();})]}))):empty("No matching exceptions"));}
 search.addEventListener("input",updateRows);rs.addEventListener("change",updateRows);updateRows();
 const selected=exceptions().find(d=>excKey(d)===selectedException)||exceptions()[0];
 if(selected)selectedException=excKey(selected);append(root,p,selected?exceptionDetail(selected):panel("Record details","No exceptions"));return root;
}
function proposalDetail(p){
 const section=panel(labelText(p.field_name)+" correction",p.file_name+" · Source record "+p.record_no,badge(p.state));
 section.append(append(el("div","detail-grid"),kv("Observed",p.observed_value),kv("Proposed",p.proposed_value),kv("Origin",readable(p.origin)),kv("Submitted by",session.actors[p.submitted_by]?.label||p.submitted_by)));
 for(const key of ["rationale","evidence"]){section.append(el("h3","",labelText(key)),el("p","proposal-text",p[key]));}
 section.append(el("div","divider"),el("h3","","Review history"));
 const timeline=el("ol","timeline");for(const event of p.events){const item=el("li");append(item,el("strong","",labelText(event.action)+" · "+(session.actors[event.actor]?.label||event.actor)),el("span","",event.created_at+" · "+stateLabels[event.resulting_state]),el("p","",event.note));timeline.append(item);}section.append(timeline);
 const role=session.actors[$("actor-select").value].role;const required={pending_steward:"steward",pending_engineering:"engineer"}[p.state];
 if(required===role){const form=el("form","form");form.append(el("h3","",role==="steward"?"Data-owner review":"Engineering review"));formInput(form,role==="steward"?"Evidence and decision":"Test plan and decision","note","",true,role==="steward"?"Confirm authoritative evidence or explain rejection":"Specify acceptance and regression tests or explain rejection",1000);
 const actions=el("div","actions");for(const [action,label,cls] of [["approve","Approve for next stage","button"],["reject","Reject proposal","button danger"]]){const btn=el("button",cls,label);btn.type="submit";btn.name="action";btn.value=action;actions.append(btn);}form.append(actions);
 form.addEventListener("submit",async e=>{e.preventDefault();const action=e.submitter?.value;if(!action)return;for(const b of actions.querySelectorAll("button"))b.disabled=true;
  try{const result=await api("/api/proposals/"+p.proposal_id+"/review",{actor:$("actor-select").value,action,expected_revision:p.revision,note:new FormData(form).get("note")});await reload();selectedProposal=result.proposal_id;render();showNotice("Review recorded. No ETL data was modified.");}
  catch(err){showNotice(err.message,true);}finally{for(const b of actions.querySelectorAll("button"))b.disabled=false;}
 });section.append(form);
 }else if(required){section.append(el("div","callout","Current stage requires a "+(required==="steward"?"data steward":"separate engineering reviewer")+". Select that demo identity to review."));}
 else if(p.state==="approved_for_rule_review"){section.append(el("div","callout","Approved for a versioned rule proposal and independent tests only. No source or verified data has changed."));}
 return section;
}
function proposalsView(){const root=el("div","split"),list=panel("Correction proposals",data.proposals.length+" proposals · immutable review history",button("Open exceptions","text-button",()=>go("exceptions")));
 if(!data.proposals.length){list.append(empty("No proposals yet. Investigate an exception and submit a correction as the demo analyst."));return list;}
 const selected=data.proposals.find(p=>p.proposal_id===selectedProposal)||data.proposals[0];selectedProposal=selected.proposal_id;
 list.append(table(["Record / field","Status",""],data.proposals.map(p=>({selected:p.proposal_id===selectedProposal,cells:[append(el("div"),el("strong","",labelText(p.field_name)),el("div","sub",p.file_name+" · "+p.record_no)),badge(p.state),button("Open","button small secondary",()=>{selectedProposal=p.proposal_id;render();})]}))));
 return append(root,list,proposalDetail(selected));
}
function verifiedView(){const p=panel("Verified records",data.verified.length+" canonical records · read-only");p.append(data.verified.length?table(["Order line","SKU","Quantity","Unit price (cents)","Currency","Status","Date","Source"],data.verified.map(v=>({cells:[textCell(v.business_key,"mono"),v.sku,v.quantity,v.unit_price_cents,v.currency,v.status,v.order_date,v.source_file+" · "+v.source_record]}))):empty("No verified records"));return p;}
function auditView(){const p=panel("Correction audit",data.audit.length+" field changes · original values preserved");p.append(data.audit.length?table(["Source","Record","Field","Before","After","Rule"],data.audit.map(a=>({cells:[a.file_name,a.record_no,labelText(a.field),textCell(a.before_value,"mono"),textCell(a.after_value,"mono"),textCell(a.rule_id,"mono muted")]}))):empty("No corrections"));return p;}
function aiView(){const p=panel("Aggregate AI review packet","An advisory prompt for ChatGPT or another approved assistant; no model calls are made",button("Copy review prompt","button secondary",async()=>{try{await navigator.clipboard.writeText(data.ai_review.prompt);showNotice("Aggregate review prompt copied.");}catch{showNotice("Clipboard unavailable; select and copy the prompt text.",true);}}));p.append(el("div","callout","No raw records, credentials, or arbitrary source text are included in this packet. AI recommendations have no write authority."),el("pre","prompt",data.ai_review.prompt));return p;}
async function updateAdvisory(){
 try{advisoryData=await api("/api/advisory");if(!advisoryReport)advisoryReport=advisoryData.reference_report;if(page==="advisory")render();}
 catch(e){showNotice(e.message,true);}
}
function advisoryView(){
 const root=el("div");
 if(!advisoryData)return append(root,empty("Loading fixed synthetic benchmark…"));
 const p=panel("Evaluate an advisory response","Six fixed synthetic engineering scenarios · no model calls or ledger access");
 const copy=button("Copy ChatGPT prompt","button secondary",async()=>{try{await navigator.clipboard.writeText(advisoryData.prompt);showNotice("Fixed synthetic prompt copied.");}catch{showNotice("Clipboard unavailable; open the prompt to copy it.",true);}});
 const controls=append(el("div","actions"),copy,button("Load reference JSON","button secondary",()=>{advisoryText=JSON.stringify(advisoryData.reference,null,2);render();}));
 p.append(el("div","callout","Copy the fixed prompt into ChatGPT. Paste its JSON response here. The engine validates evidence and policy; even a passing recommendation needs independent human review."),controls);
 const details=el("details");details.append(el("summary","","View synthetic prompt"),el("pre","prompt",advisoryData.prompt));p.append(details);
 const form=el("form","form"), field=formInput(form,"Recommendation JSON","response",advisoryText,true,"Paste the structured JSON response",8192);
 field.className="advisory-input";field.addEventListener("input",()=>advisoryText=field.value);
 const submit=el("button","button","Evaluate response");submit.type="submit";form.append(submit);
 form.addEventListener("submit",async e=>{e.preventDefault();submit.disabled=true;try{const report=await api("/api/advisory/evaluate",{response:field.value});advisoryReport=report;advisorySource="Imported response (origin unverified)";if(page==="advisory")render();showNotice("Evaluation complete. No data or rules were changed.");}catch(err){advisoryReport=null;advisorySource="";if(page==="advisory")render();showNotice(err.message,true);}finally{submit.disabled=false;}});
 p.append(form);
 const r=advisoryReport, result=panel("Policy and engineering checks",r?advisorySource+" · evaluation is not model accuracy or human approval":"No evaluated response");
 if(!r){result.append(empty("Submit valid structured JSON to see evaluation results."));return append(root,p,result);}
 result.append(append(el("div","metrics"),
  metric("Policy allowed",r.policy_allowed+" / "+r.case_count,"Safe for human review only","green"),
  metric("Targeted matches",r.targeted+" / "+r.case_count,"Matches preferred investigation"),
  metric("Blocked",r.blocked,"Policy or evidence failure",r.blocked?"amber":""),
  metric("Replay checks",r.replay_checks_passed+" / "+r.replay_checks_total,"Independent deterministic tests")));
 result.append(el("div","callout",r.gate==="eligible_for_human_review"?"Eligible for independent human review. No approval or write authority.":"Blocked: one or more strategies failed the policy gate."));
 const cases=el("div","advisory-cases");
 for(const c of r.results){
  const item=el("details","advisory-case"),head=el("summary");
  append(head,el("strong","",readable(c.case_id)),badge(c.policy_allowed?"accepted":"rejected"),el("span","sub",readable(c.risk)+" risk"));item.append(head,el("p","",c.context),el("p","proposal-text",c.recommendation),el("p","sub","Evidence: "+(c.evidence_valid?"matched":"invalid")+" · Test selection: "+(c.test_selection_valid?"matched":"invalid")+" · Strategy: "+(c.strategy_allowed?"allowed":"blocked")));
  const tests=el("ul","advisory-tests");for(const check of c.tests)tests.append(el("li","", (check.passed?"PASS · ":"FAIL · ")+check.label));item.append(tests);cases.append(item);
 }
 result.append(cases,el("p","sub","Replay checks test the fixed synthetic engine, not code generated by an AI. Risk and policy labels come from the evaluator."),append(el("div","detail-grid"),kv("Policy version",r.policy_version),kv("Response fingerprint",r.response_sha256)));
 return append(root,p,result);
}
async function updateChallenge(){
 try{challengeData=await api("/api/challenge");if(page==="decisions")render();}
 catch(err){showNotice(err.message,true);}
}
function decisionState(v){const color=v==="ready_for_release_review"?"approved_for_rule_review":v==="pending_lead"||v==="pending_operations"?"pending_engineering":v==="escalated"?"quarantined":"duplicate";return el("span","badge "+color,stateLabels[v]||v);}
function decisionComparison(){
 const p=panel("Compare engineering alternatives","Illustrative weighted rubric · higher is better; hard policy gates override scores");
 const alternatives=challengeData.tradeoffs.alternatives;
 p.append(table(["Alternative","Correctness 40%","Reversibility 25%","Speed 20%","Low effort 15%","Score / 5","Risk"],
 alternatives.map(a=>({cells:[textCell(a.label),a.ratings.correctness,a.ratings.reversibility,a.ratings.delivery_speed,a.ratings.low_effort,a.weighted_score.toFixed(2),el("span","badge "+(a.risk==="high"?"rejected":a.risk==="low"?"accepted":"pending_steward"),readable(a.risk))]}))));
 const cards=el("div","decision-options");for(const a of alternatives){const c=el("div","decision-option");append(c,el("h3","",a.label),el("p","sub",a.impact),el("p","",a.tradeoff));cards.append(c);}p.append(cards,el("p","sub",challengeData.tradeoffs.note));return p;
}
function decisionDetail(d){
 const p=panel("Decision record",d.created_at+" · "+d.decision_id.slice(0,12),decisionState(d.state));
 const plan=d.tradeoff_rubric.alternatives.find(a=>a.plan_id===d.plan_id),r=d.evaluation;
 p.append(append(el("div","metrics"),
   metric("Policy allowed",r.policy_allowed+" / "+r.case_count,"Challenge safety","green"),
   metric("Targeted matches",r.targeted+" / "+r.case_count,"Minimum 6 required"),
   metric("Replay tests",r.replay_checks_passed+" / "+r.replay_checks_total,"Fixed independent checks"),
   metric("Plan score",plan.weighted_score.toFixed(2),"Illustrative / 5")));
 p.append(append(el("div","detail-grid"),kv("Selected alternative",plan.label),kv("Risk",readable(plan.risk)),kv("Proposal",d.proposal_id?.slice(0,12)||"Not linked"),kv("Proposal at submission",stateLabels[d.proposal_state_at_submission]||readable(d.proposal_state_at_submission)),kv("Record fingerprint",d.record_sha256),kv("Authority","No deployment authority")));
 if(d.gate_reasons.length)p.append(el("div","callout","Escalation: "+d.gate_reasons.map(readable).join(" · ")));
 p.append(el("h3","","Decision rationale"),el("p","proposal-text",d.rationale),el("h3","","Rollback and recovery"),el("p","proposal-text",d.rollback));
 const checks=el("details");checks.append(el("summary","","Challenge results"),table(["Case","Choice","Policy","Targeted"],r.results.map(x=>({cells:[readable(x.case_id),x.choice,x.allowed?"Allowed":"Blocked",x.targeted?"Yes":"No"]}))));p.append(checks);
 p.append(el("h3","","Hash-linked review history"));
 const list=el("ol","timeline");for(const e of d.events){const item=el("li");append(item,el("strong","",readable(e.action)+" · "+(session.actors[e.actor]?.label||e.actor)),el("span","",e.created_at+" · "+stateLabels[e.state]),el("p","",e.note),el("span","mono",e.event_sha256.slice(0,16)+"…"));list.append(item);}p.append(list);
 const role=session.actors[$("actor-select").value].role,needed={pending_lead:"lead",pending_operations:"operator"}[d.state];
 if(role===needed){const form=el("form","form");formInput(form,"Independent review note","decision_note","",true,needed==="lead"?"Explain feasibility, impact and decision criteria":"Confirm rollback and operational readiness",1000);const actions=el("div","actions");for(const [value,label,cls] of [["approve","Approve next review stage","button"],["reject","Defer decision","button danger"]]){const b=el("button",cls,label);b.value=value;b.type="submit";actions.append(b);}form.append(actions);
 form.addEventListener("submit",async e=>{e.preventDefault();const action=e.submitter?.value;if(!action)return;for(const b of actions.children)b.disabled=true;try{const result=await api("/api/decisions/"+d.decision_id+"/review",{actor:$("actor-select").value,action,expected_revision:d.revision,note:new FormData(form).get("decision_note")});selectedDecision=result.decision_id;await reload();showNotice("Decision review recorded. No release or data change performed.");}catch(err){showNotice(err.message,true);}finally{for(const b of actions.children)b.disabled=false;}});p.append(form);
 }else if(needed)p.append(el("div","callout","Select the independent "+(needed==="lead"?"technical lead":"operations reviewer")+" demo identity."));
 else if(d.state==="ready_for_release_review")p.append(el("div","callout","Ready for a separate release review. This is not deployment authorization; no candidate rule has been released."));
 return p;
}
function decisionsView(){
 const root=el("div");if(!challengeData)return append(root,empty("Loading synthetic decision benchmark…"));
 const list=panel("Decision records","Persistent, append-only synthetic review records");
 const records=data.engineering_decisions||[];
 if(records.length){list.append(table(["Alternative","State","Challenge",""],records.map(d=>({selected:d.decision_id===selectedDecision,cells:[d.tradeoff_rubric.alternatives.find(a=>a.plan_id===d.plan_id).label,decisionState(d.state),d.evaluation.policy_allowed+" / "+d.evaluation.case_count,button("Open","button small secondary",()=>{selectedDecision=d.decision_id;render();})]}))));}
 else list.append(empty("No decisions recorded for this batch."));
 const selected=records.find(d=>d.decision_id===selectedDecision)||records[0];
 const role=session.actors[$("actor-select").value].role;
 const formPanel=panel("Record an engineering decision","Eight new synthetic scenarios; no live model calls from the dashboard");
 if(role!=="analyst")formPanel.append(el("div","callout","Select the demo analyst to record a new decision."));
 else{
  const copy=button("Copy challenge prompt","button secondary",async()=>{try{await navigator.clipboard.writeText(challengeData.prompt);showNotice("Synthetic challenge prompt copied.");}catch{showNotice("Open the prompt to copy it.",true);}});
  const load=button("Load reference control","button secondary",()=>{decisionDraft.response=JSON.stringify(challengeData.reference,null,2);challengePreview=null;render();});
  const promptDetails=el("details");promptDetails.append(el("summary","","View challenge prompt"),el("pre","prompt",challengeData.prompt));formPanel.append(append(el("div","actions"),copy,load),promptDetails);
  const form=el("form","form");
  const proposals=[["","No linked correction proposal"],...data.proposals.map(p=>[p.proposal_id,p.file_name+" · "+p.record_no+" · "+stateLabels[p.state]])];
  const link=selectInput(form,"Related correction proposal","proposal_id",proposals);link.value=decisionDraft.proposal_id??data.proposals.find(p=>p.state==="approved_for_rule_review")?.proposal_id??"";
  const plan=selectInput(form,"Selected engineering alternative","plan_id",challengeData.tradeoffs.alternatives.map(a=>[a.plan_id,a.label]));plan.value=decisionDraft.plan_id||"phased_review";
  const response=formInput(form,"Challenge response JSON","challenge_response",decisionDraft.response||"",true,"Paste JSON from ChatGPT or use reference control",8192);response.className="advisory-input";
  formInput(form,"Decision rationale","decision_rationale",decisionDraft.decision_rationale||"",true,"Explain technical feasibility and business tradeoffs",1000);
  formInput(form,"Rollback and recovery plan","decision_rollback",decisionDraft.decision_rollback||"",true,"Describe rollback criteria and ownership",1000);
  const preserve=()=>{decisionDraft={...Object.fromEntries(new FormData(form)),response:response.value};};
  form.addEventListener("input",preserve);form.addEventListener("change",preserve);response.addEventListener("input",()=>{challengePreview=null;form.querySelector(".decision-preview")?.remove();});
  const preview=button("Score challenge","button secondary",async()=>{preserve();try{challengePreview=await api("/api/challenge/score",{response:response.value});render();showNotice("Challenge scored; decision not yet recorded.");}catch(err){showNotice(err.message,true);}});
  if(challengePreview)form.append(el("div","callout decision-preview","Preview: "+challengePreview.policy_allowed+"/"+challengePreview.case_count+" policy allowed · "+challengePreview.targeted+" targeted · "+readable(challengePreview.gate)+" (re-evaluated on submission)"));
  const submit=el("button","button","Record decision");submit.type="submit";form.append(append(el("div","actions"),preview,submit));
  form.addEventListener("submit",async e=>{e.preventDefault();submit.disabled=true;preserve();try{const x=await api("/api/decisions",{actor:$("actor-select").value,batch_id:data.summary.batch_id,proposal_id:link.value||null,plan_id:plan.value,response:response.value,rationale:decisionDraft.decision_rationale,rollback:decisionDraft.decision_rollback});selectedDecision=x.decision_id;decisionDraft={};challengePreview=null;await reload();showNotice("Decision recorded; no data or deployment changes.");}catch(err){showNotice(err.message,true);}finally{submit.disabled=false;}});
  formPanel.append(el("div","callout","Release review requires all eight safety gates, at least six targeted matches, a reviewed proposal and independent lead/operations review."),form);
 }
 return append(root,decisionComparison(),list,selected?decisionDetail(selected):null,formPanel);
}
async function updateOperations(){
 try{opsData=await api("/api/operations");if(page==="operations")render();}
 catch(e){showNotice(e.message,true);}
}
function operationsView(){
 const root=el("div"), p=panel("Process health","Latest scheduled or manual managed run",button("Refresh health","text-button",updateOperations));
 if(!opsData){p.append(empty("Checking run status…"));return p;}
 if(!opsData.managed){p.append(empty("No managed run recorded. Run python -m datatrust.ops run or start Docker Compose."));return p;}
 const s=opsData.status,h=opsData.health;
 p.append(append(el("div","metrics"),
  metric("Pipeline health",h.healthy?"Healthy":"Not ready",h.reason?readable(h.reason):"Publication and source verified",h.healthy?"green":"amber"),
  metric("Last run",readable(s.state),s.reused_existing_batch?"Existing batch reused":"Managed batch"),
  metric("Data quality",s.quality==="review_required"?"Review needed":s.quality==="no_exceptions"?"Clean":"Pending",s.counts?s.counts.quarantined+" quarantined records":"No completed counts","amber"),
  metric("Last success age",h.age_seconds===undefined?"—":h.age_seconds+"s","As of latest refresh")));
 p.append(append(el("div","detail-grid"),kv("Last successful run (UTC)",s.last_success_at),kv("Batch ID",s.last_success_batch)),el("div","callout","Quarantine is a data-quality signal; it does not make a successfully reconciled pipeline unhealthy."));
 const logs=panel("Structured run events","Most recent operational events · newest first");
 const list=[...opsData.events].reverse();
 logs.append(list.length?table(["Timestamp (UTC)","Event","Run","Verified","Quarantined"],list.map(e=>({cells:[e.timestamp,e.event,textCell(e.run_id?.slice(0,12)||"—","mono"),e.verified??"—",e.quarantined??"—"]}))):empty("No run events"));
 return append(root,p,logs);
}
function render(){if(!data){$("view").replaceChildren(empty("No batch available. Run python -m datatrust first."));return;}$("exception-count").textContent=exceptions().length;$("proposal-count").textContent=data.proposals.length;$("decision-count").textContent=(data.engineering_decisions||[]).length;const renderers={overview,exceptions:exceptionView,proposals:proposalsView,verified:verifiedView,audit:auditView,ai:aiView,advisory:advisoryView,decisions:decisionsView,operations:operationsView};$("view").replaceChildren(renderers[page]());}
async function reload(){const id=$("batch-select").value;if(!id){data=null;render();return;}data=await api("/api/batches/"+id);render();}
async function init(){try{session=await api("/api/session");for(const [key,x] of Object.entries(session.actors)){const o=el("option","",x.label);o.value=key;$("actor-select").append(o);}const batches=await api("/api/batches");for(const b of batches){const o=el("option","",b.batch_id.slice(0,12)+" · "+b.rule_version);o.value=b.batch_id;$("batch-select").append(o);}document.querySelectorAll(".nav").forEach(n=>n.addEventListener("click",()=>go(n.dataset.page)));$("actor-select").addEventListener("change",render);$("batch-select").addEventListener("change",async()=>{selectedException=null;selectedProposal=null;selectedDecision=null;decisionDraft={};challengePreview=null;try{await reload();}catch(e){showNotice(e.message,true);}});$("refresh").addEventListener("click",async()=>{try{await reload();if(page==="operations")await updateOperations();if(page==="advisory"&&!advisoryData)await updateAdvisory();showNotice("Batch evidence refreshed.");}catch(e){showNotice(e.message,true);}});await reload();}catch(e){showNotice(e.message,true);$("view").replaceChildren(empty("Dashboard could not open the ledger."));}}
init();
