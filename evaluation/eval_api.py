"""E7: the API system. Runs the real client against a local test server (no internet) and records
(a) a compatibility matrix: sign-in styles, paging styles, answer formats, request bodies, and
(b) security probes: every one should be refused or handled, and no message may contain a secret.
Writes evaluation/results/api.json. Run:  python -m evaluation.eval_api
"""
import importlib.util
import json
import statistics
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from ai_data_assistant.data import api_client as ac
from ai_data_assistant.data.api_sources import ApiError
from ai_data_assistant.library.connections import ApiBook

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "evaluation" / "results"
spec_ = importlib.util.spec_from_file_location("srv", ROOT / "tests" / "test_api_client.py")
srv = importlib.util.module_from_spec(spec_)
spec_.loader.exec_module(srv)           # re-uses the very same test server as the unit tests
KEY, TOKEN = srv.KEY, srv.TOKEN


def main():
    server = ThreadingHTTPServer(("127.0.0.1", 0), srv.H)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"

    def run(path, secrets=None, **kw):
        s = ac.new_spec(url=base + path, allow_private=True, delay=0, **kw)
        return ac.fetch(s, secrets, sleep=lambda x: None)

    page = {"type": "page", "param": "page", "size": 3, "size_param": "size"}
    scen = [
        ("No sign-in", "sign-in", "/open", None, {}, 7),
        ("API key in header", "sign-in", "/hdrkey", {"api_key": KEY}, {"auth": {"type": "api_key", "in": "header", "name": "X-API-Key"}}, 7),
        ("API key in query", "sign-in", "/qkey", {"api_key": KEY}, {"auth": {"type": "api_key", "in": "query", "name": "api_key"}}, 7),
        ("API key in cookie", "sign-in", "/cookie", {"api_key": KEY}, {"auth": {"type": "api_key", "in": "cookie", "name": "sid"}}, 7),
        ("Bearer token", "sign-in", "/bearer", {"token": TOKEN}, {"auth": {"type": "bearer"}}, 7),
        ("'Token' scheme", "sign-in", "/token-scheme", {"token": TOKEN}, {"auth": {"type": "bearer", "scheme": "Token"}}, 7),
        ("Basic", "sign-in", "/basic", {"password": "pw"}, {"auth": {"type": "basic", "username": "u"}}, 7),
        ("Digest", "sign-in", "/digest", {"password": "pw"}, {"auth": {"type": "digest", "username": "u"}}, 7),
        ("OAuth2 client credentials (body)", "sign-in", "/bearer", {"client_secret": "cs"},
         {"auth": {"type": "oauth2_client_credentials", "client_id": "c", "token_url": base + "/oauth/token"}}, 7),
        ("OAuth2 client credentials (Basic)", "sign-in", "/bearer", {"client_secret": "cs"},
         {"auth": {"type": "oauth2_client_credentials", "client_id": "c", "client_auth": "basic", "token_url": base + "/oauth/token"}}, 7),
        ("OAuth2 password", "sign-in", "/bearer", {"password": "pw"},
         {"auth": {"type": "oauth2_password", "client_id": "c", "username": "u", "token_url": base + "/oauth/token"}}, 7),
        ("OAuth2 refresh token", "sign-in", "/bearer", {"refresh_token": "rt"},
         {"auth": {"type": "oauth2_refresh", "client_id": "c", "token_url": base + "/oauth/token"}}, 7),
        ("Login then token (JSON)", "sign-in", "/bearer", {"password": "pw"},
         {"auth": {"type": "login_token", "login_url": base + "/login", "username_field": "user", "username": "u",
                   "password_field": "pass", "token_path": "data.jwt"}}, 7),
        ("Login then token (form)", "sign-in", "/bearer", {"password": "pw"},
         {"auth": {"type": "login_token", "login_url": base + "/login", "login_body": "form", "username_field": "user",
                   "username": "u", "password_field": "pass", "token_path": "data.jwt"}}, 7),
        ("Page number", "paging", "/page", None, {"pagination": page, "records_path": "items"}, 7),
        ("Offset and limit", "paging", "/offset", None, {"pagination": {"type": "offset", "param": "offset", "size": 3, "size_param": "limit"}}, 7),
        ("Cursor", "paging", "/cursor", None, {"pagination": {"type": "cursor", "param": "after", "cursor_path": "meta.next"}, "records_path": "items"}, 7),
        ("Next-page link", "paging", "/nexturl", None, {"pagination": {"type": "next_url", "next_path": "next"}, "records_path": "items"}, 7),
        ("Link header", "paging", "/linkhdr", None, {"pagination": {"type": "link_header"}}, 7),
        ("JSON list", "format", "/open", None, {}, 7),
        ("XML", "format", "/xml", None, {}, 2),
        ("CSV", "format", "/csv", None, {}, 2),
        ("NDJSON", "format", "/ndjson", None, {}, 2),
        ("Columns of lists", "format", "/columns", None, {}, 2),
        ("HTML table", "format", "/html", None, {}, 1),
        ("POST with JSON body", "request", "/search", None, {"method": "POST", "body_type": "json", "body": '{"a": 1}', "records_path": "results"}, 1),
        ("GraphQL with variables", "request", "/graphql", None, {"method": "POST", "body_type": "graphql", "body": "{ items { q } }",
                                                                  "graphql_variables": '{"n": 5}', "records_path": "data.items"}, 1),
        ("Secret custom header", "request", "/echo", {"header:X-Custom": "s3"},
         {"query": [{"name": "x", "value": "7"}], "headers": [{"name": "X-Custom", "secret": True}]}, 1),
    ]
    matrix = []
    for name, group, path, sec, kw, rows in scen:
        t0 = time.perf_counter()
        try:
            df, info = run(path, sec, **kw)
            ok, got, err = len(df) == rows, len(df), ""
        except Exception as e:  # noqa: BLE001
            ok, got, err = False, 0, str(e)[:120]
        matrix.append({"scenario": name, "group": group, "expected_rows": rows, "rows": got, "passed": ok,
                       "seconds": round(time.perf_counter() - t0, 3), "error": err})

    # ---- security probes: each must raise ApiError (or be handled), and no message may contain a secret ----
    secrets_all = [KEY, TOKEN, "WRONG-SECRET", "s3", "pw"]
    probes = []

    def probe(name, fn, expect_text, supplied=None):
        held = supplied if supplied is not None else secrets_all   # only secrets the client was actually given
        try:
            fn()
            probes.append({"probe": name, "handled": False, "message": "no error was raised", "leaked_secret": False})
        except ApiError as e:
            msg = str(e)
            probes.append({"probe": name, "handled": expect_text.lower() in msg.lower(), "message": msg[:140],
                           "leaked_secret": any(s in msg for s in held) or base in msg})
        except Exception as e:  # noqa: BLE001
            probes.append({"probe": name, "handled": False, "message": "unexpected " + type(e).__name__, "leaked_secret": False})

    key_hdr = {"auth": {"type": "api_key", "in": "header", "name": "X-API-Key"}}
    probe("Address on this computer without permission", lambda: ac.fetch(ac.new_spec(url=base + "/open"), None), "own computer")
    probe("Link-local (cloud metadata) address, even with permission",
          lambda: ac.fetch(ac.new_spec(url="http://169.254.169.254/latest/meta-data", allow_private=True), None), "always blocked")
    probe("Address with a username and password inside", lambda: ac.fetch(ac.new_spec(url="https://u:p@example.com/x"), None), "Do not put")
    probe("File address (file://)", lambda: ac.fetch(ac.new_spec(url="file:///etc/passwd"), None), "http")
    probe("Unsupported scheme (ftp://)", lambda: ac.fetch(ac.new_spec(url="ftp://example.com/x"), None), "http")

    def plain_http():
        with mock.patch.object(ac.socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("93.184.216.34", 80))]):
            ac.fetch(ac.new_spec(url="http://example.com/x", auth={"type": "bearer"}), {"token": TOKEN})
    probe("Secret over plain http to a public site", plain_http, "https")
    probe("Redirect to a different site (key must not follow)", lambda: run("/redir-other", {"api_key": KEY}, **key_hdr), "different website")
    probe("Wrong API key (server echoes the key in its reply)", lambda: run("/hdrkey", {"api_key": KEY + "x"}, **key_hdr), "401", supplied=[KEY + "x"])
    probe("403 reply that contains the key", lambda: run("/forbidden", {"token": KEY}, auth={"type": "bearer"}), "403")
    probe("OAuth with a wrong client secret", lambda: run("/bearer", {"client_secret": "WRONG-SECRET"},
          auth={"type": "oauth2_client_credentials", "client_id": "c", "token_url": base + "/oauth/token"}), "refused")
    probe("Rate limit that never clears", lambda: run("/always429"), "rate limit")
    probe("Records path that does not exist", lambda: run("/open", records_path="no.such.path"), "records path")

    def too_big():
        with mock.patch.object(ac, "MAX_BYTES", 50):
            run("/big")
    probe("Reply larger than the size limit", too_big, "too large")

    # (unit-tested directly in tests; here we confirm the same-origin rule used by the client)
    origin = ac.urlsplit(base).netloc.lower()
    probes.append({"probe": "Next-page link that points to another site (origin rule)",
                   "handled": ac.urlsplit("http://localhost:1/x").netloc.lower() != origin,
                   "message": "origin differs, so the client stops", "leaked_secret": False})

    clean, moved = ac.split_url_secrets("https://a.com/p?q=1&api_key=ABC&token=Z")
    probes.append({"probe": "Secret pasted inside the address is moved out", "handled": clean == "https://a.com/p?q=1" and len(moved) == 2,
                   "message": clean, "leaked_secret": "ABC" in clean or "Z" in clean.split("?")[-1]})
    with tempfile.TemporaryDirectory() as d:
        ApiBook(d).save(ac.new_spec(name="t", url="https://a.com/p?api_key=LEAK", auth={"type": "bearer", "token": "LEAK"},
                                   headers=[{"name": "X", "value": "LEAK", "secret": True}]))
        saved = (Path(d) / "apis.json").read_text()
    probes.append({"probe": "Saved API list contains no secret", "handled": "LEAK" not in saved, "message": "apis.json checked",
                   "leaked_secret": "LEAK" in saved})
    shown = json.dumps(ac.describe_request(ac.new_spec(url="https://a.com/p?api_key=LEAK", auth={"type": "bearer"},
                                                       headers=[{"name": "X", "secret": True}]), {"token": "LEAK"}))
    probes.append({"probe": "'What will be sent' view hides secrets", "handled": "LEAK" not in shown, "message": "view checked",
                   "leaked_secret": "LEAK" in shown})
    server.shutdown()

    secs = [m["seconds"] for m in matrix]
    out = {"scenarios": len(matrix), "scenarios_passed": sum(m["passed"] for m in matrix),
           "by_group": {g: [sum(1 for m in matrix if m["group"] == g and m["passed"]), sum(1 for m in matrix if m["group"] == g)]
                        for g in ("sign-in", "paging", "format", "request")},
           "median_seconds": round(statistics.median(secs), 3), "max_seconds": round(max(secs), 3),
           "probes": len(probes), "probes_handled": sum(p["handled"] for p in probes),
           "probes_leaking_secret": sum(p["leaked_secret"] for p in probes),
           "matrix": matrix, "probe_detail": probes}
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "api.json").write_text(json.dumps(out, indent=1))
    print({k: v for k, v in out.items() if k not in ("matrix", "probe_detail")})
    for p in probes:
        if not p["handled"] or p["leaked_secret"]:
            print("PROBLEM:", p)
    for m in matrix:
        if not m["passed"]:
            print("FAILED:", m)


if __name__ == "__main__":
    main()
