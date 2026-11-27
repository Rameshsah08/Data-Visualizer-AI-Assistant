"""A general API client: fetch data from almost any web API and turn it into a pandas table.

You describe the request in a plain dictionary (a "spec"): the URL, the method, the authentication, extra
headers/parameters, an optional body, how to read the answer and how to page through many results.
The spec holds NO secrets. Passwords, keys and tokens are passed separately, in a `secrets` dictionary that comes
from the session's SecretStore, so the spec can be saved to disk and shown on screen safely.

Authentication types (see AUTH_TYPES): none, API key (header / query / cookie), bearer token or any
"Scheme token" header, basic (username + password), digest, OAuth 2.0 (client credentials, password, refresh token),
and "log in first, then use the token" (the common JWT pattern).

Not supported, on purpose or for now: browser-based OAuth sign-in (paste the access token instead), AWS request
signing, client certificates (mTLS), and web pages that build their content with JavaScript.
Only reading is supported: methods are GET and POST (many search APIs read data with POST).

Safety rules built in:
- addresses that point to your own computer or a private network are blocked unless you tick the box for it
  (link-local addresses such as cloud metadata services are always blocked);
- credentials are only sent over https (or to your own computer/network);
- redirects are followed only within the same website, so a key can never be passed on to another site;
- the response size is capped, requests have time limits, rate limits and server errors are retried politely;
- error messages never contain the URL or a secret; the API's reply is treated as DATA, never as instructions.
"""
import io
import ipaddress
import json
import re
import socket
import time
from urllib.parse import parse_qsl, urljoin, urlsplit

import pandas as pd
import requests

from ai_data_assistant.core.security import SecretStore, redact
from ai_data_assistant.data.api_sources import ApiError, to_dataframe

MAX_BYTES = 25_000_000     # largest single response we will read
MAX_REDIRECTS = 5
RESPONSE_FORMATS = ["auto", "json", "ndjson", "csv", "xml", "html_table"]
PAGINATION_TYPES = {
    "none": "No paging (one request)",
    "page": "Page number (?page=1, 2, 3 ...)",
    "offset": "Offset and limit (?offset=0, 100, 200 ...)",
    "cursor": "Cursor / token from the reply",
    "next_url": "Next-page link inside the reply",
    "link_header": "Link header (rel=\"next\")",
}
# Query parameters that usually carry a secret. If one is pasted into the URL it is moved to the secret fields.
SECRET_PARAM_NAMES = {"key", "apikey", "api_key", "api-key", "token", "access_token", "auth", "appid", "app_id",
                      "secret", "client_secret", "password", "pwd", "signature", "sig", "x-api-key", "subscription-key"}

# What each authentication type needs. Fields marked secret live in the SecretStore and are never saved.
AUTH_TYPES = {
    "none": {"label": "No authentication", "fields": []},
    "api_key": {"label": "API key", "fields": [
        {"key": "in", "label": "Send the key in", "choices": ["header", "query", "cookie"], "default": "header"},
        {"key": "name", "label": "Name of the header / parameter / cookie", "default": "X-API-Key"},
        {"key": "api_key", "label": "API key", "secret": True}]},
    "bearer": {"label": "Bearer token (or other 'Scheme token')", "fields": [
        {"key": "scheme", "label": "Scheme", "default": "Bearer"},
        {"key": "token", "label": "Token", "secret": True}]},
    "basic": {"label": "Basic (username and password)", "fields": [
        {"key": "username", "label": "Username"},
        {"key": "password", "label": "Password", "secret": True}]},
    "digest": {"label": "Digest (username and password)", "fields": [
        {"key": "username", "label": "Username"},
        {"key": "password", "label": "Password", "secret": True}]},
    "oauth2_client_credentials": {"label": "OAuth 2.0: client credentials", "fields": [
        {"key": "token_url", "label": "Token URL"},
        {"key": "client_id", "label": "Client ID"},
        {"key": "client_secret", "label": "Client secret", "secret": True},
        {"key": "scope", "label": "Scope (optional)", "optional": True},
        {"key": "audience", "label": "Audience (optional)", "optional": True},
        {"key": "client_auth", "label": "Send client ID and secret", "choices": ["body", "basic"], "default": "body"}]},
    "oauth2_password": {"label": "OAuth 2.0: username and password", "fields": [
        {"key": "token_url", "label": "Token URL"},
        {"key": "client_id", "label": "Client ID"},
        {"key": "client_secret", "label": "Client secret (if any)", "secret": True, "optional": True},
        {"key": "username", "label": "Username"},
        {"key": "password", "label": "Password", "secret": True},
        {"key": "scope", "label": "Scope (optional)", "optional": True}]},
    "oauth2_refresh": {"label": "OAuth 2.0: refresh token", "fields": [
        {"key": "token_url", "label": "Token URL"},
        {"key": "client_id", "label": "Client ID"},
        {"key": "client_secret", "label": "Client secret (if any)", "secret": True, "optional": True},
        {"key": "refresh_token", "label": "Refresh token", "secret": True},
        {"key": "scope", "label": "Scope (optional)", "optional": True}]},
    "login_token": {"label": "Log in first, then use the token", "fields": [
        {"key": "login_url", "label": "Login URL"},
        {"key": "login_body", "label": "Send the login as", "choices": ["json", "form"], "default": "json"},
        {"key": "username_field", "label": "Username field name", "default": "username"},
        {"key": "username", "label": "Username"},
        {"key": "password_field", "label": "Password field name", "default": "password"},
        {"key": "password", "label": "Password", "secret": True},
        {"key": "token_path", "label": "Where the token is in the reply", "default": "access_token"},
        {"key": "header_name", "label": "Send the token in header", "default": "Authorization"},
        {"key": "prefix", "label": "Text before the token", "default": "Bearer "}]},
}


