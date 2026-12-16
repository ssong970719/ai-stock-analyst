/* 합의 표: 종목당 한 줄. 합의 · AI 의견 · 20일 시나리오 · 가장 강한 근거/위험 · 1년 그림.
   엇갈린 종목은 '왜 엇갈리나' 줄이 붙고, 줄을 누르면 긴 카드(cards.js stockCard)가 아래에 펼쳐진다. */
const SORTS={agree:'일치·엇갈림 순',rating:'AI 의견별',verdict:'시나리오별',fail:'판정 실패'};
function sortRows(L,mode){
  const ro=s=>isFailed(s)?9:RATINGS.indexOf(s.reports.judge.rating),vo={'유리':0,'동전 던지기':1,'불리':2};
  const R=s=>((s.verify||{}).mc||{}).avg_R_net??-9;
  if(mode==='fail')return L.filter(isFailed);
  const A=L.slice();
  if(mode==='rating')return A.sort((a,b)=>ro(a)-ro(b)||((b.reports.judge||{}).confidence||0)-((a.reports.judge||{}).confidence||0)||R(b)-R(a));
  if(mode==='verdict')return A.sort((a,b)=>(vo[(a.verify||{}).verdict]??3)-(vo[(b.verify||{}).verdict]??3)||R(b)-R(a));
  return A.sort((a,b)=>consensus(a).o-consensus(b).o||ro(a)-ro(b)||R(b)-R(a));
}
function tilesHTML(L,mkName){
  const C={ok:0,x:0,wait:0,fail:0};L.forEach(s=>C[consensus(s).k]++);
  const warn=L.filter(s=>dataWarns(s).length).length;
  return `<div class="kpis">
    <div class="kpi hl"><div class="l">✓✓ 의견·시나리오 일치</div><div class="v">${C.ok}</div><div class="s">${esc(mkName)} ${L.length}종목 중 · 먼저 볼 후보</div></div>
    <div class="kpi"><div class="l">⚠ 엇갈림</div><div class="v">${C.x}</div><div class="s">이유를 펼쳐서 확인</div></div>
    <div class="kpi"><div class="l">· 관망·숫자 팽팽</div><div class="v">${C.wait}</div><div class="s">근거나 손익이 팽팽 · 신규 진입 보류</div></div>
    <div class="kpi${C.fail?' bad':''}"><div class="l">자료 부족·실패</div><div class="v">${warn}</div><div class="s">${C.fail?`판정 실패 ${C.fail} · `:''}재무·뉴스·시나리오 빠짐</div></div>
  </div>`;
}
function rowHTML(s,i,opt){
  const c=consensus(s),j=s.reports.judge||{},q=opt.q?'&d='+opt.q:'';
  const href=`report.html?t=${encodeURIComponent(s.ticker)}${q}`,ind=(s.fund||{}).industry||s.industry||s.sector||'';
  const plus=firstText((j.why||[])[0]),minus=(j.key_risks||[])[0]||'';
  const warns=dataWarns(s).filter(w=>w!=='판정 실패');
  const why=isFailed(s)?`<span class="err">AI 최종 판정을 읽지 못했습니다(${esc(clip(s.failed||'',60))}). Hold로 바꾸지 않고 실패로 표시합니다.</span>`
    :`<b class="up">＋</b> ${esc(clip(plus,64))}<br><b class="dn">－</b> ${esc(clip(minus,64))}`;
  let h=`<tr class="row" data-i="${i}" tabindex="0" aria-expanded="false"><td class="rk">${i+1}</td>
    <td><a class="nm" href="${href}">${esc(s.name)}</a><span class="sub">${esc(s.market==='KR'?s.code:s.ticker)}${ind?' · '+esc(ind):''}${warns.length?` · <span class="wtag">${esc(warns.join(' · '))}</span>`:''}</span></td>
    <td><span class="agr ${c.c}">${c.t}</span></td>
    <td>${rbadge(s)}${isFailed(s)?'':`<span class="sub">확신 ${j.confidence||'–'}/5</span>`}</td>
    <td class="scn">${vbadge2(s.verify)}${meter3(s.verify)}</td>
    <td class="cwhy">${why}</td>
    <td class="sp">${spark(s)}</td></tr>`;
  if(c.k==='x')h+=`<tr class="xrow"><td></td><td colspan="6"><div class="callout"><b>왜 엇갈리나:</b> ${mismatchWhy(s)} <a href="${href}">상세 리포트 →</a></div></td></tr>`;
  h+=`<tr class="open" data-for="${i}" hidden><td colspan="7"><div class="openbox"></div></td></tr>`;
  return h;
}
function tableHTML(L,opt={}){
  if(!L.length)return `<div class="empty">${esc(opt.empty||'해당하는 종목이 없습니다.')}</div>`;
  return `<div class="tblwrap2"><table class="ctbl"><thead><tr><th>#</th><th>종목</th><th>합의</th><th>AI 의견(${esc(D_HORIZON)})</th><th>20일 시나리오 <span class="sub" style="display:inline">· 예측 아님</span></th><th>가장 강한 근거 / 가장 큰 위험</th><th>1년 · 목표/손절</th></tr></thead>
    <tbody>${L.map((s,i)=>rowHTML(s,i,opt)).join('')}</tbody></table></div>`;
}
/* 줄을 누르면 긴 카드 펼치기 */
function bindRows(root,L,opt={}){
  root.querySelectorAll('tr.row').forEach(tr=>{
    const tog=e=>{if(e.target.closest('a,button'))return;const i=+tr.dataset.i,o=root.querySelector(`tr.open[data-for="${i}"]`);
      const show=o.hidden;o.hidden=!show;tr.setAttribute('aria-expanded',show);
      if(show&&!o.dataset.done){const s=L[i];o.querySelector('.openbox').innerHTML=isFailed(s)?`<div class="empty err">판정 실패: ${esc(s.failed||'')}</div>`:stockCard(s,i+1,opt);o.dataset.done=1}};
    tr.addEventListener('click',tog);tr.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();tog(e)}});
  });
}
function sortPills(cur,L){
  const nf=L.filter(isFailed).length;
  return Object.entries(SORTS).map(([k,n])=>`<button class="spill${k===cur?' on':''}" data-sort="${k}" aria-pressed="${k===cur}">${esc(n)}${k==='fail'?`<i>${nf}</i>`:''}</button>`).join('');
}
