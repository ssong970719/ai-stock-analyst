/* 종목 카드 (주식 스크리너와 같은 틀): 순위·이름 / 의견 배지 / 숫자 검증 막대 / 근거 3개 / 미니 차트(주가 + 진입·손절·목표 + 20거래일 모의 실험 범위) */
const RDESC={Buy:'강한 확신으로 사거나 늘릴 만하다는 의견입니다.',Overweight:'유리한 편이라 비중을 조금씩 늘릴 만하다는 의견입니다.',
  Hold:'상승·하락 근거가 팽팽해 지금 비중을 유지하라는 의견입니다.',Underweight:'불리한 편이라 비중을 줄이라는 의견입니다.',Sell:'팔거나 피하라는 의견입니다.'};
const VERDICTS=['유리','동전 던지기','불리'];
const VDESC={'유리':'손절가와 목표가(손절 폭의 2배)를 정하고 앞으로 20거래일을 1만 번 모의 실험했을 때, 비용을 빼고도 기대값이 플러스인 종목입니다.',
  '동전 던지기':'목표가에 먼저 닿을 확률이 본전 수준이라, 숫자로는 유리하지도 불리하지도 않은 종목입니다.',
  '불리':'세금·수수료를 빼면 기대값이 마이너스라, 숫자로는 불리한 종목입니다.'};
const PROCESS=[['후보','주식 스크리너의 종합·차트 종합 상위 종목'],['분석가 3명','기업(재무·가치)·매크로(금리·업종)·퀀트(추세·변동성)'],['리스크','세 보고서를 받아 손실 요인과 조기 신호 정리'],
  ['찬반 토론','상승론자와 하락론자가 근거를 들어 맞섬'],['최종 의견','판단자가 5단계 의견과 근거를 냄'],['숫자 검증','손절·목표(2R)로 20거래일을 1만 번 모의 실험']];

const CW=560,CH=230,CPL=56,CPR=64,CPT=14,CPB=26;
function cscale(d0,d1,r0,r1){return v=>r0+(r1-r0)*((v-d0)/((d1-d0)||1))}
function cticks(lo,hi,n=4){const raw=(hi-lo)/n||1,p=Math.pow(10,Math.floor(Math.log10(raw)));const s=[1,2,2.5,5,10].map(k=>k*p).find(k=>k>=raw);const o=[];for(let v=Math.ceil(lo/s)*s;v<=hi+1e-9;v+=s)o.push(+v.toFixed(10));return o}
function cnum(v,cur){const a=Math.abs(v);if(cur==='KRW'){if(a>=1e4)return (v/1e4).toFixed(a>=1e5?0:1).replace(/\.0$/,'')+'만';return Math.round(v).toLocaleString('ko-KR')}
  if(a>=1000)return Math.round(v).toLocaleString('en-US');return v.toFixed(a>=100?0:a>=10?1:2)}
const ctD=s=>new Date(s+'T00:00:00').getTime();
const CSTY=`<style>.ax{font:11px var(--f-mono);fill:var(--ink-3)}.lb{font:600 11px var(--f-body);fill:var(--ink)}.lb2{font:11px var(--f-body);fill:var(--ink-2)}</style>`;
function cpath(pts){return pts.map((p,i)=>(i?'L':'M')+p[0].toFixed(1)+','+p[1].toFixed(1)).join('')}
function legendHTML(L){return `<div class="legend">${L.map(([k,c,t])=>`<span>${k==='box'?`<i class="box" style="background:${c}"></i>`:`<i style="border-color:${c};${k==='dash'?'border-top-style:dashed':''}"></i>`}${esc(t)}</span>`).join('')}</div>`}

