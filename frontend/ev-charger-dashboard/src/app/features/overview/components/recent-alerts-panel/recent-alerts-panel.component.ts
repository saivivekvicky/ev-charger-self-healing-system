import { TitleCasePipe } from '@angular/common';
import { Component, input } from '@angular/core';
import { MatCardModule } from '@angular/material/card';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { ChargerAlert, ViewState } from '../../../../shared/models/dashboard.models';

@Component({
  selector: 'app-recent-alerts-panel',
  standalone: true,
  imports: [MatCardModule, MatIconModule, MatProgressSpinnerModule, TitleCasePipe],
  templateUrl: './recent-alerts-panel.component.html',
  styleUrl: './recent-alerts-panel.component.scss'
})
export class RecentAlertsPanelComponent {
  alerts = input<ChargerAlert[]>([]);
  state = input<ViewState>('loading');
}
