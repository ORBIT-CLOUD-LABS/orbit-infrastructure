// 실행: node --test tools/telemetry-insights/test
const test = require('node:test');
const assert = require('node:assert/strict');
const A = require('../analysis.js');

const ev = (vid, cid, result, fin, rec, extra = {}) => ({
  record_type: 'vehicle_event', external_id: vid, campaign_id: cid, result,
  failure_reason: result === 'FAILED' ? 'DOWNLOAD_FAILED' : '',
  finished_at: fin, recorded_at: rec, ...extra,
});

test('Athena·RDS 시각 표기를 모두 같은 시각으로 읽는다', () => {
  const a = A.parseTime('2026-12-07 05:00:00.000');
  const b = A.parseTime('2026-12-07T05:00:00.000Z');
  assert.equal(a, b);
  assert.ok(Number.isNaN(A.parseTime('')));
});

test('record_type 이 없어도 컬럼으로 이벤트·상태를 나누고 중복을 지운다', () => {
  const rows = [
    { id: '1', external_id: 'a', campaign_id: '1', result: 'SUCCEEDED', edge_id: 'edge-seoul', finished_at: '2026-12-07 01:00:00', recorded_at: '2026-12-07 01:00:05' },
    { id: '1', external_id: 'a', campaign_id: '1', result: 'SUCCEEDED', edge_id: 'edge-seoul', finished_at: '2026-12-07 01:00:00', recorded_at: '2026-12-07 01:00:05' },
    { external_id: 'a', latitude: '37.5', longitude: '127.0', assigned_edge_id: 'edge-seoul', updated_at: '2026-12-07 01:00:05' },
  ];
  const d = A.normalize(rows);
  assert.equal(d.events.length, 1);
  assert.equal(d.status.length, 1);
});

test('재시도 비용: 첫 시도 실패 후 성공은 최종 성공이지만 첫 시도 성공률에서 빠진다', () => {
  const d = A.normalize([
    ev('a', '1', 'FAILED', '2026-12-07 01:00:00', '2026-12-07 01:00:10', { id: 1 }),
    ev('a', '1', 'SUCCEEDED', '2026-12-07 01:20:00', '2026-12-07 01:20:05', { id: 2 }),
    ev('b', '1', 'SUCCEEDED', '2026-12-07 01:05:00', '2026-12-07 01:05:03', { id: 3 }),
  ]);
  const r = A.retryCost(d.events).all;
  assert.equal(r.pairs, 2);
  assert.equal(r.fasr, 0.5);
  assert.equal(r.eventual, 1);
  assert.equal(r.extra, 0.5);
  assert.equal(r.recoverP50, 20);
});

test('Edge 배정 품질: 서울에 있는데 부산으로 배정되면 불일치로 센다', () => {
  const status = A.normalize([
    { record_type: 'vehicle_status', external_id: 'a', latitude: '37.56', longitude: '126.97', assigned_edge_id: 'edge-busan', downloaded_edge_id: 'edge-daejeon', campaign_id: '1', result: 'SUCCEEDED', finished_at: '2026-12-07 01:00:00', location_updated_at: '2026-12-07 00:30:00', updated_at: '2026-12-07 01:00:00' },
    { record_type: 'vehicle_status', external_id: 'b', latitude: '35.18', longitude: '129.07', assigned_edge_id: 'edge-busan', downloaded_edge_id: 'edge-busan', campaign_id: '1', result: 'SUCCEEDED', finished_at: '2026-12-07 01:00:00', location_updated_at: '2026-12-07 00:59:30', updated_at: '2026-12-07 01:00:00' },
  ]).status;
  const e = A.edgeQuality(status);
  assert.equal(e.n, 2);
  assert.equal(e.mismatch, 1);
  assert.equal(e.fallback, 1);
  assert.ok(e.excessP50 > 250);
  assert.equal(e.ageBuckets.find(b => b.label === '15–60분').mis, 1);
});

