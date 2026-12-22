import { Component, input } from '@angular/core';
import { RouterLink, RouterLinkActive } from '@angular/router';
import { MatIconModule } from '@angular/material/icon';

interface NavItem {
  label: string;
  icon: string;
  path: string;
}

@Component({
  selector: 'app-sidebar',
  standalone: true,
  imports: [RouterLink, RouterLinkActive, MatIconModule],
  templateUrl: './sidebar.component.html',
  styleUrl: './sidebar.component.scss'
})
export class SidebarComponent {
  compact = input<boolean>(false);

  readonly navItems: NavItem[] = [
    { label: 'Overview', icon: 'space_dashboard', path: '/overview' },
    { label: 'Chargers', icon: 'ev_station', path: '/chargers' },
    { label: 'Live Monitoring', icon: 'monitor_heart', path: '/live-monitoring' },
    { label: 'AI Predictions', icon: 'model_training', path: '/ai-predictions' },
    { label: 'Fault Management', icon: 'report_problem', path: '/fault-management' },
    { label: 'Self-Healing Logs', icon: 'autorenew', path: '/self-healing-logs' },
    { label: 'Analytics', icon: 'analytics', path: '/analytics' },
    { label: 'Settings', icon: 'settings', path: '/settings' }
  ];
}