/* 최근 1년 주간 종가 + 앞으로 20거래일 모의 실험 범위(5~95%, 25~75%) + 진입·손절·목표 */
function miniChart(s){
  const cur=s.currency,w=((s.px||{}).weekly||[]).filter(x=>x[1]!=null).slice(-53);
  if(w.length<8)return '<div class="read">주가 기록이 부족해 그림을 그리지 않았습니다.</div>';
  const v=s.verify||{},pl=v.plan||null,mc=v.mc||null;
  const P=w.map(x=>[ctD(x[0]),x[1]]);const tL=P[P.length-1][0];
  const bands=(mc&&mc.bands||[]).map((b,i)=>[tL+i*1.4*864e5,b]);
  const t0=P[0][0],t1=bands.length?bands[bands.length-1][0]:tL;
  const vals=P.map(p=>p[1]);if(pl)vals.push(pl.stop,pl.target,pl.entry);bands.forEach(([,b])=>vals.push(b[0],b[4]));
  const lo=Math.min(...vals)*0.97,hi=Math.max(...vals)*1.02;
  const x=cscale(t0,t1,CPL,CW-CPR),y=cscale(lo,hi,CH-CPB,CPT);
  let g=cticks(lo,hi).map(t=>`<line x1="${CPL}" x2="${CW-CPR}" y1="${y(t)}" y2="${y(t)}" stroke="var(--line-2)"/><text x="${CPL-6}" y="${y(t)+4}" text-anchor="end" class="ax">${cnum(t,cur)}</text>`).join('');
  // 월 눈금(3달마다)
  const a=new Date(t0),c=new Date(a.getFullYear(),a.getMonth()+1,1);let i=0;
  while(c.getTime()<=tL){if(i%3===0)g+=`<text x="${x(c.getTime())}" y="${CH-8}" text-anchor="middle" class="ax">${String(c.getFullYear()).slice(2)}.${c.getMonth()+1}</text>`;c.setMonth(c.getMonth()+1);i++}
  if(bands.length){
    g+=`<rect x="${x(tL)}" y="${CPT}" width="${CW-CPR-x(tL)}" height="${CH-CPB-CPT}" fill="var(--bg)"/>`;
    const area=(a1,b1)=>cpath(bands.map(([t,b])=>[x(t),y(b[a1])]))+bands.slice().reverse().map(([t,b])=>'L'+x(t).toFixed(1)+','+y(b[b1]).toFixed(1)).join('')+'Z';
    g+=`<path d="${area(4,0)}" fill="var(--accent-soft)"/><path d="${area(3,1)}" fill="var(--accent)" opacity=".18"/>`;
    g+=`<path d="${cpath(bands.map(([t,b])=>[x(t),y(b[2])]))}" fill="none" stroke="var(--accent)" stroke-width="1.4" stroke-dasharray="4 3"/>`;
    g+=`<text x="${x(tL)+4}" y="${CPT+11}" class="lb2">앞으로 20거래일</text>`;
  }
  if(pl){
    const L=[[pl.target,'var(--good)','목표'],[pl.entry,'var(--ink-2)','진입'],[pl.stop,'var(--bad)','손절']];
    L.forEach(([val,col,t])=>{g+=`<line x1="${CPL}" x2="${CW-CPR}" y1="${y(val)}" y2="${y(val)}" stroke="${col}" stroke-width="1.2" stroke-dasharray="${t==='진입'?'2 3':'5 4'}"/><text x="${CW-CPR+5}" y="${y(val)+4}" class="lb" style="fill:${col}">${t} ${cnum(val,cur)}</text>`});
  }
  g+=`<path d="${cpath(P.map(p=>[x(p[0]),y(p[1])]))}" fill="none" stroke="var(--accent)" stroke-width="2" stroke-linejoin="round"/>`;
  const Lp=P[P.length-1];g+=`<circle cx="${x(Lp[0])}" cy="${y(Lp[1])}" r="4.5" fill="var(--accent)" stroke="var(--panel)" stroke-width="2"/>`;
  const leg=[['line','var(--accent)','주간 종가(1년)']];
  if(bands.length)leg.push(['box','var(--accent-soft)','모의 실험 범위(5~95%)']);
  if(pl)leg.push(['dash','var(--good)','목표'],['dash','var(--bad)','손절']);
  return legendHTML(leg)+`<div class="chart"><svg viewBox="0 0 ${CW} ${CH}" role="img" aria-label="${esc(s.name)} 최근 1년 주가와 20거래일 모의 실험 범위">${CSTY}${g}</svg></div>`;
}

