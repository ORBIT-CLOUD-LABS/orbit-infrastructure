{
const $ = id => document.getElementById(id);
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const pct = (x, d = 1) => isNaN(x) || x == null ? '–' : (x * 100).toFixed(d) + '%';
const mins = x => x == null || isNaN(x) ? '도달 못함' : x < 60 ? x.toFixed(0) + '분' : (x / 60).toFixed(1) + '시간';
const secs = x => isNaN(x) || x == null ? '–' : x < 60 ? x.toFixed(0) + '초' : x < 3600 ? (x / 60).toFixed(1) + '분' : (x / 3600).toFixed(1) + '시간';
const fmtDate = t => isNaN(t) || t == null ? '–' : new Date(t).toISOString().slice(0, 16).replace('T', ' ') + ' UTC';
const colors = ['var(--route)', 'var(--brown)', 'var(--ok)', 'var(--soft)', '#6a5acd', '#2b8cbe'];
let data = null, summary = {};
const status = (t, p) => { $('status').textContent = t; if (p != null) $('prog').firstElementChild.style.width = (p * 100) + '%'; };

let edges = EDGES_DEFAULT.slice();
$('edges').value = edges.map(e => `${e.id},${e.lat},${e.lon}`).join('\n');

function kpi(label, value, hot, sub) {
  return `<div class="kpi${hot ? ' hot' : ''}"><div class="muted">${esc(label)}</div><div class="num">${esc(value)}</div>${sub ? `<div class="muted">${esc(sub)}</div>` : ''}</div>`;
}
function hist(items, total, hotIdx = -1) {
  const max = Math.max(1, ...items.map(i => i.n));
  return `<div class="hist">${items.map((i, k) => `<div><span>${esc(i.label)}</span><span><span class="bar${k === hotIdx ? ' hot' : ''}" style="display:block;width:${(i.n / max * 100).toFixed(1)}%"></span></span><span class="muted" style="text-align:right">${total ? pct(i.n / total) : i.n}</span></div>`).join('')}</div>`;
}

function renderAll() {
  if (!data) return;
  const ov = overview(data);
  $('ov').className = '';
  $('ov').innerHTML = `<div class="kpis">${kpi('이벤트 레코드', ov.events.toLocaleString())}${kpi('상태 레코드', ov.status.toLocaleString())}${kpi('차량', ov.vehicles.toLocaleString())}${kpi('캠페인', ov.campaigns)}</div><p class="muted">기간 ${fmtDate(ov.from)} ~ ${fmtDate(ov.to)}</p>`;
  summary = { ov };
  render1(); render4(); render5();
}

function render1() {
  if (!data.events.length) { $('r1').innerHTML = '<p class="empty">이벤트 레코드가 없어 계산할 수 없습니다.</p>'; return; }
  const r = retryCost(data.events), a = r.all;
  summary.retry = a;
  $('r1').className = '';
  $('r1').innerHTML = `<p class="find">최종 성공률은 ${pct(a.eventual)}이지만, 첫 시도에 성공한 건 ${pct(a.fasr)}입니다</p>
  <p class="muted">재시도 때문에 다운로드 시도가 ${pct(a.extra)} 더 발생했습니다.</p>
  <div class="kpis">${kpi('첫 시도 성공률', pct(a.fasr), a.fasr < a.eventual - 0.05)}${kpi('최종 성공률', pct(a.eventual))}${kpi('재시도로 늘어난 시도', pct(a.extra), a.extra > 0.1)}${kpi('실패 후 회복한 비율', pct(a.recoveredShare))}${kpi('회복까지 (중앙값)', mins(a.recoverP50), false, '90%: ' + mins(a.recoverP90))}${kpi('끝내 성공 못 함', a.stuck.toLocaleString() + '건')}</div>
  <div class="grid2"><div><h3 style="font-size:17px">차량·캠페인당 시도 횟수</h3>${hist(['1번', '2번', '3번', '4번', '5번 이상'].map((label, i) => ({ label, n: r.hist[i] })), a.pairs, 1)}</div>
  <div class="scroll"><h3 style="font-size:17px">캠페인별</h3><table class="stack"><thead><tr><th>캠페인</th><th class="r">차량</th><th class="r">첫 시도 성공</th><th class="r">최종 성공</th><th class="r">추가 시도</th></tr></thead><tbody>${r.campaigns.map(c => `<tr><td>${esc(c.cid)}</td><td class="r">${c.pairs}</td><td class="r">${pct(c.fasr)}</td><td class="r">${pct(c.eventual)}</td><td class="r">${pct(c.extra)}</td></tr>`).join('')}</tbody></table></div></div>`;
}




function render4() {
  if (!data.status.length) { $('r4').innerHTML = '<p class="empty">상태 레코드가 없어 계산할 수 없습니다.</p>'; return; }
  const e = edgeQuality(data.status, edges);
  summary.edge = { mismatchRate: e.mismatchRate, excessP50: e.excessP50, fallbackRate: e.fallbackRate, ages: e.ageBuckets.map(b => ({ label: b.label, n: b.n, rate: b.n ? b.mis / b.n : null })) };
  const worst = e.ageBuckets.filter(b => b.n >= 20).sort((a, b) => b.mis / b.n - a.mis / a.n)[0];
  const ageRows = e.ageBuckets.map(b => ({ label: b.label, n: b.n ? b.mis / b.n : 0, cnt: b.n }));
  const maxR = Math.max(0.01, ...ageRows.map(a => a.n));
  $('r4').className = '';
  $('r4').innerHTML = e.n ? `<p class="find">스냅샷의 ${pct(e.mismatchRate)}가 가장 가까운 Edge가 아닌 곳에 배정됐습니다${worst ? `, 위치가 ${esc(worst.label)} 지난 경우 ${pct(worst.mis / worst.n)}` : ''}</p>
  <div class="kpis">${kpi('배정 불일치율', pct(e.mismatchRate), e.mismatchRate > 0.05)}${kpi('더 멀리 배정된 거리 (중앙값)', isNaN(e.excessP50) ? '–' : e.excessP50.toFixed(1) + 'km', false, '90%: ' + (isNaN(e.excessP90) ? '–' : e.excessP90.toFixed(1) + 'km'))}${kpi('예비 Edge로 넘어간 비율', pct(e.fallbackRate), e.fallbackRate > 0.05, `${e.fallback}/${e.both}건`)}</div>
  <div class="grid2"><div><h3 style="font-size:17px">위치 신선도별 불일치율</h3><div class="hist">${ageRows.map(a => `<div><span>${esc(a.label)}</span><span><span class="bar${a.n === maxR ? ' hot' : ''}" style="display:block;width:${(a.n / maxR * 100).toFixed(1)}%"></span></span><span class="muted" style="text-align:right">${a.cnt ? pct(a.n) : '–'}</span></div>`).join('')}</div><p class="muted">위치 신선도 = 스냅샷 갱신 시각 − 위치 수신 시각</p></div>
  <div><h3 style="font-size:17px">받은 Edge까지 거리별 실패율</h3><div class="hist">${e.dist.map(b => `<div><span>${esc(b.label)}</span><span><span class="bar" style="display:block;width:${b.n ? (b.f / b.n * 100 / Math.max(0.01, ...e.dist.map(x => x.n ? x.f / x.n : 0)) / 100 * 100).toFixed(1) : 0}%"></span></span><span class="muted" style="text-align:right">${b.n ? pct(b.f / b.n) : '–'}</span></div>`).join('')}</div>
  <h3 style="font-size:17px;margin-top:14px">배정 → 실제로 받은 Edge</h3><table><tbody>${e.pairs.slice(0, 6).map(([k, n]) => `<tr><td>${esc(k)}</td><td class="r">${n}</td></tr>`).join('')}</tbody></table></div></div>` : '<p class="empty">위도·경도와 배정 Edge가 있는 상태 레코드가 없습니다. Edge 좌표의 id가 데이터와 같은지 확인하세요.</p>';
}

function render5() {
  if (!data.events.length) { $('r5').innerHTML = '<p class="empty">이벤트 레코드가 없어 계산할 수 없습니다.</p>'; return; }
  const w = Math.max(0, +$('wait').value || 0), sm = Math.max(1, +$('silentMin').value || 30);
  const d = reportDelay(data.events, data.status, w, sm);
  summary.delay = { okP95: d.ok.p95, failP95: d.fail.p95, lateOk: d.lateOk, lateFail: d.lateFail, wait: w, silent: d.silent, tracked: d.tracked };
  const ratio = d.ok.p95 ? d.fail.p95 / d.ok.p95 : NaN;
  $('r5').className = '';
  $('r5').innerHTML = `<p class="find">${d.fail.n ? `실패 보고의 95%는 ${secs(d.fail.p95)} 안에 도착합니다. 성공 보고(${secs(d.ok.p95)})의 ${isNaN(ratio) ? '–' : ratio.toFixed(1)}배입니다` : '실패 보고가 없어 결과별 비교를 할 수 없습니다'}</p>
  <div class="kpis">${kpi('성공 보고 지연 P95', secs(d.ok.p95), false, '중앙값 ' + secs(d.ok.p50))}${kpi('실패 보고 지연 P95', secs(d.fail.p95), ratio > 1.5, '중앙값 ' + secs(d.fail.p50))}${kpi(w + '분 넘어 도착한 실패 보고', pct(d.lateFail), d.lateFail > d.lateOk + 0.05, '성공 보고는 ' + pct(d.lateOk))}${kpi(sm + '분 넘게 끊긴 차량', d.silent + '대', d.silent > 0, '추적 ' + d.tracked + '대 중')}</div>
  <div class="grid2"><div><h3 style="font-size:17px">보고 지연 분포 (전체)</h3>${hist(d.hist, d.all.n)}</div>
  <div><h3 style="font-size:17px">끊긴 차량 (지역별)</h3>${d.silentBy.length ? `<table><tbody>${d.silentBy.slice(0, 8).map(([k, n]) => `<tr><td>${esc(k)}</td><td class="r">${n}대</td></tr>`).join('')}</tbody></table>` : '<p class="empty">없습니다.</p>'}<p class="muted">기준 시각은 데이터에서 가장 늦은 체크인입니다.</p></div></div>`;
}

// 시뮬레이션은 화면이 멈추지 않게 Worker에서 돈다
const workerSrc = [mulberry32, quantile, wilson, simulateOnce, runScenario, canarySweep].map(f => f.toString()).join('\n') +
  '\nonmessage=e=>{const{emp,opt}=e.data;const res=canarySweep(emp,opt,p=>postMessage({p}));postMessage({res});};';
let worker = null;
$('simRun').addEventListener('click', () => {
  if (!data || !data.events.length) { $('simStatus').textContent = '먼저 이벤트 레코드가 있는 데이터를 불러오세요.'; return; }
  const emp = empirical(data.events);
  const waits = $('sWaits').value.split(',').map(s => +s.trim()).filter(x => !isNaN(x) && x >= 0).slice(0, 10);
  const opt = {
    n: Math.max(5, +$('sN').value || 50), runs: Math.min(200000, Math.max(100, +$('sRuns').value || 10000)),
    horizon: Math.max(30, +$('sH').value || 360), waits: waits.length ? waits : [10],
    minSuccess: +$('sSucc').value || 90, minRep: Math.max(1, +$('sMinRep').value || 20),
    haltOn: $('sHaltOn').checked, haltRate: +$('sHalt').value || 20, haltMin: Math.max(1, +$('sHaltMin').value || 10),
    pGood: emp.pFail, qRetryGood: emp.qRetry, pBad: (+$('sBad').value || 30) / 100, qBad: (+$('sBadQ').value || 0) / 100,
  };
  if (worker) worker.terminate();
  worker = new Worker(URL.createObjectURL(new Blob([workerSrc], { type: 'text/javascript' })));
  const started = performance.now();
  $('simRun').disabled = true;
  $('simStatus').textContent = `${(opt.runs * opt.waits.length * 3).toLocaleString()}번 실행 중…`;
  worker.onmessage = e => {
    if (e.data.p != null) { $('simStatus').textContent = `${Math.round(e.data.p * 100)}% 진행`; return; }
    $('simRun').disabled = false;
    $('simStatus').textContent = `${(opt.runs * opt.waits.length * 3).toLocaleString()}번, ${((performance.now() - started) / 1000).toFixed(1)}초`;
    renderSim(e.data.res, emp, opt);
  };
  worker.onerror = err => { $('simRun').disabled = false; $('simStatus').textContent = '실행 중 오류: ' + err.message; };
  worker.postMessage({ emp, opt });
});

function renderSim(res, emp, opt) {
  const ci = c => `±${((c[1] - c[0]) / 2 * 100).toFixed(1)}%p`;
  const pick = res.find(r => r.wait === +$('wait').value) || res[Math.floor(res.length / 2)];
  const gap = pick.bad.promote - pick.fair.promote;
  summary.sim = { opt: { n: opt.n, runs: opt.runs, minSuccess: opt.minSuccess, minRep: opt.minRep, haltRate: opt.haltOn ? opt.haltRate : null, pBad: opt.pBad }, pGood: emp.pFail, rows: res.map(r => ({ wait: r.wait, badPromote: r.bad.promote, fairPromote: r.fair.promote, goodHalt: r.good.halt, goodT: r.good.tMed })) };
  const maxP = Math.max(0.01, ...res.map(r => Math.max(r.bad.promote, r.fair.promote)));
  $('r6').className = '';
  $('r6').innerHTML = `<p class="find">대기 ${pick.wait}분일 때 불량 릴리스가 자동 승격될 확률은 ${pct(pick.bad.promote)}이고, 그중 ${pct(Math.max(0, gap))}p는 실패 보고가 늦게 오는 편향 때문입니다</p>
  <p class="muted">정상 릴리스의 첫 시도 실패율은 데이터에서 ${pct(emp.pFail)}, 재시도 성공률 ${pct(emp.qRetry)}. 불량 릴리스는 ${pct(opt.pBad)} / ${pct(opt.qBad)}. 단계 차량 ${opt.n}대, 시나리오마다 ${opt.runs.toLocaleString()}번.${emp.notes.length ? ' 데이터가 부족해 기본값을 쓴 항목: ' + esc(emp.notes.join(', ')) : ''}</p>
  <h3 style="font-size:17px;margin-top:12px">불량 릴리스 자동 승격 확률 (분홍: 실제 지연, 갈색: 지연 편향 제거)</h3>
  <div class="hist">${res.map(r => `<div><span>대기 ${r.wait}분</span><span><span class="bar hot" style="display:block;width:${(r.bad.promote / maxP * 100).toFixed(1)}%"></span><span class="bar" style="display:block;margin-top:3px;width:${(r.fair.promote / maxP * 100).toFixed(1)}%"></span></span><span class="muted" style="text-align:right">${pct(r.bad.promote)}</span></div>`).join('')}</div>
  <div class="scroll" style="margin-top:14px"><table class="stack"><thead><tr><th>대기</th><th class="r">불량 → 승격</th><th class="r">편향 제거 시 승격</th><th class="r">불량 → 중단</th><th class="r">정상 → 오중단</th><th class="r">정상 → 승격</th><th class="r">정상 판정까지 (중앙값)</th></tr></thead><tbody>${res.map(r => `<tr><td>${r.wait}분</td><td class="r"><b>${pct(r.bad.promote, 2)}</b> <span class="muted">${ci(r.bad.promoteCI)}</span></td><td class="r">${pct(r.fair.promote, 2)}</td><td class="r">${pct(r.bad.halt)}</td><td class="r">${pct(r.good.halt)}</td><td class="r">${pct(r.good.promote)}</td><td class="r">${mins(r.good.tMed)}</td></tr>`).join('')}</tbody></table></div>`;
}

function load(rows, label) {
  data = normalize(rows);
  $('sampleTag').textContent = label;
  status(`${rows.length.toLocaleString()}행을 읽었습니다. 이벤트 ${data.events.length.toLocaleString()}건, 상태 ${data.status.length.toLocaleString()}건.`, 1);
  renderAll();
  $('r6').innerHTML = '<p class="empty">아래 값을 확인하고 "시뮬레이션 실행"을 누르세요.</p>';
}

function parseFiles(files) {
  if (!files.length) return;
  if (typeof Papa === 'undefined') { status('CSV 읽기 도구를 불러오지 못했습니다. 네트워크를 확인하세요.'); return; }
  const all = [];
  let i = 0, bytes = 0;
  const total = [...files].reduce((s, f) => s + f.size, 0);
  const next = () => {
    if (i >= files.length) { load(all, '업로드한 데이터'); return; }
    const f = files[i++];
    let base = bytes;
    Papa.parse(f, {
      header: true, skipEmptyLines: true, encoding: $('enc').value, chunkSize: 1024 * 1024 * 4,
      chunk: r => { for (const row of r.data) all.push(row); status(`${esc(f.name)} 읽는 중… ${(r.meta.cursor / 1048576).toFixed(1)}MB`, (base + r.meta.cursor) / total); },
      complete: () => { bytes += f.size; next(); },
      error: err => status(`${f.name}을 읽지 못했습니다: ${err.message}`),
    });
  };
  status('읽는 중…', 0);
  next();
}

$('file').addEventListener('change', e => parseFiles(e.target.files));
const drop = $('drop');
drop.addEventListener('dragover', e => { e.preventDefault(); drop.classList.add('over'); });
drop.addEventListener('dragleave', () => drop.classList.remove('over'));
drop.addEventListener('drop', e => { e.preventDefault(); drop.classList.remove('over'); parseFiles(e.dataTransfer.files); });
$('sample').addEventListener('click', () => load(sampleRows(), '예시 데이터 (시뮬레이터 형식으로 만든 값, 실제 측정 아님)'));
$('wait').addEventListener('change', () => data && render5());
$('silentMin').addEventListener('change', () => data && render5());
$('edgesApply').addEventListener('click', () => {
  const parsed = $('edges').value.split('\n').map(l => l.split(',').map(s => s.trim())).filter(p => p.length === 3 && !isNaN(+p[1]) && !isNaN(+p[2])).map(p => ({ id: p[0], lat: +p[1], lon: +p[2] }));
  if (parsed.length) { edges = parsed; data && render4(); }
});

$('copy').addEventListener('click', async () => {
  if (!data) { status('복사할 결과가 없습니다.'); return; }
  const s = summary, L = [];
  L.push(`# ORBIT 텔레메트리 심층 지표 (${fmtDate(s.ov.from)} ~ ${fmtDate(s.ov.to)})`);
  L.push(`- 데이터: 이벤트 ${s.ov.events}건, 상태 ${s.ov.status}건, 차량 ${s.ov.vehicles}대, 캠페인 ${s.ov.campaigns}개`);
  if (s.retry) L.push(`- 재시도 비용: 첫 시도 성공률 ${pct(s.retry.fasr)}, 최종 ${pct(s.retry.eventual)}, 재시도로 늘어난 시도 ${pct(s.retry.extra)}, 회복 중앙값 ${mins(s.retry.recoverP50)}`);
  if (s.edge) L.push(`- Edge 배정 불일치 ${pct(s.edge.mismatchRate)}, 초과 거리 중앙값 ${isNaN(s.edge.excessP50) ? '–' : s.edge.excessP50.toFixed(1) + 'km'}, 예비 Edge 전환 ${pct(s.edge.fallbackRate)}`);
  if (s.delay) L.push(`- 보고 지연 P95: 성공 ${secs(s.delay.okP95)}, 실패 ${secs(s.delay.failP95)}; ${s.delay.wait}분 넘어 도착한 실패 보고 ${pct(s.delay.lateFail)} (성공 ${pct(s.delay.lateOk)}); 끊긴 차량 ${s.delay.silent}/${s.delay.tracked}대`);
  if (s.sim) for (const r of s.sim.rows) L.push(`- 시뮬레이션 대기 ${r.wait}분: 불량 승격 ${pct(r.badPromote, 2)} (편향 제거 ${pct(r.fairPromote, 2)}), 정상 오중단 ${pct(r.goodHalt)}`);
  const text = L.join('\n');
  try { await navigator.clipboard.writeText(text); status('요약을 복사했습니다.'); }
  catch { status('복사가 막혀 있습니다. 아래 상자에서 직접 복사하세요.'); const t = document.createElement('textarea'); t.value = text; t.rows = 8; t.style.width = '100%'; $('status').after(t); t.select(); }
});
}
