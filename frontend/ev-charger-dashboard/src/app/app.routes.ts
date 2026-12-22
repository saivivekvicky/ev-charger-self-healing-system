import { Routes } from '@angular/router';

export const routes: Routes = [
	{
		path: '',
		loadComponent: () =>
			import('./core/layout/dashboard-layout/dashboard-layout.component').then((module) => module.DashboardLayoutComponent),
		children: [
			{
				path: '',
				pathMatch: 'full',
				redirectTo: 'overview'
			},
			{
				path: 'overview',
				data: { title: 'Overview' },
				loadComponent: () => import('./features/overview/overview-page.component').then((module) => module.OverviewPageComponent)
			},
			createPlaceholderRoute('chargers', 'Chargers'),
			createPlaceholderRoute('live-monitoring', 'Live Monitoring'),
			createPlaceholderRoute('ai-predictions', 'AI Predictions'),
			createPlaceholderRoute('fault-management', 'Fault Management'),
			createPlaceholderRoute('self-healing-logs', 'Self-Healing Logs'),
			createPlaceholderRoute('analytics', 'Analytics'),
			createPlaceholderRoute('settings', 'Settings')
		]
	},
	{
		path: '**',
		redirectTo: 'overview'
	}
];

function createPlaceholderRoute(path: string, title: string) {
	return {
		path,
		data: { title },
		loadComponent: () =>
			import('./shared/components/coming-soon/coming-soon.component').then((module) => module.ComingSoonComponent)
	};
}
