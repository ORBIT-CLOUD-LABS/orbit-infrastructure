// ORBIT 텔레메트리 분석 — 순수 함수만 둔다 (브라우저·Node 공용)
const EDGES_DEFAULT = [
  { id: 'edge-seoul', lat: 37.5665, lon: 126.9780 },
  { id: 'edge-daejeon', lat: 36.3504, lon: 127.3845 },
  { id: 'edge-busan', lat: 35.1796, lon: 129.0756 },
];

function parseTime(s) {
  if (s === undefined || s === null) return NaN;
  let t = String(s).trim();
  if (!t) return NaN;
  t = t.replace(' ', 'T');
  if (!/[zZ]$|[+-]\d\d:?\d\d$/.test(t)) t += 'Z';
  return Date.parse(t);
}

function num(v) {
  if (v === undefined || v === null || v === '') return NaN;
  return Number(v);
}

function haversineKm(lat1, lon1, lat2, lon2) {
  const r = Math.PI / 180;
  const a = Math.sin((lat2 - lat1) * r / 2) ** 2 +
    Math.cos(lat1 * r) * Math.cos(lat2 * r) * Math.sin((lon2 - lon1) * r / 2) ** 2;
  return 2 * 6371 * Math.asin(Math.min(1, Math.sqrt(a)));
}

function quantile(sorted, q) {
  if (!sorted.length) return NaN;
  const pos = (sorted.length - 1) * q;
  const lo = Math.floor(pos), hi = Math.ceil(pos);
  return sorted[lo] + (sorted[hi] - sorted[lo]) * (pos - lo);
}

function wilson(k, n, z = 1.96) {
  if (!n) return [NaN, NaN];
  const p = k / n, z2 = z * z;
  const c = (p + z2 / (2 * n)) / (1 + z2 / n);
  const h = z * Math.sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / (1 + z2 / n);
  return [Math.max(0, c - h), Math.min(1, c + h)];
}

// 컬럼 이름을 소문자·공백 제거로 맞추고 레코드 종류를 정한다
function normalize(rows) {
  const status = [], events = [];
  const seenEv = new Set(), seenSt = new Set();
  for (const raw of rows) {
    const r = {};
    for (const k in raw) r[String(k).trim().toLowerCase()] = typeof raw[k] === 'string' ? raw[k].trim() : raw[k];
    let type = r.record_type;
    if (!type) {
      if ('recorded_at' in r && 'edge_id' in r) type = 'vehicle_event';
      else if ('latitude' in r || 'assigned_edge_id' in r || 'last_seen_at' in r) type = 'vehicle_status';
    }
    if (type === 'vehicle_event') {
      const key = r.id ? 'i' + r.id : [r.external_id, r.campaign_id, r.finished_at].join('|');
      if (seenEv.has(key)) continue;
      seenEv.add(key);
      events.push({
        vid: r.external_id || r.vehicle_id, cid: r.campaign_id, result: r.result,
        reason: r.failure_reason || '', edge: r.edge_id || '', region: r.region || '',
        factory: r.factory || '', model: r.model || '',
        fin: parseTime(r.finished_at), rec: parseTime(r.recorded_at),
      });
    } else if (type === 'vehicle_status') {
      const key = [r.external_id, r.updated_at].join('|');
      if (seenSt.has(key)) continue;
      seenSt.add(key);
      status.push({
        vid: r.external_id, cid: r.campaign_id, result: r.result || '', reason: r.failure_reason || '',
        lat: num(r.latitude), lon: num(r.longitude), locAt: parseTime(r.location_updated_at),
        assigned: r.assigned_edge_id || '', downloaded: r.downloaded_edge_id || '',
        region: r.region || '', zone: r.region_zone || '', factory: r.factory || '', model: r.model || '',
        seen: parseTime(r.last_seen_at), fin: parseTime(r.finished_at), upd: parseTime(r.updated_at),
      });
    }
  }
  return { status, events };
}