function verifyMeter(v){
  if(!v||!v.mc)return '<div class="vm">숫자 검증 결과가 없습니다.</div>';
  const m=v.mc,pl=v.plan||{},t=Math.round(m.p_target*100),s=Math.round(m.p_stop*100),n=Math.max(0,100-t-s);
  const R=m.avg_R_net!=null?m.avg_R_net:m.avg_R;
  const pct=(a,b)=>a&&b?((a/b-1)*100).toFixed(1).replace('-','−')+'%':'–';
  return `<div class="vm"><div class="vh"><span>숫자 검증 · 20거래일 1만 번 모의 실험</span>${vbadge(v,true)}</div>
    <div class="ostack" role="img" aria-label="목표 먼저 ${t}%, 둘 다 안 닿음 ${n}%, 손절 먼저 ${s}%"><i class="t" style="width:${t}%">${t>=9?'목표 '+t+'%':''}</i><i class="n" style="width:${n}%">${n>=12?'미도달 '+n+'%':''}</i><i class="s" style="width:${s}%">${s>=9?'손절 '+s+'%':''}</i></div>
    <div style="margin-top:5px">비용 뺀 기대값 <b class="mono ${R>0?'up':R<0?'dn':''}">${R>0?'+':''}${R.toFixed(2)}R</b> · 손절 <span class="mono">${pct(pl.stop,pl.entry)}</span> · 목표 <span class="mono">+${pct(pl.target,pl.entry)}</span></div></div>`;
}
function analystViews(r){
  const a=[['기업',r.equity],['매크로',r.macro],['퀀트',r.quant]].map(([n,x])=>`<div>${n}<b class="${x&&!x.error?vcls(x.view):''}">${x&&!x.error?vsym(x.view)+' '+esc(x.view):'–'}</b></div>`);
  const k=r.risk;a.push(`<div>리스크<b class="${k&&!k.error?(k.level==='높음'?'vneg':k.level==='낮음'?'vpos':'vneu'):''}">${k&&!k.error?esc(k.level):'–'}</b></div>`);
  return `<div class="views">${a.join('')}</div>`;
}
function changeLine(s){
  const j=s.reports.judge,parts=[];
  if(!s.prev)parts.push('<span class="pill new">이번 주 첫 분석</span>');
  else if(s.prev.rating!==j.rating)parts.push(`<span class="pill chg">${esc(s.prev.date.slice(5))} ${esc(s.prev.rating)} → ${esc(j.rating)}</span>`);
  else parts.push(`<span class="pill">${s.is_new?'다시 편입 · ':''}지난 의견 유지</span>`);
  if(j.winner)parts.push(`<span>토론 <b>${esc(j.winner)}</b> 우세</span>`);
  const pb=(s.picked_by||[]).slice(0,3);if(pb.length)parts.push(`<span class="sm">스크리너: ${esc(pb.join(' · '))}</span>`);
  if(isMine(s))parts.push('<span class="sm">★ 내 관심 종목</span>');
  return `<div class="tg">${parts.join('')}</div>`;
}
function whyText(p){const t=typeof p==='string'?p:p.text;return srcify(t)+(p&&p.src?' '+srcify(p.src):'')}
function stockCard(s,rank,opt={}){
  const j=s.reports.judge,px=s.px||{},q=opt.q?'&d='+opt.q:'';
  const href=`report.html?t=${encodeURIComponent(s.ticker)}${q}`;
  const ind=(s.fund||{}).industry||s.industry||s.sector||'';
  return `<article class="card"><div class="hd"><div class="rank">${rank}</div>
    <div><h3><a href="${href}">${esc(s.name)}</a></h3><div class="sub">${esc(s.market==='KR'?s.code:s.ticker)} · ${MKN[s.market]}${ind?' · '+esc(ind):''} · 현재가 <span class="mono">${money(px.close??s.price,s.currency)}</span> <span class="mono ${cls(px.ret_1m)}">(1개월 ${pc(px.ret_1m)})</span></div></div>
    <div class="score">${rt(j.rating)}<span class="k">확신 ${dots(j.confidence)}</span></div></div>
    ${verifyMeter(s.verify)}
    <ul class="why">${(j.why||[]).slice(0,3).map(p=>`<li>${whyText(p)}</li>`).join('')}</ul>
    ${changeLine(s)}
    ${analystViews(s.reports)}
    <div>${miniChart(s)}</div>
    <div class="read"><b>판단 요약</b> ${srcify(j.summary||'')}</div>
    <div class="cfoot"><span class="muted" style="font-size:12.5px">${s.analyzed?'분석 '+esc(s.analyzed.slice(5)):''}${s.added?' · 추가 '+esc(s.added.slice(5)):''}</span><span style="display:flex;gap:8px;flex-wrap:wrap">${opt.extra||''}<a class="go" href="${href}">상세 리포트 →</a></span></div>
  </article>`;
}
/* 탭 분류·정렬 */
function sortStocks(L){return L.slice().sort((a,b)=>RATINGS.indexOf(a.reports.judge.rating)-RATINGS.indexOf(b.reports.judge.rating)
  ||(b.reports.judge.confidence||0)-(a.reports.judge.confidence||0)||((b.verify||{}).mc?.avg_R_net??-9)-((a.verify||{}).mc?.avg_R_net??-9))}
