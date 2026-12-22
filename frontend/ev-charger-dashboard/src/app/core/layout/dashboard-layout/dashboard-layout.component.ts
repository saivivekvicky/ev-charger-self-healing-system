import { BreakpointObserver } from '@angular/cdk/layout';
import { Component, ViewChild, computed, inject, signal } from '@angular/core';
import { ActivatedRoute, NavigationEnd, Router, RouterOutlet } from '@angular/router';
import { MatSidenav, MatSidenavModule } from '@angular/material/sidenav';
import { filter } from 'rxjs';
import { SidebarComponent } from '../sidebar/sidebar.component';
import { TopbarComponent } from '../topbar/topbar.component';

@Component({
  selector: 'app-dashboard-layout',
  standalone: true,
  imports: [RouterOutlet, MatSidenavModule, SidebarComponent, TopbarComponent],
  templateUrl: './dashboard-layout.component.html',
  styleUrl: './dashboard-layout.component.scss'
})
export class DashboardLayoutComponent {
  @ViewChild('sidenav') sidenav?: MatSidenav;

  private readonly breakpointObserver = inject(BreakpointObserver);
  private readonly router = inject(Router);
  private readonly activatedRoute = inject(ActivatedRoute);

  readonly isTablet = signal(false);
  readonly pageTitle = signal('Overview');
  readonly compactSidebar = computed(() => this.isTablet());

  constructor() {
    this.breakpointObserver.observe('(max-width: 1200px)').subscribe((state) => {
      this.isTablet.set(state.matches);
      if (!state.matches) {
        this.sidenav?.open();
      }
    });

    this.router.events.pipe(filter((event) => event instanceof NavigationEnd)).subscribe(() => {
      this.pageTitle.set(this.resolvePageTitle());
      if (this.isTablet()) {
        this.sidenav?.close();
      }
    });
  }

  openSidebar(): void {
    this.sidenav?.toggle();
  }

  private resolvePageTitle(): string {
    let route = this.activatedRoute.firstChild;
    while (route?.firstChild) {
      route = route.firstChild;
    }
    return route?.snapshot.data['title'] ?? 'Overview';
  }
}