def secret_fields(auth_type):
    """Names of the secret fields of an authentication type."""
    return [f["key"] for f in AUTH_TYPES[auth_type]["fields"] if f.get("secret")]


# ---------------------------------------------------------------------------------------------- spec helpers
def new_spec(**overrides):
    """A blank spec with every setting at its default."""
    spec = {"name": "", "url": "", "method": "GET", "query": [], "headers": [], "form": [], "body_type": "none",
            "body": "", "graphql_variables": "", "auth": {"type": "none"}, "response_format": "auto",
            "records_path": "", "pagination": {"type": "none"}, "max_pages": 10, "max_rows": 5000,
            "timeout": 20, "delay": 0.2, "allow_private": False}
    spec.update(overrides)
    return spec


def public_spec(spec):
    """A copy of the spec that is safe to save: no secret values anywhere."""
    out = json.loads(json.dumps(spec))
    auth = out.get("auth") or {"type": "none"}
    secrets = set(secret_fields(auth.get("type", "none")) if auth.get("type", "none") in AUTH_TYPES else [])
    out["auth"] = {k: v for k, v in auth.items() if k not in secrets}
    for section in ("query", "headers", "form"):
        for item in out.get(section) or []:
            if item.get("secret"):
                item["value"] = ""
    return out


def safe_label(url):
    """The address without user info, query string or fragment: safe to show and to store as a data name."""
    p = urlsplit(str(url))
    return f"{p.scheme}://{p.hostname or ''}{(':' + str(p.port)) if p.port else ''}{p.path}"


def split_url_secrets(url):
    """Move secret-looking query parameters out of the URL. Returns (clean_url, [(name, value), ...])."""
    p = urlsplit(str(url).strip())
    keep, moved = [], []
    for name, value in parse_qsl(p.query, keep_blank_values=True):
        (moved if name.lower() in SECRET_PARAM_NAMES else keep).append((name, value))
    if not moved:
        return str(url).strip(), []
    query = "&".join(f"{n}={v}" for n, v in keep)
    clean = f"{p.scheme}://{p.netloc}{p.path}" + (f"?{query}" if query else "")
    return clean, moved


def _mask(text, secrets):
    store = SecretStore()
    for k, v in (secrets or {}).items():
        store.set(k, v)
    return redact(str(text), store)


def describe_request(spec, secrets=None):
    """What will be sent, with every secret hidden (for showing on screen)."""
    spec = _normalise(spec)
    secrets = secrets or {}
    a = spec["auth"]
    hide = lambda it, section: ("••••" if it.get("secret") else it.get("value", ""))  # noqa: E731
    return {"method": spec["method"], "url": safe_label(spec["url"]),
            "auth": AUTH_TYPES.get(a.get("type", "none"), {"label": "?"})["label"],
            "headers": {i["name"]: hide(i, "h") for i in spec["headers"] if i.get("name")},
            "query": {i["name"]: hide(i, "q") for i in spec["query"] if i.get("name")},
            "body_type": spec["body_type"], "paging": PAGINATION_TYPES.get(spec["pagination"].get("type", "none"))}