function sortByVerify(L){const o={'유리':0,'동전 던지기':1,'불리':2};return L.slice().sort((a,b)=>(o[(a.verify||{}).verdict]??3)-(o[(b.verify||{}).verdict]??3)
  ||((b.verify||{}).mc?.avg_R_net??-9)-((a.verify||{}).mc?.avg_R_net??-9))}
function distHTML(L){
  const n=L.length||1,c={};RATINGS.forEach(r=>c[r]=L.filter(s=>s.reports.judge.rating===r).length);
  const vc={};VERDICTS.forEach(k=>vc[k]=L.filter(s=>(s.verify||{}).verdict===k).length);
  const VCOL={'유리':'var(--good)','동전 던지기':'var(--flip)','불리':'var(--bad)'};
  return `<div class="cap">AI 의견 분포</div><div class="dist">${RATINGS.filter(r=>c[r]).map(r=>`<i style="width:${c[r]/n*100}%;background:${RCOL[r]}" title="${r} ${c[r]}"></i>`).join('')}</div>
    <div class="dlg">${RATINGS.map(r=>`<span style="--c:${RCOL[r]}">${RKO[r]} ${c[r]}</span>`).join('')}</div>
    <div class="cap" style="margin-top:12px">숫자 검증 분포</div><div class="dist">${VERDICTS.filter(k=>vc[k]).map(k=>`<i style="width:${vc[k]/n*100}%;background:${VCOL[k]}" title="${k} ${vc[k]}"></i>`).join('')}</div>
    <div class="dlg">${VERDICTS.map(k=>`<span style="--c:${VCOL[k]}">${k} ${vc[k]}</span>`).join('')}</div>`;
}
function macroHTML(M){return (M&&M.length)?`<div class="cap" style="margin-top:12px">시장 지표 (1주 · 1개월 변화)</div><div class="macro">${M.map(m=>`<div class="mc">${esc(m.name)}<div class="v">${Number(m.last).toLocaleString('ko-KR',{maximumFractionDigits:2})}</div><span class="${cls(m.chg_1w)}">${pc(m.chg_1w)}</span> · <span class="${cls(m.chg_1m)}">${pc(m.chg_1m)}</span></div>`).join('')}</div>`:''}
function processHTML(){return `<h4>이렇게 분석합니다</h4><ol>${PROCESS.map(([a,b])=>`<li><b>${a}</b> — ${b}</li>`).join('')}</ol>`}
/* 묶음(의견별·검증별) × 탭 */
function tabKeys(g,L){
  if(g==='verify')return [['all','★ 전체',L.length]].concat(VERDICTS.map(k=>[k,k,L.filter(s=>(s.verify||{}).verdict===k).length]));
  return [['all','★ 전체',L.length]].concat(RATINGS.map(r=>[r,`${RKO[r]}`,L.filter(s=>s.reports.judge.rating===r).length]).filter(x=>x[2]));
}
function tabFilter(g,k,L){
  if(k==='all')return g==='verify'?sortByVerify(L):sortStocks(L);
  return g==='verify'?sortByVerify(L.filter(s=>(s.verify||{}).verdict===k)):sortStocks(L.filter(s=>s.reports.judge.rating===k));
}
function tabTitle(g,k){
  if(k==='all')return g==='verify'?['숫자 검증 순','AI 의견과 별개로, 손절·목표를 정해 20거래일을 1만 번 모의 실험한 결과가 좋은 순서입니다. 같은 판정 안에서는 비용 뺀 기대값이 높은 종목이 앞에 옵니다.']
    :['AI 의견 순','최종 판단자의 의견이 강한 순서(매수 → 매도)로, 같은 의견 안에서는 확신이 높고 숫자 검증 기대값이 좋은 종목이 앞에 옵니다.'];
  return g==='verify'?[`검증 판정: ${k}`,VDESC[k]]:[`${k} · ${RKO[k]}`,RDESC[k]];
}
