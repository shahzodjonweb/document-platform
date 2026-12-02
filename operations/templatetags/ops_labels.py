"""Plain-language names for the codes the database keeps: statuses, services, channels, actions."""
from django import template
from operations.i18n import CATALOGS
register = template.Library()

@register.simple_tag
def status_label(value, lang='en'):
    key={'failed':'failed_status','queued':'queued_status','no_op':'no_op'}.get(value,value)
    return CATALOGS.get(lang,CATALOGS['en']).get(key,value)


@register.simple_tag
def service_name(feature_id, lang='en'):
    """A service as the bot's menu names it ("Slides on a topic · AI"); its id when it has no name."""
    if not feature_id:
        return '—'
    from operations.rating_views import service_label
    return service_label(feature_id, lang)


# Where something came from. Telegram and Mini App are names, the rest is said.
CHANNELS = {
    'en': {'bot': 'Telegram bot', 'web': 'Website', 'mini_app': 'Mini App', 'api': 'API', 'admin': 'Admin'},
    'uz': {'bot': 'Telegram bot', 'web': 'Veb-sayt', 'mini_app': 'Mini App', 'api': 'API', 'admin': 'Admin'},
    'ru': {'bot': 'Telegram-бот', 'web': 'Сайт', 'mini_app': 'Mini App', 'api': 'API', 'admin': 'Админка'},
}


@register.simple_tag
def channel_label(value, lang='en'):
    """"bot" → "Telegram bot": a channel as people say it; an unknown one as stored, a blank one as a dash."""
    if not value:
        return '—'
    return CHANNELS.get(lang, CHANNELS['en']).get(value, value)


@register.simple_tag
def action_label(action, lang='en'):
    """An audit action ("staff.login") in words; the code itself when it has none."""
    catalog = CATALOGS.get(lang, CATALOGS['en'])
    return catalog.get('audit_' + action.replace('.', '_'), '') or action


@register.simple_tag
def file_state(value, lang='en'):
    """A stored file's state in words: ready, deleted, expired."""
    catalog = CATALOGS.get(lang, CATALOGS['en'])
    return catalog.get('file_state_' + str(value), value)
