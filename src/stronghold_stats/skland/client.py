"""Skland (森空岛) official API client for Arknights Stronghold Protocol (卫戍协议)."""

from __future__ import annotations

import base64
import gzip
import hashlib
import hmac
import json
import os
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable

SKLAND_BASE_URL = "https://zonai.skland.com"
DEFAULT_API_VERSION = "2.2.0"
DEFAULT_BUILD = "200200057"
DEFAULT_VNAME = "1.21.0"
DEFAULT_PLATFORM = "1"
DEFAULT_LANGUAGE = "zh-hans-CN"
ARKNIGHTS_GAME_ID = 1
DEFAULT_USER_AGENT = (
    f"Skland/{DEFAULT_API_VERSION} (com.hypergryph.skland; build:{DEFAULT_BUILD}; Android; )"
)
TOKEN_RETRY_CODES = frozenset({10002, 10003, 10004, 10005})

TransportFn = Callable[[str, str, dict[str, str], bytes | None, float], tuple[int, bytes]]


class SklandError(RuntimeError):
    """Base error for Skland API operations."""


class SklandAuthError(SklandError):
    """Raised when Skland credentials (cred/token) are invalid or expired."""


class SklandApiError(SklandError):
    """Raised when Skland returns a non-zero API code or unexpected HTTP status."""

    def __init__(
        self,
        message: str,
        *,
        http_status: int = 0,
        code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.http_status = http_status
        self.code = code
        self.message = message


class SklandRoleNotFoundError(SklandApiError):
    """The selected role could not be resolved by a Garrison endpoint."""


def generate_sign(
    token: str,
    path: str,
    query_or_body: str,
    timestamp: int,
    *,
    platform: str = DEFAULT_PLATFORM,
    device_id: str = "",
    v_name: str = DEFAULT_VNAME,
) -> str:
    """Compute Skland dynamic request signature: MD5(HMAC-SHA256(token, path+payload+ts+headerCA))."""
    header_for_sign = {
        "platform": str(platform),
        "timestamp": str(timestamp),
        "dId": device_id or "",
        "vName": v_name,
    }
    header_json = json.dumps(header_for_sign, separators=(",", ":"), ensure_ascii=False)
    sign_source = f"{path}{query_or_body}{timestamp}{header_json}"
    hex_hmac = hmac.new(
        (token or "").encode("utf-8"),
        sign_source.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return hashlib.md5(hex_hmac.encode("utf-8")).hexdigest()


def load_credentials(path: Path) -> dict[str, Any]:
    """Load saved local Skland credentials from JSON (returns {} if absent)."""
    p = Path(path)
    if not p.is_file():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def load_sync_credentials(path: Path) -> dict[str, Any]:
    """Keep a saved credential and its selected role together; use the environment as a fallback."""
    saved = load_credentials(path)
    if str(saved.get("cred") or "").strip():
        return {**saved, "source": "file"}
    cred = (os.environ.get("SKLAND_CRED") or "").strip()
    return {"cred": cred, "source": "env" if cred else "none"}


def save_credentials(
    path: Path,
    *,
    cred: str,
    uid: str = "",
    nick_name: str = "",
    channel_name: str = "",
    channel_master_id: str = "1",
    device_id: str = "",
) -> None:
    """Persist local Skland credentials to a gitignored JSON file."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "cred": cred.strip(),
        "uid": str(uid or "").strip(),
        "nick_name": str(nick_name or "").strip(),
        "channel_name": str(channel_name or "").strip(),
        "channel_master_id": str(channel_master_id or "1").strip(),
        "device_id": str(device_id or "").strip(),
    }
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(dir=p.parent, mode="w", encoding="utf-8", delete=False) as temp:
            temp_path = Path(temp.name)
            json.dump(payload, temp, ensure_ascii=False, indent=2)
        temp_path.replace(p)
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


def _maybe_gunzip(raw: bytes, content_encoding: str = "") -> bytes:
    if not raw:
        return raw
    if "gzip" in content_encoding.lower() or raw[:2] == b"\x1f\x8b":
        try:
            return gzip.decompress(raw)
        except OSError:
            return raw
    return raw


def _default_transport(
    method: str,
    url: str,
    headers: dict[str, str],
    body: bytes | None,
    timeout: float,
) -> tuple[int, bytes]:
    req = urllib.request.Request(url, data=body, headers=headers, method=method.upper())
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            encoding = resp.headers.get("Content-Encoding", "")
            return int(resp.status), _maybe_gunzip(raw, encoding)
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        encoding = exc.headers.get("Content-Encoding", "") if exc.headers else ""
        return int(exc.code), _maybe_gunzip(raw, encoding)


class SklandClient:
    """Authenticated HTTP client for Skland Arknights & Garrison (卫戍协议) endpoints."""

    def __init__(
        self,
        cred: str,
        *,
        token: str = "",
        uid: str = "",
        channel_master_id: str = "1",
        device_id: str = "",
        platform: str = DEFAULT_PLATFORM,
        v_name: str = DEFAULT_VNAME,
        user_agent: str = DEFAULT_USER_AGENT,
        timeout: float = 15.0,
        base_url: str = SKLAND_BASE_URL,
        transport: TransportFn | None = None,
    ) -> None:
        cred_clean = (cred or "").strip()
        if not cred_clean:
            raise SklandAuthError("缺少森空岛 cred 凭证")
        self.cred = cred_clean
        self.token = (token or "").strip()
        self.uid = str(uid or "").strip()
        self.channel_master_id = str(channel_master_id or "1").strip()
        self._ambiguous_uid = False
        self._fallback_career: tuple[str, str, str, dict[str, Any]] | None = None
        self.device_id = (device_id or "").strip()
        self.platform = str(platform)
        self.v_name = v_name
        self.user_agent = user_agent
        self.timeout = float(timeout)
        self.base_url = base_url.rstrip("/")
        self._transport: TransportFn = transport or _default_transport
        self._token_expires_at: float = (time.time() + 300.0) if self.token else 0.0

    def _build_headers(
        self,
        path: str,
        query_or_body: str,
        *,
        timestamp: int,
        is_refresh: bool = False,
        extra_headers: dict[str, str] | None = None,
    ) -> dict[str, str]:
        sign_key = "" if is_refresh else self.token
        sign = generate_sign(
            sign_key,
            path,
            query_or_body,
            timestamp,
            platform=self.platform,
            device_id=self.device_id,
            v_name=self.v_name,
        )
        headers: dict[str, str] = {
            "User-Agent": self.user_agent,
            "Accept-Encoding": "gzip",
            "Content-Type": "application/json",
            "platform": self.platform,
            "Accept-Language": "zh-Hans-CN;q=1.0",
            "dId": self.device_id,
            "vName": self.v_name,
            "language": DEFAULT_LANGUAGE,
            "sign": sign,
            "timestamp": str(timestamp),
            "cred": self.cred,
        }
        if not is_refresh and self.token:
            headers["token"] = self.token
        if extra_headers:
            headers.update(extra_headers)
        return headers

    def refresh_token(self) -> str:
        """Fetch a fresh API signing token via GET /api/v1/auth/refresh."""
        data = self._request_json("GET", "/api/v1/auth/refresh", is_refresh=True)
        new_token = str(data.get("token") or "").strip()
        if not new_token:
            raise SklandAuthError("森空岛 /api/v1/auth/refresh 未返回有效 token，请检查 cred 是否过期")
        expires_raw = data.get("expiresIn") or data.get("expireIn")
        try:
            ttl = int(expires_raw) - 15 if expires_raw is not None else 300
        except (TypeError, ValueError):
            ttl = 300
        ttl = max(30, min(ttl, 86400))
        self.token = new_token
        self._token_expires_at = time.time() + ttl
        return new_token

    def _request_json(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        body: dict[str, Any] | None = None,
        extra_headers: dict[str, str] | None = None,
        is_refresh: bool = False,
        _retried: bool = False,
    ) -> dict[str, Any]:
        if not is_refresh and (not self.token or time.time() >= self._token_expires_at):
            self.refresh_token()

        clean_params = {
            k: str(v)
            for k, v in (params or {}).items()
            if v is not None and str(v) != ""
        }
        query_str = urllib.parse.urlencode(clean_params)
        url = f"{self.base_url}{path}"
        if query_str:
            url = f"{url}?{query_str}"

        body_str = (
            json.dumps(body, separators=(",", ":"), ensure_ascii=False)
            if body is not None
            else ""
        )
        body_bytes = body_str.encode("utf-8") if body is not None else None
        payload_for_sign = query_str if method.upper() == "GET" else body_str

        timestamp = int(time.time())
        headers = self._build_headers(
            path,
            payload_for_sign,
            timestamp=timestamp,
            is_refresh=is_refresh,
            extra_headers=extra_headers,
        )

        status, raw = self._transport(method.upper(), url, headers, body_bytes, self.timeout)
        try:
            payload = json.loads(raw.decode("utf-8")) if raw else {}
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise SklandApiError(
                f"森空岛响应非 JSON (HTTP {status})", http_status=status
            ) from exc

        api_code = payload.get("code")
        api_msg = str(payload.get("message") or payload.get("msg") or "")
        if "/garrison/" in path and "未查询到游戏角色" in api_msg:
            raise SklandRoleNotFoundError(
                f"森空岛查询卫戍角色失败 (HTTP {status}, code={api_code}): {api_msg}",
                http_status=status,
                code=api_code if isinstance(api_code, int) else None,
            )

        # Automatic 1-shot token refresh & retry on 401 or retryable 403 token codes
        should_retry = (
            not is_refresh
            and not _retried
            and (
                status == 401
                or (status == 403 and api_code in TOKEN_RETRY_CODES)
                or (api_code in TOKEN_RETRY_CODES)
            )
        )
        if should_retry:
            self.refresh_token()
            return self._request_json(
                method,
                path,
                params=params,
                body=body,
                extra_headers=extra_headers,
                is_refresh=False,
                _retried=True,
            )

        if status in (401, 403) or api_code in (10001, *TOKEN_RETRY_CODES):
            raise SklandAuthError(
                f"森空岛鉴权失败 (HTTP {status}, code={api_code}): {api_msg or 'cred 可能已过期'}"
            )
        if status != 200 or api_code != 0:
            raise SklandApiError(
                f"森空岛接口请求失败 {path} (HTTP {status}, code={api_code}): {api_msg}",
                http_status=status,
                code=api_code if isinstance(api_code, int) else None,
            )

        data = payload.get("data")
        return data if isinstance(data, dict) else {"value": data}

    def get_arknights_binding(self) -> dict[str, Any]:
        """List bound roles and resolve the saved role or the account's default."""
        data = self._request_json("GET", "/api/v1/game/player/binding")
        app_list = data.get("list") or []
        ak_entry: dict[str, Any] | None = None
        for item in app_list:
            if isinstance(item, dict) and item.get("appCode") == "arknights":
                ak_entry = item
                break
        if ak_entry is None:
            raise SklandApiError("当前森空岛账号未绑定《明日方舟》角色")

        binding_list = ak_entry.get("bindingList") or []
        roles: dict[tuple[str, str], dict[str, str]] = {}
        for binding in binding_list:
            if not isinstance(binding, dict):
                continue
            uid = str(binding.get("uid") or "").strip()
            channel_id = str(binding.get("channelMasterId") or "").strip()
            if uid and channel_id:
                roles[uid, channel_id] = {
                    "uid": uid,
                    "nick_name": str(binding.get("nickName") or "").strip(),
                    "channel_name": str(binding.get("channelName") or "").strip(),
                    "channel_master_id": channel_id,
                }
        if not roles:
            raise SklandApiError("森空岛没有返回可同步的明日方舟角色，请检查角色绑定")

        if self.uid:
            selected = roles.get((self.uid, self.channel_master_id))
            if selected is None:
                raise SklandApiError("当前同步角色已不在森空岛的绑定列表中，请在设置中重新选择")
        else:
            default_uid = str(ak_entry.get("defaultUid") or "").strip()
            selected = next(
                (role for role in roles.values() if role["uid"] == default_uid),
                next(iter(roles.values())),
            )
            self.uid = selected["uid"]
            self.channel_master_id = selected["channel_master_id"]
        self._ambiguous_uid = sum(uid == self.uid for uid, _ in roles) > 1
        self._fallback_career = None
        return {**selected, "roles": list(roles.values()), "binding_list": binding_list}

    def ensure_uid(self) -> str:
        if not self.uid:
            self.get_arknights_binding()
        return self.uid

    def _role_headers(self) -> dict[str, str]:
        uid = self.ensure_uid()
        # The first field is the game ID (1 = Arknights), not the server channel.
        return {"sk-game-role": f"{ARKNIGHTS_GAME_ID}_{uid}_0"}

    def get_garrison_resource(
        self,
        *,
        season_id: str = "",
        version_id: str = "",
    ) -> dict[str, Any]:
        """Fetch Stronghold Protocol static resource catalog (chars, items, strategies, bonds)."""
        return self._request_json(
            "GET",
            "/api/v1/game/garrison/guide/resource",
            params={"seasonId": season_id, "versionId": version_id},
        )

    def get_garrison_history(self, *, season_id: str = "") -> dict[str, Any]:
        """Fetch Stronghold Protocol recent match history log (`data.records`)."""
        try:
            return self._request_json(
                "GET",
                "/api/v1/game/garrison/guide/history-log",
                params={"seasonId": season_id},
                extra_headers=self._role_headers(),
            )
        except SklandRoleNotFoundError:
            # The career endpoint includes the same records and takes the bound UID.
            try:
                career = self.get_garrison_career(season_id=season_id)
            except SklandRoleNotFoundError as exc:
                raise SklandRoleNotFoundError(
                    f"{exc}。请在森空岛 App 切到该角色，确认「卫戍协议」战绩可查。",
                    http_status=exc.http_status,
                    code=exc.code,
                ) from exc
            history = career.get("history")
            if not isinstance(history, dict) or not isinstance(history.get("records"), list):
                raise SklandApiError("森空岛未返回所选角色的卫戍战绩，请在森空岛 App 核对该角色的战绩。")
            self._fallback_career = (self.uid, self.channel_master_id, season_id, career)
            return history

    def get_garrison_career(self, *, season_id: str = "") -> dict[str, Any]:
        """Fetch Stronghold Protocol career statistics (automatically decodes base64 content)."""
        uid = self.ensure_uid()
        if self._ambiguous_uid:
            raise SklandApiError("森空岛的多个区服绑定了相同 UID，生涯接口无法区分这两个角色。")
        cached, self._fallback_career = self._fallback_career, None
        if cached is not None and cached[:3] == (uid, self.channel_master_id, season_id):
            return cached[3]
        data = self._request_json(
            "GET",
            "/api/ms/game/arknights/garrison/info",
            params={"uid": uid, "activityId": season_id},
            extra_headers={"x-transformed": "base64"},
        )
        content = data.get("content")
        if isinstance(content, str) and content.strip():
            try:
                decoded = base64.b64decode(content).decode("utf-8")
                parsed = json.loads(decoded)
                if isinstance(parsed, dict):
                    return parsed
            except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise SklandApiError("解析森空岛卫戍生涯 base64 数据失败") from exc
        return data
