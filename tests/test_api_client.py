"""API client tests against a real local HTTP server (no internet needed)."""
import base64
import hashlib
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import pytest

from ai_data_assistant.data import api_client as ac
from ai_data_assistant.data.api_sources import ApiError

KEY, TOKEN = "k-SECRET-123", "tok-SECRET-456"
ROWS = [{"id": i, "v": i * 10} for i in range(1, 8)]
hits = {"n429": 0, "stale": 0}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json", extra=None):
        data = body if isinstance(body, bytes) else (body if isinstance(body, str) else json.dumps(body)).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n).decode() if n else ""

    def do_POST(self):
        p, raw = urlsplit(self.path), self.body()
        if p.path == "/oauth/token":
            f = {k: v[0] for k, v in parse_qs(raw).items()}
            if self.headers.get("Authorization", "").startswith("Basic "):
                cid, _, sec = base64.b64decode(self.headers["Authorization"][6:]).decode().partition(":")
                f.update(client_id=cid, client_secret=sec)
            ok = {"client_credentials": f.get("client_secret") == "cs",
                  "password": f.get("username") == "u" and f.get("password") == "pw",
                  "refresh_token": f.get("refresh_token") == "rt"}.get(f.get("grant_type"), False)
            return self.send(200, {"access_token": TOKEN}) if ok else self.send(401, {"error": "bad " + raw})
        if p.path == "/login":
            d = json.loads(raw) if "json" in self.headers.get("Content-Type", "") else {k: v[0] for k, v in parse_qs(raw).items()}
            if d.get("user") == "u" and d.get("pass") == "pw":
                return self.send(200, {"data": {"jwt": TOKEN}})
            return self.send(401, {})
        if p.path == "/graphql":
            d = json.loads(raw)
            return self.send(200, {"data": {"items": [{"q": d["query"], "n": d.get("variables", {}).get("n")}]}})
        if p.path == "/search":
            return self.send(200, {"results": [{"got": json.loads(raw)}]})
        self.send(404, {})

    def do_GET(self):
        p = urlsplit(self.path)
        q = {k: v[0] for k, v in parse_qs(p.query).items()}
        h = self.headers
        path = p.path
        if path == "/open":
            return self.send(200, ROWS)
        if path == "/hdrkey":
            return self.send(200, ROWS) if h.get("X-Api-Key") == KEY else self.send(401, {"e": "no " + KEY})
        if path == "/qkey":
            return self.send(200, ROWS) if q.get("api_key") == KEY else self.send(401, {})
        if path == "/cookie":
            return self.send(200, ROWS) if f"sid={KEY}" in (h.get("Cookie") or "") else self.send(401, {})
        if path == "/bearer":
            return self.send(200, ROWS) if h.get("Authorization") == f"Bearer {TOKEN}" else self.send(401, {})
        if path == "/token-scheme":
            return self.send(200, ROWS) if h.get("Authorization") == f"Token {TOKEN}" else self.send(401, {})
        if path == "/basic":
            want = "Basic " + base64.b64encode(b"u:pw").decode()
            return self.send(200, ROWS) if h.get("Authorization") == want else self.send(401, {})
        if path == "/digest":
            a = h.get("Authorization", "")
            if not a.startswith("Digest"):
                return self.send(401, {}, extra={"WWW-Authenticate": 'Digest realm="r", nonce="n0nce", qop="auth", algorithm=MD5'})
            f = dict(x.strip().split("=", 1) for x in a[7:].split(","))
            f = {k: v.strip('"') for k, v in f.items()}
            ha1 = hashlib.md5(b"u:r:pw").hexdigest()
            ha2 = hashlib.md5(f"GET:{f['uri']}".encode()).hexdigest()
            want = hashlib.md5(f"{ha1}:{f['nonce']}:{f['nc']}:{f['cnonce']}:auth:{ha2}".encode()).hexdigest()
            return self.send(200, ROWS) if f["response"] == want else self.send(401, {})
        if path == "/page":
            pg, size = int(q.get("page", 1)), int(q.get("size", 3))
            return self.send(200, {"items": ROWS[(pg - 1) * size: pg * size]})
        if path == "/offset":
            o, l = int(q.get("offset", 0)), int(q.get("limit", 3))
            return self.send(200, {"data": ROWS[o:o + l]})
        if path == "/cursor":
            i = int(q.get("after", 0))
            nxt = i + 3
            return self.send(200, {"items": ROWS[i:nxt], "meta": {"next": str(nxt) if nxt < len(ROWS) else None}})
        if path == "/nexturl":
            i = int(q.get("i", 0))
            nxt = f"/nexturl?i={i + 3}" if i + 3 < len(ROWS) else None
            return self.send(200, {"items": ROWS[i:i + 3], "next": nxt})
        if path == "/linkhdr":
            i = int(q.get("i", 0))
            extra = {"Link": f'</linkhdr?i={i + 3}>; rel="next"'} if i + 3 < len(ROWS) else {}
            return self.send(200, ROWS[i:i + 3], extra=extra)
        if path == "/loop":
            return self.send(200, {"items": ROWS[:2], "next": "/loop"})
        if path == "/429":
            hits["n429"] += 1
            if hits["n429"] < 2:
                return self.send(429, {}, extra={"Retry-After": "0"})
            return self.send(200, ROWS)
        if path == "/always429":
            return self.send(429, {}, extra={"Retry-After": "0"})
        if path == "/stale":  # token refreshed after first 401
            hits["stale"] += 1
            return self.send(200, ROWS) if h.get("Authorization") == f"Bearer {TOKEN}" else self.send(401, {})
        if path == "/xml":
            return self.send(200, "<root><row><id>1</id><v>5</v></row><row><id>2</id><v>6</v></row></root>", "application/xml")
        if path == "/csv":
            return self.send(200, "id,v\n1,2\n3,4\n", "text/csv")
        if path == "/ndjson":
            return self.send(200, '{"id":1}\n{"id":2}\n', "application/x-ndjson")
        if path == "/columns":
            return self.send(200, {"hourly": {"time": ["a", "b"], "t": [1, 2]}})
        if path == "/html":
            return self.send(200, "<html><table><tr><th>a</th><th>b</th></tr><tr><td>1</td><td>2</td></tr></table></html>", "text/html")
        if path == "/redir-same":
            return self.send(302, b"", extra={"Location": "/open"})
        if path == "/redir-other":
            return self.send(302, b"", extra={"Location": f"http://localhost:{self.server.server_port}/open"})
        if path == "/big":
            return self.send(200, b"[" + b"1," * 100 + b"1]")
        if path == "/echo":
            return self.send(200, [{"q": q.get("x"), "h": h.get("X-Custom")}])
        if path == "/forbidden":
            return self.send(403, "nope " + KEY)
        self.send(404, {})


