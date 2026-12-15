"""A new deck's design is seen, and flipped through, on its review before anything is spent.

Customers complained of their decks' designs (December 2026): the model chose
one while writing, a category deck always got its category's first look, and
the only way to change it was a Mini App button few found. The review now shows
the design's card above itself and offers [◀ Back] [🎨 n/N] [Next ▶] right
under Generate, through designs the model ranked for the description.
"""
import json

import pytest
from asgiref.sync import async_to_sync

from apps.core.errors import DomainError
from apps.studio import categories, deck_designs, design_pick
from apps.studio.domain import DOCUMENT, SLIDES, create_draft
from apps.studio.models import GenerationDraft, ProviderAttempt
from operations.integrations import save_config
from telegram import generation as ai
from telegram.bot import COPY, review_picture
from telegram.local import dispatch_local
from tests.test_bot_categories import ready, switch  # noqa: F401
from tests.test_bot_category_review import decks  # noqa: F401
from tests.test_bot_generation import body, buttons, customer, describe, latest, tap  # noqa: F401

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.usefixtures('bot_verification_disabled')]

RANKED = ['observatory', 'tangram', 'gala', 'forest', 'midnight', 'petri', 'groove', 'heatmap', 'lagoon', 'corporate']


@pytest.fixture(autouse=True)
def model():
    save_config('ai', {'mode': 'openai', 'model': 'gpt-5.6-luna', 'api_key': 'sk-offline-test-only'})


def design_row(result):
    """The last review's [◀] [🎨 n/N] [▶] row, as labels."""
    screen = [message for message in result['messages'] if message.get('direction') != 'inbound'][-1]
    return next([button['label'] for button in row] for row in screen['buttons']
                if any(button['label'].startswith('🎨 ') and '/' in button['label'] for button in row))


def deck(account):
    return GenerationDraft.objects.filter(account=account, feature_id=SLIDES).latest('created_at')


def answered(designs):
    """A Responses API reply naming `designs`, as design_pick reads one."""
    reply = {'id': 'resp_design', 'model': 'gpt-5.6-luna', 'status': 'completed',
             'usage': {'input_tokens': 2400, 'output_tokens': 60},
             'output': [{'type': 'message', 'content': [{'type': 'output_text',
                                                         'text': json.dumps({'designs': designs})}]}]}

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self, limit):
            return json.dumps(reply).encode()
    return Response()


def test_a_free_deck_flips_from_the_models_choice_through_varied_designs(customer):
    review = describe(customer, 'Tides for a school lesson', service='Slides on a topic')
    # Nothing ranked (no model in the suite): the model's choice while writing leads, then the general list.
    assert 'Design: Auto' in body(review)
    count = 1 + len(deck_designs.GENERAL)
    assert design_row(review) == ['◀ Back', f'🎨 1/{count}', 'Next ▶']
    screen = [message for message in review['messages'] if message.get('direction') != 'inbound'][-1]
    assert [button['label'] for button in screen['buttons'][0]] == ['✨ Generate'], 'the row is right under Generate'

    first = tap(customer, review, 'Next ▶')
    assert 'Design: Tangram' in body(first) and design_row(first) == ['◀ Back', f'🎨 2/{count}', 'Next ▶']
    assert latest(customer, SLIDES)['options']['deck_design'] == 'tangram'
    # Generate pays for the deck as it now stands: a new quote, for the draft's new version.
    from apps.core.models import BotCallback, Quote

    def quoted(result):
        generate = [button for button in buttons(result) if button['label'] == '✨ Generate'][-1]
        return Quote.objects.get(pk=BotCallback.objects.get(token=generate['callback_data']).payload['quote_id'])
    assert quoted(first).pk != quoted(review).pk

    back = tap(customer, first, '◀ Back')
    assert 'Design: Auto' in body(back) and latest(customer, SLIDES)['options']['deck_design'] == 'auto'
    # Back from the first goes round to the last.
    last = tap(customer, back, '◀ Back')
    assert design_row(last) == ['◀ Back', f'🎨 {count}/{count}', 'Next ▶']
    assert latest(customer, SLIDES)['options']['deck_design'] == deck_designs.GENERAL[-1]
    # Where it stands only shows it: a tap changes nothing.
    same = tap(customer, last, f'🎨 {count}/{count}')
    assert latest(customer, SLIDES)['options']['deck_design'] == deck_designs.GENERAL[-1]
    assert design_row(same) == ['◀ Back', f'🎨 {count}/{count}', 'Next ▶']


def test_a_category_deck_starts_in_its_own_look_and_flips_through_its_list(customer, decks):
    from tests.test_bot_category_review import MAVZU, TOPIC_DECK, described
    described(customer, TOPIC_DECK, MAVZU)
    draft = deck(customer)
    ids, at = ai.design_steps(draft)
    look = deck_designs.shortlist(categories.get(MAVZU).look['designs'])
    assert ids == look and at == 0 and ids[0] == 'baseline'
    flipped, _ = ai.choose_design(customer, draft.id, ids[1])
    assert ai.design_steps(flipped) == (ids, 1)


