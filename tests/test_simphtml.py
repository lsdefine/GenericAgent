import unittest

from bs4 import BeautifulSoup

from simphtml import smart_truncate


class SmartTruncateTests(unittest.TestCase):
    def test_single_text_block(self):
        html = '<html><body><pre>' + 'line of text\n' * 5000 + '</pre></body></html>'
        soup = BeautifulSoup(html, 'html.parser')
        smart_truncate(soup, 5000)
        self.assertLessEqual(len(str(soup)), 5000)
        self.assertTrue(soup.body.pre.text.startswith('line of text'))
        self.assertIn('[TRUNCATED ', soup.body.pre.text)

    def test_protected_hint_is_not_cut(self):
        html = '<section><div>[FAKE ELEMENT] ' + 'sample ' * 100 + '</div></section>'
        soup = BeautifulSoup(html, 'html.parser')
        smart_truncate(soup, 100)
        self.assertEqual(str(soup), html)
