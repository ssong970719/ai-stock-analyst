const $=s=>document.querySelector(s);
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const RATINGS=['Buy','Overweight','Hold','Underweight','Sell'];
const RKO={Buy:'매수',Overweight:'비중 확대',Hold:'보유',Underweight:'비중 축소',Sell:'매도'};
const RCOL={Buy:'var(--buy)',Overweight:'var(--ow)',Hold:'var(--hold)',Underweight:'var(--uw)',Sell:'var(--sell)'};
const MKN={KR:'한국',US:'미국'};
const pc=(x,d=1)=>x==null?'–':(x>0?'+':'')+(x*100).toFixed(d)+'%';
const cls=x=>x==null?'':x>0?'up':x<0?'down':'';
function money(v,cur){if(v==null)return '–';return cur==='KRW'?Math.round(v).toLocaleString('ko-KR')+'원':'$'+Number(v).toLocaleString('en-US',{maximumFractionDigits:2})}
function rt(r,big){return `<span class="rt ${r}${big?' big':''}">${esc(r)}<small>${RKO[r]||''}</small></span>`}
function dots(n){n=Math.max(0,Math.min(5,+n||0));return `<span class="dots" title="확신 ${n}/5">${'●'.repeat(n)}${'○'.repeat(5-n)}</span>`}
function vcls(v){return v==='긍정'?'vpos':v==='부정'?'vneg':'vneu'}
function vsym(v){return v==='긍정'?'▲':v==='부정'?'▼':'■'}
/* 출처 표시 [주가] 등을 작은 꼬리표로, (추정)은 흐리게 */
function srcify(t){
  return esc(t).replace(/\[(재무|주가|뉴스(\d+)|매크로|전망|스크리너)\]/g,(m,a,n)=>n?`<a class="src" href="#news${n}">${a}</a>`:`<span class="src">${a}</span>`)
    .replace(/\(추정\)/g,'<span class="est">(추정)</span>');
}
function pt(p){return typeof p==='string'?srcify(p):`${srcify(p.text)} ${p.src?srcify(p.src):''}`}
function dataUrl(){const d=new URLSearchParams(location.search).get('d');return d&&/^\d{4}-\d{2}-\d{2}$/.test(d)?`data/archive/${d}.json`:'data/latest.json'}
function getJSON(u){return fetch(u,{cache:'no-store'}).then(r=>{if(!r.ok)throw new Error(u+' '+r.status);return r.json()})}
/* 숫자 검증(스윙 20거래일) 판정 꼬리표 */
const VDC={'유리':'good','동전 던지기':'flip','불리':'bad'};
function vbadge(v,small){if(!v||!v.verdict)return '';return `<span class="vd ${VDC[v.verdict]||'flip'}${small?' sm':''}" title="숫자 검증: 20거래일 1만 번 모의 실험">검증 ${esc(v.verdict)}${v.strength&&v.verdict!=='동전 던지기'?`<small>${esc(v.strength)}</small>`:''}</span>`}
const safeName=t=>String(t).replace(/[^\w.-]/g,'_');
/* 스크리너가 고른 종목인지, 내가 추가한 관심 종목인지 (예전 자료에는 source 가 없음 → 스크리너) */
const srcOf=s=>s.source||['screener'];
const isScreener=s=>srcOf(s).includes('screener');
const isMine=s=>srcOf(s).includes('mine');
/* ---------------- 공통 상단 띠(세 도구 같은 메뉴) ---------------- */
const NAV=[['scr','후보 탐색','https://ssong970719.github.io/stock-screener/'],['ai','AI 근거','./'],['mine','내 관심','mine.html'],['dt','단타 실험','http://127.0.0.1:8790/']];
function gnbHTML(on,meta){
  return `<nav class="gnb" aria-label="주식 모음 메뉴"><div class="in"><a class="logo" href="./">📈 주식 모음</a>${NAV.map(([k,n,u])=>`<a href="${u}"${k===on?' class="on" aria-current="page"':''}${k==='dt'?' title="단타 실험은 내 PC에서 단타 검증 프로그램을 켜 둔 경우에만 열립니다"':''}>${n}${k==='dt'?'<span class="tag">내 PC</span>':''}</a>`).join('')}<span class="sp"></span><span class="meta">${esc(meta||'')}</span></div></nav>`;
}
function mountGnb(on,meta){const d=document.createElement('div');d.innerHTML=gnbHTML(on,meta);document.body.prepend(d.firstElementChild)}
/* ---------------- 합의(AI 의견 × 20일 시나리오) ---------------- */
const POS=['Buy','Overweight'],NEG=['Underweight','Sell'];
const isFailed=s=>!!s.failed||!((s.reports||{}).judge||{}).rating;
function consensus(s){
  if(isFailed(s))return {k:'fail',t:'✕ 판정 실패',c:'a-fail',o:4};
  const r=s.reports.judge.rating,v=(s.verify||{}).verdict;
  if(!v)return {k:'wait',t:'· 시나리오 없음',c:'a-wait',o:3};
  if(r==='Hold')return {k:'wait',t:'· 관망',c:'a-wait',o:2};
  if((POS.includes(r)&&v==='유리')||(NEG.includes(r)&&v==='불리'))return {k:'ok',t:POS.includes(r)?'✓✓ 일치(긍정)':'✓✓ 일치(부정)',c:POS.includes(r)?'a-ok':'a-neg',o:0};
  if((POS.includes(r)&&v==='불리')||(NEG.includes(r)&&v==='유리'))return {k:'x',t:'⚠ 엇갈림',c:'a-x',o:1};
  return {k:'wait',t:'· 숫자 팽팽',c:'a-wait',o:2};
}
function rbadge(s){if(isFailed(s))return '<span class="badge b-warn">판정 실패</span>';const r=s.reports.judge.rating;return `<span class="badge ${POS.includes(r)?'b-pos':NEG.includes(r)?'b-neg':'b-neu'}">${esc(RKO[r]||r)}</span>`}
function vbadge2(v){if(!v||!v.verdict)return '<span class="badge b-out">시나리오 없음</span>';const c=v.verdict==='유리'?'var(--good)':v.verdict==='불리'?'var(--bad)':'var(--flip)';return `<span class="badge b-out" style="color:${c}">${esc(v.verdict)}${v.strength&&v.verdict!=='동전 던지기'?' · '+esc(v.strength):''}</span>`}
function meter3(v){if(!v||!v.mc)return '';const m=v.mc,t=Math.round(m.p_target*100),s=Math.round(m.p_stop*100),n=Math.max(0,100-t-s),R=m.avg_R_net;
  return `<div class="meter3" role="img" aria-label="목표 먼저 ${t}%, 미도달 ${n}%, 손절 먼저 ${s}%"><i class="m-t" style="width:${t}%"></i><i class="m-n" style="width:${n}%"></i><i class="m-s" style="width:${s}%"></i></div><div class="mlab">목표 ${t}% · 미도달 ${n}% · 손절 ${s}% · 기대 <b class="${R>0?'up':R<0?'dn':''}">${R>0?'+':''}${R.toFixed(2)}R</b></div>`}
