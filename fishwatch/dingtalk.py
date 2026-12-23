from __future__ import annotations

import hashlib
import hmac
import base64
import time
import urllib.parse
from dataclasses import dataclass
from typing import Literal

import httpx


@dataclass
class DingResult:
    success: bool
    state: str
    message: str
    process_key: str | None = None


class DingTalkClient:
    def __init__(self, kind: Literal["webhook", "enterprise"], config: dict):
        self.kind = kind
        self.config = config
        self._token: str | None = None
        self._token_expiry = 0.0

    async def send_test(self, trace_id: str) -> DingResult:
        return await self.send(
            {
                "title": "【测试】FishWatch",
                "price": "0",
                "reason": "钉钉单条测试",
                "item_url": "https://www.goofish.com/",
                "trace_id": trace_id,
                "source_label": "test",
            },
            test=True,
        )

    async def send(self, payload: dict, test: bool = False) -> DingResult:
        if self.kind == "webhook":
            return await self._send_webhook(payload, test)
        return await self._send_enterprise(payload, test)

    async def _send_webhook(self, payload: dict, test: bool) -> DingResult:
        url = self.config.get("webhook_url", "").strip()
        if not url:
            return DingResult(False, "failed", "Webhook 未配置")
        body = self._card_payload(payload, test)
        timestamp = str(round(time.time() * 1000))
        if secret := self.config.get("secret", "").strip():
            signed = f"{timestamp}\n{secret}"
            digest = hmac.new(secret.encode(), signed.encode(), hashlib.sha256).digest()
            sign = urllib.parse.quote(base64.b64encode(digest).decode())
            sep = "&" if "?" in url else "?"
            url = f"{url}{sep}timestamp={timestamp}&sign={sign}"
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                res = await client.post(url, json=body)
                data = res.json()
            if res.status_code == 200 and str(data.get("errcode", "-1")) in ("0", ""):
                return DingResult(True, "accepted", "钉钉已受理", str(data.get("processQueryKey") or ""))
            return DingResult(False, "failed", f"钉钉业务错误: {data}")
        except Exception as exc:
            return DingResult(False, "unknown", f"网络或超时: {exc}")

    async def _send_enterprise(self, payload: dict, test: bool) -> DingResult:
        app_key = self.config.get("app_key", "").strip()
        app_secret = self.config.get("app_secret", "").strip()
        robot_code = self.config.get("robot_code", "").strip()
        conversation_id = self.config.get("open_conversation_id", "").strip()
        if not all((app_key, app_secret, robot_code, conversation_id)):
            return DingResult(False, "failed", "企业机器人配置不完整")
        token = await self._get_access_token(app_key, app_secret)
        if not token:
            return DingResult(False, "unknown", "无法获取企业访问令牌")
        card = self._card_payload(payload, test)
        body = {
            "robotCode": robot_code,
            "openConversationId": conversation_id,
            "msgKey": "sampleActionCard3" if len(card.get("_actions", [])) >= 2 else "sampleMarkdown",
            "msgParam": __import__("json").dumps(card),
        }
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                res = await client.post(
                    "https://api.dingtalk.com/v1.0/robot/groupMessages/send",
                    headers={"x-acs-dingtalk-access-token": token},
                    json=body,
                )
                data = res.json()
            if res.status_code == 200 and (data.get("processQueryKey") or data.get("process_query_key")):
                key = data.get("processQueryKey") or data.get("process_query_key")
                return DingResult(True, "accepted", "钉钉已受理", str(key))
            return DingResult(False, "failed", f"企业机器人错误: {data}")
        except Exception as exc:
            return DingResult(False, "unknown", f"网络或超时: {exc}")

    async def _get_access_token(self, app_key: str, app_secret: str) -> str | None:
        if self._token and time.time() < self._token_expiry:
            return self._token
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                res = await client.post(
                    "https://api.dingtalk.com/v1.0/oauth2/accessToken",
                    json={"appKey": app_key, "appSecret": app_secret},
                )
                data = res.json()
            token = data.get("accessToken")
            if token:
                self._token = token
                self._token_expiry = time.time() + max(300, int(data.get("expireIn", 7200)) - 300)
                return token
        except Exception:
            return None
        return None

    def _card_payload(self, payload: dict, test: bool) -> dict:
        title = payload["title"]
        if test:
            title = "【测试】" + title.replace("【测试】", "")
        text = (
            f"{title}\n\n"
            f"价格：{payload.get('price')} 分\n"
            f"地区：{payload.get('region', '未知')}\n"
            f"卖家：{payload.get('seller_name') or '未知'}\n"
            f"关键词：{payload.get('reason', '')}\n"
            f"追踪号：`{payload.get('trace_id', '')}`"
        )
        item_url = payload.get("item_url")
        if item_url and item_url.startswith("https://"):
            text += f"\n\n[查看商品]({item_url})"
        return {
            "title": title,
            "text": text,
            "singleTitle": "查看商品" if item_url else "",
            "singleURL": item_url or "",
        }
