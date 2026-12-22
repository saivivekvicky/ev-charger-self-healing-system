import { Component, computed, input } from '@angular/core';
import { MatCardModule } from '@angular/material/card';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { NgxEchartsDirective } from 'ngx-echarts';
import { EChartsOption } from 'echarts';
import { TrendPoint, ViewState } from '../../../../shared/models/dashboard.models';

@Component({
  selector: 'app-status-trend-chart',
  standalone: true,
  imports: [MatCardModule, MatProgressSpinnerModule, NgxEchartsDirective],
  templateUrl: './status-trend-chart.component.html',
  styleUrl: './status-trend-chart.component.scss'
})
export class StatusTrendChartComponent {
  trend = input<TrendPoint[]>([]);
  state = input<ViewState>('loading');

  readonly options = computed<EChartsOption>(() => ({
    backgroundColor: 'transparent',
    tooltip: { trigger: 'axis' },
    legend: {
      textStyle: { color: '#cbd5e1' }
    },
    grid: { left: 16, right: 12, top: 28, bottom: 20, containLabel: true },
    xAxis: {
      type: 'category',
      boundaryGap: false,
      data: this.trend().map((point) => point.time),
      axisLabel: { color: '#94a3b8' },
      axisLine: { lineStyle: { color: '#334155' } }
    },
    yAxis: {
      type: 'value',
      axisLabel: { color: '#94a3b8' },
      splitLine: { lineStyle: { color: 'rgba(100, 116, 139, 0.2)' } }
    },
    series: [
      {
        name: 'Healthy',
        type: 'line',
        smooth: true,
        symbol: 'circle',
        data: this.trend().map((point) => point.healthy),
        lineStyle: { color: '#10b981', width: 2 },
        areaStyle: { color: 'rgba(16, 185, 129, 0.14)' }
      },
      {
        name: 'Warning',
        type: 'line',
        smooth: true,
        symbol: 'circle',
        data: this.trend().map((point) => point.warning),
        lineStyle: { color: '#f59e0b', width: 2 }
      },
      {
        name: 'Critical',
        type: 'line',
        smooth: true,
        symbol: 'circle',
        data: this.trend().map((point) => point.critical),
        lineStyle: { color: '#ef4444', width: 2 }
      }
    ]
  }));
}
