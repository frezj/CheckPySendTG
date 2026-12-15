"""Send a Telegram message when a Python job fails.

As a decorator:

    from error_notification import notify_on_error

    @notify_on_error
    def main():
        ...

Or run any script through it, without changing the script:

    python error_notification.py my_job.py --some-arg

Config: TG_BOT_TOKEN and TG_CHAT_ID from the environment or a .env file next to this file.
"""
import functools
import os
import platform
import runpy
import sys
import time
import traceback
from datetime import datetime

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
API_URL = 'https://api.telegram.org/bot{token}/sendMessage'
# API limit is 4096 characters after entities parsing, keep a margin
MAX_LENGTH = 4000
TIMEOUT = 30
# Wait on flood control (429) once, if Telegram asks for no more than this
MAX_RETRY_AFTER = 60

USAGE = '''usage: python error_notification.py SCRIPT.py [ARGS...]
       python error_notification.py --test

SCRIPT.py   run the script, send a message to Telegram if it fails
--test      send a test message and exit'''


class ConfigError(Exception):
    pass


class TelegramError(Exception):
    pass


# Optional: read variables from a .env file in the given folder
def load_dotenv_file(folder):
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    load_dotenv(os.path.join(folder, '.env'))


def load_config(env=None):
    if env is None:
        load_dotenv_file(HERE)
        env = os.environ
    token = env.get('TG_BOT_TOKEN', '').strip()
    chat_id = env.get('TG_CHAT_ID', '').strip()
    missing = [name for name, value in (('TG_BOT_TOKEN', token), ('TG_CHAT_ID', chat_id)) if not value]
    if missing:
        raise ConfigError('Missing environment variables: ' + ', '.join(missing))
    thread_id = env.get('TG_THREAD_ID', '').strip()
    if thread_id and not thread_id.lstrip('-').isdigit():
        raise ConfigError(f'TG_THREAD_ID must be a number, got {thread_id!r}')
    return {'token': token, 'chat_id': chat_id, 'thread_id': int(thread_id) if thread_id else None}


# Keep the start (job name, host) and the end of a long text (the error itself)
def truncate(text, limit=MAX_LENGTH):
    if len(text) <= limit:
        return text
    marker = '\n[...]\n'
    head = (limit - len(marker)) // 4
    tail = limit - len(marker) - head
    return text[:head] + marker + text[-tail:]


def _mask(text, token):
    return text.replace(token, '***') if token else text


def send_message(text, config=None):
    """Send plain text to TG_CHAT_ID. Returns the sent Message object from the API."""
    config = config or load_config()
    token = config['token']
    payload = {'chat_id': config['chat_id'], 'text': truncate(text or '(empty message)')}
    if config.get('thread_id'):
        payload['message_thread_id'] = config['thread_id']

    for attempt in range(2):
        try:
            resp = requests.post(API_URL.format(token=token), json=payload, timeout=TIMEOUT)
        except requests.RequestException as e:
            # Error text of requests has the URL, and the URL has the token
            raise TelegramError(_mask(f'Request to Telegram failed: {e}', token)) from None
        try:
            data = resp.json()
        except ValueError:
            data = {}
        if resp.ok and data.get('ok'):
            return data.get('result')

        params = data.get('parameters') or {}
        retry_after = params.get('retry_after')
        if resp.status_code == 429 and attempt == 0 and retry_after and retry_after <= MAX_RETRY_AFTER:
            time.sleep(retry_after)
            continue

        message = f'Telegram sendMessage failed: {resp.status_code} {data.get("description") or resp.reason}'
        if params.get('migrate_to_chat_id'):
            message += f'. The group is now a supergroup, set TG_CHAT_ID={params["migrate_to_chat_id"]}'
        raise TelegramError(_mask(message, token))


# Old name, kept for scripts that already import it
def send_error_to_telegramm(text):
    print(text)
    send_message(text)


def failure_message(job, details):
    return f'FAILED: {job}\nHost: {platform.node()}\nTime: {datetime.now():%Y-%m-%d %H:%M:%S}\n\n{details}'


def notify_failure(job, details):
    """Send a failure message. Never raises: a broken notification must not hide the job error."""
    try:
        send_message(failure_message(job, details))
        return True
    except Exception as e:
        print(f'Could not send Telegram message: {e}', file=sys.stderr)
        return False


def _job_name(func):
    if func.__module__ == '__main__':
        return f'{os.path.basename(sys.argv[0]) or "__main__"}:{func.__qualname__}'
    return f'{func.__module__}.{func.__qualname__}'


def notify_on_error(func=None, *, name=None, reraise=True):
    """Send the traceback to Telegram if the function raises an exception.

    @notify_on_error, or @notify_on_error(name='daily load', reraise=False).
    The exception is raised again by default, so exit codes and logs do not change.
    KeyboardInterrupt and SystemExit are not caught.
    """
    def decorator(f):
        job = name or _job_name(f)

        @functools.wraps(f)
        def wrapper(*args, **kwargs):
            try:
                return f(*args, **kwargs)
            except Exception:
                notify_failure(job, traceback.format_exc())
                if reraise:
                    raise
                return None
        return wrapper

    if func is None:
        return decorator
    return decorator(func)


def run_script(path, args=()):
    """Run a script as __main__, notify if it raises or exits with a non-zero code. Returns the exit code."""
    path = os.path.abspath(path)
    job = os.path.basename(path)
    old_argv, old_path = sys.argv, list(sys.path)
    sys.argv = [path, *args]
    sys.path.insert(0, os.path.dirname(path))
    try:
        runpy.run_path(path, run_name='__main__')
    except SystemExit as e:
        if e.code is None or e.code == 0:
            return 0
        if isinstance(e.code, int):
            notify_failure(job, f'Exited with code {e.code}')
            return e.code
        # sys.exit('message') prints the message and exits with 1
        print(e.code, file=sys.stderr)
        notify_failure(job, f'Exited with message: {e.code}')
        return 1
    except Exception:
        details = traceback.format_exc()
        print(details, file=sys.stderr, end='')
        notify_failure(job, details)
        return 1
    finally:
        sys.argv, sys.path[:] = old_argv, old_path
    return 0


def is_interactive():
    return sys.stdin is not None and sys.stdin.isatty()


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0] in ('-h', '--help'):
        print(USAGE)
        return 0 if argv else 2
    if argv[0] == '--test':
        send_message(f'Test message from error_notification.py on {platform.node()}')
        print('Test message sent')
        return 0
    if argv[0].startswith('-'):
        raise ConfigError(f'Unknown option: {argv[0]}')
    if not os.path.isfile(argv[0]):
        raise ConfigError(f'Script not found: {argv[0]}')
    # Check config before the job runs, not when it fails
    load_config()
    return run_script(argv[0], argv[1:])


def run(argv=None):
    try:
        exit_code = main(argv)
    except ConfigError as e:
        print(f'Config error: {e}')
        exit_code = 2
    except TelegramError as e:
        print(f'Error: {e}')
        exit_code = 1
    except Exception:
        traceback.print_exc()
        exit_code = 1
    # Keep the console open on double-click, do not block cron/Airflow
    if is_interactive():
        input('Press Enter to exit...')
    return exit_code


if __name__ == '__main__':
    sys.exit(run())