test('Edge 배정 품질: 경도가 빈 상태 레코드가 있어도 멈추지 않고 건너뛴다', () => {
  const status = A.normalize([
    { record_type: 'vehicle_status', external_id: 'a', latitude: '37.56', longitude: '', assigned_edge_id: 'edge-seoul', downloaded_edge_id: 'edge-seoul', campaign_id: '1', result: 'SUCCEEDED', finished_at: '2026-12-07 01:00:00', updated_at: '2026-12-07 01:00:00' },
    { record_type: 'vehicle_status', external_id: 'b', latitude: '35.18', longitude: '129.07', assigned_edge_id: 'edge-busan', downloaded_edge_id: 'edge-busan', campaign_id: '1', result: 'SUCCEEDED', finished_at: '2026-12-07 01:00:00', updated_at: '2026-12-07 01:00:00' },
  ]).status;
  const e = A.edgeQuality(status);
  assert.equal(e.n, 1);
  assert.equal(e.dist.reduce((s, b) => s + b.n, 0), 1);
});

test('보고 지연: 대기 시간보다 늦게 온 실패 보고 비율을 결과별로 나눈다', () => {
  const d = A.normalize([
    ev('a', '1', 'SUCCEEDED', '2026-12-07 01:00:00', '2026-12-07 01:00:30', { id: 1 }),
    ev('b', '1', 'FAILED', '2026-12-07 01:00:00', '2026-12-07 01:20:00', { id: 2 }),
    ev('c', '1', 'FAILED', '2026-12-07 01:00:00', '2026-12-07 01:01:00', { id: 3 }),
  ]);
  const r = A.reportDelay(d.events, d.status, 10, 30);
  assert.equal(r.lateOk, 0);
  assert.equal(r.lateFail, 0.5);
});

test('Wilson 신뢰구간은 0~1 안에 있고 표본이 클수록 좁다', () => {
  const [lo1, hi1] = A.wilson(10, 50);
  const [lo2, hi2] = A.wilson(100, 500);
  assert.ok(lo1 >= 0 && hi1 <= 1);
  assert.ok(hi2 - lo2 < hi1 - lo1);
});

const emp = {
  offsets: [0, 1, 2, 3, 4, 5], gaps: [5, 10], dOk: [5, 10, 20], dFail: [5, 10, 20],
  pFail: 0.05, qRetry: 0.8, notes: [],
};
const cfg = { n: 30, horizon: 120, every: 1, maxAttempts: 3, haltOn: true, haltRate: 20, haltMin: 10, minRep: 20, minSuccess: 90, wait: 10 };

test('시뮬레이션: 모두 성공하면 대기 시간이 지난 뒤 승격한다', () => {
  const [d, t] = A.simulateOnce(A.mulberry32(1), emp, 0, 1, cfg, emp.dFail);
  assert.equal(d, 1);
  assert.ok(t >= cfg.wait);
});

test('시뮬레이션: 모두 실패하면 승격 전에 자동 중단한다', () => {
  const [d] = A.simulateOnce(A.mulberry32(1), emp, 1, 0, cfg, emp.dFail);
  assert.equal(d, 2);
});

test('시뮬레이션: 같은 시드면 결과가 같다', () => {
  const a = A.runScenario(emp, 0.3, 0.3, cfg, 500, 7, false);
  const b = A.runScenario(emp, 0.3, 0.3, cfg, 500, 7, false);
  assert.deepEqual(a, b);
});

test('시뮬레이션: 실패 보고가 늦으면 불량 릴리스 승격 확률이 오른다', () => {
  const slow = { ...emp, dFail: [600, 1200, 1800] };
  const biased = A.runScenario(slow, 0.3, 0.3, cfg, 3000, 3, false);
  const fair = A.runScenario(slow, 0.3, 0.3, cfg, 3000, 3, true);
  assert.ok(biased.promote > fair.promote);
});
