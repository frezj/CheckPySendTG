"""Example job: fails on purpose to check that the message comes to Telegram.

python example_job.py
"""
import sys
import traceback

from error_notification import is_interactive, notify_on_error


@notify_on_error(name='example_job')
def main():
    print('Loading data...')
    rows = []
    # ZeroDivisionError, the traceback goes to Telegram
    return len(rows) / len(rows)


def run():
    try:
        main()
        exit_code = 0
    except Exception:
        traceback.print_exc()
        exit_code = 1
    # Keep the console open on double-click, do not block cron/Airflow
    if is_interactive():
        input('Press Enter to exit...')
    return exit_code


if __name__ == '__main__':
    sys.exit(run())