function overview({ status, events }) {
  const times = [];
  for (const e of events) if (!isNaN(e.fin)) times.push(e.fin);
  for (const s of status) if (!isNaN(s.upd)) times.push(s.upd);
  times.sort((a, b) => a - b);
  return {
    events: events.length, status: status.length,
    vehicles: new Set([...events.map(e => e.vid), ...status.map(s => s.vid)]).size,
    campaigns: new Set(events.map(e => e.cid).filter(Boolean)).size,
    from: times[0], to: times[times.length - 1],
  };
}

// 차량×캠페인 단위로 시도 이력을 묶는다
function attemptGroups(events) {
  const g = new Map();
  for (const e of events) {
    if (!e.vid || !e.cid || isNaN(e.fin)) continue;
    const k = e.vid + '|' + e.cid;
    if (!g.has(k)) g.set(k, []);
    g.get(k).push(e);
  }
  const out = [];
  for (const [k, list] of g) {
    list.sort((a, b) => a.fin - b.fin);
    const si = list.findIndex(e => e.result === 'SUCCEEDED');
    out.push({
      vid: list[0].vid, cid: list[0].cid, n: list.length,
      first: list[0].result, success: si >= 0, toSuccess: si >= 0 ? si + 1 : null,
      firstAt: list[0].fin, successAt: si >= 0 ? list[si].fin : null, lastAt: list[list.length - 1].fin,
      recoverMin: si > 0 ? (list[si].fin - list[0].fin) / 60000 : null,
    });
  }
  return out;
}

// 지표 1. 재시도 비용: 최종 결과가 가리는 시도 수
function retryCost(events) {
  const groups = attemptGroups(events);
  const summarize = gs => {
    const n = gs.length;
    const attempts = gs.reduce((s, x) => s + x.n, 0);
    const firstOk = gs.filter(x => x.first === 'SUCCEEDED').length;
    const firstFail = gs.filter(x => x.first === 'FAILED');
    const recovered = firstFail.filter(x => x.success);
    const rec = recovered.map(x => x.recoverMin).sort((a, b) => a - b);
    return {
      pairs: n, attempts,
      fasr: n ? firstOk / n : NaN,
      eventual: n ? gs.filter(x => x.success).length / n : NaN,
      recoveredShare: firstFail.length ? recovered.length / firstFail.length : NaN,
      stuck: gs.filter(x => !x.success).length,
      extra: n ? (attempts - n) / n : NaN,
      recoverP50: quantile(rec, 0.5), recoverP90: quantile(rec, 0.9),
    };
  };
  const hist = [0, 0, 0, 0, 0];
  for (const x of groups) hist[Math.min(x.n, 5) - 1]++;
  const byCampaign = {};
  for (const x of groups) (byCampaign[x.cid] ||= []).push(x);
  return {
    all: summarize(groups), hist,
    campaigns: Object.entries(byCampaign).map(([cid, gs]) => ({ cid, ...summarize(gs) }))
      .sort((a, b) => b.pairs - a.pairs),
  };
}



