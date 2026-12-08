import assert from 'node:assert/strict';
import test from 'node:test';
import { getStatus, getInsights } from '../src/api/dashboard.ts';
import { ApiError } from '../src/api/agents.ts';
import { chartSegments, parseStatus, parseInsights, priorities, systemAlerts, navigationCounts, percentage } from '../src/features/dashboard/model.ts';

const status = {
  company: 'Fixture', engine: { running: false, last_cycle_at: null },
  budget: { day: 8, day_limit: 10, month: 8, month_limit: 100 },
  tasks: { pending: 2, running: 1, done: 5, done_today: 1, failed: 1, blocked: 2 },
  active_agents: 2, agents_total: 16, approval_counts: { pending: 2, uncertain: 1 },
  nav_counts: { inbox: 3, support: 4 }, verified_rate: null, evaluated_tasks: 0,
  test_mode: true, stripe: false, real_revenue_month: -12, revenue: { test_month: 1 },
  orders_to_deliver: 0, xp: 10, level: 1, level_progress: 10, objective: null,
  achievements: [], uncertain_spend: 0, backup_external_problem: null,
  provider: 'not needed',
};
const insights = {
  days: ['2026-12-01','2026-12-02','2026-12-03','2026-12-04','2026-12-05','2026-12-06','2026-12-07'],
  done: [0,1,2,0,0,0,0], cost: [0,.03,0,0,0,0,0], verified: [0,0,1,0,0,0,0],
  verified_rate: [null,0,100,null,null,null,null],
  pipeline: [{stage:'Emails reçus',value:1,open:'inbox'}],
  commercial:{contacted:1,answered:0,paid:0}, schedule:[],
};
test('status: projection, compteurs, alertes et absence de taux', () => {
  const parsed = parseStatus(status);
  assert.ok(parsed);
  assert.equal(parsed.provider, undefined);
  assert.equal(parsed.real_revenue_month, -12);
  assert.equal(parsed.verified_rate, null);
  assert.deepEqual(navigationCounts(parsed), { decisions: 3, inbox: 3, support: 4 });
  assert.equal(priorities(parsed).find(p => p.label === 'Tâches bloquées').value, 2);
  assert.equal(systemAlerts(parsed).length, 3);
  assert.equal(percentage(15,10),100);
  assert.equal(percentage(0,0),0);
  assert.equal(parseStatus({...status, tasks: {...status.tasks, done:'5'}}),null);
});
test('insights: série réelle et lacunes distinctes des zéros', () => {
  assert.deepEqual(parseInsights(insights,7).verified_rate, insights.verified_rate);
  assert.equal(parseInsights(insights,30),null);
  assert.equal(parseInsights({...insights,cost:[1]},7),null);
  assert.equal(parseInsights({...insights,pipeline:[{stage:'bad',value:1,open:'https://example.test'}]},7),null);
  assert.equal(chartSegments([0,null,100],100).length,2);
  assert.equal(chartSegments([null,null],100).length,0);
});
test('GET status/insights même origine et erreurs de session ou contrat', async () => {
  const signal = new AbortController().signal;
  for (const [path, data, get] of [
    ['/api/status',status, options => getStatus(options)],
    ['/api/insights?days=7',insights, options => getInsights(7,options)],
  ]) {
    const response = await get({ signal, fetcher: async (url, opts) => {
      assert.equal(url,path); assert.equal(opts.method,'GET'); assert.equal(opts.credentials,'same-origin');
      assert.equal(opts.cache,'no-store'); assert.equal(opts.redirect,'error'); assert.equal(opts.signal,signal);
      assert.equal(opts.body,undefined);
      return new Response(JSON.stringify(data));
    }});
    assert.ok(response);
    await assert.rejects(get({fetcher:async()=>new Response(null,{status:401})}), e=>e instanceof ApiError && e.status===401);
    await assert.rejects(get({fetcher:async()=>new Response('{}')}), e=>e instanceof ApiError && e.status===502);
  }
});
