from datetime import date

from django.core.management.base import BaseCommand, CommandError

from drivers.services.recurring import run_recurring_rules


class Command(BaseCommand):
    help = (
        'Award points for every recurring point rule that has not yet run in the '
        'current period. Safe to run as often as you like; schedule it at least daily.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--date',
            help='Run as if today were this date (YYYY-MM-DD). For testing and catch-up.',
        )

    def handle(self, *args, **options):
        today = None
        if options['date']:
            try:
                today = date.fromisoformat(options['date'])
            except ValueError:
                raise CommandError('Use --date YYYY-MM-DD.') from None
        results = run_recurring_rules(today)
        awarded = 0
        for result in results:
            if result.skipped:
                continue
            awarded += result.awarded
            self.stdout.write(
                f'Rule {result.rule_id} ({result.sponsor}, {result.period}): '
                f'{result.awarded} driver(s) awarded, {len(result.failures)} skipped.'
            )
            for name, message in result.failures:
                self.stdout.write(f'  - {name}: {message}')
        ran = sum(1 for result in results if not result.skipped)
        self.stdout.write(self.style.SUCCESS(f'{ran} rule(s) ran; {awarded} award(s) recorded.'))