def _normalise(spec):
    base = new_spec()
    out = {**base, **(spec or {})}
    out["auth"] = {"type": "none", **(out.get("auth") or {})}
    out["pagination"] = {"type": "none", **(out.get("pagination") or {})}
    for k in ("query", "headers", "form"):
        out[k] = [dict(i) for i in (out.get(k) or [])]
    out["method"] = str(out["method"]).upper()
    out["url"] = str(out["url"]).strip()
    return out


def validate_spec(spec, secrets=None):
    """Return a plain-English problem with the request, or None if it is complete."""
    spec, secrets = _normalise(spec), secrets or {}
    if not spec["url"]:
        return "Please enter the API address (URL)."
    p = urlsplit(spec["url"])
    if p.scheme not in ("http", "https") or not p.hostname:
        return "The address must start with http:// or https:// and include a website name."
    if p.username or p.password:
        return "Do not put a username or password in the URL. Use the Authentication tab instead."
    if spec["method"] not in ("GET", "POST"):
        return "Only GET and POST requests are supported (this tool reads data)."
    a = spec["auth"]
    t = a.get("type", "none")
    if t not in AUTH_TYPES:
        return "Unknown authentication type."
    missing = []
    for f in AUTH_TYPES[t]["fields"]:
        if f.get("optional") or f.get("choices") and f["key"] in a:
            continue
        have = secrets.get(f["key"]) if f.get("secret") else a.get(f["key"], f.get("default"))
        if not str(have or "").strip():
            missing.append(f["label"])
    if missing:
        return "Please fill in: " + ", ".join(missing) + "."
    for section, prefix in (("headers", "header"), ("query", "query"), ("form", "form")):
        for it in spec[section]:
            if it.get("secret") and it.get("name") and not secrets.get(f"{prefix}:{it['name']}"):
                return f"Please enter the value of the secret {prefix} '{it['name']}'."
    if spec["body_type"] == "json":
        try:
            json.loads(spec["body"] or "null")
        except ValueError:
            return "The request body is not valid JSON."
    if spec["body_type"] == "graphql":
        if not spec["body"].strip():
            return "Please enter the GraphQL query."
        if spec["graphql_variables"].strip():
            try:
                json.loads(spec["graphql_variables"])
            except ValueError:
                return "The GraphQL variables are not valid JSON."
        if spec["method"] != "POST":
            return "GraphQL requests must use POST."
    if spec["body_type"] != "none" and spec["method"] == "GET":
        return "A GET request cannot have a body. Choose POST, or remove the body."
    pg = spec["pagination"]
    needs = {"page": ["param"], "offset": ["param"], "cursor": ["param", "cursor_path"], "next_url": ["next_path"]}
    for k in needs.get(pg.get("type", "none"), []):
        if not str(pg.get(k, "")).strip():
            return f"Paging needs a value for '{k}'."
    for key, lo, hi in (("max_pages", 1, 500), ("max_rows", 1, 500_000), ("timeout", 1, 120)):
        try:
            if not lo <= float(spec[key]) <= hi:
                return f"'{key}' must be between {lo} and {hi}."
        except (TypeError, ValueError):
            return f"'{key}' must be a number."
    return None