/* 자료 부족 경고: 재무 요약 없음·뉴스 없음·판정 실패 */
function dataWarns(s){const w=[];if(isFailed(s))w.push('판정 실패');const f=s.fund||{};if(!f.trailingPE&&!f.returnOnEquity&&!(f.naver&&f.naver.PER))w.push('재무 요약 없음');if(!(s.news||[]).length)w.push('뉴스 없음');if(!s.verify)w.push('시나리오 없음');return w}
function firstText(p){return p==null?'':typeof p==='string'?p:(p.text||'')}
function clip(t,n){t=String(t||'');return t.length>n?t.slice(0,n)+'…':t}
function mismatchWhy(s){
  const j=s.reports.judge,v=s.verify||{},m=v.mc||{};
  const pt=Math.round((m.p_target||0)*100),ps=Math.round((m.p_stop||0)*100);
  const side=POS.includes(j.rating)?'긍정':'부정';
  return `AI는 ${esc(D_HORIZON)} 관점에서 <b>${esc(RKO[j.rating])}</b>(${side})이지만, 20일 매수 시나리오는 <b>${esc(v.verdict)}</b>로 나왔습니다. 목표 먼저 ${pt}% · 손절 먼저 ${ps}% · 비용 뺀 기대 ${m.avg_R_net>0?'+':''}${(m.avg_R_net||0).toFixed(2)}R. 두 계산은 기간과 질문이 다릅니다 — AI는 근거 해석, 시나리오는 이 종목의 과거 변동성만으로 본 손익 구조입니다.`;
}
let D_HORIZON='3~6개월';
/* 작은 1년 주가 선 + 목표/손절 선 */
function spark(s){
  const w=((s.px||{}).weekly||[]).filter(x=>x[1]!=null).slice(-53);if(w.length<8)return '';
  const pl=(s.verify||{}).plan,vals=w.map(x=>x[1]);if(pl)vals.push(pl.stop,pl.target);
  const lo=Math.min(...vals),hi=Math.max(...vals),W=110,H=30,Y=v=>(2+(1-(v-lo)/((hi-lo)||1))*(H-4)).toFixed(1);
  const pts=w.map((x,i)=>`${(i/(w.length-1)*W).toFixed(1)},${Y(x[1])}`).join(' ');
  const ln=pl?`<line x1="0" x2="${W}" y1="${Y(pl.target)}" y2="${Y(pl.target)}" stroke="var(--good)" stroke-dasharray="3 2"/><line x1="0" x2="${W}" y1="${Y(pl.stop)}" y2="${Y(pl.stop)}" stroke="var(--bad)" stroke-dasharray="3 2"/>`:'';
  return `<svg class="spark" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" aria-hidden="true">${ln}<polyline fill="none" stroke="var(--accent)" stroke-width="1.6" points="${pts}"/></svg>`;
}
