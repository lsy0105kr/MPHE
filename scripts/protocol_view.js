/* Protocol role explorer. Role filters illustrate ownership, not authorization. */
(function(root) {
  const STEPS = ['키 설정','등록','질의','내적','부분 복호화','Fusion'];
  const short = value => value ? String(value) : '아직 생성되지 않음';
  const topScores = scores => [...scores].sort((a,b)=>b.ckks-a.ckks).slice(0,10);
  function model(state, previews, latest, role='observer', step=5, mode='protocol') {
    const companies = state?.companies || [];
    const worker = state?.worker || {};
    const rows = state?.enrollments || [];
    const candidate=latest?.report?.trace;
    const valid = !!worker.worker_id && !!latest?.report?.query?.id && !!candidate && latest.report.worker.worker_id === worker.worker_id && latest.report.worker.gallery_revision === worker.gallery_revision && candidate.worker_id === worker.worker_id && candidate.gallery_revision === worker.gallery_revision && candidate.query_id === latest.report.query.id && (candidate.policy_revision || 0) === (worker.policy_revision || 0);
    const data = valid ? latest : null, report = data?.report, trace = report?.trace;
    const plain = values => values?.length ? '['+values.map(x=>Number(x).toFixed(5)).join(', ')+', …]' : '평문 미리보기 대기';
    const cards = companies.map(company => {
      const own = rows.filter(r=>r.company === company);
      const visible = role === 'observer' || role === company;
      const preview = previews[company];
      const consistent = preview?.worker_id === worker.worker_id && preview?.gallery_revision === worker.gallery_revision;
      const templates = visible && consistent ? preview.enrollments.map(r=>({
        id:r.id,label:r.person,image:r.image_url,vector:plain(r.values_preview),ciphertext:r.ciphertext_fingerprint,sample:r.ciphertext_sample
      })) : [];
      const lines = ['보유: x_'+company+' · s_'+company, '등록: '+own.length+'명'];
      if (!visible) lines.push('비공개 데이터 숨김');
      if (step >= 1) for (const r of own.slice(0,8)) lines.push('→ Gate: Enc(x) · '+r.person+' · 지문 '+short(worker.ciphertext_fingerprints?.[r.id]));
      if (step >= 4) {
        lines.push('← Gate: 점수 암호문 '+(trace?.score_ciphertexts.length ?? 0)+'개');
        if (visible && trace) {
          for (const ct of trace.score_ciphertexts.slice(0,8)) lines.push('수신 C_score['+ct.template+'] = 지문 '+ct.fingerprint);
          const part = trace.partial_decryptions.find(p=>p.party === company);
          lines.push('연산: '+(part?.api || (company === 'A' ? 'MultipartyDecryptLead' : 'MultipartyDecryptMain')));
          for (const item of (part?.items || []).slice(0,8)) lines.push('송신 → Gate: D_'+company+'['+item.template+'] = 지문 '+item.fingerprint);
        } else lines.push(trace ? '해당 회사의 관점에서 조각 지문 확인 가능' : '질의를 실행하면 조각을 볼 수 있습니다');

      }
      return {id:company,title:'회사 '+company+' ('+own.length+'명)',active:step === 0 || step === 1 || step === 4,
        visible,templates,lines};
    });
    const gateVisible = role === 'observer' || role === 'Gate';
    const gate = {id:'Gate',title:'Gate',active:[2,3,5].includes(step),visible:gateVisible,templates:[],lines:[
      '공개키: '+short(worker.public_key_fingerprint), '암호화된 템플릿: '+rows.length+'명']};
    if (step >= 2) {

      gate.lines.push(gateVisible ? 'q[0:8] = '+plain(data?.query_preview) : '질의 평문은 이 회사 관점에서 표시하지 않음');
      gate.lines.push(trace?.query_mode==='plain' ? '질의는 암호화하지 않음 (평문 q × Enc(x))' : 'Enc_PK(q): 지문 '+short(trace?.query_ciphertext));
    }
    if (step >= 3) {
      gate.lines.push('연산: '+(trace?.operation || (trace?.query_mode==='plain' ? 'EvalSum(EvalMult(Enc(x_i), q), 512)' : 'EvalInnerProduct(Enc(q), Enc(x_i), 512)')));
      for (const ct of (trace?.score_ciphertexts || []).slice(0,8)) gate.lines.push('C_score · 회사 '+ct.company+' · '+ct.template+' · 지문 '+ct.fingerprint);
    }
    if (step >= 4) {
      for (const p of trace?.partial_decryptions || []) gate.lines.push('수신 ← 회사 '+p.party+': '+p.items.length+'개 부분 복호화 조각');
    }
    if (step >= 5) {
      gate.lines.push('공식 MultipartyDecryptFusion: 점수마다 '+companies.length+'개 조각 사용');
      const top = gateVisible && report ? topScores(report.query.scores) : [];
      for (const score of top) gate.lines.push('복원 점수 · 회사 '+score.company+' · '+score.template+' = '+score.ckks.toFixed(6));
      if (gateVisible && report && report.query.scores.length > top.length) gate.lines.push('… 점수 상위 '+top.length+'개만 표시 (전체 '+report.query.scores.length+'개)');
      gate.lines.push(gateVisible && report ? '최종 판정: '+(report.query.ckks_allow ? '허용' : '거부') : 'Gate가 수치 점수와 허용·거부를 확인');

    }
    const messages = step === 0 ? [
      {from:'회사 A',to:'키 결합 역할',type:'공개키 기여분',value:'A만 KeyGen()으로 공통 a 생성'},
      ...companies.slice(1).map(c=>({from:'회사 '+c,to:'키 결합 역할',type:'공개키·평가키 기여분',value:'동일 pk_A 사용 · 비밀키 조각 s_'+c+'는 송신하지 않음'})),
      {from:'키 결합 역할',to:'회사 전체 · Gate',type:'공개키 PK · 평가키 EK',value:'균형 트리 결합 · PK 지문 '+short(worker.public_key_fingerprint)}
    ] : step === 1 ? companies.map(c=>({from:'회사 '+c,to:'Gate',type:'등록 암호문',value:'Enc_PK(x_'+c+') · '+rows.filter(r=>r.company===c).length+'개 · 원본 임베딩 제외'}))
      : step === 2 ? [trace?.query_mode==='plain' ? {from:'Gate 웹캠',to:'Gate 인코딩',type:'질의 평문 (암호화 없음)',value:'q → CKKS 평문 인코딩'} : {from:'Gate 웹캠',to:'Gate 암호화',type:'질의 평문 → 암호문',value:'q → Enc_PK(q) · 지문 '+short(trace?.query_ciphertext)}]
      : step === 3 ? [{from:'Gate 보관 암호문',to:'Gate 계산',type:'암호문 연산',value:(trace?.query_mode==='plain'?'q × Enc(x_i)':'Enc(q) × Enc(x_i)')+' → C_score[i] · '+(trace?.score_ciphertexts.length ?? 0)+'개 실제 결과'}]
      : step === 4 ? companies.flatMap(c=>[
        {from:'Gate',to:'회사 '+c,type:'점수 암호문',value:'전체 등록에 대한 C_score[i]'},
        {from:'회사 '+c,to:'Gate',type:'부분 복호화 조각',value:'D_'+c+'[i] · '+(c==='A' ? 'Lead' : 'Main')+' · 원본 s_'+c+'는 보내지 않음'}])
      : [{from:'회사 전체의 부분 조각',to:'Gate Fusion',type:'공동 복호화',value:companies.length+'개 조각/점수 → 수치 점수 → 임계값 판정'}];
    const matrix = mode === 'protocol' ? [
      ['등록 사진·평문 임베딩 x_i','해당 회사','등록 원본 수신 안 함'],
      ['비밀키 조각 s_i','해당 회사','수신 안 함'],
      ['공동 공개키·평가키','회사 전체·Gate','공개 자료'],
      ['등록 암호문 Enc(x_i)','해당 회사·Gate','검색 대상으로 보관'],
      ['웹캠 사진·질의 평문 q','Gate','Gate에서 촬영·추출'],
      ['점수 암호문 C_score[i]','Gate·전체 회사','Gate 계산 → 각 회사에 전달'],
      ['부분 복호화 D_i','생성 회사·Gate','Gate가 N개 수집'],
      ['복원 수치 점수·허용/거부','Gate','1비트 전용 출력은 미구현']
    ] : [
      ['등록 사진','Python 서버의 로컬 파일','C++에는 사진을 전달하지 않음'],
      ['등록·질의 평문 임베딩','Python 서버와 C++ 워커 모두','C++ FP64 비교에도 사용'],
      ['모든 회사 비밀키 조각','단일 C++ 워커 메모리','Python·브라우저에 숫자 원문 미전송'],
      ['공동 키·등록/질의/점수 암호문','단일 C++ 워커 메모리','브라우저는 진단 지문을 표시'],
      ['회사별 부분 복호화 조각','단일 C++ 워커 메모리','브라우저는 진단 지문을 표시'],
      ['복원 점수·FP64 비교 점수','C++·Python·관찰자 화면','현재 실제 구현은 프로세스 격리 없음'],
      ['직원 사진·임베딩 미리보기','관찰자용 웹 인터페이스','역할 선택은 인증·접근 제어가 아님']
    ];
    return {cards:[...cards,gate],messages,matrix,valid:!!data,queryId:report?.query.id,
      role,step,mode,caption:mode === 'protocol' ? '프로토콜 역할' : '실제 로컬 프로세스 (격리 없음)'};
  }
  if (typeof module !== 'undefined' && module.exports) module.exports = {model,STEPS};
  if (!root.document) return;
  const doc=root.document, get=id=>doc.getElementById(id);
  const params=new URLSearchParams(root.location.search);
  const phase=Number(params.get('phase') || 1);
  let state=null, previews={}, latest=null, role=params.get('view') || 'observer',step=Number.isFinite(phase)?Math.max(0,Math.min(5,Math.trunc(phase)-1)):0,mode=params.get('scope')==='local'?'local':'protocol',sequence=0, cacheKey='';
  get('protocolMode').value=mode;
  const make=(tag,text,cls)=>{const n=doc.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
  function render() {
    if (!state) return;
    const view=model(state,previews,latest,role,step,mode);
    root.MPHESpeed?.update(state,view.valid?latest:null);
    root.MPHECKKS?.update(state,view.valid?latest:null);
    root.MPHEError?.update(view.valid?latest:null);
    get('protocolCaption').textContent=view.caption;
    get('protocolEvidence').textContent=view.valid ? '질의 '+view.queryId+' · 기록된 trace' : '질의를 실행하면 trace가 기록됩니다';
    get('protocolStage').textContent=(step+1)+'/6 · '+STEPS[step];
    get('protocolPrev').disabled=step===0;get('protocolNext').disabled=step===5;
    get('protocolSteps').replaceChildren(...STEPS.map((label,i)=>{
      const button=make('button',(i+1)+'. '+label,i===step?'selected':'');
      button.setAttribute('aria-pressed',String(i===step));button.onclick=()=>{step=i;render();};return button;
    }));
    get('protocolRoles').replaceChildren(...['observer','Gate',...state.companies].map(id=>{
      const option=make('option',id==='observer'?'연구 관찰자':id==='Gate'?'Gate':'회사 '+id);
      option.value=id;return option;
    }));
    get('protocolRoles').value=role;
    get('observerPanel').hidden=role!=='observer';
    function cardNode(card) {
      const lane=make('article',undefined,'role-card '+(card.id==='Gate'?'gate-card':'company-card')+(card.active?' active':''));
      lane.append(make('h3',card.title));
      if(card.templates.length>4) lane.append(make('small','미리보기는 처음 4명만 표시 (전체 '+card.templates.length+'명, 나머지는 등록 관리 탭)'));
      for(const template of card.templates.slice(0,4)) {
        const box=make('div',undefined,'template-preview'),img=make('img');img.src=template.image;img.alt=template.label;img.width=64;img.height=64;
        const detail=make('details'),summary=make('summary','평문 / 암호문');
        detail.append(summary,make('pre','x[0:8] = '+template.vector),make('pre','Enc(x) 잔여값: '+(template.sample?.residues.join(', ') || '대기 중')),make('small','ID '+template.ciphertext));
        box.append(img,make('strong',template.label),detail);lane.append(box);
      }
      const summaryLines=card.lines.slice(0,2), extra=card.lines.slice(2);
      lane.append(make('pre',summaryLines.join('\n')));
      if(card.id==='Gate') {
        const decision=latest?.gate;
        lane.append(make('strong',view.valid && decision ? (decision.allow?'통과':'거부')+' · 점수 '+decision.best_score.toFixed(6)+' / τ '+decision.threshold : '질의 대기','gate-decision'));
      }
      if(extra.length) {const detail=make('details');detail.append(make('summary','데이터와 메시지'),make('pre',extra.join('\n')));lane.append(detail);}
      return lane;
    }
    get('protocolLanes').replaceChildren(...view.cards.filter(c=>c.id!=='Gate').map(cardNode));
    get('protocolGate').replaceChildren(cardNode(view.cards.at(-1)));
    const sample=latest?.report?.trace?.query_sample;
    get('researchQuery').textContent=view.valid ? '평문 q[0:8] = '+latest.query_preview.map(x=>Number(x).toFixed(6)).join(', ')+'\nEnc(q), c0/limb0: '+(latest?.report?.trace?.query_mode==='plain'?'없음 (평문 질의)':(sample?.residues.join(', ')||'대기 중'))+'\n관찰자 검증: '+(latest.report.passed?'일치':'차이 있음')+' · 최대 |오차| '+latest.report.query.max_abs_error.toExponential(3)+'\n잔여값은 복호화된 CKKS 슬롯이 아닙니다.' : '질의를 실행하세요.';
    get('researchScores').replaceChildren(...(view.valid?topScores(latest.report.query.scores):[]).map(score=>{
      const tr=make('tr'), sample=latest.report.trace.score_ciphertexts.find(c=>c.template===score.template||c.template===score.unit)?.sample;
      tr.append(...[score.company+' / '+(state.enrollments.find(e=>e.id===score.template)?.person || score.template),
        sample?.residues.join(', ')||'—',score.fp64.toFixed(9),score.ckks.toFixed(9),Math.abs(score.fp64-score.ckks).toExponential(3)].map(v=>make('td',v)));return tr;
    }));
    get('protocolMessages').replaceChildren(...view.messages.map(m=>{
      const row=make('div',undefined,'message-row');row.append(make('strong',m.from+' → '+m.to),make('span',m.type,'payload-type'),make('span',m.value));return row;
    }));
    get('disclosureBody').replaceChildren(...view.matrix.map(row=>{const tr=make('tr');tr.append(...row.map(value=>make('td',value)));return tr;}));
  }
  async function loadPreviews() {
    if(!state) return;
    const token=++sequence, snapshot=state;
    const nonempty=state.companies.filter(c=>state.enrollments.some(e=>e.company===c));
    const targets=role==='observer'?nonempty:nonempty.includes(role)?[role]:[];
    try {
      const results=await Promise.all(targets.map(async company=>{
        const response=await root.fetch('/company-inspection?company='+encodeURIComponent(company));
        if(!response.ok) throw Error('평문 미리보기 응답 오류');
        return [company,await response.json()];
      }));
      if(token!==sequence || snapshot.worker?.worker_id !== state.worker?.worker_id || snapshot.worker?.gallery_revision !== state.worker?.gallery_revision) return;
      previews=Object.fromEntries(results);render();
    } catch(e) {if(token===sequence)get('protocolEvidence').textContent='미리보기 오류: '+e.message;}
  }
  root.MPHEProtocol={
    update(next){
      const key=next.worker?.worker_id+':'+next.worker?.gallery_revision+':'+(next.worker?.policy_revision || 0);
      if(!next.worker?.ready || key!==cacheKey) {latest=null;previews={};sequence++;}
      const reload=key!==cacheKey;cacheKey=key;state=next;
      if(role!=='observer'&&role!=='Gate'&&!state.companies.includes(role))role='observer';
      render();if(reload)loadPreviews();
    },
    query(data){latest=data;step=5;render();},
    clear(){latest=null;render();}
  };
  get('protocolRoles').onchange=e=>{role=e.target.value;render();loadPreviews();};
  get('protocolMode').onchange=e=>{mode=e.target.value;render();};
  get('protocolPrev').onclick=()=>{step=Math.max(0,step-1);render();};
  get('protocolNext').onclick=()=>{step=Math.min(5,step+1);render();};
})(typeof window !== 'undefined'?window:globalThis);
