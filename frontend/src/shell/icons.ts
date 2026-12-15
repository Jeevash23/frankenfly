import {
  Activity,
  Bot,
  Brain,
  ClipboardCheck,
  Crosshair,
  FlaskConical,
  Hammer,
  LayoutDashboard,
  Library,
  ListChecks,
  MonitorPlay,
  Network,
  Puzzle,
  ScrollText,
  Waypoints,
  type LucideIcon,
} from 'lucide-react';
import type {RouteId} from '../route';

// One icon per page, in the sidebar and the command palette.
export const ROUTE_ICONS: Record<RouteId, LucideIcon> = {
  overview: LayoutDashboard,
  workbench: MonitorPlay,
  protocols: FlaskConical,
  openloop: Crosshair,
  library: Library,
  reports: ScrollText,
  jobs: ListChecks,
  scorecard: ClipboardCheck,
  explorer: Network,
  build: Hammer,
  circuit: Activity,
  atlas: Brain,
  connectivity: Waypoints,
  plugins: Puzzle,
  agents: Bot,
};