def test_the_models_ranking_leads_and_its_first_is_the_decks_design(customer, monkeypatch):
    sent = []
    monkeypatch.setattr(design_pick, 'asked', lambda config: True)
    monkeypatch.setattr(design_pick, '_post', lambda request, timeout: sent.append(json.loads(request.data)) or answered(
        [*RANKED, 'tangram']))
    review = describe(customer, 'A deck about stars and galaxies for a school club', service='Slides on a topic')
    options = latest(customer, SLIDES)['options']
    assert options['design_choices'] == RANKED, 'each once, as many as the review shows'
    # Softly, as a category's look: the description's colours would still apply over it.
    assert options['template_style']['deck_design'] == 'observatory' and 'deck_design' not in options
    assert 'Design: Observatory' in body(review) and design_row(review) == ['◀ Back', '🎨 1/10', 'Next ▶']
    # The call: the description and the list, once, recorded as the deck's design call.
    (asked,) = sent
    assert 'stars and galaxies' in asked['input'] and '- observatory:' in asked['instructions']
    attempt = ProviderAttempt.objects.get(stage='design')
    assert attempt.status == 'succeeded' and attempt.origin_channel == 'bot'
    # Flipping and coming back to it never asks again.
    tap(customer, tap(customer, review, 'Next ▶'), '◀ Back')
    assert len(sent) == 1 and latest(customer, SLIDES)['options']['design_choices'] == RANKED


def test_a_failed_ranking_leaves_the_deck_as_before(customer, monkeypatch):
    def refused(request, timeout):
        raise OSError('the model is down')
    monkeypatch.setattr(design_pick, 'asked', lambda config: True)
    monkeypatch.setattr(design_pick, '_post', refused)
    review = describe(customer, 'Tides for a school lesson', service='Slides on a topic')
    assert 'design_choices' not in latest(customer, SLIDES)['options'] and 'Design: Auto' in body(review)
    assert ProviderAttempt.objects.get(stage='design').status != 'succeeded'


def test_the_review_shows_the_designs_card_above_itself(customer, settings):
    settings.ADMIN_ORIGIN = 'https://api.docmaster.live'
    describe(customer, 'Tides for a school lesson', service='Slides on a topic')
    draft = deck(customer)
    # The model's choice while writing has no picture yet: none, and any shown before is cleared.
    assert async_to_sync(review_picture)(draft).is_disabled
    draft, _ = ai.choose_design(customer, draft.id, 'tangram')
    picture = async_to_sync(review_picture)(draft)
    assert picture.url == (f'https://api.docmaster.live/static/previews/deck-design-cards/tangram-en.jpg'
                           f'?v={deck_designs.card_version()}')
    assert picture.show_above_text and picture.prefer_large_media and not picture.is_disabled
    # A document is drawn as before.
    describe(customer, 'A 3 page guide to tide tables.')
    document = GenerationDraft.objects.filter(account=customer).exclude(feature_id=SLIDES).latest('created_at')
    assert async_to_sync(review_picture)(document) is None


def test_every_preview_is_drawn_by_the_image_build(tmp_path):
    from PIL import Image
    import io
    from apps.studio import previews
    from apps.studio.cv.templates import TEMPLATES
    # Every design and template, in every language, for each picture the app shows.
    everything = previews.jobs()
    assert len(everything) == len(set(everything)) == 3 * (2 * len(deck_designs.DESIGNS) + len(TEMPLATES))
    assert {kind for kind, _, _ in everything} == set(previews.KINDS)
    only = [('deck-design-cards', 'tangram', 'uz'), ('deck-designs', 'tangram', 'uz'), ('cv-templates', 'lab', 'uz')]
    assert previews.build(root=tmp_path, only=only, workers=1) == 3
    card = Image.open(io.BytesIO(previews.path(*only[0], root=tmp_path).read_bytes()))
    assert card.format == 'JPEG' and card.width == 1920 and card.height > 1080, 'the cover over two content slides, wide enough to read'
    assert all(Image.open(previews.path(*job, root=tmp_path)).format == 'PNG' and
               Image.open(previews.path(*job, root=tmp_path)).width == 480 for job in only[1:])


