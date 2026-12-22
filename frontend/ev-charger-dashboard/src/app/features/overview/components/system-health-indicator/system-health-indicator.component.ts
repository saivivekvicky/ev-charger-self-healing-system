import { Component, input } from '@angular/core';
import { MatCardModule } from '@angular/material/card';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { ViewState } from '../../../../shared/models/dashboard.models';

@Component({
  selector: 'app-system-health-indicator',
  standalone: true,
  imports: [MatCardModule, MatProgressBarModule],
  templateUrl: './system-health-indicator.component.html',
  styleUrl: './system-health-indicator.component.scss'
})
export class SystemHealthIndicatorComponent {
  score = input<number>(0);
  uptime = input<string>('0%');
  recoverySuccessRate = input<string>('0%');
  state = input<ViewState>('loading');
}
