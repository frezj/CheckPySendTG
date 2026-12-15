import json

import pytest
import requests
import responses
from conftest import TOKEN, URL, ok

import error_notification as en


def test_load_config_requires_token_and_chat():
    with pytest.raises(en.ConfigError, match='TG_BOT_TOKEN, TG_CHAT_ID'):
        en.load_config({})


def test_load_config_thread_id():
    cfg = en.load_config({'TG_BOT_TOKEN': ' t ', 'TG_CHAT_ID': '-100', 'TG_THREAD_ID': '42'})
    assert cfg == {'token': 't', 'chat_id': '-100', 'thread_id': 42}
    with pytest.raises(en.ConfigError, match='TG_THREAD_ID'):
        en.load_config({'TG_BOT_TOKEN': 't', 'TG_CHAT_ID': '1', 'TG_THREAD_ID': 'abc'})


def test_send_message_payload(api, env):
    ok(api)
    assert en.send_message('hello') == {'message_id': 1}
    body = json.loads(api.calls[0].request.body)
    # Plain text: no parse_mode, so < and > in tracebacks do not break the message
    assert body == {'chat_id': '-100123', 'text': 'hello'}


def test_send_message_thread(api, env, monkeypatch):
    monkeypatch.setenv('TG_THREAD_ID', '7')
    ok(api)
    en.send_message('hello')
    assert json.loads(api.calls[0].request.body)['message_thread_id'] == 7


def test_retry_once_on_429(api, env, sleeps):
    api.add(responses.POST, URL, status=429,
            json={'ok': False, 'error_code': 429, 'description': 'Too Many Requests: retry after 3',
                  'parameters': {'retry_after': 3}})
    ok(api)
    en.send_message('hello')
    assert sleeps == [3]
    assert len(api.calls) == 2


def test_no_retry_when_wait_is_too_long(api, env, sleeps):
    api.add(responses.POST, URL, status=429,
            json={'ok': False, 'description': 'Too Many Requests', 'parameters': {'retry_after': 600}})
    with pytest.raises(en.TelegramError, match='429'):
        en.send_message('hello')
    assert sleeps == []


def test_error_has_description_and_no_token(api, env):
    api.add(responses.POST, URL, status=400,
            json={'ok': False, 'error_code': 400, 'description': 'Bad Request: chat not found'})
    with pytest.raises(en.TelegramError) as e:
        en.send_message('hello')
    assert 'chat not found' in str(e.value)
    assert TOKEN not in str(e.value)


def test_error_on_migrated_group(api, env):
    api.add(responses.POST, URL, status=400,
            json={'ok': False, 'description': 'Bad Request: group chat was upgraded to a supergroup chat',
                  'parameters': {'migrate_to_chat_id': -1009876}})
    with pytest.raises(en.TelegramError, match='TG_CHAT_ID=-1009876'):
        en.send_message('hello')


def test_connection_error_masks_token(api, env):
    error = requests.ConnectionError(f'Max retries exceeded with url: /bot{TOKEN}/sendMessage')
    api.add(responses.POST, URL, body=error)
    with pytest.raises(en.TelegramError) as e:
        en.send_message('hello')
    assert TOKEN not in str(e.value)
    assert '/bot***/sendMessage' in str(e.value)


def test_non_json_response(api, env):
    api.add(responses.POST, URL, status=502, body='<html>Bad Gateway</html>')
    with pytest.raises(en.TelegramError, match='502'):
        en.send_message('hello')


def test_truncate_keeps_start_and_end():
    text = 'FAILED: job\n' + 'x' * 10000 + '\nZeroDivisionError: division by zero'
    short = en.truncate(text)
    assert len(short) == en.MAX_LENGTH
    assert short.startswith('FAILED: job')
    assert short.endswith('ZeroDivisionError: division by zero')
    assert '[...]' in short
    assert en.truncate('short') == 'short'


def test_long_text_is_cut_before_send(api, env):
    ok(api)
    en.send_message('a' * 5000)
    assert len(json.loads(api.calls[0].request.body)['text']) == en.MAX_LENGTH