@pytest.fixture(scope="module")
def base():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def run(base, path, secrets=None, **kw):
    spec = ac.new_spec(url=base + path, allow_private=True, delay=0, **kw)
    return ac.fetch(spec, secrets, sleep=lambda s: None)


def test_none_and_private_blocked(base):
    df, info = run(base, "/open")
    assert len(df) == 7 and info["rows"] == 7 and KEY not in str(info)
    with pytest.raises(ApiError, match="own computer"):
        ac.fetch(ac.new_spec(url=base + "/open"), None)
    with pytest.raises(ApiError, match="always blocked"):
        ac.fetch(ac.new_spec(url="http://169.254.169.254/latest", allow_private=True), None)


@pytest.mark.parametrize("path,auth,sec", [
    ("/hdrkey", {"type": "api_key", "in": "header", "name": "X-API-Key"}, {"api_key": KEY}),
    ("/qkey", {"type": "api_key", "in": "query", "name": "api_key"}, {"api_key": KEY}),
    ("/cookie", {"type": "api_key", "in": "cookie", "name": "sid"}, {"api_key": KEY}),
    ("/bearer", {"type": "bearer"}, {"token": TOKEN}),
    ("/token-scheme", {"type": "bearer", "scheme": "Token"}, {"token": TOKEN}),
    ("/basic", {"type": "basic", "username": "u"}, {"password": "pw"}),
    ("/digest", {"type": "digest", "username": "u"}, {"password": "pw"}),
])
def test_simple_auth(base, path, auth, sec):
    df, _ = run(base, path, sec, auth=auth)
    assert len(df) == 7


