import type { PageId } from '../../components/layout/navigation.ts';

export type Period = 7 | 30;
type Budget = { day: number; day_limit: number; month: number; month_limit: number };
type Tasks = { pending: number; running: number; done: number; done_today: number; failed: number; blocked: number };
type Achievement = { name: string; desc: string; value: number; max: number };
type Objective = { text: string; tasks_total: number; tasks_done: number };
export type DashboardStatus = {
  company: string; engine: { running: boolean; last_cycle_at: string | null };
  budget: Budget; tasks: Tasks; active_agents: number; agents_total: number;
  approval_counts: Record<string, number>; nav_counts: Record<string, number>;
  verified_rate: number | null; evaluated_tasks: number; test_mode: boolean;
  stripe: boolean; real_revenue_month: number; revenue: { test_month?: number };
  orders_to_deliver: number; xp: number; level: number; level_progress: number;
  objective: Objective | null; achievements: Achievement[];
  uncertain_spend: number; backup_external_problem: string | null;
};
export type Insights = {
  days: string[]; done: number[]; cost: number[]; verified: number[];
  verified_rate: (number | null)[];
  pipeline: { stage: string; value: number; open?: 'inbox' | 'sales' }[];
  commercial: { contacted: number; answered: number; paid: number };
  schedule: { at: string; title: string; who: string }[];
};

function record(x: unknown): x is Record<string, unknown> { return typeof x === 'object' && x !== null && !Array.isArray(x); }
function number(x: unknown): x is number { return typeof x === 'number' && Number.isFinite(x); }
function count(x: unknown): x is number { return number(x) && Number.isSafeInteger(x) && x >= 0; }
function positive(x: unknown): x is number { return number(x) && x >= 0; }
function text(x: unknown): x is string { return typeof x === 'string'; }
function date(x: unknown): x is string { return text(x) && Number.isFinite(Date.parse(x)); }
function rate(x: unknown): x is number | null { return x === null || (positive(x) && x <= 100); }
function fields(x: unknown, keys: string[], check: (v: unknown) => boolean): x is Record<string, unknown> {
  return record(x) && keys.every(key => check(x[key]));
}
function counterMap(x: unknown): x is Record<string, number> { return record(x) && Object.values(x).every(count); }

