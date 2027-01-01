import os
import tempfile
import unittest
import urllib.request
import urllib.error
from unittest.mock import patch
from types import SimpleNamespace
from fc_api_budget import observe, summarize

class BudgetTest(unittest.TestCase):
    def test_success_and_failure(self):
        with tempfile.TemporaryDirectory() as root:
            path = root + '/budget.jsonl'
            with patch.dict(os.environ, {'FC_API_BUDGET_FILE': path, 'GITHUB_TOKEN': 'secret'}):
                req = urllib.request.Request('https://api.github.com/repos/a/b?secret=hidden')
                with observe('test', req, 'secret') as record:
                    record(SimpleNamespace(code=200, headers={'X-RateLimit-Remaining': '42'}))
                with self.assertRaises(urllib.error.HTTPError):
                    with observe('test', req, 'secret'):
                        raise urllib.error.HTTPError(req.full_url, 403, 'denied', {}, None)
                with self.assertRaises(OSError):
                    with observe('test', req, 'secret'):
                        raise OSError('secret')
                result = summarize(path)['groups'][0]
                self.assertEqual((result['attempted'], result['completed'], result['errors']), (3, 2, 2))
                with open(path) as f:
                    self.assertNotIn('secret', f.read())

    def test_quota_windows(self):
        with tempfile.TemporaryDirectory() as root:
            path = root + '/budget.jsonl'
            with patch.dict(os.environ, {'FC_API_BUDGET_FILE': path, 'GITHUB_TOKEN': 'secret'}):
                req = urllib.request.Request('https://api.github.com/repos/a/b')
                for reset, used in [(100, 10), (100, 15), (200, 1)]:
                    with observe('test', req, 'secret') as record:
                        record(SimpleNamespace(code=200, headers={
                            'X-RateLimit-Resource': 'core', 'X-RateLimit-Limit': '5000',
                            'X-RateLimit-Reset': str(reset), 'X-RateLimit-Used': str(used),
                            'X-RateLimit-Remaining': str(5000-used)}))
                result = summarize(path)
                self.assertEqual(result['requests_attempted'], 3)
                self.assertEqual(result['missing_quota'], 0)
                self.assertEqual([q['observed_used_delta'] for q in result['quota_observations']], [5, None])

    def test_disabled_and_empty(self):
        with patch.dict(os.environ, {'FC_API_BUDGET_FILE': ''}):
            with observe('test', None, None) as record:
                record(None)
        with tempfile.NamedTemporaryFile() as f:
            self.assertEqual(summarize(f.name)['coverage'], 'no_observations')

    def test_missing_headers_and_original_exception(self):
        with tempfile.TemporaryDirectory() as root:
            path = root + '/budget.jsonl'
            with patch.dict(os.environ, {'FC_API_BUDGET_FILE': path}):
                req = urllib.request.Request('https://api.github.com/repos/a/b')
                with observe('test', req, '') as record:
                    record(SimpleNamespace(code=200))
                original = urllib.error.HTTPError(req.full_url, 403, 'denied', None, None)
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    with observe('test', req, ''):
                        raise original
                self.assertIs(caught.exception, original)
                with patch('fc_api_budget.emit', side_effect=OSError('write failed')):
                    with self.assertRaises(OSError) as caught:
                        with observe('test', req, ''):
                            raise original
                    self.assertIs(caught.exception, original)
                self.assertEqual(summarize(path)['requests_attempted'], 2)

if __name__ == '__main__':
    unittest.main()