def test_wrong_credentials_message_has_no_secret(base):
    with pytest.raises(ApiError) as e:
        run(base, "/hdrkey", {"api_key": KEY + "x"}, auth={"type": "api_key", "in": "header", "name": "X-API-Key"})
    assert "401" in str(e.value)
    with pytest.raises(ApiError) as e:
        run(base, "/forbidden", {"token": KEY}, auth={"type": "bearer"})
    assert KEY not in str(e.value) and "403" in str(e.value)


@pytest.mark.parametrize("typ,auth,sec", [
    ("cc", {"type": "oauth2_client_credentials", "client_id": "c", "scope": "r"}, {"client_secret": "cs"}),
    ("cc-basic", {"type": "oauth2_client_credentials", "client_id": "c", "client_auth": "basic"}, {"client_secret": "cs"}),
    ("pw", {"type": "oauth2_password", "client_id": "c", "username": "u"}, {"password": "pw"}),
    ("rt", {"type": "oauth2_refresh", "client_id": "c"}, {"refresh_token": "rt"}),
])
def test_oauth2(base, typ, auth, sec):
    auth = {**auth, "token_url": base + "/oauth/token"}
    df, _ = run(base, "/bearer", sec, auth=auth)
    assert len(df) == 7


def test_oauth_failure_is_safe(base):
    auth = {"type": "oauth2_client_credentials", "client_id": "c", "token_url": base + "/oauth/token"}
    with pytest.raises(ApiError) as e:
        run(base, "/bearer", {"client_secret": "WRONG-SECRET"}, auth=auth)
    assert "WRONG-SECRET" not in str(e.value) and "refused" in str(e.value)


@pytest.mark.parametrize("body", ["json", "form"])
def test_login_token(base, body):
    auth = {"type": "login_token", "login_url": base + "/login", "login_body": body, "username_field": "user",
            "username": "u", "password_field": "pass", "token_path": "data.jwt"}
    df, _ = run(base, "/bearer", {"password": "pw"}, auth=auth)
    assert len(df) == 7


def test_pagination_types(base):
    df, i = run(base, "/page", pagination={"type": "page", "param": "page", "size": 3, "size_param": "size"},
                records_path="items")
    assert list(df["id"]) == list(range(1, 8)) and i["pages"] == 3
    df, _ = run(base, "/offset", pagination={"type": "offset", "param": "offset", "size": 3, "size_param": "limit"})
    assert len(df) == 7
    df, _ = run(base, "/cursor", pagination={"type": "cursor", "param": "after", "cursor_path": "meta.next"},
                records_path="items")
    assert len(df) == 7
    df, _ = run(base, "/nexturl", pagination={"type": "next_url", "next_path": "next"}, records_path="items")
    assert len(df) == 7
    df, _ = run(base, "/linkhdr", pagination={"type": "link_header"})
    assert len(df) == 7


def test_limits_and_loop_guard(base):
    df, i = run(base, "/page", pagination={"type": "page", "param": "page", "size": 3, "size_param": "size"},
                records_path="items", max_rows=4)
    assert len(df) == 4 and i["truncated"]
    df, i = run(base, "/loop", pagination={"type": "next_url", "next_path": "next"}, records_path="items")
    assert i["pages"] <= 2
    df, i = run(base, "/page", pagination={"type": "page", "param": "page", "size": 3, "size_param": "size"},
                records_path="items", max_pages=2)
    assert i["pages"] == 2


def test_retry_and_rate_limit(base):
    hits["n429"] = 0
    assert len(run(base, "/429")[0]) == 7
    with pytest.raises(ApiError, match="rate limit"):
        run(base, "/always429")


def test_formats(base):
    assert list(run(base, "/xml")[0]["id"]) == ["1", "2"] or list(run(base, "/xml")[0]["id"]) == [1, 2]
    assert len(run(base, "/csv")[0]) == 2
    assert len(run(base, "/ndjson")[0]) == 2
    assert list(run(base, "/columns")[0].columns) == ["time", "t"]
    assert list(run(base, "/html")[0].columns) == ["a", "b"]
    assert len(run(base, "/open", response_format="json", records_path="[2]")[0]) == 1
    with pytest.raises(ApiError, match="records path"):
        run(base, "/open", records_path="nothing.here")


