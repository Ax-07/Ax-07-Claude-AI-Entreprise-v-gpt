import { create } from 'zustand';

export type AgentView = 'cards' | 'table';
type UIState = {
  sidebarOpen: boolean;
  agentsView: AgentView;
  toggleSidebar: () => void;
  setAgentsView: (view: AgentView) => void;
};

// Exclusivement l'état d'interface. Ni données API, ni identifiants, ni persist.
export const useUIStore = create<UIState>()(set => ({
  sidebarOpen: true,
  agentsView: 'cards',
  toggleSidebar: () => set(state => ({ sidebarOpen: !state.sidebarOpen })),
  setAgentsView: agentsView => set({ agentsView }),
}));
