import { create } from 'zustand';
import { persist, createJSONStorage, type StateStorage } from 'zustand/middleware';
import { navigation, type NavigationGroup } from '../components/layout/navigation.ts';

export type AgentView = 'cards' | 'table';
type Preferences = {
  sidebarOpen: boolean;
  compact: boolean;
  quiet: boolean;
  agentsView: AgentView;
  foldedGroups: NavigationGroup[];
};
type UIState = Preferences & {
  toggleSidebar: () => void;
  setCompact: (compact: boolean) => void;
  setQuiet: (quiet: boolean) => void;
  resetPreferences: () => void;
  setAgentsView: (view: AgentView) => void;
  toggleGroup: (group: NavigationGroup) => void;
};

const defaults: Preferences = { sidebarOpen: true, agentsView: 'cards', foldedGroups: [], compact: false, quiet: false };
const allowedGroups = new Set<string>(navigation.map(group => group.id));
export function readPreferences(value: unknown): Preferences {
  if (!value || typeof value !== 'object') return { ...defaults, foldedGroups: [] };
  const raw = value as Record<string, unknown>;
  return {
    compact: raw.compact === true,
    quiet: raw.quiet === true,
    sidebarOpen: typeof raw.sidebarOpen === 'boolean' ? raw.sidebarOpen : defaults.sidebarOpen,
    agentsView: raw.agentsView === 'table' ? 'table' : 'cards',
    foldedGroups: Array.isArray(raw.foldedGroups)
      ? [...new Set(raw.foldedGroups.filter((key): key is NavigationGroup => typeof key === 'string' && allowedGroups.has(key)))]
      : [],
  };
}

// Une indisponibilité de localStorage ne doit pas rendre le cockpit inutilisable.
const safeStorage: StateStorage = {
  getItem: key => { try { return globalThis.localStorage.getItem(key); } catch { return null; } },
  setItem: (key, value) => { try { globalThis.localStorage.setItem(key, value); } catch { /* préférence facultative */ } },
  removeItem: key => { try { globalThis.localStorage.removeItem(key); } catch { /* idem */ } },
};

export function createUIStore(storage: StateStorage = safeStorage) {
  return create<UIState>()(persist(
    set => ({
      ...defaults, foldedGroups: [],
      setCompact: compact => set({ compact }),
      setQuiet: quiet => set({ quiet }),
      resetPreferences: () => set({ ...defaults, foldedGroups: [] }),
      toggleSidebar: () => set(state => ({ sidebarOpen: !state.sidebarOpen })),
      setAgentsView: agentsView => set({ agentsView }),
      toggleGroup: group => set(state => ({
        foldedGroups: state.foldedGroups.includes(group)
          ? state.foldedGroups.filter(key => key !== group)
          : [...state.foldedGroups, group],
      })),
    }),
    {
      name: 'command-hq-react-ui-v1',
      version: 1,
      storage: createJSONStorage(() => storage),
      partialize: ({ sidebarOpen, agentsView, foldedGroups, compact, quiet }) => ({ sidebarOpen, agentsView, foldedGroups, compact, quiet }),
      merge: (saved, current) => ({ ...current, ...readPreferences(saved) }),
    }
  ));
}

export const useUIStore = createUIStore();
