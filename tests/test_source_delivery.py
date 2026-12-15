"""The source emitter waits for a transient outage without counting a second turn."""

from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock, patch, call
from urllib.error import HTTPError, URLError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules/telemetry"))
import emit


class SourceDeliveryTests(unittest.TestCase):
    def test_transient_timeout_reuses_event_and_acknowledges_once(self):
        response = MagicMock()
        response.__enter__.return_value.status = 200
        response.__enter__.return_value.read.return_value = b'{"partialSuccess":{}}'
        request = object()
        with (
            patch(
                "emit.urllib.request.urlopen",
                side_effect=[
                    URLError(ConnectionRefusedError()),
                    TimeoutError(),
                    response,
                ],
            ) as post,
            patch("emit.time.sleep") as pause,
        ):
            emit.deliver(request)
            self.assertEqual(post.call_args_list, [call(request, timeout=8)] * 3)
            self.assertEqual(pause.call_count, 2)

    def test_bound_retries_and_distinguish_permanent_errors(self):
        for error, count in [
            (HTTPError("url", 401, "Unauthorized", None, None), 1),
            (TimeoutError(), 15),
        ]:
            with (
                patch("emit.urllib.request.urlopen", side_effect=error) as post,
                patch("emit.time.sleep"),
            ):
                with self.assertRaises(type(error)):
                    emit.deliver("sample")
                self.assertEqual(post.call_count, count)
        response = MagicMock()
        response.__enter__.return_value.status = 200
        response.__enter__.return_value.read.return_value = (
            b'{"partialSuccess":{"rejectedSpans":"2"}}'
        )
        with patch("emit.urllib.request.urlopen", return_value=response):
            with self.assertRaisesRegex(RuntimeError, "rejected"):
                emit.deliver("sample")
