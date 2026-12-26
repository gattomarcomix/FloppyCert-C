import unittest
from unittest.mock import Mock, patch
from fc011_source_authorization import authorize_source

class SourceAuthorizationTests(unittest.TestCase):
    def test_head_without_lookup(self):
        lookup, api = Mock(), Mock()
        self.assertEqual(authorize_source({"service":"DEV_TEST"}, api, "", lookup), "branch_head")
        lookup.assert_not_called()
        api.assert_not_called()

    def test_historical_pipeline(self):
        row = dict(id="r1", repository="gattomarcomix/FloppyC", branch="line/test",
                   sha="a"*40, service="DEV_TEST", test="smoke", source_policy="historical_commit")
        path, rev = "inbox/LINE-0/request.json", "b"*40
        request = dict(row, requester="LINE 2", authorized_manifest=path, manifest_revision=rev)
        scope = dict(row, requester="LINE 2", manifest_path=path, manifest_revision=rev)
        scope["request_id"] = scope.pop("id")
        approval = dict(schema_version=1, authority="LINE 0", decision="APPROVED", scope=scope)
        lookup, api = Mock(return_value=approval), Mock()
        with patch("fc011_source_authorization.acquire_manifest", return_value=dict(requester="LINE 2", requests=[row])) as acquire:
            self.assertEqual(authorize_source(request, api, "offline", lookup), "historical_commit")
            acquire.assert_called_once_with(api, "offline", path, rev, rev)
            lookup.assert_called_once_with("r1")
        with patch("fc011_source_authorization.acquire_manifest") as acquire:
            with self.assertRaises(ValueError):
                authorize_source(request, api, "offline", Mock(return_value=None))
            acquire.assert_not_called()
        with patch("fc011_source_authorization.acquire_manifest", return_value={"requests":[]}):
            with self.assertRaises(ValueError):
                authorize_source(request, api, "offline", lookup)