def test_a_request_never_draws_a_preview(client, customer, settings, tmp_path, monkeypatch):
    from apps.studio import previews
    from apps.studio.cv import templates
    def drawn(*args, **kwargs):
        raise AssertionError('drawn on a request')
    for module, name in ((deck_designs, 'card'), (deck_designs, 'thumbnail'), (templates, 'thumbnail')):
        monkeypatch.setattr(module, name, drawn)
    settings.PREVIEWS_ROOT = tmp_path
    settings.ADMIN_ORIGIN = 'https://api.docmaster.live'
    # The bot points Telegram at the gateway's static copy: no route draws its card any more.
    describe(customer, 'Tides for a school lesson', service='Slides on a topic')
    draft, _ = ai.choose_design(customer, deck(customer).id, 'tangram')
    assert '/static/previews/deck-design-cards/tangram-en.jpg?v=' in async_to_sync(review_picture)(draft).url
    assert client.get('/api/v1/studio/deck-design-cards/tangram.jpg?locale=uz').status_code == 404
    # A picker tile the build did not leave is missing, not drawn.
    assert client.get('/api/v1/studio/deck-designs/tangram.png?locale=uz').status_code == 404
    assert client.get('/api/v1/studio/cv-templates/lab.png?locale=uz').status_code == 404
    saved = previews.path('deck-designs', 'tangram', 'uz')
    saved.parent.mkdir(parents=True)
    saved.write_bytes(b'\x89PNG saved at build')
    response = client.get('/api/v1/studio/deck-designs/tangram.png?locale=uz')
    assert response.status_code == 200 and response.content == b'\x89PNG saved at build'
    assert response['Content-Type'] == 'image/png' and 'immutable' in response['Cache-Control']
    assert client.get('/api/v1/studio/deck-designs/no_such.png?locale=uz').status_code == 404
    assert client.get('/api/v1/studio/deck-designs/tangram.png?locale=de').status_code == 404


def test_a_design_picked_on_the_setup_screen_leads_the_list(customer):
    review = describe(customer, 'Tides for a school lesson', service='Slides on a topic')
    draft = deck(customer)
    picked, _ = ai._changed(customer, draft.id, lambda data: {'options': {**data['options'], 'deck_design': 'after_hours'}})
    ids, at = ai.design_steps(picked)
    assert ids[0] == 'after_hours' and at == 0 and ids[1:] == ['', *deck_designs.GENERAL]
    assert review


def test_ranked_designs_are_checked(customer):
    base = {'prompt': 'Tides for a school lesson', 'output_format': 'pptx'}
    with pytest.raises(DomainError):
        create_draft(customer, {**base, 'feature_id': SLIDES, 'options': {'design_choices': ['no_such_design']}})
    with pytest.raises(DomainError):
        create_draft(customer, {**base, 'feature_id': SLIDES, 'options': {'design_choices': RANKED + ['alloy']}})
    with pytest.raises(DomainError):
        create_draft(customer, {**base, 'feature_id': DOCUMENT, 'output_format': 'pdf',
                                'options': {'design_choices': RANKED}})
    # A retired id is its replacement.
    draft = create_draft(customer, {**base, 'feature_id': SLIDES, 'options': {'design_choices': ['cyber', 'gala']}})
    assert ai.design_steps(draft) == (['firewall', 'gala'], 0)


def test_a_flip_on_an_old_review_is_refused_as_stale(customer):
    review = describe(customer, 'Tides for a school lesson', service='Slides on a topic')
    draft = deck(customer)
    GenerationDraft.objects.filter(pk=draft.pk).delete()
    stale = tap(customer, review, 'Next ▶')
    assert COPY['en']['stale_button'] in body(stale).split('Next ▶')[-1]
    with pytest.raises(DomainError):
        ai.choose_design(customer, draft.id, 'tangram')
    with pytest.raises(DomainError):
        ai.choose_design(customer, draft.id, 'no_such_design')


def test_the_list_the_model_reads_is_the_one_the_writer_reads():
    assert deck_designs.reference(True).endswith(deck_designs.listing(True))
    assert '- postcard:' in deck_designs.listing(True) and '- postcard:' not in deck_designs.listing(False)
    assert all(key in deck_designs.DESIGNS and deck_designs.DESIGNS[key]['category'] != 'photo'
               for key in deck_designs.GENERAL)
    assert len(deck_designs.GENERAL) == deck_designs.SHORTLIST
    assert design_pick.ranked({'designs': ['postcard', 'gala', 'gala']}, photos=False) == ['gala']


def test_the_ranking_replaces_a_categorys_own_look_and_is_told_it(customer, decks, monkeypatch):
    from apps.studio.domain import unpack
    from tests.test_bot_category_review import MAVZU, TOPIC_DECK, described
    sent = []
    monkeypatch.setattr(design_pick, 'asked', lambda config: True)
    monkeypatch.setattr(design_pick, '_post', lambda request, timeout: sent.append(json.loads(request.data)) or answered(
        RANKED))
    described(customer, TOPIC_DECK, MAVZU)
    draft = deck(customer)
    assert unpack(draft.encrypted_data)['options']['template_style']['deck_design'] == 'observatory'
    assert ai.design_steps(draft) == (RANKED, 0)
    asked = json.loads(sent[0]['input'])
    assert asked['recommended_for_this_kind'][0] == 'baseline' and asked['kind_of_deck']
    # A count changed afterwards keeps the model's first, not the category's.
    resized, _ = ai.resize(customer, draft.id, 8)
    assert unpack(resized.encrypted_data)['options']['template_style']['deck_design'] == 'observatory'
