import { Injectable } from '@angular/core';
import { DashboardOverviewData } from '../../../shared/models/dashboard.models';

@Injectable({ providedIn: 'root' })
export class OverviewMockService {
  getOverviewData(): DashboardOverviewData {
    return {
      metrics: [
        { label: 'Total Chargers', value: '240', trend: '+12 this month', tone: 'neutral' },
        { label: 'Online Chargers', value: '226', trend: '94.1% availability', tone: 'healthy' },
        { label: 'Faulty Chargers', value: '8', trend: '-2 vs yesterday', tone: 'critical' },
        { label: 'Recovering Chargers', value: '6', trend: 'AI workflows active', tone: 'recovering' },
        { label: 'System Uptime', value: '99.94%', trend: 'Last 30 days', tone: 'healthy' },
        { label: 'Recovery Success Rate', value: '92.8%', trend: '+1.4% this week', tone: 'healthy' }
      ],
      chargers: [
        { chargerId: 'EV-CH-014', location: 'Bengaluru Hub A', status: 'healthy', lastHeartbeat: '10 sec ago', powerKw: 58 },
        { chargerId: 'EV-CH-032', location: 'Chennai Port Zone', status: 'warning', lastHeartbeat: '35 sec ago', powerKw: 41 },
        { chargerId: 'EV-CH-045', location: 'Hyderabad DC East', status: 'critical', lastHeartbeat: '2 min ago', powerKw: 0 },
        { chargerId: 'EV-CH-078', location: 'Pune Transit Yard', status: 'recovering', lastHeartbeat: '22 sec ago', powerKw: 27 },
        { chargerId: 'EV-CH-083', location: 'Mumbai Central', status: 'healthy', lastHeartbeat: '12 sec ago', powerKw: 62 }
      ],
      alerts: [
        {
          id: 'ALT-9001',
          chargerId: 'EV-CH-045',
          severity: 'critical',
          message: 'Output relay anomaly detected. Auto-recovery sequence started.',
          timestamp: '2 min ago'
        },
        {
          id: 'ALT-9002',
          chargerId: 'EV-CH-032',
          severity: 'warning',
          message: 'Thermal threshold nearing limit during peak load.',
          timestamp: '7 min ago'
        },
        {
          id: 'ALT-9003',
          chargerId: 'EV-CH-078',
          severity: 'warning',
          message: 'Firmware patch rollback completed by AI orchestrator.',
          timestamp: '14 min ago'
        }
      ],
      trend: [
        { time: '06:00', healthy: 214, warning: 8, critical: 5 },
        { time: '08:00', healthy: 218, warning: 6, critical: 4 },
        { time: '10:00', healthy: 221, warning: 7, critical: 3 },
        { time: '12:00', healthy: 224, warning: 5, critical: 4 },
        { time: '14:00', healthy: 226, warning: 4, critical: 3 },
        { time: '16:00', healthy: 226, warning: 6, critical: 2 }
      ],
      systemHealthScore: 93,
      systemUptime: '99.94%',
      recoverySuccessRate: '92.8%'
    };
  }
}
