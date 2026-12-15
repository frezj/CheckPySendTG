import json

import pytest
import responses

import error_notification as en

TOKEN = '123456:TEST-TOKEN'
URL = f'https://api.telegram.org/bot{TOKEN}/sendMessage'


@pytest.fixture
def api():
    # Fails the test if a registered call was not made
    with responses.RequestsMock() as rsps:
        yield rsps


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setattr(en, 'load_dotenv_file', lambda folder: None)
    monkeypatch.setenv('TG_BOT_TOKEN', TOKEN)
    monkeypatch.setenv('TG_CHAT_ID', '-100123')
    monkeypatch.delenv('TG_THREAD_ID', raising=False)


@pytest.fixture
def sleeps(monkeypatch):
    # No real waits in tests, record them instead
    calls = []
    monkeypatch.setattr(en.time, 'sleep', calls.append)
    return calls


def ok(api):
    api.add(responses.POST, URL, json={'ok': True, 'result': {'message_id': 1}})


def sent_text(call):
    return json.loads(call.request.body)['text']
