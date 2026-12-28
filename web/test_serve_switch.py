"""The loopback launcher only serves the generated site."""

from contextlib import closing
from http.client import HTTPConnection
from threading import Thread

import pytest
from serve_switch import local_builder


def test_refuse_general_site(tmp_path):
    (tmp_path / "version.json").write_text('{"version":"1"}')
    (tmp_path / "index.html").write_text("Builder")
    with pytest.raises(ValueError, match="switch-only"):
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


def test_full_builder_only_serves_the_two_projects(tmp_path):
    site = tmp_path / "bunker"
    site.mkdir()
    (site / "version.json").write_text('{"jp":{"separateSite":true}}')
    (site / "index.html").write_text("All platforms")
    (tmp_path / "private.apk").write_text("private")
    for path in ("bundles/android.zip", "bundles/ios-framework.zip", "bundles/ios-python.zip", "switch/global.nro.pack"):
        (site / path).parent.mkdir(exist_ok=True)
        (site / path).touch()
    with pytest.raises(ValueError, match="complete"):
        local_builder(tmp_path, full=True)
    jp = tmp_path / "reincomp/switch/jp.nro.pack"
    jp.parent.mkdir(parents=True)
    jp.write_bytes(b"jp")
    with local_builder(tmp_path, full=True) as http:
        assert http.start_path == "/bunker/"
        thread = Thread(target=http.serve_forever, daemon=True)
        thread.start()
        try:
            with closing(HTTPConnection(*http.server_address)) as client:
                for url, expected in (("/bunker/?test", b"All platforms"), ("/reincomp/switch/jp.nro.pack", b"jp")):
                    client.request("GET", url)
                    assert client.getresponse().read() == expected
                for url in ("/", "/private.apk", "/bunker/%2e%2e/private.apk", "/reincomp/"):
                    client.request("GET", url)
                    assert client.getresponse().status == 404
        finally:
            http.shutdown()
            thread.join()