// 지표 2. Edge 배정 품질: 서버가 고른 Edge와 실제 가장 가까운 Edge의 차이, 위치 신선도의 영향
function edgeQuality(status, edges = EDGES_DEFAULT) {
  const byId = Object.fromEntries(edges.map(e => [e.id, e]));
  const rows = status.filter(s => !isNaN(s.lat) && !isNaN(s.lon) && s.assigned && byId[s.assigned]);
  const excess = [], ageBuckets = [
    { label: '1분 미만', max: 1 }, { label: '1–5분', max: 5 }, { label: '5–15분', max: 15 },
    { label: '15–60분', max: 60 }, { label: '60분 이상', max: Infinity },
  ].map(b => ({ ...b, n: 0, mis: 0 }));
  let mismatch = 0;
  for (const s of rows) {
    let best = null, bestD = Infinity;
    for (const e of edges) { const d = haversineKm(s.lat, s.lon, e.lat, e.lon); if (d < bestD) { bestD = d; best = e.id; } }
    const da = haversineKm(s.lat, s.lon, byId[s.assigned].lat, byId[s.assigned].lon);
    const mis = best !== s.assigned;
    if (mis) { mismatch++; excess.push(da - bestD); }
    if (!isNaN(s.locAt) && !isNaN(s.upd)) {
      const age = Math.max(0, (s.upd - s.locAt) / 60000);
      const b = ageBuckets.find(b => age < b.max);
      b.n++; if (mis) b.mis++;
    }
  }
  excess.sort((a, b) => a - b);

  // 배정 Edge와 실제로 받은 Edge가 다른 비율 = 예비 Edge로 넘어간 비율
  const pairs = new Map(); let both = 0, fallback = 0;
  const seen = new Set();
  for (const s of status) {
    if (!s.assigned || !s.downloaded) continue;
    const k = [s.vid, s.cid, s.fin].join('|');
    if (seen.has(k)) continue;
    seen.add(k); both++;
    if (s.assigned !== s.downloaded) fallback++;
    const pk = s.assigned + ' → ' + s.downloaded;
    pairs.set(pk, (pairs.get(pk) || 0) + 1);
  }

  // 받은 Edge까지 거리별 실패율 (결과 보고 시점의 위치 기준)
  const dist = [{ label: '0–50km', max: 50 }, { label: '50–100km', max: 100 }, { label: '100–200km', max: 200 }, { label: '200km 이상', max: Infinity }]
    .map(b => ({ ...b, n: 0, f: 0 }));
  const seen2 = new Set();
  for (const s of status) {
    if (!s.result || !s.downloaded || !byId[s.downloaded] || isNaN(s.lat) || isNaN(s.lon)) continue;
    const k = [s.vid, s.cid, s.fin].join('|');
    if (seen2.has(k)) continue;
    seen2.add(k);
    const d = haversineKm(s.lat, s.lon, byId[s.downloaded].lat, byId[s.downloaded].lon);
    const b = dist.find(b => d < b.max);
    b.n++; if (s.result === 'FAILED') b.f++;
  }
  return {
    n: rows.length, mismatch, mismatchRate: rows.length ? mismatch / rows.length : NaN,
    excessP50: quantile(excess, 0.5), excessP90: quantile(excess, 0.9), excessMax: excess[excess.length - 1],
    ageBuckets, both, fallback, fallbackRate: both ? fallback / both : NaN,
    pairs: [...pairs].sort((a, b) => b[1] - a[1]), dist,
  };
}

// 지표 3. 보고 지연: 차량이 업데이트를 끝낸 뒤 서버에 기록되기까지
function reportDelay(events, status, waitMin = 10, silentMin = 30) {
  const d = { all: [], SUCCEEDED: [], FAILED: [] };
  for (const e of events) {
    if (isNaN(e.fin) || isNaN(e.rec)) continue;
    const sec = Math.max(0, (e.rec - e.fin) / 1000);
    d.all.push(sec);
    if (d[e.result]) d[e.result].push(sec);
  }
  for (const k in d) d[k].sort((a, b) => a - b);
  const q = a => ({ n: a.length, p50: quantile(a, 0.5), p90: quantile(a, 0.9), p95: quantile(a, 0.95), p99: quantile(a, 0.99), max: a[a.length - 1] });
  const late = a => a.length ? a.filter(x => x > waitMin * 60).length / a.length : NaN;
  const bins = [10, 30, 60, 300, 600, 1800, Infinity];
  const labels = ['10초 미만', '10–30초', '30초–1분', '1–5분', '5–10분', '10–30분', '30분 이상'];
  const hist = labels.map(l => ({ label: l, n: 0 }));
  for (const x of d.all) hist[bins.findIndex(b => x < b)].n++;

  // 마지막 체크인이 오래된 차량
  const last = new Map();
  let ref = -Infinity;
  for (const s of status) {
    if (isNaN(s.seen)) continue;
    ref = Math.max(ref, s.seen);
    const p = last.get(s.vid);
    if (!p || s.seen > p.seen) last.set(s.vid, s);
  }
  const silent = [...last.values()].filter(s => (ref - s.seen) / 60000 > silentMin);
  const silentBy = {};
  for (const s of silent) { const k = s.zone || s.region || '(없음)'; silentBy[k] = (silentBy[k] || 0) + 1; }
  return {
    all: q(d.all), ok: q(d.SUCCEEDED), fail: q(d.FAILED),
    lateAll: late(d.all), lateOk: late(d.SUCCEEDED), lateFail: late(d.FAILED), hist,
    tracked: last.size, silent: silent.length, silentBy: Object.entries(silentBy).sort((a, b) => b[1] - a[1]),
  };
}