// Projection des seuls champs consommés ; les informations de configuration inutiles restent ignorées.
export function parseStatus(value: unknown): DashboardStatus | null {
  if (!record(value)) return null;
  const s = value;
  if (!text(s.company) || !record(s.engine) || typeof s.engine.running !== 'boolean' ||
      !(s.engine.last_cycle_at === null || date(s.engine.last_cycle_at)) ||
      !fields(s.budget, ['day', 'day_limit', 'month', 'month_limit'], positive) ||
      !fields(s.tasks, ['pending', 'running', 'done', 'done_today', 'failed', 'blocked'], count) ||
      !fields(s, ['active_agents','agents_total','evaluated_tasks','orders_to_deliver','xp','level','level_progress','uncertain_spend'], count) ||
      !counterMap(s.approval_counts) || !counterMap(s.nav_counts) || !rate(s.verified_rate) ||
      typeof s.stripe !== 'boolean' || typeof s.test_mode !== 'boolean' || !number(s.real_revenue_month) ||
      !record(s.revenue) || !(s.revenue.test_month === undefined || count(s.revenue.test_month)) ||
      !(s.backup_external_problem === null || text(s.backup_external_problem)) ||
      !(s.objective === null || (fields(s.objective, ['tasks_total','tasks_done'], count) && text(s.objective.text))) ||
      !Array.isArray(s.achievements) || !s.achievements.every(a => fields(a, ['value','max'], count) && text(a.name) && text(a.desc))) return null;
  const valid = s as unknown as DashboardStatus;
  return {
    company: valid.company,
    engine: { running: valid.engine.running, last_cycle_at: valid.engine.last_cycle_at },
    budget: { day: valid.budget.day, day_limit: valid.budget.day_limit, month: valid.budget.month, month_limit: valid.budget.month_limit },
    tasks: { pending: valid.tasks.pending, running: valid.tasks.running, done: valid.tasks.done, done_today: valid.tasks.done_today, failed: valid.tasks.failed, blocked: valid.tasks.blocked },
    active_agents: valid.active_agents, agents_total: valid.agents_total,
    approval_counts: valid.approval_counts, nav_counts: valid.nav_counts,
    verified_rate: valid.verified_rate, evaluated_tasks: valid.evaluated_tasks, test_mode: valid.test_mode,
    stripe: valid.stripe, real_revenue_month: valid.real_revenue_month, revenue: { test_month: valid.revenue.test_month },
    orders_to_deliver: valid.orders_to_deliver, xp: valid.xp, level: valid.level, level_progress: valid.level_progress,
    objective: valid.objective && { text: valid.objective.text, tasks_total: valid.objective.tasks_total, tasks_done: valid.objective.tasks_done },
    achievements: valid.achievements.map(a => ({ name: a.name, desc: a.desc, value: a.value, max: a.max })),
    uncertain_spend: valid.uncertain_spend, backup_external_problem: valid.backup_external_problem,
  };
}
export function parseInsights(value: unknown, period: Period): Insights | null {
  if (!record(value)) return null;
  const s = value;
  if (!Array.isArray(s.days) || s.days.length !== period || !s.days.every(d => text(d) && /^\d{4}-\d{2}-\d{2}$/.test(d) && date(d))) return null;
  if (s.days.some((d, i, days) => i > 0 && d <= days[i - 1])) return null;
  const series = (x: unknown, check: (v: unknown) => boolean) => Array.isArray(x) && x.length === period && x.every(check);
  if (!series(s.done, count) || !series(s.cost, positive) || !series(s.verified, count) ||
      !series(s.verified_rate, rate) || !Array.isArray(s.pipeline) ||
      !s.pipeline.every(p => fields(p, ['value'], count) && text(p.stage) && (p.open === undefined || p.open === 'inbox' || p.open === 'sales')) ||
      !fields(s.commercial, ['contacted','answered','paid'], count) ||
      !Array.isArray(s.schedule) || !s.schedule.every(e => record(e) && date(e.at) && text(e.title) && text(e.who))) return null;
  const valid = s as unknown as Insights;
  return { days: valid.days, done: valid.done, cost: valid.cost, verified: valid.verified, verified_rate: valid.verified_rate,
    pipeline: valid.pipeline.map(p => ({ stage: p.stage, value: p.value, open: p.open })),
    commercial: { contacted: valid.commercial.contacted, answered: valid.commercial.answered, paid: valid.commercial.paid },
    schedule: valid.schedule.map(e => ({ at: e.at, title: e.title, who: e.who })) };
}
export const usd = (n: number) => n.toLocaleString('fr-FR', { style: 'currency', currency: 'USD', minimumFractionDigits: 2, maximumFractionDigits: 4 });
export const eur = (n: number) => n.toLocaleString('fr-FR', { style: 'currency', currency: 'EUR' });
export function percentage(value: number, max: number) {
  return max > 0 ? Math.max(0, Math.min(100, Math.round(100 * value / max))) : 0;
}
export function navigationCounts(s: DashboardStatus): Partial<Record<PageId, number>> {
  return { decisions: (s.approval_counts.pending ?? 0) + (s.approval_counts.uncertain ?? 0), inbox: s.nav_counts.inbox, support: s.nav_counts.support };
}
export function priorities(s: DashboardStatus) {
  const a = s.approval_counts;
  return [
    { label: 'À décider', value: a.pending ?? 0, page: 'decisions' },
    { label: 'Incidents', value: a.uncertain ?? 0, page: 'decisions' },
    { label: 'En relecture', value: a.review ?? 0, page: 'decisions' },
    { label: 'En exécution', value: a.processing ?? 0, page: 'decisions' },
    { label: 'Commandes à livrer', value: s.orders_to_deliver, page: 'sales' },
    { label: 'Tâches bloquées', value: s.tasks.blocked, page: 'missions' },
  ] as const;
}
export function systemAlerts(s: DashboardStatus): string[] {
  const alerts: string[] = [];
  if (s.test_mode) alerts.push('MODE TEST — destinataires email limités');
  if (!s.engine.running) alerts.push('Moteur : dernier cycle absent ou ancien');
  if (s.backup_external_problem) alerts.push('Copie externe des sauvegardes suspendue : ' + s.backup_external_problem);
  if (s.uncertain_spend) alerts.push('Budget API : ' + s.uncertain_spend + ' dépense(s) incertaine(s) à vérifier dans Finances');
  const b = s.budget;
  if (b.day >= b.day_limit || b.month >= b.month_limit) alerts.push('Budget API : plafond atteint');
  else if (b.day_limit > 0 && b.day / b.day_limit >= .8) alerts.push('Budget API : au moins 80 % du plafond quotidien consommé');
  return alerts;
}
// Une absence de taux vérifié doit rester une lacune, jamais un 0 % inventé.
export function chartSegments(values: (number | null)[], max: number, width = 300, height = 100): string[] {
  const result: string[] = [];
  let points: string[] = [];
  values.forEach((value, i) => {
    if (value === null) { if (points.length) result.push(points.join(' ')); points = []; return; }
    const x = 4 + i * (width - 8) / Math.max(1, values.length - 1);
    const y = height - 4 - Math.min(1, Math.max(0, value / Math.max(max, 0.00001))) * (height - 8);
    points.push(x.toFixed(2) + ',' + y.toFixed(2));
  });
  if (points.length) result.push(points.join(' '));
  return result;
}
