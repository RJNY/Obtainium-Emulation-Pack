import unittest
from unittest import mock
from urllib.error import HTTPError, URLError

import http_client

OK = http_client.Response(b'{"ok": true}', {}, "https://example.com")


class TimeoutRetryTest(unittest.TestCase):
    def setUp(self) -> None:
        sleep = mock.patch.object(http_client.time, "sleep")
        self.sleep = sleep.start()
        self.addCleanup(sleep.stop)

    def _fetch_with(self, *outcomes: object) -> tuple[mock.Mock, http_client.Response | None]:
        with mock.patch.object(http_client, "_read_response", side_effect=outcomes) as read:
            return read, http_client.fetch("https://example.com")

    def test_retries_after_a_timeout(self) -> None:
        read, response = self._fetch_with(TimeoutError(), OK)
        self.assertEqual(read.call_count, 2)
        self.assertEqual(response, OK)
        self.sleep.assert_called_once_with(http_client.TIMEOUT_RETRY_DELAYS_SECONDS[0])

    def test_backs_off_between_retries(self) -> None:
        read, response = self._fetch_with(TimeoutError(), TimeoutError(), OK)
        self.assertEqual(read.call_count, 3)
        self.assertEqual(response, OK)
        delays = [call.args[0] for call in self.sleep.call_args_list]
        self.assertEqual(delays, list(http_client.TIMEOUT_RETRY_DELAYS_SECONDS))

    def test_retries_a_wrapped_timeout(self) -> None:
        read, _ = self._fetch_with(URLError(TimeoutError()), OK)
        self.assertEqual(read.call_count, 2)

    def test_gives_up_after_the_last_retry(self) -> None:
        attempts = len(http_client.TIMEOUT_RETRY_DELAYS_SECONDS) + 1
        with self.assertRaises(TimeoutError):
            self._fetch_with(*[TimeoutError()] * attempts)

    def test_does_not_retry_other_errors(self) -> None:
        error = HTTPError("https://example.com", 404, "Not Found", {}, None)
        with (
            mock.patch.object(http_client, "_read_response", side_effect=[error, OK]) as read,
            self.assertRaises(HTTPError),
        ):
            http_client.fetch("https://example.com")
        self.assertEqual(read.call_count, 1)


class RequestHeadersTest(unittest.TestCase):
    def test_identifies_as_obtainium_and_merges_headers(self) -> None:
        with mock.patch.object(http_client, "_read_response", return_value=OK) as read:
            http_client.fetch_json("https://example.com", headers={"X-Test": "1"})
        request = read.call_args.args[0]
        self.assertEqual(request.get_header("User-agent"), http_client.USER_AGENT)
        self.assertEqual(request.get_header("Accept"), "application/json")
        self.assertEqual(request.get_header("X-test"), "1")

    def test_response_decodes_json(self) -> None:
        self.assertEqual(OK.json(), {"ok": True})


if __name__ == "__main__":
    unittest.main()