// 지표 4. 카나리 자동 판정 몬테카를로: 서버 규칙(RolloutAutoJudgeService)을 그대로 옮겨 반복 실행
function mulberry32(a) {
  return function () {
    a |= 0; a = a + 0x6D2B79F5 | 0;
    let t = Math.imul(a ^ a >>> 15, 1 | a);
    t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t;
    return ((t ^ t >>> 14) >>> 0) / 4294967296;
  };
}

// 업로드한 데이터에서 시뮬레이션 입력 분포를 뽑는다. 부족하면 기본값을 쓰고 그 사실을 남긴다
function empirical(events) {
  const groups = attemptGroups(events);
  const t0 = {};
  for (const g of groups) t0[g.cid] = Math.min(t0[g.cid] ?? Infinity, g.firstAt);
  const offsets = groups.map(g => (g.firstAt - t0[g.cid]) / 60000).filter(x => x >= 0);
  const byKey = new Map();
  for (const e of events) {
    if (!e.vid || !e.cid || isNaN(e.fin)) continue;
    const k = e.vid + '|' + e.cid;
    if (!byKey.has(k)) byKey.set(k, []);
    byKey.get(k).push(e);
  }
  const gaps = [];
  let retries = 0, retryOk = 0;
  for (const list of byKey.values()) {
    list.sort((a, b) => a.fin - b.fin);
    for (let i = 1; i < list.length; i++) {
      gaps.push((list[i].fin - list[i - 1].fin) / 60000);
      if (list[i - 1].result === 'FAILED') { retries++; if (list[i].result === 'SUCCEEDED') retryOk++; }
    }
  }
  const dOk = [], dFail = [];
  for (const e of events) {
    if (isNaN(e.fin) || isNaN(e.rec)) continue;
    const sec = Math.max(0, (e.rec - e.fin) / 1000);
    (e.result === 'FAILED' ? dFail : dOk).push(sec);
  }
  const firstFail = groups.length ? groups.filter(g => g.first === 'FAILED').length / groups.length : NaN;
  const notes = [];
  const use = (arr, fb, name) => { if (arr.length >= 20) return arr; notes.push(name); return fb; };
  return {
    offsets: use(offsets, [...Array(60)].map((_, i) => i * 1.5), '첫 시도 시각'),
    gaps: use(gaps, [5, 10, 15, 20, 30, 45], '재시도 간격'),
    dOk: use(dOk, [3, 5, 10, 20, 40, 60], '성공 보고 지연'),
    dFail: use(dFail, dOk.length >= 20 ? dOk : [3, 5, 10, 20, 40, 60], '실패 보고 지연'),
    pFail: isNaN(firstFail) ? 0.05 : firstFail,
    qRetry: retries >= 10 ? retryOk / retries : 0.7,
    n: { groups: groups.length, ok: dOk.length, fail: dFail.length, retries },
    notes,
  };
}