def check_url(url, allow_private=False):
    """Refuse addresses that are unsafe. Returns True if the address is on this computer or a private network."""
    p = urlsplit(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise ApiError("The address must start with http:// or https://")
    if p.username or p.password:
        raise ApiError("Do not put a username or password in the URL. Use the Authentication tab instead.")
    try:
        infos = socket.getaddrinfo(p.hostname, p.port or (443 if p.scheme == "https" else 80), proto=socket.IPPROTO_TCP)
    except socket.gaierror:
        raise ApiError("I could not find that website name. Check the address and your internet connection.")
    local = False
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%")[0])
        if ip.is_link_local or ip.is_multicast or ip.is_unspecified or ip.is_reserved:
            raise ApiError("That address is not allowed (link-local, reserved or multicast addresses are always blocked).")
        if ip.is_private or ip.is_loopback:
            local = True
    if local and not allow_private:
        raise ApiError("That address points to your own computer or a private network, which is blocked by default "
                       "for safety. Tick 'This API is on my own computer or network' if that is what you want.")
    return local


# ---------------------------------------------------------------------------------------------- reading answers
def _path_tokens(path):
    return [m.group(1) if m.group(1) is not None else int(m.group(2))
            for m in re.finditer(r"([^.\[\]]+)|\[(\d+)\]", str(path or ""))]


def get_path(node, path):
    """Follow 'a.b[0].c' inside parsed JSON. Raises ApiError if it is not there."""
    for tok in _path_tokens(path):
        try:
            node = node[tok]
        except (KeyError, IndexError, TypeError):
            raise ApiError(f"I could not find '{path}' in the API reply. Check the records path.")
    return node


def find_records(payload, path=""):
    """Turn parsed JSON into a DataFrame. Handles lists of objects, a list inside an object, columns of equal-length
    lists (e.g. Open-Meteo), a single object, and a plain list of values."""
    node = get_path(payload, path) if path else payload
    if isinstance(node, list):
        if node and all(isinstance(x, dict) for x in node):
            return to_dataframe(node)
        if node and all(not isinstance(x, (dict, list)) for x in node):
            return pd.DataFrame({"value": node})
        if node and all(isinstance(x, list) for x in node):
            return pd.DataFrame(node)
        return to_dataframe(node)  # empty list or mixed content: gives the standard "no data" message
    if isinstance(node, dict):
        lists = {k: v for k, v in node.items() if isinstance(v, list)}
        records = [(k, v) for k, v in lists.items() if v and all(isinstance(x, dict) for x in v)]
        if records:
            return to_dataframe(max(records, key=lambda kv: len(kv[1]))[1])
        cols = {k: v for k, v in lists.items() if v and all(not isinstance(x, (dict, list)) for x in v)}
        if cols and len({len(v) for v in cols.values()}) == 1:
            return pd.DataFrame(cols)
        for v in node.values():  # one level down, e.g. {"hourly": {"time": [...], "temp": [...]}}
            if isinstance(v, dict) and v and all(isinstance(c, list) for c in v.values()):
                if len({len(c) for c in v.values()}) == 1 and len(next(iter(v.values()))) > 0:
                    return pd.DataFrame(v)
        return to_dataframe([node])  # a single object becomes one row
    raise ApiError("The API reply did not contain records I can turn into a table.")


def _xml_records(text, path=""):
    try:
        from defusedxml import ElementTree as ET
    except ImportError:  # pragma: no cover - defusedxml is in requirements
        import xml.etree.ElementTree as ET
    try:
        root = ET.fromstring(text.encode("utf-8") if isinstance(text, str) else text)
    except Exception:
        raise ApiError("The API reply was not valid XML.")
    strip = lambda tag: str(tag).split("}")[-1]  # noqa: E731

    def to_dict(el, depth=0):
        d = {f"@{strip(k)}": v for k, v in el.attrib.items()}
        kids = list(el)
        if not kids:
            text = (el.text or "").strip()
            if d:
                d["#text"] = text
                return d
            return text
        for k in kids:
            val = to_dict(k, depth + 1) if depth < 4 else (k.text or "").strip()
            key = strip(k.tag)
            if key in d:
                d[key] = d[key] if isinstance(d[key], list) else [d[key]]
                d[key].append(val)
            else:
                d[key] = val
        return d

    if path:
        els = [root]
        for tag in str(path).split("."):
            els = [c for e in els for c in e if strip(c.tag) == tag]
        if not els:
            raise ApiError(f"I could not find '{path}' in the XML reply. Check the records path.")
        return to_dataframe([x if isinstance(x, dict) else {"value": x} for x in map(to_dict, els)])
    best = (0, None)
    for parent in root.iter():
        counts = {}
        for c in parent:
            counts[strip(c.tag)] = counts.get(strip(c.tag), 0) + 1
        for tag, n in counts.items():
            if n > best[0]:
                best = (n, [c for c in parent if strip(c.tag) == tag])
    recs = best[1] if best[0] >= 1 and best[1] and len(list(root)) > 0 else [root]
    return to_dataframe([x if isinstance(x, dict) else {"value": x} for x in map(to_dict, recs)])


def _detect_format(content_type, text):
    ct = (content_type or "").lower()
    if "ndjson" in ct or "jsonl" in ct or "x-json-stream" in ct:
        return "ndjson"
    if "json" in ct:
        return "json"
    if "csv" in ct:
        return "csv"
    if "xml" in ct:
        return "xml"
    if "html" in ct:
        return "html_table"
    head = text.lstrip()[:1]
    if head in "[{":
        return "json"
    if head == "<":
        return "html_table" if re.search(r"<html|<table", text[:2000], re.I) else "xml"
    return "csv"


def parse_text(text, content_type="", fmt="auto", records_path=""):
    """Parse an API reply into (DataFrame, parsed_json_or_None). Raises ApiError with a plain message."""
    if not str(text).strip():
        raise ApiError("The API returned no data for that request. Try different filters.")
    fmt = _detect_format(content_type, text) if fmt == "auto" else fmt
    if fmt == "json":
        try:
            payload = json.loads(text)
        except ValueError:
            try:
                return parse_text(text, content_type, "ndjson", records_path)
            except ApiError:
                raise ApiError("The API reply was not valid JSON. Try another response format.")
        return find_records(payload, records_path), payload
    if fmt == "ndjson":
        rows = []
        for line in text.splitlines():
            if line.strip():
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    raise ApiError("A line of the reply was not valid JSON (expected one JSON object per line).")
        return find_records(rows, ""), None
    if fmt == "csv":
        try:
            df = pd.read_csv(io.StringIO(text), sep=None, engine="python")
        except Exception:
            raise ApiError("The API reply could not be read as a CSV table. Try another response format.")
        if df.empty:
            raise ApiError("The API returned no data for that request. Try different filters.")
        return df, None
    if fmt == "xml":
        return _xml_records(text, records_path), None
    if fmt == "html_table":
        try:
            tables = pd.read_html(io.StringIO(text))
        except Exception:
            raise ApiError("No table was found on that page. (Pages that build their content with JavaScript "
                           "cannot be read; look for an API or a CSV download instead.)")
        idx = int(records_path) if str(records_path).strip().isdigit() and int(records_path) < len(tables) else None
        df = tables[idx] if idx is not None else max(tables, key=len)
        df.columns = [" ".join(map(str, c)) if isinstance(c, tuple) else str(c) for c in df.columns]
        return df, None
    raise ApiError("Unknown response format.")


# ---------------------------------------------------------------------------------------------- the client
class _Unauthorized(ApiError):
    """HTTP 401 (so the caller can refresh a token and try once more)."""


class _Resp:
    def __init__(self, status, headers, body, links, url):
        self.status, self.headers, self.body, self.links, self.url = status, headers, body, links, url

    @property
    def text(self):
        enc = "utf-8"
        m = re.search(r"charset=([\w-]+)", self.headers.get("content-type", ""), re.I)
        if m:
            enc = m.group(1)
        try:
            return self.body.decode(enc, errors="replace")
        except LookupError:
            return self.body.decode("utf-8", errors="replace")


def _snippet(text, secrets):
    line = " ".join(str(text).split())[:160]
    if not line or not line.isprintable():
        return ""
    return " The server said: " + _mask(line, secrets)


class _Client:
    def __init__(self, spec, secrets, sleep):
        self.spec, self.secrets, self.sleep = spec, dict(secrets or {}), sleep
        self.session = requests.Session()
        self.session.headers.pop("User-Agent", None)
        self.token = None
        self.origin = urlsplit(spec["url"]).netloc.lower()
        self.allow_private = bool(spec["allow_private"])

    # ----- items (headers / query / form) -----
    def _items(self, section, prefix):
        out = []
        for it in self.spec[section]:
            name = str(it.get("name", "")).strip()
            if name:
                val = self.secrets.get(f"{prefix}:{name}") if it.get("secret") else it.get("value", "")
                out.append((name, "" if val is None else str(val)))
        return out

    # ----- one HTTP exchange (redirects, retries, size cap, error messages) -----
    def _http(self, method, url, *, params=None, headers=None, data=None, json_body=None, auth=None, kind="data"):
        t = float(self.spec["timeout"])
        retries = 2
        for attempt in range(retries + 1):
            hops, cur_url, cur_method, cur_params = 0, url, method, params
            cur_data, cur_json = data, json_body
            try:
                while True:
                    check_url(cur_url, self.allow_private)
                    r = self.session.request(cur_method, cur_url, params=cur_params, headers=headers, data=cur_data,
                                             json=cur_json, auth=auth, timeout=(min(10.0, t), t),
                                             allow_redirects=False, stream=True)
                    if 300 <= r.status_code < 400 and r.headers.get("Location"):
                        r.close()
                        hops += 1
                        if hops > MAX_REDIRECTS:
                            raise ApiError("The site redirected too many times.")
                        new = urljoin(cur_url, r.headers["Location"])
                        if kind == "data" and urlsplit(new).netloc.lower() != self.origin:
                            raise ApiError("The site redirected to a different website. For safety I did not follow it "
                                           "or send your credentials there. Use that address directly if you trust it.")
                        if r.status_code in (301, 302, 303) and cur_method != "GET":
                            cur_method, cur_data, cur_json = "GET", None, None
                        cur_url, cur_params = new, None
                        continue
                    break
                body = b""
                for chunk in r.iter_content(65536):
                    body += chunk
                    if len(body) > MAX_BYTES:
                        r.close()
                        raise ApiError("The API reply is too large (over 25 MB). Use filters or paging to ask for less.")
                status, hdrs, links = r.status_code, {k.lower(): v for k, v in r.headers.items()}, dict(r.links)
                final_url = r.url
            except requests.Timeout:
                if attempt == retries:
                    raise ApiError("The service did not respond in time. Try again later or raise the timeout.")
                self.sleep(min(2 ** attempt, 4))
                continue
            except requests.exceptions.SSLError:
                raise ApiError("The website's security certificate could not be verified, so I did not connect.")
            except requests.ConnectionError:
                raise ApiError("I could not connect to the service. Check the address and your internet connection.")
            except requests.exceptions.InvalidURL:
                raise ApiError("That address is not valid.")
            except requests.RequestException:
                raise ApiError("The request could not be completed. Check the address and settings.")
            resp = _Resp(status, hdrs, body, links, final_url)
            if status == 429 or status >= 500:
                if status == 429:
                    try:
                        wait = max(1, int(hdrs.get("retry-after", 2 ** attempt)))
                    except ValueError:
                        wait = 2 ** attempt
                    if attempt == retries:
                        raise ApiError(f"The API rate limit was reached. Wait about {wait} seconds and try again.")
                    self.sleep(min(wait, 10))
                else:
                    if attempt == retries:
                        raise ApiError("The service reported an error (HTTP %d). Try again later." % status)
                    self.sleep(min(2 ** attempt, 4))
                continue
            self._raise_for_status(resp, kind)
            return resp
        raise ApiError("The request failed.")

    def _raise_for_status(self, r, kind):
        if r.status < 400:
            return
        said = _snippet(r.text[:400], self.secrets)
        if kind == "token":
            raise ApiError("The sign-in server refused the credentials. Check the client ID and secret, the username "
                           "and password, the scope and the token URL." + said)
        if r.status == 401:
            raise _Unauthorized("The API did not accept your credentials (HTTP 401). Check the key, token, username "
                                "or password for the chosen authentication type." + said)
        msgs = {400: "The API rejected the request (HTTP 400). Check the parameters and body.",
                403: "The API refused access (HTTP 403). The account may lack permission, or the key may be restricted.",
                404: "The API could not find that address (HTTP 404). Check the URL and the parameters.",
                405: "That method is not allowed here (HTTP 405). Try the other method (GET or POST).",
                406: "The API cannot send the format requested (HTTP 406). Try another response format.",
                415: "The API does not accept that body type (HTTP 415). Try another body type.",
                422: "The API could not process the parameters (HTTP 422). Check their values."}
        raise ApiError(msgs.get(r.status, f"The API refused the request (HTTP {r.status}).") + said)

    # ----- authentication -----
    def _oauth_header(self, force=False):
        if self.token and not force:
            return self.token
        a, sec = self.spec["auth"], self.secrets
        t = a["type"]
        data = {"grant_type": {"oauth2_client_credentials": "client_credentials", "oauth2_password": "password",
                               "oauth2_refresh": "refresh_token"}[t]}
        basic = None
        if t == "oauth2_client_credentials" and a.get("client_auth", "body") == "basic":
            basic = requests.auth.HTTPBasicAuth(a.get("client_id", ""), sec.get("client_secret", ""))
        else:
            data["client_id"] = a.get("client_id", "")
            if sec.get("client_secret"):
                data["client_secret"] = sec["client_secret"]
        if t == "oauth2_password":
            data.update(username=a.get("username", ""), password=sec.get("password", ""))
        if t == "oauth2_refresh":
            data["refresh_token"] = sec.get("refresh_token", "")
        for k in ("scope", "audience"):
            if a.get(k):
                data[k] = a[k]
        r = self._http("POST", a["token_url"], data=data, auth=basic, headers={"Accept": "application/json"}, kind="token")
        try:
            tok = json.loads(r.text)["access_token"]
        except (ValueError, KeyError, TypeError):
            raise ApiError("The sign-in server did not return an access token.")
        self.secrets["access_token"] = tok            # so it is hidden in any message
        self.token = f"Bearer {tok}"
        return self.token

    def _login_token(self, force=False):
        if self.token and not force:
            return self.token
        a, sec = self.spec["auth"], self.secrets
        creds = {a.get("username_field") or "username": a.get("username", ""),
                 a.get("password_field") or "password": sec.get("password", "")}
        kw = {"json_body": creds} if a.get("login_body", "json") == "json" else {"data": creds}
        r = self._http("POST", a["login_url"], headers={"Accept": "application/json"}, kind="token", **kw)
        try:
            tok = get_path(json.loads(r.text), a.get("token_path") or "access_token")
        except (ValueError, ApiError):
            raise ApiError("The login worked but I could not find the token in the reply. Check 'Where the token is'.")
        if not isinstance(tok, str) or not tok:
            raise ApiError("The login reply did not contain a token text at that place.")
        self.secrets["access_token"] = tok
        self.token = tok
        return self.token

    def _apply_auth(self, headers, params, force=False):
        a, sec = self.spec["auth"], self.secrets
        t, auth = a.get("type", "none"), None
        if t == "api_key":
            where, name, key = a.get("in", "header"), a.get("name") or "X-API-Key", sec.get("api_key", "")
            if where == "query":
                params.append((name, key))
            elif where == "cookie":
                headers["Cookie"] = (headers.get("Cookie", "") + "; " if headers.get("Cookie") else "") + f"{name}={key}"
            else:
                headers[name] = key
        elif t == "bearer":
            headers["Authorization"] = f"{a.get('scheme') or 'Bearer'} {sec.get('token', '')}".strip()
        elif t == "basic":
            auth = requests.auth.HTTPBasicAuth(a.get("username", ""), sec.get("password", ""))
        elif t == "digest":
            auth = requests.auth.HTTPDigestAuth(a.get("username", ""), sec.get("password", ""))
        elif t.startswith("oauth2"):
            headers["Authorization"] = self._oauth_header(force)
        elif t == "login_token":
            headers[a.get("header_name") or "Authorization"] = f"{a.get('prefix', 'Bearer ')}{self._login_token(force)}"
        return auth

    def _check_secure_transport(self):
        """Never send credentials over plain http to another website."""
        spec = self.spec
        has_secret = spec["auth"].get("type", "none") != "none" or any(
            it.get("secret") for s in ("headers", "query", "form") for it in spec[s])
        if has_secret and urlsplit(spec["url"]).scheme == "http":
            if not check_url(spec["url"], self.allow_private):
                raise ApiError("For safety, passwords and keys are only sent over https (or to your own computer or "
                               "network). Use an https:// address.")
        for k in ("token_url", "login_url"):
            u = spec["auth"].get(k)
            if u and urlsplit(u).scheme == "http" and not check_url(u, True):
                raise ApiError("For safety, the sign-in address must use https (or be on your own computer or network).")

    # ----- one data request -----
    def _body_kwargs(self, headers):
        s = self.spec
        bt = s["body_type"]
        if bt == "json":
            return {"json_body": json.loads(s["body"] or "null")}
        if bt == "graphql":
            payload = {"query": s["body"]}
            if s["graphql_variables"].strip():
                payload["variables"] = json.loads(s["graphql_variables"])
            return {"json_body": payload}
        if bt == "form":
            return {"data": dict(self._items("form", "form"))}
        if bt == "text":
            return {"data": s["body"].encode("utf-8")}
        return {}

    def _get(self, url, extra_params=None, first=True):
        s = self.spec
        for attempt in (0, 1):
            headers = {"Accept": "application/json, text/csv;q=0.9, application/xml;q=0.8, */*;q=0.5",
                       "User-Agent": "AI_Data_assistant"}
            headers.update(dict(self._items("headers", "header")))
            params = (self._items("query", "query") if first else []) + list(extra_params or [])
            auth = self._apply_auth(headers, params, force=bool(attempt))
            try:
                return self._http(s["method"], url, params=params or None, headers=headers, auth=auth,
                                  **(self._body_kwargs(headers) if first or s["method"] == "POST" else {}))
            except _Unauthorized:
                refreshable = s["auth"].get("type", "none").startswith("oauth2") or s["auth"].get("type") == "login_token"
                if attempt == 0 and refreshable:
                    self.token = None
                    continue
                raise

    def run(self, max_rows, max_pages):
        s = self.spec
        self._check_secure_transport()
        pg = s["pagination"]
        ptype = pg.get("type", "none")
        limit_rows = int(max_rows or s["max_rows"])
        limit_pages = int(max_pages or s["max_pages"]) if ptype != "none" else 1
        size = int(pg["size"]) if str(pg.get("size", "")).strip().isdigit() else None
        start = int(pg["start"]) if str(pg.get("start", "")).strip().lstrip("-").isdigit() else 1
        frames, seen, pages, total, truncated = [], set(), 0, 0, False
        url, extra, first, cursor, offset = s["url"], [], True, None, 0
        fmt_used, status = "", 200
        while True:
            extra = []
            if ptype == "page":
                extra.append((pg["param"], start + pages))
            if ptype == "offset":
                extra.append((pg["param"], offset))
            if ptype in ("page", "offset") and size and pg.get("size_param"):
                extra.append((pg["size_param"], size))
            if ptype == "cursor" and cursor:
                extra.append((pg["param"], cursor))
            resp = self._get(url, extra, first=first)
            try:
                df, payload = parse_text(resp.text, resp.headers.get("content-type", ""), s["response_format"],
                                         s["records_path"])
            except ApiError:
                if pages == 0:
                    raise
                break  # an empty or odd later page just ends the paging
            status = resp.status
            fmt_used = fmt_used or s["response_format"]
            frames.append(df)
            pages += 1
            total += len(df)
            if total >= limit_rows:
                truncated = total > limit_rows or pages < limit_pages and ptype != "none"
                break
            if pages >= limit_pages or ptype == "none":
                break
            nxt = None
            if ptype == "page":
                if size and len(df) < size:
                    break
            elif ptype == "offset":
                offset += size or len(df)
                if size and len(df) < size:
                    break
            elif ptype == "cursor":
                try:
                    cursor = get_path(payload, pg["cursor_path"]) if payload is not None else None
                except ApiError:
                    cursor = None
                if not cursor:
                    break
                cursor = str(cursor)
                if cursor in seen:
                    break
                seen.add(cursor)
            elif ptype in ("next_url", "link_header"):
                if ptype == "next_url":
                    try:
                        nxt = get_path(payload, pg["next_path"]) if payload is not None else None
                    except ApiError:
                        nxt = None
                else:
                    nxt = (resp.links.get("next") or {}).get("url")
                if not nxt or not isinstance(nxt, str):
                    break
                nxt = urljoin(resp.url, nxt)
                if urlsplit(nxt).netloc.lower() != self.origin:
                    raise ApiError("The next-page link points to a different website, so I stopped for safety.")
                if nxt in seen:
                    break
                seen.add(nxt)
                url, first = nxt, False
            if ptype in ("page", "offset", "cursor"):
                first = True
            if float(s["delay"]) > 0:
                self.sleep(float(s["delay"]))
        df = pd.concat(frames, ignore_index=True) if len(frames) > 1 else frames[0]
        if len(df) > limit_rows:
            df, truncated = df.head(limit_rows), True
        p = urlsplit(s["url"])
        info = {"name": (s.get("name") or f"API · {p.hostname}{p.path}").strip(), "url": safe_label(s["url"]),
                "pages": pages, "rows": len(df), "truncated": bool(truncated), "format": fmt_used, "status": status}
        return df, info


def fetch(spec, secrets=None, max_rows=None, max_pages=None, sleep=time.sleep):
    """Run the request described by `spec` and return (DataFrame, info). Raises ApiError with a safe message.

    `secrets` holds the secret values by field name ('api_key', 'token', 'password', 'client_secret',
    'refresh_token', and 'header:NAME' / 'query:NAME' / 'form:NAME' for secret custom items)."""
    spec = _normalise(spec)
    problem = validate_spec(spec, secrets)
    if problem:
        raise ApiError(problem)
    return _Client(spec, secrets, sleep).run(max_rows, max_pages)
