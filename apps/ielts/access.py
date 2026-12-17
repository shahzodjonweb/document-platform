"""Who sees the IELTS section: nobody, the owner alone, or everyone (Admin → IELTS).

One `IntegrationConfig` row `ielts`, `{'audience': 'off' | 'owner' | 'everyone'}`,
off until the owner changes it. It is read on every call, so a change takes
effect at once, without a deploy. The owner is the Telegram account payment
alerts go to, as for saved cards (apps/commerce/autopay.py): each phase is
tried there first.

Nothing customers use reads it yet: the bot and web screens come in later
pull requests and ask `available(account)` before showing anything.
"""
from django.db import transaction

KEY = 'ielts'
AUDIENCES = ('off', 'owner', 'everyone')


class AccessError(ValueError):
    """A rejected edit, with a message meant for the operator."""


def audience():
    from operations.models import IntegrationConfig
    row = IntegrationConfig.objects.filter(pk=KEY).only('configuration').first()
    value = row.configuration.get('audience') if row and isinstance(row.configuration, dict) else None
    return value if value in AUDIENCES else 'off'


def _owner_telegram_id():
    from operations.integrations import manual_payment_config
    return manual_payment_config().get('alert_telegram_id')


def available(account):
    """Whether this customer may see the IELTS section now."""
    chosen = audience()
    if chosen == 'everyone':
        return account is not None
    if chosen == 'owner':
        owner = _owner_telegram_id()
        return bool(account is not None and owner and account.telegram_user_id == owner)
    return False


def save(value, user):
    """Store a new audience and audit it. Returns (before, after); an edit that changes nothing leaves no audit row."""
    from operations.auth import audit
    from operations.models import IntegrationConfig
    if value not in AUDIENCES:
        raise AccessError('Choose off, owner or everyone.')
    with transaction.atomic():
        current = audience()
        row, _ = IntegrationConfig.objects.select_for_update().get_or_create(pk=KEY, defaults={'configuration': {}})
        configuration = row.configuration if isinstance(row.configuration, dict) else {}
        row.configuration = {**configuration, 'audience': value}
        row.save(update_fields=['configuration', 'updated_at'])
        if current != value:
            audit(user, 'ielts.settings', KEY, reason='Changed who sees IELTS', before={'audience': current},
                  after={'audience': value})
    return current, value