function simulateOnce(rnd, emp, p, q, cfg, dFail) {
  const pick = a => a[Math.floor(rnd() * a.length)];
  const ev = [];
  for (let v = 0; v < cfg.n; v++) {
    let a = pick(emp.offsets);
    let ok = rnd() >= p;
    ev.push([a + pick(ok ? emp.dOk : dFail) / 60, v, ok]);
    for (let k = 1; !ok && k < cfg.maxAttempts; k++) {
      a += pick(emp.gaps);
      ok = rnd() < q;
      ev.push([a + pick(ok ? emp.dOk : dFail) / 60, v, ok]);
    }
  }
  ev.sort((x, y) => x[0] - y[0]);
  const st = new Uint8Array(cfg.n);
  let rep = 0, fail = 0, i = 0;
  for (let m = cfg.every; m <= cfg.horizon; m += cfg.every) {
    while (i < ev.length && ev[i][0] <= m) {
      const [, v, ok] = ev[i++];
      if (st[v] === 0) rep++;
      if (st[v] === 2) fail--;
      st[v] = ok ? 1 : 2;
      if (!ok) fail++;
    }
    if (cfg.haltOn && rep >= cfg.haltMin && fail * 100 > cfg.haltRate * rep) return [2, m];
    if (m >= cfg.wait && rep >= cfg.minRep && (rep - fail) * 100 >= cfg.minSuccess * rep) return [1, m];
  }
  return [0, cfg.horizon];
}

function runScenario(emp, p, q, cfg, runs, seed, fairDelay) {
  const rnd = mulberry32(seed);
  const dFail = fairDelay ? emp.dOk : emp.dFail;
  let promote = 0, halt = 0;
  const times = [];
  for (let r = 0; r < runs; r++) {
    const [d, t] = simulateOnce(rnd, emp, p, q, cfg, dFail);
    if (d === 1) promote++; else if (d === 2) halt++;
    if (d) times.push(t);
  }
  times.sort((a, b) => a - b);
  return {
    runs, promote: promote / runs, halt: halt / runs, stay: (runs - promote - halt) / runs,
    promoteCI: wilson(promote, runs), haltCI: wilson(halt, runs), tMed: quantile(times, 0.5),
  };
}

// 대기 시간별로 정상 릴리스·불량 릴리스·(불량 + 지연 편향 제거) 세 경우를 runs 번씩 돌린다
function canarySweep(emp, opt, onProgress) {
  const waits = opt.waits;
  const cfg0 = {
    n: opt.n, horizon: opt.horizon, every: 1, maxAttempts: 3,
    haltOn: opt.haltOn, haltRate: opt.haltRate, haltMin: opt.haltMin,
    minRep: opt.minRep, minSuccess: opt.minSuccess,
  };
  const out = [];
  const total = waits.length * 3;
  let done = 0;
  for (const w of waits) {
    const cfg = { ...cfg0, wait: w };
    const good = runScenario(emp, opt.pGood, emp.qRetry, cfg, opt.runs, 11 + w, false); onProgress && onProgress(++done / total);
    const bad = runScenario(emp, opt.pBad, opt.qBad, cfg, opt.runs, 23 + w, false); onProgress && onProgress(++done / total);
    const fair = runScenario(emp, opt.pBad, opt.qBad, cfg, opt.runs, 23 + w, true); onProgress && onProgress(++done / total);
    out.push({ wait: w, good, bad, fair });
  }
  return out;
}

