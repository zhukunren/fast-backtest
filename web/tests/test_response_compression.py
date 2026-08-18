import gzip

from flask import Flask, request
from werkzeug.wrappers import Response

from web.response_compression import compress_response


def test_compress_response_only_when_gzip_is_accepted():
    app = Flask(__name__)
    payload = ("策略目录" * 800).encode("utf-8")

    with app.test_request_context(headers={"Accept-Encoding": "gzip"}):
        response = compress_response(
            Response(payload, mimetype="application/json"),
            request=request,
        )

    assert response.headers["Content-Encoding"] == "gzip"
    assert response.headers["Vary"] == "Accept-Encoding"
    assert gzip.decompress(response.get_data()) == payload


def test_compress_response_leaves_clients_without_gzip_untouched():
    app = Flask(__name__)
    payload = b"x" * 4096

    with app.test_request_context(headers={"Accept-Encoding": "identity"}):
        response = compress_response(
            Response(payload, mimetype="application/json"),
            request=request,
        )

    assert response.get_data() == payload
    assert "Content-Encoding" not in response.headers
