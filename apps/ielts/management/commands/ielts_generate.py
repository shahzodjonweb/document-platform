"""Make IELTS practice items for staff to review in Admin → IELTS.

    python manage.py ielts_generate --kind reading_set --module academic --band 6-7 --topic "urban farming" --count 3

Needs Admin → Integrations → AI set to OpenAI with a key. Every call is in
Admin → AI usage under `ielts.bank`. In production there is no shell: staff
queue items from Admin → IELTS instead (apps/ielts/making.py).
"""
from django.core.management.base import BaseCommand, CommandError

from apps.ielts import generate, model_call
from apps.ielts.kinds import KINDS, MODULES


class Command(BaseCommand):
    help = 'Generate IELTS bank items; each waits for a person in Admin → IELTS.'

    def add_arguments(self, parser):
        parser.add_argument('--kind', required=True, choices=KINDS)
        parser.add_argument('--module', required=True, choices=MODULES)
        parser.add_argument('--band', required=True, help='6, 6-7 or 5.5-6.5')
        parser.add_argument('--topic', required=True)
        parser.add_argument('--count', type=int, default=1)
        parser.add_argument('--brief', default='', help='One more line for the model, e.g. "Essay type: discussion"')

    def handle(self, *args, **options):
        try:
            made = generate.generate(options['kind'], options['module'], options['band'], options['topic'],
                                     options['count'], brief=options['brief'], report=self.stdout.write)
        except (generate.GenerateError, model_call.NotConfigured) as error:
            raise CommandError(str(error)) from None
        waiting = sum(item.status == 'review' for item in made)
        self.stdout.write(f'Made {len(made)}: {waiting} waiting for review, {len(made) - waiting} rejected.')
