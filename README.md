# CheckPySendTG

Send a Telegram message when a Python job fails.

Scheduled scripts (cron, Windows Task Scheduler, Airflow `BashOperator`) often fail silently: the log is on a server nobody opens, and you learn about it when a report is empty. `error_notification.py` sends the traceback to a Telegram chat at the moment of the failure, with the job name, host and time.

Two ways to use it:

- **Runner.** `python error_notification.py job.py` runs any script without changes to it.
- **Decorator.** `@notify_on_error` on the main function of your script.

## Setup

Python 3.8 or newer.

```bash
pip install -r requirements.txt
```

1. Create a bot with [@BotFather](https://t.me/BotFather) (`/newbot`) and copy the token.
2. Add the bot to the group where the alerts should go. For a channel, the bot must be an admin to post.
3. Get the chat id: send a command to the bot in the group, for example `/start@your_bot`, then open `https://api.telegram.org/bot<TOKEN>/getUpdates` in a browser and find `"chat":{"id":...}`. Group ids are negative, supergroup ids start with `-100`.
4. Copy `.env.example` to `.env` next to `error_notification.py` and fill it in, or set the same variables in the environment. `.env` is in `.gitignore`, do not commit it.
5. Check: `python error_notification.py --test` sends a test message.

| Variable | Required | Description |
|---|---|---|
| `TG_BOT_TOKEN` | yes | Bot token from @BotFather |
| `TG_CHAT_ID` | yes | Chat id (number) or `@channelusername` |
| `TG_THREAD_ID` | no | Topic id, if the group has topics |

Environment variables win over values in `.env`. `python-dotenv` is optional: without it only the environment is read.

## Runner

```bash
python error_notification.py path/to/job.py --job-arg value
```

- Runs `job.py` as `__main__` with its own arguments. The folder of the script is added to `sys.path`, so its local imports work.
- Sends a message if the script raises an exception or calls `sys.exit()` with a non-zero code.
- Exit code is the exit code of the script (1 on exception), so cron and Airflow still see the failure.
- Config is checked before the script starts. Without `TG_BOT_TOKEN` or `TG_CHAT_ID` the script does not run, exit code 2.

Windows Task Scheduler: program `python.exe`, arguments `C:\scripts\error_notification.py C:\scripts\job.py`.

## Decorator

Copy `error_notification.py` next to your script.

```python
from error_notification import notify_on_error


@notify_on_error
def main():
    ...


# Or with a readable name, and without raising the error again
@notify_on_error(name='daily sales load', reraise=False)
def load_sales():
    ...
```

- By default the exception is raised again after the message, so logs and exit codes do not change.
- Only `Exception` is caught. `KeyboardInterrupt` and `SystemExit` pass through.
- If the message cannot be sent (no network, wrong token), the reason is printed to stderr and the original exception is raised as before. A broken alert never hides the job error.

`example_job.py` fails on purpose. Run it to see what the message looks like.

Use the runner or the decorator, not both for one job, or you get two messages.

To send any text, not only errors:

```python
from error_notification import send_message

send_message('Load finished: 1520 rows')
```

`send_error_to_telegramm(text)`, the old function name, still works.

## Message

```text
FAILED: daily sales load
Host: etl-server-01
Time: 2026-12-15 03:00:12

Traceback (most recent call last):
  ...
ZeroDivisionError: division by zero
```

Time is local time of the host.

## Gotchas

- **Message length.** Telegram accepts up to 4096 characters per message. Longer text is cut in the middle: the start (job, host) and the end of the traceback (the actual error) are kept.
- **Plain text.** No `parse_mode`, so `<`, `>` and `_` in tracebacks do not break the message.
- **Flood control.** On `429 Too Many Requests` the script waits `retry_after` seconds once, if it is 60 seconds or less, then gives up.
- **Group upgraded to supergroup.** The chat id changes, and Telegram returns the new one. The error text tells you which `TG_CHAT_ID` to set.
- **Token in logs.** The bot token is part of the API URL. Error texts from the script replace it with `***`.
- **Proxy.** If `api.telegram.org` is blocked on the server, set `HTTPS_PROXY`. `requests` reads it from the environment. For a SOCKS proxy install `requests[socks]`.

## Tests

```bash
pip install -r requirements-dev.txt
ruff check .
pytest
```

HTTP calls to Telegram are mocked with `responses`. CI runs the same on every push and pull request.

## License

Public domain, see [LICENSE](LICENSE).
