import { Component, input } from '@angular/core';
import { MatCardModule } from '@angular/material/card';
import { MatTableModule } from '@angular/material/table';
import { MatChipsModule } from '@angular/material/chips';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { ChargerRecord, ViewState } from '../../../../shared/models/dashboard.models';

@Component({
  selector: 'app-charger-monitoring-table',
  standalone: true,
  imports: [MatCardModule, MatTableModule, MatChipsModule, MatProgressSpinnerModule],
  templateUrl: './charger-monitoring-table.component.html',
  styleUrl: './charger-monitoring-table.component.scss'
})
export class ChargerMonitoringTableComponent {
  chargers = input<ChargerRecord[]>([]);
  state = input<ViewState>('loading');
  readonly displayedColumns = ['chargerId', 'location', 'status', 'powerKw', 'lastHeartbeat'];
}