def test_post_bodies(base):
    df, _ = run(base, "/graphql", method="POST", body_type="graphql", body="{ items { q } }",
                graphql_variables='{"n": 5}', records_path="data.items")
    assert df.iloc[0]["n"] == 5
    df, _ = run(base, "/search", method="POST", body_type="json", body='{"a": 1}', records_path="results")
    assert "got.a" in df.columns or "got" in df.columns


def test_custom_params_headers_secret_items(base):
    df, _ = run(base, "/echo", {"header:X-Custom": "s3"}, query=[{"name": "x", "value": "7"}],
                headers=[{"name": "X-Custom", "secret": True}])
    assert df.iloc[0]["q"] == "7" and df.iloc[0]["h"] == "s3"


def test_redirects(base):
    assert len(run(base, "/redir-same")[0]) == 7
    with pytest.raises(ApiError, match="different website"):
        run(base, "/redir-other", {"api_key": KEY}, auth={"type": "api_key", "in": "header", "name": "X-API-Key"})


def test_unauthorized_token_refresh(base):
    auth = {"type": "login_token", "login_url": base + "/login", "username_field": "user", "username": "u",
            "password_field": "pass", "token_path": "data.jwt"}
    assert len(run(base, "/stale", {"password": "pw"}, auth=auth)[0]) == 7


def test_validation_messages():
    assert "address" in ac.validate_spec(ac.new_spec())
    assert "Do not put" in ac.validate_spec(ac.new_spec(url="https://u:p@x.com/"))
    assert "API key" in ac.validate_spec(ac.new_spec(url="https://x.com", auth={"type": "api_key", "in": "header", "name": "K"}))
    assert "GET request" in ac.validate_spec(ac.new_spec(url="https://x.com", body_type="json", body="{}"))
    assert "not valid JSON" in ac.validate_spec(ac.new_spec(url="https://x.com", method="POST", body_type="json", body="{"))
    assert ac.validate_spec(ac.new_spec(url="https://x.com", auth={"type": "bearer"}), {"token": "t"}) is None
    assert "http" in ac.validate_spec(ac.new_spec(url="ftp://x.com"))


def test_plain_http_secret_to_public_host_refused(monkeypatch):
    monkeypatch.setattr(ac.socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("93.184.216.34", 80))])
    spec = ac.new_spec(url="http://example.com/x", auth={"type": "bearer"})
    with pytest.raises(ApiError, match="https"):
        ac.fetch(spec, {"token": "t"})


def test_url_secret_split_and_labels():
    clean, moved = ac.split_url_secrets("https://a.com/p?q=1&api_key=ABC&token=Z")
    assert clean == "https://a.com/p?q=1" and dict(moved) == {"api_key": "ABC", "token": "Z"}
    assert ac.safe_label("https://user:pw@a.com:8080/p?key=1#f") == "https://a.com:8080/p"


def test_public_spec_and_description_hide_secrets():
    spec = ac.new_spec(url="https://a.com/p", auth={"type": "bearer", "scheme": "Bearer", "token": "LEAK"},
                       headers=[{"name": "X", "value": "LEAK2", "secret": True}])
    saved = json.dumps(ac.public_spec(spec))
    assert "LEAK" not in saved
    assert "LEAK" not in json.dumps(ac.describe_request(spec, {"token": "LEAK"}))


def test_size_cap(base, monkeypatch):
    monkeypatch.setattr(ac, "MAX_BYTES", 50)
    with pytest.raises(ApiError, match="too large"):
        run(base, "/big")


def test_apibook_never_stores_secrets(tmp_path):
    from ai_data_assistant.library.connections import ApiBook
    book = ApiBook(tmp_path)
    spec = ac.new_spec(name="My API", url="https://a.com/p?api_key=LEAK&x=1", auth={"type": "bearer", "token": "LEAK"},
                       headers=[{"name": "X", "value": "LEAK", "secret": True}])
    book.save(spec)
    assert "LEAK" not in (tmp_path / "apis.json").read_text()
    assert book.list()[0]["name"] == "My API"
    book.remove("My API")
    assert book.list() == []
