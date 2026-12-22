import { Component, computed, inject, signal } from '@angular/core';
import { MetricsGridComponent } from './components/metrics-grid/metrics-grid.component';
import { SystemHealthIndicatorComponent } from './components/system-health-indicator/system-health-indicator.component';
import { ChargerMonitoringTableComponent } from './components/charger-monitoring-table/charger-monitoring-table.component';
import { RecentAlertsPanelComponent } from './components/recent-alerts-panel/recent-alerts-panel.component';
import { StatusTrendChartComponent } from './components/status-trend-chart/status-trend-chart.component';
import { OverviewMockService } from './data/overview-mock.service';
import { DashboardOverviewData, ViewState } from '../../shared/models/dashboard.models';

@Component({
  selector: 'app-overview-page',
  standalone: true,
  imports: [
    MetricsGridComponent,
    SystemHealthIndicatorComponent,
    ChargerMonitoringTableComponent,
    RecentAlertsPanelComponent,
    StatusTrendChartComponent
  ],
  templateUrl: './overview-page.component.html',
  styleUrl: './overview-page.component.scss'
})
export class OverviewPageComponent {
  private readonly mockService = inject(OverviewMockService);

  readonly state = signal<ViewState>('loading');
  readonly data = signal<DashboardOverviewData | null>(null);

  readonly metrics = computed(() => this.data()?.metrics ?? []);
  readonly chargers = computed(() => this.data()?.chargers ?? []);
  readonly alerts = computed(() => this.data()?.alerts ?? []);
  readonly trend = computed(() => this.data()?.trend ?? []);
  readonly healthScore = computed(() => this.data()?.systemHealthScore ?? 0);
  readonly systemUptime = computed(() => this.data()?.systemUptime ?? '0%');
  readonly recoverySuccessRate = computed(() => this.data()?.recoverySuccessRate ?? '0%');

  constructor() {
    this.bootstrapOverview();
  }

  private bootstrapOverview(): void {
    setTimeout(() => {
      const payload = this.mockService.getOverviewData();
      if (!payload.metrics.length) {
        this.state.set('empty');
        return;
      }
      this.data.set(payload);
      this.state.set('ready');
    }, 850);
  }
}