// 예시 데이터: 실제 데이터가 없을 때 화면을 확인하는 용도
function sampleRows(seed = 7) {
  let x = seed;
  const rnd = () => (x = (x * 1103515245 + 12345) % 2147483648) / 2147483648;
  const pick = a => a[Math.floor(rnd() * a.length)];
  const factories = ['ULSAN', 'ASAN', 'HWASEONG', 'GWANGJU'];
  const regions = ['KR-SEOUL', 'KR-GYEONGGI', 'KR-CHUNGCHEONG', 'KR-YEONGNAM', 'KR-HONAM'];
  const models = ['ORBIT-S', 'ORBIT-X'];
  const rows = [];
  const base = Date.parse('2026-12-07T01:00:00Z');
  const fmt = t => new Date(t).toISOString().replace('T', ' ').replace('Z', '');
  let id = 1;
  for (let v = 0; v < 420; v++) {
    const vid = 'veh-' + String(v).padStart(4, '0');
    const factory = pick(factories), region = pick(regions), model = pick(models);
    const lat = 34.8 + rnd() * 3, lon = 126.6 + rnd() * 2.6;
    for (const cid of ['101', '102']) {
      if (cid === '102' && rnd() < 0.35) continue;
      let t = base + (cid === '102' ? 6 : 0) * 3600e3 + rnd() * 90 * 60e3;
      const pf = (factory === 'HWASEONG' ? 0.33 : 0.09) + (lon > 128.6 ? 0.06 : 0);
      let done = false;
      for (let a = 0; a < 5 && !done; a++) {
        const fail = rnd() < pf * (a ? 0.7 : 1);
        const edge = lat > 37 ? 'edge-seoul' : lon > 128.4 ? 'edge-busan' : 'edge-daejeon';
        const delay = fail ? 20 + rnd() ** 3 * 2400 : 2 + rnd() ** 3 * 400;
        rows.push({
          record_type: 'vehicle_event', id: id++, external_id: vid, model, factory, region, campaign_id: cid,
          result: fail ? 'FAILED' : 'SUCCEEDED', failure_reason: fail ? pick(['DOWNLOAD_FAILED', 'DOWNLOAD_FAILED', 'HASH_MISMATCH', 'INSTALL_FAILED']) : '',
          edge_id: edge, finished_at: fmt(t), recorded_at: fmt(t + delay * 1000),
        });
        const locAge = rnd() ** 2 * 50;
        const drift = locAge * 1.5 / 111;
        const assignedLat = lat - drift, assignedLon = lon - drift;
        const near = EDGES_DEFAULT.map(e => [e.id, haversineKm(assignedLat, assignedLon, e.lat, e.lon)]).sort((a, b) => a[1] - b[1])[0][0];
        rows.push({
          record_type: 'vehicle_status', external_id: vid, model, factory, region, campaign_id: cid,
          result: fail ? 'FAILED' : 'SUCCEEDED', latitude: lat.toFixed(6), longitude: lon.toFixed(6),
          location_updated_at: fmt(t - locAge * 60e3), assigned_edge_id: near,
          downloaded_edge_id: rnd() < 0.06 ? pick(EDGES_DEFAULT).id : near,
          last_seen_at: fmt(t + (rnd() < 0.05 ? -50 * 60e3 : 0)), finished_at: fmt(t), updated_at: fmt(t + delay * 1000),
        });
        done = !fail;
        t += (5 + rnd() * 40) * 60e3;
      }
    }
    const end = base + 12 * 3600e3;
    const quiet = rnd() < 0.04;
    rows.push({
      record_type: 'vehicle_status', external_id: vid, model, factory, region,
      latitude: lat.toFixed(6), longitude: lon.toFixed(6),
      last_seen_at: fmt(end - (quiet ? (60 + rnd() * 180) * 60e3 : rnd() * 5 * 60e3)),
      updated_at: fmt(end - (quiet ? 4 * 3600e3 : rnd() * 5 * 60e3)),
    });
  }
  return rows;
}

if (typeof module !== 'undefined') module.exports = {
  EDGES_DEFAULT, parseTime, haversineKm, quantile, wilson, normalize, overview,
  retryCost, edgeQuality, reportDelay, sampleRows,
  mulberry32, empirical, simulateOnce, runScenario, canarySweep,
};
