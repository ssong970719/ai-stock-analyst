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
