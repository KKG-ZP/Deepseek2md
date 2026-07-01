#!/usr/bin/env python3
"""Convert a DeepSeek share link into a Markdown transcript."""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path
from typing import Iterable
from urllib import error, parse, request

DEFAULT_DOC_TITLE = "DeepSeek 对话整理"
GENERIC_REMOTE_TITLES = {"Shared Conversation", "来自分享的对话", "DeepSeek"}
MODEL_TYPE_LABELS = {
    "default": "flash",
}
SHARE_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")
SHARE_PATH_RE = re.compile(r"/share/([A-Za-z0-9_-]+)")


def parse_share_id(share: str) -> str:
    """Parse a DeepSeek share id from a share URL or a raw id."""
    value = share.strip()
    if not value:
        raise ValueError("Share link or share id cannot be empty.")

    if SHARE_ID_RE.fullmatch(value) and "/" not in value and not value.startswith("http"):
        return value

    parsed = parse.urlparse(value)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError("Share input must be a DeepSeek share URL or a raw share id.")

    match = SHARE_PATH_RE.search(parsed.path)
    if not match:
        raise ValueError("Could not find a DeepSeek share id in the provided URL.")
    return match.group(1)


def canonical_share_url(share_id: str) -> str:
    return f"https://chat.deepseek.com/share/{share_id}"


def share_api_url(share_id: str) -> str:
    return f"https://chat.deepseek.com/api/v0/share/content?share_id={share_id}"


def build_request_headers(share_id: str) -> dict[str, str]:
    return {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/135.0.0.0 Safari/537.36"
        ),
        "Accept": "application/json, text/plain, */*",
        "Referer": canonical_share_url(share_id),
    }


def fetch_share_payload(
    share_id: str,
    *,
    timeout: float = 30.0,
    disable_env_proxy: bool = False,
) -> dict:
    """Fetch the public DeepSeek share payload."""
    opener = request.build_opener(request.ProxyHandler({} if disable_env_proxy else None))
    req = request.Request(share_api_url(share_id), headers=build_request_headers(share_id))

    try:
        with opener.open(req, timeout=timeout) as response:
            charset = response.headers.get_content_charset() or "utf-8"
            payload = json.loads(response.read().decode(charset))
    except error.HTTPError as exc:
        message = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"DeepSeek API returned HTTP {exc.code}: {message}") from exc
    except error.URLError as exc:
        raise RuntimeError(f"Failed to connect to DeepSeek: {exc.reason}") from exc
    except json.JSONDecodeError as exc:
        raise RuntimeError("DeepSeek API did not return valid JSON.") from exc

    if payload.get("code") != 0:
        raise RuntimeError(
            f"DeepSeek API failed with code={payload.get('code')}, msg={payload.get('msg', '')!r}."
        )

    data = payload.get("data") or {}
    if data.get("biz_code") != 0:
        raise RuntimeError(
            "DeepSeek share payload reported an error: "
            f"biz_code={data.get('biz_code')}, biz_msg={data.get('biz_msg', '')!r}."
        )

    biz_data = data.get("biz_data")
    if not isinstance(biz_data, dict):
        raise RuntimeError("DeepSeek share payload is missing biz_data.")
    return biz_data


def collect_fragment_content(message: dict, allowed_types: Iterable[str]) -> str:
    """Join visible content from selected fragment types or newer content fields."""
    allowed = set(allowed_types)
    fragments = message.get("fragments") or []
    content_parts = []
    body_found = False
    for fragment in fragments:
        if fragment.get("type") in allowed:
            content = str(fragment.get("content", "")).strip()
            if content:
                content_parts.append(content)
                if fragment.get("type") in {"REQUEST", "RESPONSE"}:
                    body_found = True

    if not body_found and ("REQUEST" in allowed or "RESPONSE" in allowed):
        content = str(message.get("content", "")).strip()
        if content:
            content_parts.append(content)

    if "TIP" in allowed:
        for tip in message.get("tips") or []:
            content = str(tip.get("content", "")).strip()
            if content:
                content_parts.append(content)
    return "\n\n".join(content_parts).strip()


def resolve_doc_title(remote_title: str | None) -> str:
    if remote_title and remote_title.strip() and remote_title.strip() not in GENERIC_REMOTE_TITLES:
        return remote_title.strip()
    return DEFAULT_DOC_TITLE


def resolve_model_type(remote_model_type: str | None) -> str:
    model_type = str(remote_model_type or "").strip()
    return MODEL_TYPE_LABELS.get(model_type, model_type)


def render_markdown(
    biz_data: dict,
    *,
    share_url: str,
    extracted_on: str | None = None,
    include_tip: bool = False,
) -> str:
    """Render the Markdown transcript from DeepSeek share data."""
    if extracted_on is None:
        extracted_on = date.today().isoformat()

    doc_title = resolve_doc_title(biz_data.get("title"))
    model_type = resolve_model_type(biz_data.get("model_type"))

    parts: list[str] = [f"# {doc_title}", ""]
    parts.append(f"- 来源链接：{share_url}")
    parts.append(f"- 提取日期：{extracted_on}")
    if model_type:
        parts.append(f"- 模型类型：{model_type}")
    parts.append("- 说明：仅保留可见的用户提问与助手回复，未收录 THINK 等内部推理片段。")
    parts.append("")

    round_index = 0
    messages = biz_data.get("messages") or []
    for message in messages:
        role = message.get("role")
        if role == "USER":
            user_text = collect_fragment_content(message, ["REQUEST"])
            if not user_text:
                continue
            round_index += 1
            parts.extend(
                [
                    f"## 第{round_index}轮",
                    "",
                    "### 用户",
                    "",
                    user_text,
                    "",
                ]
            )
            continue

        if role == "ASSISTANT":
            visible_types = ["RESPONSE"]
            if include_tip:
                visible_types.append("TIP")
            assistant_text = collect_fragment_content(message, visible_types)
            if not assistant_text:
                continue
            parts.extend(
                [
                    "### DeepSeek",
                    "",
                    assistant_text,
                    "",
                ]
            )

    return "\n".join(parts).rstrip() + "\n"


def default_output_path(share_id: str) -> Path:
    return Path("docs") / f"deepseek-share-{share_id}.md"


def write_markdown(markdown: str, output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(markdown, encoding="utf-8")
    return output_path


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Convert a DeepSeek share link or share id into a Markdown transcript."
    )
    parser.add_argument("share", help="DeepSeek share link or raw share id.")
    parser.add_argument(
        "-o",
        "--output",
        help="Output Markdown path. Defaults to docs/deepseek-share-<share-id>.md",
    )
    parser.add_argument(
        "--include-tip",
        action="store_true",
        help="Include TIP fragments when they exist.",
    )
    parser.add_argument(
        "--no-proxy",
        action="store_true",
        help="Ignore HTTP(S)_PROXY environment variables for this request.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=30.0,
        help="HTTP timeout in seconds. Default: 30",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        share_id = parse_share_id(args.share)
        share_url = canonical_share_url(share_id)
        output_path = Path(args.output) if args.output else default_output_path(share_id)
        biz_data = fetch_share_payload(
            share_id,
            timeout=args.timeout,
            disable_env_proxy=args.no_proxy,
        )
        markdown = render_markdown(
            biz_data,
            share_url=share_url,
            include_tip=args.include_tip,
        )
        saved_path = write_markdown(markdown, output_path)
    except (ValueError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    print(saved_path.resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
