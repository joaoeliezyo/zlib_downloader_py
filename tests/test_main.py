import threading
import unittest
from unittest.mock import Mock

from main import (
    click_and_wait_for_download_or_limit,
    parse_links,
    parse_progress,
    wait_for_download_result,
)


class ParseLinksTests(unittest.TestCase):
    def test_accepts_more_than_ten_links(self):
        links = [f"https://example.com/book/{index}" for index in range(25)]

        self.assertEqual(parse_links("\n".join(links)), links)

    def test_rejects_non_http_links(self):
        with self.assertRaisesRegex(ValueError, "Link inválido"):
            parse_links("ftp://example.com/book")


class ParseProgressTests(unittest.TestCase):
    def test_converts_in_progress_item_to_interrupted(self):
        items, download_dir = parse_progress(
            {
                "version": 1,
                "download_dir": "C:\\Downloads",
                "items": [
                    {"url": "https://example.com/book/1", "status": "success"},
                    {"url": "https://example.com/book/2", "status": "downloading"},
                    {"url": "https://example.com/book/3", "status": "limit_reached"},
                ],
            }
        )

        self.assertEqual(download_dir, "C:\\Downloads")
        self.assertEqual(
            [item.status for item in items],
            ["success", "interrupted", "limit_reached"],
        )

    def test_rejects_unsupported_progress_version(self):
        with self.assertRaisesRegex(ValueError, "inválido ou não suportado"):
            parse_progress({"version": 2, "download_dir": "C:\\Downloads", "items": []})


class DownloadLimitTests(unittest.TestCase):
    def test_detects_the_limit_error_section(self):
        page = Mock()
        page.locator.return_value.count.return_value = 1

        self.assertTrue(wait_for_download_result(page))
        page.wait_for_function.assert_called_once()

    def test_returns_false_when_the_limit_section_is_absent(self):
        page = Mock()
        page.locator.return_value.count.return_value = 0

        self.assertFalse(wait_for_download_result(page))
        page.wait_for_function.assert_called_once()

    def test_detects_limit_page_after_download_button_click(self):
        page = Mock()
        events = []
        page.locator.return_value.count.side_effect = lambda: events.append("check") or 1
        button = Mock()
        button.click.side_effect = lambda: events.append("click")

        download, limit_reached = click_and_wait_for_download_or_limit(
            page, button, threading.Event()
        )

        self.assertIsNone(download)
        self.assertTrue(limit_reached)
        button.click.assert_called_once()
        self.assertEqual(events, ["click", "check"])
        page.remove_listener.assert_called_once()

    def test_returns_download_event_after_button_click(self):
        page = Mock()
        button = Mock()
        download_event = Mock()
        listeners = {}
        page.on.side_effect = lambda name, listener: listeners.update({name: listener})
        button.click.side_effect = lambda: listeners["download"](download_event)

        download, limit_reached = click_and_wait_for_download_or_limit(
            page, button, threading.Event()
        )

        self.assertIs(download, download_event)
        self.assertFalse(limit_reached)
        page.locator.assert_not_called()
        page.remove_listener.assert_called_once()


if __name__ == "__main__":
    unittest.main()
