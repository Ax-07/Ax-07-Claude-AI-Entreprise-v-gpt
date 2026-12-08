import type { ReactNode } from 'react';
import { PanelLeftIcon } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { useUIStore } from '@/stores/ui.store';

export function AppShell({ children }: { children: ReactNode }) {
  const open = useUIStore(state => state.sidebarOpen);
  const toggle = useUIStore(state => state.toggleSidebar);
  return (
    <div className="mx-auto max-w-[1680px] p-4 md:p-6">
      <a className="sr-only focus:not-sr-only focus:absolute focus:z-10 focus:bg-card focus:p-3" href="#main">Aller au contenu</a>
      <header className="mb-4 flex items-center gap-3">
        <Button type="button" variant="outline" size="icon" aria-expanded={open} aria-controls="app-navigation"
          aria-label={open ? 'Masquer la navigation' : 'Afficher la navigation'} onClick={toggle}>
          <PanelLeftIcon className="size-5" aria-hidden="true" />
        </Button>
        <strong className="text-xl tracking-tight">Command HQ</strong>
        <span className="text-xs text-muted-foreground">Aperçu React</span>
      </header>
      <div className={open ? 'grid gap-4 md:grid-cols-[15rem_minmax(0,1fr)]' : 'grid gap-4'}>
        <aside id="app-navigation" hidden={!open} className="self-start rounded-xl border border-border bg-card p-4">
          <p className="mb-3 text-xs font-medium uppercase tracking-wide text-muted-foreground">Pilotage</p>
          <nav aria-label="Navigation principale" className="grid gap-1">
            <a className="rounded-md bg-secondary px-3 py-2 font-medium" aria-current="page" href="/react-preview/index.html">Équipe IA</a>
            <a className="rounded-md px-3 py-2 hover:bg-secondary" href="/">Cockpit existant</a>
          </nav>
          <p className="mt-4 text-xs leading-relaxed text-muted-foreground">Les autres modules restent dans le cockpit actuel.</p>
        </aside>
        {children}
      </div>
    </div>
  );
}
