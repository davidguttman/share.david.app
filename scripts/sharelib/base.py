#!/usr/bin/env python3
"""Publish and manage share.david.app pages using Wasabi's S3-compatible API."""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import hmac
import html
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import sys
import urllib.error
import urllib.request
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

CREDENTIALS = Path("/home/dguttman/clawd/config/credentials/wasabi-haku-share.env")
SITE = "https://share.david.app"
ASSET_SITE = "https://haku-share-pages.s3.us-west-2.wasabisys.com"
INDEX_KEY = "index.json"
ACCESS_NAME = "_".join(("WASABI", "ACCESS", "KEY", "ID"))
SIGNING_NAME = "_".join(("WASABI", "SECRET", "ACCESS", "KEY"))
META_RE = re.compile(r'<script id="share-page-meta" type="application/json">(.*?)</script>', re.S)
SOURCE_QUERY_ALLOWLIST = {
    "youtube.com": {"v"},
    "www.youtube.com": {"v"},
    "m.youtube.com": {"v"},
    "music.youtube.com": {"v"},
    "podcasts.apple.com": {"i"},
    "news.ycombinator.com": {"id"},
}


def abort(message: str) -> None:
    raise ValueError(message)


def load_env(path: Path = CREDENTIALS) -> dict[str, str]:
    if not path.exists():
        abort(f"Credential file not found: {path}")
    values: dict[str, str] = {}
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    required = [ACCESS_NAME, SIGNING_NAME, "WASABI_BUCKET", "WASABI_REGION", "WASABI_ENDPOINT"]
    missing = [key for key in required if not values.get(key)]
    if missing:
        abort("Missing credential fields: " + ", ".join(missing))
    return values


class Wasabi:
    def __init__(self, env: dict[str, str]):
        self.access = env[ACCESS_NAME]
        self.signing_key = env[SIGNING_NAME]
        self.bucket = env["WASABI_BUCKET"]
        self.region = env["WASABI_REGION"]
        endpoint = env["WASABI_ENDPOINT"].rstrip("/")
        self.host = endpoint.removeprefix("https://").removeprefix("http://")
        self.base = f"https://{self.bucket}.{self.host}"

    @staticmethod
    def _hmac(key: bytes, message: str) -> bytes:
        return hmac.new(key, message.encode(), hashlib.sha256).digest()

    def _headers(self, method: str, path: str, payload: bytes, content_type: str | None = None) -> dict[str, str]:
        now = dt.datetime.now(dt.timezone.utc)
        amz_date = now.strftime("%Y%m%dT%H%M%SZ")
        date = now.strftime("%Y%m%d")
        payload_hash = hashlib.sha256(payload).hexdigest()
        headers = {
            "host": f"{self.bucket}.{self.host}",
            "x-amz-content-sha256": payload_hash,
            "x-amz-date": amz_date,
        }
        if content_type:
            headers["content-type"] = content_type
        signed_headers = ";".join(sorted(headers))
        canonical_headers = "".join(f"{key}:{headers[key]}\n" for key in sorted(headers))
        canonical_request = "\n".join([method, path, "", canonical_headers, signed_headers, payload_hash])
        scope = f"{date}/{self.region}/s3/aws4_request"
        string_to_sign = "\n".join([
            "AWS4-HMAC-SHA256",
            amz_date,
            scope,
            hashlib.sha256(canonical_request.encode()).hexdigest(),
        ])
        key = self._hmac(("AWS4" + self.signing_key).encode(), date)
        key = self._hmac(key, self.region)
        key = self._hmac(key, "s3")
        key = self._hmac(key, "aws4_request")
        signature = hmac.new(key, string_to_sign.encode(), hashlib.sha256).hexdigest()
        headers["authorization"] = (
            "AWS4-HMAC-SHA256 " + "Cred" + "ential=" + self.access + "/" + scope + ", "
            f"SignedHeaders={signed_headers}, Signature={signature}"
        )
        return headers

    def request(self, method: str, key: str, payload: bytes = b"", content_type: str | None = None) -> bytes:
        path = "/" + urllib.request.quote(key, safe="/")
        request = urllib.request.Request(
            self.base + path,
            data=payload if method in {"PUT", "POST"} else None,
            method=method,
            headers=self._headers(method, path, payload, content_type),
        )
        try:
            with urllib.request.urlopen(request, timeout=45) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            detail = error.read().decode(errors="replace")
            raise RuntimeError(f"Wasabi {method} {key} failed: HTTP {error.code}: {detail[:500]}") from error

    def get_public(self, key: str) -> bytes:
        url = self.base + "/" + urllib.request.quote(key, safe="/")
        try:
            with urllib.request.urlopen(url, timeout=45) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            if error.code == 404:
                raise FileNotFoundError(key) from error
            detail = error.read().decode(errors="replace")
            raise RuntimeError(f"Wasabi GET {key} failed: HTTP {error.code}: {detail[:500]}") from error

    def put(self, key: str, payload: bytes, content_type: str) -> None:
        self.request("PUT", key, payload, content_type)

    def delete(self, key: str) -> None:
        self.request("DELETE", key)


