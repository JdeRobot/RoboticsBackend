import io
import json
from unittest.mock import MagicMock, patch

from scripts import check_image_update


def _mock_http_response(body=None, headers=None):
    resp = MagicMock()
    resp.__enter__ = MagicMock(return_value=resp)
    resp.__exit__ = MagicMock(return_value=False)
    payload = json.dumps(body or {}).encode("utf-8")
    resp.read = MagicMock(return_value=payload)
    resp.headers = headers or {}
    return resp


def test_parse_image_ref():
    assert check_image_update.parse_image_ref("jderobot/robotics-backend:latest") == (
        "jderobot/robotics-backend",
        "latest",
    )
    assert check_image_update.parse_image_ref("jderobot/robotics-backend") == (
        "jderobot/robotics-backend",
        "latest",
    )
    assert check_image_update.parse_image_ref("localhost:5000/myimg:v1") == (
        "localhost:5000/myimg",
        "v1",
    )


def test_check_image_up_to_date():
    digest = "sha256:abc123"
    with patch(
        "urllib.request.urlopen",
        side_effect=[
            _mock_http_response(body={"token": "tok"}),
            _mock_http_response(headers={"Docker-Content-Digest": digest}),
        ],
    ), patch.object(check_image_update, "get_local_digests", return_value=[digest]):
        assert check_image_update.check_image("jderobot/robotics-backend:latest") == 0


def test_check_image_outdated():
    with patch(
        "urllib.request.urlopen",
        side_effect=[
            _mock_http_response(body={"token": "tok"}),
            _mock_http_response(headers={"Docker-Content-Digest": "sha256:new"}),
        ],
    ), patch.object(
        check_image_update, "get_local_digests", return_value=["sha256:old"]
    ):
        assert check_image_update.check_image("jderobot/robotics-backend:latest") == 1


def test_check_image_missing_locally():
    with patch(
        "urllib.request.urlopen",
        side_effect=[
            _mock_http_response(body={"token": "tok"}),
            _mock_http_response(headers={"Docker-Content-Digest": "sha256:new"}),
        ],
    ), patch.object(
        check_image_update,
        "get_local_digests",
        side_effect=RuntimeError("No such image"),
    ):
        assert check_image_update.check_image("jderobot/robotics-backend:latest") == 2


def test_get_newest_semver_tag():
    tags_payload = {
        "results": [
            {"name": "latest"},
            {"name": "4.6.2"},
            {"name": "4.10.0"},
            {"name": "beta"},
        ]
    }
    with patch(
        "urllib.request.urlopen", return_value=_mock_http_response(body=tags_payload)
    ):
        assert check_image_update.get_newest_semver_tag("jderobot/robotics-backend") == "4.10.0"
