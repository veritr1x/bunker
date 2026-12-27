"""The loopback launcher only serves the generated site."""

from contextlib import closing
from http.client import HTTPConnection
from threading import Thread

import pytest
from serve_switch import local_builder


def test_refuse_general_site(tmp_path):
    (tmp_path / "version.json").write_text('{"version":"1"}')
    (tmp_path / "index.html").write_text("Builder")
    with pytest.raises(ValueError):
        local_builder(tmp_path)


def test_switch_site(tmp_path):
    (tmp_path / "version.json").write_text('{"switchOnly":true}')
    (tmp_path / "index.html").write_text("Builder")
    (tmp_path / "runtime.mjs").write_text("export {}")
    (tmp_path / "nested").mkdir()
    with local_builder(tmp_path) as http:
        assert http.server_address[0] == "127.0.0.1"
        thread = Thread(target=http.serve_forever, daemon=True)
        thread.start()
        try:
            with closing(HTTPConnection(*http.server_address, timeout=5)) as client:
                client.request("GET", "/")
                response = client.getresponse()
                assert response.read() == b"Builder"
                client.request("HEAD", "/runtime.mjs")
                assert client.getresponse().getheader("Content-Type") == "text/javascript"
                client.request("GET", "/nested/")
                assert client.getresponse().status == 404
                client.request("GET", "/", headers={"Host": "another.invalid"})
                assert client.getresponse().status == 400
                client.request("POST", "/")
                assert client.getresponse().status == 501
        finally:
            http.shutdown()
            thread.join()
