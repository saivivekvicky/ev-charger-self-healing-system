export type ViewState = 'loading' | 'ready' | 'empty' | 'error';

export type ChargerHealth = 'healthy' | 'warning' | 'critical' | 'recovering';

export interface DashboardMetric {
  label: string;
  value: string;
  trend: string;
  tone: ChargerHealth | 'neutral';
}

export interface ChargerRecord {
  chargerId: string;
  location: string;
  status: ChargerHealth;
  lastHeartbeat: string;
  powerKw: number;
}

export interface ChargerAlert {
  id: string;
  chargerId: string;
  severity: 'warning' | 'critical';
  message: string;
  timestamp: string;
}

export interface TrendPoint {
  time: string;
  healthy: number;
  warning: number;
  critical: number;
}

export interface DashboardOverviewData {
  metrics: DashboardMetric[];
  chargers: ChargerRecord[];
  alerts: ChargerAlert[];
  trend: TrendPoint[];
  systemHealthScore: number;
  systemUptime: string;
  recoverySuccessRate: string;
}
