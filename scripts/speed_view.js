(function(root){
  function comparisonModel(state,latest){
    const w=state?.worker,r=latest?.report,c=r?.comparison,t=r?.trace;
    const valid=!!w?.worker_id && !!r?.query?.id && w.ready!==false &&
      r.worker.worker_id===w.worker_id && r.worker.gallery_revision===w.gallery_revision &&
      (r.worker.policy_revision||0)===(w.policy_revision||0) && t?.query_id===r.query.id &&
      t.worker_id===w.worker_id && t.gallery_revision===w.gallery_revision &&
      (t.policy_revision||0)===(w.policy_revision||0);
    if(!valid||!c)return null;
    const plain=c.fp64.match_decide_ms,encrypted=c.ckks.query_encrypt_match_decrypt_decide_ms;
    if(!Number.isFinite(plain)||!Number.isFinite(encrypted)||plain<0||encrypted<0)return null;
    const common=Number.isFinite(latest.extraction_ms)?latest.extraction_ms:null;
    return {plain,encrypted,common,ratio:plain>0?encrypted/plain:null,
      plainWithFace:common===null?null:common+plain,ckksWithFace:common===null?null:common+encrypted,
      plainAllow:c.fp64.allow,ckksAllow:c.ckks.allow,agree:c.fp64.allow===c.ckks.allow,
      templates:c.templates,parties:c.parties,queryMode:c.query_mode==='plain'?'plain':'cipher',queryId:r.query.id,components:c.ckks};
  }
  if(typeof module!=='undefined'&&module.exports)module.exports={comparisonModel};
  if(!root.document)return;
  const doc=root.document,get=id=>doc.getElementById(id);
  const el=(tag,text)=>{const n=doc.createElement(tag);n.textContent=text;return n;};
  const ms=value=>value===null?'—':value<0.1?(value*1000).toFixed(3)+' µs':value.toFixed(3)+' ms';
  root.MPHESpeed={update(state,latest){
    const m=comparisonModel(state,latest),body=get('speedRows');
    if(!m){body.replaceChildren();get('speedSummary').textContent='Match a frame to measure both paths on the same input.';get('speedCommon').textContent='';get('speedBreakdown').textContent='';return;}
    const row=(label,core,withFace,allow)=>{const tr=doc.createElement('tr');tr.append(...[label,ms(core),ms(withFace),allow?'PASS':'DENY'].map(v=>el('td',v)));return tr;};
    body.replaceChildren(row('Plain FP64',m.plain,m.plainWithFace,m.plainAllow),row(m.queryMode==='plain'?'N-of-N CKKS · plain q × Enc(x)':'N-of-N CKKS · Enc(q) × Enc(x)',m.encrypted,m.ckksWithFace,m.ckksAllow));
    get('speedSummary').textContent=m.parties+' companies · '+m.templates+(m.templates===1?' template · ':' templates · ')+(m.ratio===null?'FP64 below timer resolution':'CKKS / FP64 core time ×'+m.ratio.toLocaleString(undefined,{maximumFractionDigits:1}))+' · decisions '+(m.agree?'agree':'DIFFER');
    get('speedCommon').textContent=m.common===null?'Face extraction was not included in this measurement.':'Shared face extraction: '+ms(m.common)+'. Face + core is a sum, not a separately measured end-to-end request.';
    get('speedBreakdown').textContent='CKKS: '+(m.queryMode==='plain'?'query encoding ':'query encryption ')+ms(m.components.query_encrypt_ms)+' · matching '+ms(m.components.match_ms)+' · partial decrypt '+ms(m.components.partial_decrypt_ms)+' · Fusion '+ms(m.components.fusion_ms)+'. Query '+m.queryId;
  }};
})(typeof window!=='undefined'?window:globalThis);