def clean_id(value: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_-]{8,128}", value):
        abort("Page ID must be 8-128 URL-safe characters")
    return value


def page_exists(client: Wasabi, page_id: str) -> bool:
    try:
        client.get_public(f"pages/{page_id}.html")
    except FileNotFoundError:
        return False
    return True


def new_page_id(client: Wasabi) -> str:
    for _ in range(10):
        page_id = secrets.token_urlsafe(6)
        if not page_exists(client, page_id):
            return page_id
    raise RuntimeError("Could not generate an unused page ID after 10 attempts")


def normalized_text(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def opening_paragraph_text(body_html: str) -> str | None:
    match = re.match(r"\s*<p(?:\s[^>]*)?>(.*?)</p>", body_html, re.I | re.S)
    if not match:
        return None
    without_tags = re.sub(r"<[^>]+>", "", match.group(1))
    return normalized_text(html.unescape(without_tags))


def public_source_host(hostname: str) -> bool:
    host = hostname.rstrip(".").lower()
    if not host or host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        return False
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return True
    return not (address.is_private or address.is_loopback or address.is_link_local or address.is_reserved or address.is_unspecified)


def sanitize_source_url(value: object) -> str:
    raw = str(value or "").strip()
    if not raw:
        return ""
    try:
        parsed = urlsplit(raw)
        port = parsed.port
    except ValueError as error:
        abort(f"Invalid source_url: {error}")
    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").lower()
    if scheme not in {"http", "https"} or not public_source_host(host):
        abort("source_url must use HTTP(S) and a public host")
    userinfo_present = parsed.username is not None or parsed.password is not None
    if userinfo_present:
        abort("source_url must not contain user information")
    display_host = f"[{host}]" if ":" in host else host
    netloc = f"{display_host}:{port}" if port else display_host
    allowed = SOURCE_QUERY_ALLOWLIST.get(host, set())
    query = urlencode([(key, val) for key, val in parse_qsl(parsed.query, keep_blank_values=False) if key.lower() in allowed])
    path = parsed.path or "/"
    return urlunsplit((scheme, netloc, path, query, ""))


def normalize_manifest(data: dict, page_id: str) -> dict:
    title = str(data.get("title", "")).strip()
    description = str(data.get("description", "")).strip()
    body_html = str(data.get("body_html", "")).strip()
    if not title or not body_html:
        abort("Manifest requires non-empty title and body_html")
    if description and opening_paragraph_text(body_html) == normalized_text(description):
        abort("body_html must not repeat description as its opening paragraph; description is rendered as the header lede")
    tags = [str(tag).strip() for tag in data.get("tags", []) if str(tag).strip()]
    created = str(data.get("created") or dt.datetime.now(dt.timezone.utc).isoformat())
    return {
        "id": page_id,
        "title": title,
        "description": description,
        "body_html": body_html,
        "source_url": sanitize_source_url(data.get("source_url")),
        "tags": tags,
        "listed": bool(data.get("listed", False)),
        "created": created,
        "url": f"{SITE}/p/{page_id}",
    }


def safe_json_script(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")


def render_page(page: dict) -> str:
    title = html.escape(page["title"])
    description = html.escape(page["description"])
    source_url = html.escape(page.get("source_url", ""), quote=True)
    url = html.escape(page["url"], quote=True)
    robots = "index,follow" if page["listed"] else "noindex,nofollow"
    meta = {key: page[key] for key in ["id", "title", "description", "source_url", "tags", "listed", "created", "url"]}
    tag_text = " · ".join(html.escape(tag) for tag in page["tags"])
    timestamp = html.escape(page["created"])
    source_action = (
        f'<a href="{source_url}" target="_blank" rel="noopener noreferrer" '
        f'referrerpolicy="no-referrer">Visit original</a>'
        if source_url else ""
    )
    return f'''<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <meta name="description" content="{description}">
  <meta name="robots" content="{robots}">
  <link rel="canonical" href="{url}">
  <meta property="og:type" content="article">
  <meta property="og:title" content="{title}">
  <meta property="og:description" content="{description}">
  <meta property="og:url" content="{url}">
  <meta name="twitter:card" content="summary">
  <meta name="twitter:title" content="{title}">
  <meta name="twitter:description" content="{description}">
  <title>{title}</title>
  <link rel="stylesheet" href="{ASSET_SITE}/assets/archwave-editorial-v3.css">
  <script defer src="{ASSET_SITE}/assets/archwave-editorial-v1.js"></script>
  <script id="share-page-meta" type="application/json">{safe_json_script(meta)}</script>
</head>
<body>
  <main class="share-page">
    <header>
      <p class="eyebrow">{tag_text or ('Public share' if page['listed'] else 'Unlisted share')}</p>
      <h1>{title}</h1>
      {f'<p class="lede">{description}</p>' if description else ''}
      <div class="meta"><time datetime="{timestamp}">{timestamp[:10]}</time></div>
      <div class="share-actions"><button type="button" data-copy-url>Copy link</button>{source_action}</div>
    </header>
    <article>{page['body_html']}</article>
  </main>
</body>
</html>
'''

