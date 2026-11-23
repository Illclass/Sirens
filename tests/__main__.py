"""Run the suite offline, failing on any attempted external connection."""
import socket
import sys
import unittest
from unittest.mock import patch

from app.paths import PROJECT_ROOT

attempts = []


def blocked(*args, **kwargs):
    attempts.append(True)
    raise AssertionError("Offline tests must not access external services")


with patch.object(socket.socket, "connect", blocked), \
     patch.object(socket.socket, "connect_ex", blocked), \
     patch.object(socket, "create_connection", blocked), \
     patch("dotenv.load_dotenv", return_value=False), \
     patch("psycopg.connect", side_effect=blocked), \
     patch("requests.sessions.Session.send", side_effect=blocked):
    if sys.argv[1:]:
        suite = unittest.defaultTestLoader.loadTestsFromNames(sys.argv[1:])
    else:
        suite = unittest.defaultTestLoader.discover(
            str(PROJECT_ROOT / "tests"), top_level_dir=str(PROJECT_ROOT),
        )

    result = unittest.TextTestRunner(verbosity=2).run(suite)

if attempts:
    print(f"Blocked network attempts: {len(attempts)}", file=sys.stderr)

sys.exit(0 if result.wasSuccessful() and not attempts else 1)
