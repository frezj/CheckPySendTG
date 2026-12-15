import pytest
import responses
from conftest import URL, ok, sent_text

import error_notification as en


def test_decorator_sends_traceback_and_reraises(api, env):
    ok(api)

    @en.notify_on_error
    def job():
        return 1 / 0

    with pytest.raises(ZeroDivisionError):
        job()
    text = sent_text(api.calls[0])
    assert text.startswith('FAILED: test_notify.test_decorator_sends_traceback_and_reraises.<locals>.job')
    assert 'ZeroDivisionError: division by zero' in text
    assert 'Host: ' in text


def test_decorator_with_name_no_reraise(api, env):
    ok(api)

    @en.notify_on_error(name='daily load', reraise=False)
    def job():
        raise ValueError('bad row')

    assert job() is None
    assert sent_text(api.calls[0]).startswith('FAILED: daily load')


def test_decorator_success_sends_nothing(api, env):
    @en.notify_on_error
    def job(a, b=2):
        return a + b

    assert job(1, b=3) == 4
    assert job.__name__ == 'job'
    assert len(api.calls) == 0


def test_send_failure_does_not_hide_job_error(api, env, capsys):
    api.add(responses.POST, URL, status=401, json={'ok': False, 'description': 'Unauthorized'})

    @en.notify_on_error
    def job():
        raise KeyError('id')

    with pytest.raises(KeyError):
        job()
    assert 'Could not send Telegram message' in capsys.readouterr().err


def test_missing_config_does_not_hide_job_error(monkeypatch, capsys):
    monkeypatch.setattr(en, 'load_dotenv_file', lambda folder: None)
    monkeypatch.delenv('TG_BOT_TOKEN', raising=False)
    monkeypatch.delenv('TG_CHAT_ID', raising=False)

    @en.notify_on_error
    def job():
        raise KeyError('id')

    with pytest.raises(KeyError):
        job()
    assert 'Missing environment variables' in capsys.readouterr().err


def test_run_script_ok(api, env, tmp_path):
    script = tmp_path / 'good.py'
    script.write_text('import sys\nassert sys.argv[1:] == ["--day", "1"]\nprint("done")\n')
    assert en.run_script(str(script), ['--day', '1']) == 0
    assert len(api.calls) == 0


def test_run_script_exception(api, env, tmp_path, capsys):
    ok(api)
    script = tmp_path / 'bad.py'
    script.write_text('raise RuntimeError("source is down")\n')
    assert en.run_script(str(script)) == 1
    text = sent_text(api.calls[0])
    assert text.startswith('FAILED: bad.py')
    assert 'RuntimeError: source is down' in text
    assert 'RuntimeError: source is down' in capsys.readouterr().err


def test_run_script_exit_code(api, env, tmp_path):
    ok(api)
    script = tmp_path / 'exit3.py'
    script.write_text('import sys\nsys.exit(3)\n')
    assert en.run_script(str(script)) == 3
    assert 'Exited with code 3' in sent_text(api.calls[0])


def test_run_script_exit_zero(api, env, tmp_path):
    script = tmp_path / 'exit0.py'
    script.write_text('import sys\nsys.exit(0)\n')
    assert en.run_script(str(script)) == 0
    assert len(api.calls) == 0


def test_run_script_imports_from_its_folder(api, env, tmp_path):
    (tmp_path / 'helper_mod_xyz.py').write_text('VALUE = 5\n')
    script = tmp_path / 'uses_helper.py'
    script.write_text('from helper_mod_xyz import VALUE\nassert VALUE == 5\n')
    assert en.run_script(str(script)) == 0


def test_main_checks_config_before_running(monkeypatch, tmp_path):
    monkeypatch.setattr(en, 'load_dotenv_file', lambda folder: None)
    monkeypatch.delenv('TG_BOT_TOKEN', raising=False)
    monkeypatch.delenv('TG_CHAT_ID', raising=False)
    marker = tmp_path / 'ran.txt'
    script = tmp_path / 'job.py'
    script.write_text(f'open({str(marker)!r}, "w").close()\n')
    monkeypatch.setattr('sys.stdin', None)
    assert en.run([str(script)]) == 2
    assert not marker.exists()


def test_main_test_message(api, env, monkeypatch):
    ok(api)
    monkeypatch.setattr('sys.stdin', None)
    assert en.run(['--test']) == 0
    assert sent_text(api.calls[0]).startswith('Test message from error_notification.py')


def test_main_usage_and_bad_args(env, monkeypatch, capsys):
    monkeypatch.setattr('sys.stdin', None)
    assert en.run([]) == 2
    assert 'usage:' in capsys.readouterr().out
    assert en.run(['--nope']) == 2
    assert en.run(['missing_file.py']) == 2


def test_old_function_name(api, env):
    ok(api)
    en.send_error_to_telegramm('old call')
    assert sent_text(api.calls[0]) == 'old call'
