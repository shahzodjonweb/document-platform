import os
os.environ.setdefault('DEBUG','1')
os.environ.setdefault('ENABLE_BETA_TOOLS','1')
os.environ.setdefault('DEVELOPMENT_LOGIN_ENABLED','1')
import pytest
from django.core.cache import cache
@pytest.fixture(autouse=True)
def private_storage(settings,tmp_path):
    settings.PRIVATE_STORAGE_ROOT=tmp_path/'private'
    settings.ENABLE_BETA_TOOLS=True
    settings.LOCAL_SYNC_JOBS=True
    cache.clear()


@pytest.fixture
def bot_verification_disabled(monkeypatch):
    """Legacy domain/transport tests start after the independently tested gate."""
    monkeypatch.setattr('telegram.verification.enabled', lambda: False)



@pytest.fixture(autouse=True)
def no_web_research(monkeypatch):
    """Facts are looked up on the web only in the tests of it (tests/test_research.py, which put the gate back):
    anywhere else its call would meet a fake model that answers every request as a document."""
    monkeypatch.setattr('apps.studio.research.wanted', lambda *args, **kwargs: False)


@pytest.fixture(autouse=True)
def no_design_ranking(monkeypatch):
    """A new deck's review asks the model for its designs (apps/studio/design_pick.py) only in the tests of it
    (tests/test_design_flip.py, which put the gate back and fake the call): anywhere else the review offers the
    fixed list, and no byte of that call leaves the machine."""
    monkeypatch.setattr('apps.studio.design_pick.asked', lambda config: False)

    def refuse(*args, **kwargs):
        raise AssertionError('a test tried to ask the model for designs')
    monkeypatch.setattr('apps.studio.design_pick._post', refuse)


@pytest.fixture(autouse=True)
def no_uzbek_deck_calls(monkeypatch):
    """A new Uzbek deck is planned slide by slide however short, and reviewed once it is written
    (apps/studio/uzbek_deck.py, deck_review.py), only in the tests of that (tests/test_uzbek_deck.py and
    tests/test_deck_review.py, which put both back): anywhere else their calls would meet a fake model that
    answers every request as a document."""
    monkeypatch.setattr('apps.studio.uzbek_deck.planned', lambda *args, **kwargs: False)
    monkeypatch.setattr('apps.studio.deck_review.review',
                        lambda config, data, content, *args, **kwargs: content)


@pytest.fixture(autouse=True)
def no_search_network(monkeypatch):
    """Nothing in the suite may reach Serper or a web page: searching here is on only where a test saves a key, and
    those tests fake both (tests/test_websearch.py). A developer's own key in the environment never switches it on."""
    monkeypatch.delenv('SERPER_API_KEY', raising=False)

    def refuse(*args, **kwargs):
        raise AssertionError('a test tried to search the web or read a page')
    monkeypatch.setattr('apps.studio.websearch.search', refuse)
    monkeypatch.setattr('apps.studio.websearch.read', refuse)


@pytest.fixture(autouse=True)
def no_photo_network(monkeypatch):
    """Nothing in the suite may reach Pixabay. Tests that exercise the fetcher replace this."""
    def refuse(*args, **kwargs):
        raise AssertionError('a test tried to reach the photo provider')
    monkeypatch.setattr('apps.studio.photos._open', refuse)
    # Nor the model that chooses between photos: that call is faked where it is tested.
    monkeypatch.setattr('apps.studio.photo_choice._post', refuse)
    # Nor Telegram, when checking whether a customer joined the owner's channels.
    monkeypatch.setattr('apps.core.channel_gate._call', refuse)
    # Nor inPAY: a payment provider is only ever faked (tests/test_inpay_checkout.py).
    monkeypatch.setattr('apps.commerce.inpay._call', refuse)


@pytest.fixture(autouse=True)
def object_storage_isolated():
    """Object storage settings are cached per process; never let one test's
    bucket (or a fake one) reach the next."""
    from apps.core import storage
    storage.forget_config()
    storage.client_factory = None
    storage._last_sweep['at'] = 0.0
    yield
    storage.forget_config()
    storage.client_factory = None


@pytest.fixture
def hold_back(monkeypatch):
    """Take a tool away from some plans in the catalog, for this test only.

    Every plan has every tool now, so a test of the refusal itself has to make a
    plan lack one first. The catalog is the one place that decides, so that is
    what changes; the entry is put back after the test.
    """
    from apps.core.policy import FEATURES

    def take(feature_id, *plans):
        for plan in plans:
            monkeypatch.setitem(FEATURES[feature_id]['plans'], plan, 'none')
    return take
