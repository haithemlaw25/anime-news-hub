"""Security regression tests for scraper URL validation and bounded HTTP fetching."""

import socket
from urllib.parse import urlsplit
from unittest.mock import MagicMock

import pytest

from scraper import fetcher


def _dns_info(address):
    family = socket.AF_INET6 if ":" in address else socket.AF_INET
    return (family, socket.SOCK_STREAM, 6, "", (address, 443))


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/feed.xml",
        "http://10.0.0.8/feed.xml",
        "http://169.254.169.254/latest/meta-data/",
        "http://[::1]/feed.xml",
        "http://[::ffff:127.0.0.1]/feed.xml",
        "http://example.com:8080/feed.xml",
        "https://example.com:8443/feed.xml",
        "http://user:pass@example.com/feed.xml",
        "file:///etc/passwd",
    ],
)
def test_rejects_private_or_disallowed_url_shapes(url):
    assert fetcher._is_public_http_url(url) is False


def test_accepts_public_ipv4_and_ipv6_literals():
    assert fetcher._is_public_http_url("https://1.1.1.1/feed.xml") is True
    assert fetcher._is_public_http_url("https://[2606:4700:4700::1111]/feed.xml") is True


def test_dns_rejects_domain_if_any_answer_is_private(monkeypatch):
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [
            _dns_info("1.1.1.1"),
            _dns_info("192.168.1.10"),
        ],
    )
    assert fetcher._is_public_http_url("https://mixed.example/feed.xml") is False


def test_dns_rejects_ipv4_mapped_private_address(monkeypatch):
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [_dns_info("::ffff:127.0.0.1")],
    )
    assert fetcher._is_public_http_url("https://mapped.example/feed.xml") is False


def test_dns_accepts_only_public_answers(monkeypatch):
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [_dns_info("1.1.1.1"), _dns_info("2606:4700:4700::1111")],
    )
    assert fetcher._is_public_http_url("https://public.example/feed.xml") is True


def _redirect(location):
    response = MagicMock()
    response.status_code = 302
    response.headers = {"Location": location}
    return response


def test_redirects_are_manual_checked_and_responses_closed(monkeypatch):
    monkeypatch.setattr(fetcher, "_is_public_http_url", lambda url: True)
    session = MagicMock()
    redirect = _redirect("https://cdn.example/feed.xml")
    final = MagicMock()
    final.status_code = 200
    final.headers = {}
    session.get.side_effect = [redirect, final]

    response, final_url = fetcher._request_with_safe_redirects(
        session, "https://origin.example/feed.xml", max_redirects=5
    )

    assert response is final
    assert final_url == "https://cdn.example/feed.xml"
    assert redirect.close.call_count == 1
    assert session.get.call_count == 2
    assert all(call.kwargs["allow_redirects"] is False for call in session.get.call_args_list)


def test_redirect_chain_is_limited_and_every_redirect_response_closed(monkeypatch):
    monkeypatch.setattr(fetcher, "_is_public_http_url", lambda url: True)
    session = MagicMock()
    redirects = [_redirect(f"https://cdn{i}.example/feed.xml") for i in range(6)]
    session.get.side_effect = redirects

    response, _ = fetcher._request_with_safe_redirects(
        session, "https://origin.example/feed.xml", max_redirects=5
    )

    assert response is None
    assert session.get.call_count == 6
    assert all(item.close.call_count == 1 for item in redirects)


def test_redirect_to_private_destination_is_rejected_before_request(monkeypatch):
    monkeypatch.setattr(
        fetcher, "_is_public_http_url",
        lambda url: "127.0.0.1" not in url,
    )
    session = MagicMock()
    redirect = _redirect("http://127.0.0.1/admin")
    session.get.side_effect = [redirect]

    response, _ = fetcher._request_with_safe_redirects(
        session, "https://origin.example/feed.xml"
    )

    assert response is None
    assert session.get.call_count == 1
    assert redirect.close.call_count == 1


def test_rss_response_has_independent_eight_mb_limit(monkeypatch):
    response = MagicMock()
    response.status_code = 200
    response.headers = {"Content-Length": str(fetcher.MAX_RSS_RESPONSE_BYTES + 1)}
    monkeypatch.setattr(
        fetcher, "_request_with_safe_redirects", lambda *a, **k: (response, "https://feed.example/rss")
    )
    parse = MagicMock()
    monkeypatch.setattr(fetcher, "parse_rss_content", parse)

    assert fetcher.fetch_rss_with_timeout(
        MagicMock(), "https://feed.example/rss", "Example"
    ) == []
    assert response.close.call_count == 1
    parse.assert_not_called()


