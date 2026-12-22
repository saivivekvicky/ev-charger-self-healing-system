import { Component, computed, inject, input } from '@angular/core';
import { ActivatedRoute } from '@angular/router';
import { MatCardModule } from '@angular/material/card';
import { MatIconModule } from '@angular/material/icon';

@Component({
  selector: 'app-coming-soon',
  standalone: true,
  imports: [MatCardModule, MatIconModule],
  templateUrl: './coming-soon.component.html',
  styleUrl: './coming-soon.component.scss'
})
export class ComingSoonComponent {
  private readonly route = inject(ActivatedRoute);
  title = input<string | undefined>();
  resolvedTitle = computed(() => this.title() ?? this.route.snapshot.data['title'] ?? 'Module');
  subtitle = computed(() => `${this.resolvedTitle()} is part of the next dashboard phase.`);
}
