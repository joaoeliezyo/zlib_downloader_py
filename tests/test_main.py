import unittest
from unittest.mock import Mock

from main import has_download_limit, parse_links, parse_progress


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

        self.assertTrue(has_download_limit(page))

    def test_returns_false_when_the_limit_section_is_absent(self):
        page = Mock()
        page.locator.return_value.count.return_value = 0

        self.assertFalse(has_download_limit(page))


if __name__ == "__main__":
    unittest.main()
