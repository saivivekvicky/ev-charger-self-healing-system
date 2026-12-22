import { Component, input } from '@angular/core';
import { MatCardModule } from '@angular/material/card';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { DashboardMetric, ViewState } from '../../../../shared/models/dashboard.models';

@Component({
  selector: 'app-metrics-grid',
  standalone: true,
  imports: [MatCardModule, MatProgressSpinnerModule],
  templateUrl: './metrics-grid.component.html',
  styleUrl: './metrics-grid.component.scss'
})
export class MetricsGridComponent {
  metrics = input<DashboardMetric[]>([]);
  state = input<ViewState>('loading');
}
