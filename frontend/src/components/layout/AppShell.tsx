import { useState, type ReactNode } from 'react';
import { PanelLeftIcon, MenuIcon, XIcon, ChevronDownIcon, ChevronRightIcon,
  LayoutDashboardIcon, ShieldCheckIcon, FlagIcon, TargetIcon, BotIcon, Building2Icon,
  SearchIcon, UsersIcon, ListFilterIcon, ReceiptIcon, ShoppingCartIcon, MailIcon,
  HeadsetIcon, MegaphoneIcon, ClapperboardIcon, WalletIcon, WorkflowIcon, FilesIcon,
  HistoryIcon, PlugIcon, WrenchIcon, SettingsIcon, ArrowUpRightIcon } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Sidebar, SidebarHeader, SidebarFooter, SidebarContent, SidebarGroup,
  SidebarGroupContent, SidebarMenu, SidebarMenuItem, SidebarMenuButton } from '@/components/ui/sidebar';
import { useUIStore } from '@/stores/ui.store';
import { navigation, pageHref, groupContainsPage, pageInfo, type PreviewPage, type NavigationItem } from './navigation.ts';

import { useStatus } from '@/features/dashboard/queries';
import { navigationCounts } from '@/features/dashboard/model';

const icons = {
  home: LayoutDashboardIcon, shield: ShieldCheckIcon, flag: FlagIcon, target: TargetIcon,
  bot: BotIcon, building: Building2Icon, search: SearchIcon, users: UsersIcon,
  pipeline: ListFilterIcon, receipt: ReceiptIcon, cart: ShoppingCartIcon, mail: MailIcon,
  headset: HeadsetIcon, megaphone: MegaphoneIcon, video: ClapperboardIcon, wallet: WalletIcon,
  workflow: WorkflowIcon, files: FilesIcon, history: HistoryIcon, plug: PlugIcon,
  wrench: WrenchIcon, settings: SettingsIcon,
} satisfies Record<NavigationItem['icon'], typeof BotIcon>;

export function AppShell({ children, page }: { children: ReactNode; page: PreviewPage }) {
  const status = useStatus();
  const counts = status.isError || !status.data ? {} : navigationCounts(status.data);
  const info = pageInfo(page);
  const compact = useUIStore(state => state.compact);
  const quiet = useUIStore(state => state.quiet);
  const open = useUIStore(state => state.sidebarOpen);
  const toggle = useUIStore(state => state.toggleSidebar);
  const folded = useUIStore(state => state.foldedGroups);
  const toggleGroup = useUIStore(state => state.toggleGroup);
  const [mobileOpen, setMobileOpen] = useState(false);
  return (
    <div className="hq-shell" data-compact={compact} data-quiet={quiet} data-sidebar-state={open ? 'expanded' : 'collapsed'} data-mobile-open={mobileOpen}>
      <a className="sr-only focus:not-sr-only focus:absolute focus:z-50 focus:bg-card focus:p-3" href="#main" onClick={event => { event.preventDefault(); document.getElementById("main")?.focus(); }}>Aller au contenu</a>
      <header className="hq-topbar flex min-w-0 items-center gap-3 border-b bg-background px-4 py-3">
        <Button type="button" className="hq-desktop-toggle" variant="outline" size="icon"
          aria-label={open ? 'Réduire le menu en icônes' : 'Développer le menu'}
          aria-expanded={open} aria-controls="app-navigation" onClick={toggle}>
          <PanelLeftIcon className="size-5" aria-hidden="true" />
        </Button>
        <Button type="button" className="hq-mobile-toggle" variant="outline" size="icon"
          aria-label={mobileOpen ? 'Fermer le menu' : 'Ouvrir le menu'}
          aria-expanded={mobileOpen} aria-controls="app-navigation" onClick={() => setMobileOpen(value => !value)}>
          {mobileOpen ? <XIcon className="size-5" aria-hidden="true" /> : <MenuIcon className="size-5" aria-hidden="true" />}
        </Button>
        <nav aria-label="Fil d’Ariane" className="flex min-w-0 items-center gap-2 text-sm">
          <span className="truncate text-muted-foreground">{info.group}</span>
          <ChevronRightIcon className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
          <span className="truncate font-medium" aria-current="page">{info.label}</span>
        </nav>
        <span className="ml-auto shrink-0 text-xs text-muted-foreground">Aperçu React</span>
      </header>
      <Sidebar id="app-navigation" collapsible="icon" aria-label="Menu Command HQ">
        <SidebarHeader className="hq-sidebar-brand flex-row gap-1">
          <div className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-primary text-primary-foreground">
            <BotIcon className="size-5" aria-hidden="true" />
          </div>
          <div className="hq-nav-label min-w-0"><strong className="block truncate text-sm">Command HQ</strong>
            <span className="block text-xs text-muted-foreground">Espace de travail</span></div>
        </SidebarHeader>
        <SidebarContent className="hq-sidebar-scroll">
          <nav aria-label="Navigation principale" className="grid gap-2">
            {navigation.map(group => {
              const activeGroup = groupContainsPage(group, page);
              const expanded = activeGroup || !folded.includes(group.id);
              const groupId = 'hq-nav-' + group.id;
              return <SidebarGroup key={group.id} className="gap-1">
                <button type="button" className="hq-group-toggle" aria-expanded={expanded}
                  aria-controls={groupId} disabled={activeGroup} onClick={() => toggleGroup(group.id)}>
                  <span>{group.label}</span>
                  <ChevronDownIcon className={expanded ? 'size-4' : 'size-4 -rotate-90'} aria-hidden="true" />
                </button>
                <SidebarGroupContent id={groupId} data-group-folded={!expanded}>
                  <SidebarMenu className="gap-0.5">
                    {group.items.map(item => {
                      const Icon = icons[item.icon];
                      const current = item.id === page;
                      const count = counts[item.id];
                      const label = count && count > 0 ? item.label + ' : ' + count : item.label;
                      return <SidebarMenuItem key={item.id}>
                        <SidebarMenuButton href={pageHref(item.id)} isActive={current}
                          aria-label={label} title={label} onClick={() => setMobileOpen(false)}>
                          <Icon className="size-5 shrink-0" aria-hidden="true" />
                          <span className="hq-nav-label min-w-0 flex-1 truncate">{item.label}</span>
                          {count != null && count > 0 && <span aria-hidden="true" className="hq-nav-count rounded-full bg-primary px-1.5 text-xs font-semibold text-primary-foreground tabular-nums">{count > 99 ? "99+" : count}</span>}
                        </SidebarMenuButton>
                      </SidebarMenuItem>;
                    })}
                  </SidebarMenu>
                </SidebarGroupContent>
              </SidebarGroup>;
            })}
          </nav>
        </SidebarContent>
        <SidebarFooter className="border-t border-sidebar-border p-2">
          <SidebarMenuButton href="/" title="Cockpit existant" aria-label="Cockpit existant">
            <ArrowUpRightIcon className="size-5 shrink-0" aria-hidden="true" />
            <span className="hq-nav-label truncate">Cockpit existant</span>
          </SidebarMenuButton>
        </SidebarFooter>
      </Sidebar>
      <div className="hq-main min-w-0 p-4 md:p-6">{children}</div>
    </div>
  );
}