@pytest.mark.parametrize(
    ("encoding", "bom"),
    [
        ("utf-16-le", b""),
        ("utf-16-le", b"\\xff\\xfe"),
        ("utf-16-be", b""),
        ("utf-16-be", b"\\xfe\\xff"),
        ("utf-32-le", b""),
        ("utf-32-le", b"\\xff\\xfe\\x00\\x00"),
        ("utf-32-be", b""),
        ("utf-32-be", b"\\x00\\x00\\xfe\\xff"),
    ],
)
def test_rss_rejects_dtd_and_entity_declarations_in_utf16_utf32(encoding, bom):
    payload = '<!DOCTYPE rss [<!ENTITY x "boom">]><rss>&x;</rss>'
    encoded = bom + payload.encode(encoding)
    assert fetcher._is_safe_rss_xml(encoded) is False


@pytest.mark.parametrize(
    ("encoding", "bom"),
    [
        ("utf-16-le", b""),
        ("utf-16-le", b"\\xff\\xfe"),
        ("utf-16-be", b""),
        ("utf-16-be", b"\\xfe\\xff"),
        ("utf-32-le", b""),
        ("utf-32-le", b"\\xff\\xfe\\x00\\x00"),
        ("utf-32-be", b""),
        ("utf-32-be", b"\\x00\\x00\\xfe\\xff"),
    ],
)
def test_rss_accepts_valid_utf16_utf32_xml(encoding, bom):
    payload = '<rss><channel><title>Anime News</title></channel></rss>'
    encoded = bom + payload.encode(encoding)
    assert fetcher._is_safe_rss_xml(encoded) is True


def test_rss_rejects_dtd_and_entity_declarations():
    assert fetcher._is_safe_rss_xml(b"<rss><channel></channel></rss>") is True
    payload = b'<!DOCTYPE rss [<!ENTITY x "boom">]><rss>&x;</rss>'
    assert fetcher._is_safe_rss_xml(payload) is False


def test_rss_fetch_passes_normal_feed_and_closes_response(monkeypatch):
    response = MagicMock()
    response.status_code = 200
    response.headers = {"Content-Length": "30"}
    response.iter_content.return_value = [b"<rss><channel></channel></rss>"]
    monkeypatch.setattr(
        fetcher, "_request_with_safe_redirects", lambda *a, **k: (response, "https://feed.example/rss")
    )
    expected = [{"title": "A story"}]
    parse = MagicMock(return_value=expected)
    monkeypatch.setattr(fetcher, "parse_rss_content", parse)

    result = fetcher.fetch_rss_with_timeout(
        MagicMock(), "https://feed.example/rss", "Example"
    )

    assert result == expected
    parse.assert_called_once()
    assert response.close.call_count == 1

 
def test_rss_rejects_streamed_body_over_limit(monkeypatch):
    response = MagicMock()
    response.status_code = 200
    response.headers = {}
    response.iter_content.return_value = [
        b"x" * (fetcher.MAX_RSS_RESPONSE_BYTES + 1)
    ]
    monkeypatch.setattr(
        fetcher, "_request_with_safe_redirects", lambda *a, **k: (response, "https://feed.example/rss")
    )
    parse = MagicMock()
    monkeypatch.setattr(fetcher, "parse_rss_content", parse)

    assert fetcher.fetch_rss_with_timeout(
        MagicMock(), "https://feed.example/rss", "Example"
    ) == []
    assert response.close.call_count == 1
    parse.assert_not_called()



def test_five_redirects_are_allowed_and_sixth_hop_is_requested(monkeypatch):
    monkeypatch.setattr(fetcher, "_is_public_http_url", lambda url: True)
    session = MagicMock()
    redirects = [
        _redirect(f"https://cdn{i}.example/feed.xml") for i in range(5)
    ]
    final = MagicMock()
    final.status_code = 200
    final.headers = {}
    session.get.side_effect = [*redirects, final]

    response, final_url = fetcher._request_with_safe_redirects(
        session, "https://origin.example/feed.xml", max_redirects=5
    )

    assert response is final
    assert final_url == "https://cdn4.example/feed.xml"
    assert session.get.call_count == 6
    assert all(item.close.call_count == 1 for item in redirects)


def test_configured_rss_sources_use_only_http_s_and_standard_ports():
    for feed_url, *_ in fetcher.RSS_SOURCES:
        parsed = urlsplit(feed_url)
        assert parsed.scheme in {"http", "https"}
        assert parsed.hostname
        assert parsed.port in {None, 80, 443}
