"""Fetch data from online APIs with clear, safe error messages.

Keys and tokens are read from the SecretStore and sent in headers where the API allows.
Library error messages can contain the full URL (and so a query-string key), so we never
show them: only our own ApiError messages reach the user.
"""
import io
import json
import re
import time

import pandas as pd
import requests


class ApiError(Exception):
    """A message that is safe to show to the user."""


def call_api(url, headers=None, params=None, timeout=15, retries=2, text=False):
    """GET a URL and return the JSON (or the plain text when text=True). Retries on timeouts/rate limits/server errors; raises ApiError otherwise."""
    for attempt in range(retries + 1):
        try:
            r = requests.get(url, headers=headers, params=params, timeout=timeout)
        except requests.Timeout:
            if attempt == retries:
                raise ApiError("The service did not respond in time. Please try again later.")
            time.sleep(min(2 ** attempt, 4))
            continue
        except requests.ConnectionError:
            raise ApiError("I could not connect to the service. Check the URL and your internet connection.")
        except requests.RequestException:
            raise ApiError("The request could not be completed. Check the URL.")

        code = r.status_code
        if code in (401, 403):
            raise ApiError("The API did not accept the key or token. Please check it and try again.")
        if code == 429:
            try:
                wait = int(r.headers.get("Retry-After", 2 ** attempt))
            except (ValueError, TypeError):
                wait = 2 ** attempt
            if attempt == retries:
                raise ApiError(f"The API rate limit was reached. Please wait about {wait} seconds and try again.")
            time.sleep(min(wait, 10))
            continue
        if code >= 500:
            if attempt == retries:
                raise ApiError("The service reported an error. Please try again later.")
            time.sleep(min(2 ** attempt, 4))
            continue
        if code in (400, 404):
            raise ApiError("The API could not find that request. Check the URL and the parameters.")
        if code >= 400:
            raise ApiError("The API refused the request.")
        if text:
            return r.text
        try:
            return r.json()
        except ValueError:
            raise ApiError("The API reply was not in the expected format (JSON).")
    raise ApiError("The request failed.")


def extract_records(payload, path=None):
    """Find the list of records inside a JSON reply."""
    node = payload
    if path:
        for part in path.split("."):
            if isinstance(node, dict) and part in node:
                node = node[part]
            else:
                raise ApiError(f"I could not find '{path}' in the API reply. Check the records path.")
    if isinstance(node, list):
        return node
    if isinstance(node, dict):
        for v in node.values():
            if isinstance(v, list) and v and isinstance(v[0], dict):
                return v
    raise ApiError("The API reply did not contain a list of records.")


def to_dataframe(records):
    """Turn a list of JSON records into a flat table."""
    if not records:
        raise ApiError("The API returned no data for that request. Try different filters.")
    df = pd.json_normalize(records)
    if df.empty:
        raise ApiError("The API returned no data for that request. Try different filters.")
    # Lists and dicts are not hashable, so store them as text.
    for c in df.columns:
        if df[c].map(lambda v: isinstance(v, (list, dict))).any():
            df[c] = df[c].map(lambda v: json.dumps(v) if isinstance(v, (list, dict)) else v)
    return df


# ---------- source adapters (one function per data source in the Load step) ----------
SOURCES = {
    "Art Institute of Chicago (no key)": {"needs": None},
    "TMDB popular movies (bearer token)": {"needs": "bearer"},
    "Custom JSON API (URL, optional key)": {"needs": "custom"},
}


def fetch_artic(max_rows=500):
    """Art Institute of Chicago artworks: open API, no key."""
    rows, page = [], 1
    fields = ("id,title,artist_title,date_start,date_end,place_of_origin,artwork_type_title,"
              "department_title,style_title,is_public_domain")
    while len(rows) < max_rows and page <= 10:
        j = call_api("https://api.artic.edu/api/v1/artworks",
                     params={"page": page, "limit": 100, "fields": fields})
        recs = extract_records(j, "data")
        if not recs:
            break
        rows += recs
        page += 1
    info = {"name": "Art Institute of Chicago API", "url": "https://api.artic.edu/api/v1/artworks"}
    return to_dataframe(rows[:max_rows]), info


def fetch_tmdb(secrets, max_rows=200):
    """TMDB popular movies. Needs a read-access token, which is sent in a header (never in the URL)."""
    token = secrets.get("tmdb_token")
    if not token:
        raise ApiError("Please enter your TMDB read access token.")
    headers = {"Authorization": f"Bearer {token}", "accept": "application/json"}
    rows, page = [], 1
    while len(rows) < max_rows and page <= 10:
        j = call_api("https://api.themoviedb.org/3/movie/popular", headers=headers, params={"page": page})
        recs = extract_records(j, "results")
        if not recs:
            break
        rows += recs
        page += 1
    keep = ["id", "title", "release_date", "popularity", "vote_average", "vote_count", "original_language"]
    df = to_dataframe(rows[:max_rows])
    df = df[[c for c in keep if c in df.columns]]
    info = {"name": "TMDB API (popular movies)", "url": "https://api.themoviedb.org/3/movie/popular"}
    return df, info


def fetch_custom(url, auth_mode, secrets, records_path=None, header_name="X-API-Key", query_name="api_key"):
    """Any JSON API. The key can be sent as a bearer token, a header, or a query parameter."""
    if not str(url).lower().startswith(("http://", "https://")):
        raise ApiError("The URL must start with http:// or https://")
    key = secrets.get("custom_key")
    headers, params = {"accept": "application/json"}, {}
    if auth_mode != "none" and not key:
        raise ApiError("Please enter the API key or token.")
    if auth_mode == "bearer":
        headers["Authorization"] = f"Bearer {key}"
    elif auth_mode == "header":
        headers[header_name] = key
    elif auth_mode == "query":
        params[query_name] = key
    j = call_api(url, headers=headers, params=params or None)
    df = to_dataframe(extract_records(j, records_path or None))
    return df, {"name": "Custom API", "url": url.split("?")[0]}


def google_sheet_csv_url(share_url):
    """Turn a Google Sheets link into its CSV export link. The sheet must be shared as 'anyone with the link can view'."""
    m = re.search(r"/spreadsheets/d/([A-Za-z0-9_-]+)", str(share_url))
    if not m:
        raise ApiError("That does not look like a Google Sheets link (it should contain /spreadsheets/d/...).")
    gid = re.search(r"[#&?]gid=(\d+)", str(share_url))
    return f"https://docs.google.com/spreadsheets/d/{m.group(1)}/export?format=csv&gid={gid.group(1) if gid else 0}"


def fetch_csv_url(url, name="CSV from the web"):
    """Download a CSV file from a web address into a DataFrame."""
    if not str(url).lower().startswith(("http://", "https://")):
        raise ApiError("The address must start with http:// or https://")
    body = call_api(url, text=True)
    try:
        df = pd.read_csv(io.StringIO(body), sep=None, engine="python")
    except Exception:
        raise ApiError("That address did not return a CSV file. For Google Sheets, share the sheet with 'anyone with the link'.")
    if df.empty:
        raise ApiError("The file was empty.")
    return df, {"name": name, "url": url.split("?")[0]}


def fetch_google_sheet(share_url):
    """Load a Google Sheet that is shared by link."""
    df, info = fetch_csv_url(google_sheet_csv_url(share_url), "Google Sheet")
    return df, {"name": "Google Sheet", "url": "docs.google.com (sheet)"}
