export interface Agent {
  name: string;
  title: string;
  division?: string;
  pole?: string;
  state?: string;
  mission?: string;
  model?: string;
  verified?: number;
  pending?: number;
  blocked?: number;
  decisions?: number;
  done?: number;
  success_rate?: number | null;
  cost_month?: number;
  current?: { title: string } | null;
  granted_tools?: string[];
}

// Les données JSON ne sont jamais considérées comme typées sans contrôle.
export function isAgent(value: unknown): value is Agent {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) return false;
  const row = value as Record<string, unknown>;
  if (typeof row.name !== 'string' || typeof row.title !== 'string') return false;
  for (const key of ['division', 'pole', 'state', 'mission', 'model']) {
    if (row[key] !== undefined && typeof row[key] !== 'string') return false;
  }
  for (const key of ['pending', 'blocked', 'decisions', 'done']) {
    const n = row[key];
    if (n !== undefined && (typeof n !== 'number' || !Number.isSafeInteger(n) || n < 0)) return false;
  }
  for (const key of ['verified', 'cost_month', 'success_rate']) {
    const field = row[key];
    if (field === undefined || (key === 'success_rate' && field === null)) continue;
    if (typeof field !== 'number' || !Number.isFinite(field)) return false;
  }
  if (row.granted_tools !== undefined && (!Array.isArray(row.granted_tools) ||
      !row.granted_tools.every(tool => typeof tool === 'string'))) return false;
  if (row.current !== undefined && row.current !== null &&
      (typeof row.current !== 'object' || Array.isArray(row.current) ||
       typeof (row.current as Record<string, unknown>).title !== 'string')) return false;
  return true;
}
