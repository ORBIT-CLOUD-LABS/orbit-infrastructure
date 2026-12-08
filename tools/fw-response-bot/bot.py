import asyncio
import hmac
import json
import os
import re
import ssl
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import aiohttp
from aiohttp import web
import discord

if credentials_dir := os.environ.get("CREDENTIALS_DIRECTORY"):
    credentials = Path(credentials_dir) / "bot.json"
    credentials = json.loads(credentials.read_text(encoding="utf-8"))
else:
    credentials = os.environ

AGENT = os.environ["FW_AGENT_ID"]
GUILD = int(os.environ["DISCORD_GUILD_ID"])
CHANNEL = int(os.environ["DISCORD_CHANNEL_ID"])
ROLE = int(os.environ["DISCORD_APPROVER_ROLE_ID"])
TEST = os.environ.get("FW_TEST_ENABLED") == "true"
API = os.environ["WAZUH_API_URL"].rstrip("/")
KEY = Path(os.environ["FW_INGEST_KEY_FILE"]).read_text().strip()
if not KEY or not re.fullmatch(r"[0-9]{3,}", AGENT) or not API.startswith("https://"):
    raise SystemExit("Invalid ingest key, agent ID, or Wazuh URL")
TLS = ssl.create_default_context(cafile=os.environ["WAZUH_CA_FILE"])
requests = {}
lock = asyncio.Lock()

def digest(value):
    return value if isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value) else "없음"

async def dispatch(request_id):
    auth = aiohttp.BasicAuth(credentials["WAZUH_USERNAME"], credentials["WAZUH_PASSWORD"])
    async with aiohttp.ClientSession(
        connector=aiohttp.TCPConnector(ssl=TLS),
        timeout=aiohttp.ClientTimeout(total=12),
    ) as session:
        async with session.post(
            API + "/security/user/authenticate",
            auth=auth, allow_redirects=False,
        ) as response:
            response.raise_for_status()
            token = (await response.json())["data"]["token"]
        async with session.put(
            API + "/active-response",
            params={"agents_list": AGENT},
            headers={"Authorization": f"Bearer {token}"},
            json={
                "command": "!fw-policy-response.py",
                "alert": {"data": {"request_id": request_id}},
            },
            allow_redirects=False,
        ) as response:
            response.raise_for_status()
            payload = await response.json()
    data = payload["data"]
    return (
        payload["error"] == 0 and data["total_failed_items"] == 0
        and data["affected_items"] == [AGENT]
    )

def detection_time(value):
    try:
        detected = datetime.fromisoformat(str(value))
    except ValueError:
        return "미확인"
    if detected.tzinfo is None:
        return detected.strftime("%Y-%m-%d %H:%M:%S") + " (시간대 미확인)"
    return detected.astimezone(timezone(timedelta(hours=9))).strftime("%Y-%m-%d %H:%M:%S KST")


class Approval(discord.ui.View):
    def __init__(self, request_id, path, event, timestamp):
        super().__init__(timeout=300)
        self.request_id = request_id
        self.message = None
        self.state = "pending"
        self.approver_id = None
        event_label = {"modified": "수정됨", "deleted": "삭제됨"}[event]
        self.summary = (
            f"`{path}`\n\n"
            f"**대상** fw-1 (`{AGENT}`) · **이벤트** {event_label}\n"
            f"**감지 시각** {detection_time(timestamp)}\n"
            f"**요청 ID** `{request_id}`"
        )

    def card(self, status, color=discord.Color.blue(), result=None):
        description = self.summary
        if self.approver_id is not None:
            description += f"\n**승인자 ID** `{self.approver_id}`"
        embed = discord.Embed(
            title="🛡️ [방화벽] 정책 파일 변경 감지",
            description=description,
            color=color,
        )
        embed.add_field(name="조사 상태", value=status, inline=False)
        if result is not None:
            embed.add_field(
                name="설정 파일 SHA-256", value=f"`{digest(result.get('file_sha256'))}`", inline=False
            )
            embed.add_field(
                name="적용 룰셋 SHA-256", value=f"`{digest(result.get('ruleset_sha256'))}`", inline=False
            )
        return embed

    async def on_timeout(self):
        async with lock:
            if self.state == "pending":
                self.state = "expired"
                await self.message.edit(
                    embed=self.card("⌛ **승인 만료**", discord.Color.light_grey()), view=None
                )
                requests.pop(self.request_id, None)

    @discord.ui.button(label="조사 실행 승인", emoji="🔎", style=discord.ButtonStyle.primary)
    async def approve(self, interaction, button):
        if (
            interaction.guild_id != GUILD or interaction.channel_id != CHANNEL
            or self.message is None or interaction.message.id != self.message.id
            or not any(role.id == ROLE for role in getattr(interaction.user, "roles", []))
        ):
            await interaction.response.send_message("승인 권한 또는 채널을 확인하세요.", ephemeral=True)
            return
        async with lock:
            if self.state != "pending":
                await interaction.response.send_message("이미 처리됐거나 만료된 요청입니다.", ephemeral=True)
                return
            self.state = "dispatching"
            self.approver_id = interaction.user.id
            button.disabled = True
            await interaction.response.defer(ephemeral=True, thinking=True)
            await self.message.edit(
                embed=self.card("🔎 **조사 중** · 명령 전달 확인 중"),
                view=self,
            )
        try:
            sent = await dispatch(self.request_id)
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError, KeyError):
            sent = False
        async with lock:
            if self.state == "dispatching":
                self.state = "sent" if sent else "unknown"
                status = (
                    "🔎 **조사 중** · 명령 전달 확인 · 결과 대기"
                    if sent else "⚠️ **전달 미확인** · 조사 결과 대기"
                )
                color = discord.Color.blue() if sent else discord.Color.red()
                await self.message.edit(embed=self.card(status, color), view=None)
        await interaction.followup.send("원래 메시지에서 조사 상태를 확인하세요.", ephemeral=True)
        asyncio.create_task(self.expire_result())

    async def expire_result(self):
        await asyncio.sleep(90)
        async with lock:
            if self.state in {"sent", "unknown"}:
                await self.message.edit(
                    embed=self.card("⌛ **조사 결과 대기 초과**", discord.Color.light_grey()), view=None
                )
            requests.pop(self.request_id, None)

async def receive(request):
    if not hmac.compare_digest(request.headers.get("Authorization", ""), f"Bearer {KEY}"):
        raise web.HTTPUnauthorized()
    event = await request.json()
    if event.get("agent_id") != AGENT:
        return web.Response(status=204)
    if event.get("rule") == "100161":
        async with lock:
            view = requests.get(event.get("request_id"))
            if view and view.state in {"dispatching", "sent", "unknown"}:
                view.state = "done"
                success = event.get("status") == "success"
                file_state = {"present": "있음", "missing": "없음"}.get(
                    event.get("file_state"), "미확인"
                )
                outcome = "✅ **조사 완료**" if success else "❌ **조사 실패**"
                color = discord.Color.green() if success else discord.Color.red()
                await view.message.edit(
                    embed=view.card(f"{outcome} · 설정 파일 {file_state}", color, event), view=None
                )
        return web.Response(status=204)
    path = event.get("path")
    if event.get("rule") == "100160" and path == "/etc/nftables.conf":
        pass
    elif TEST and event.get("rule") == "100162" and path == "/var/lib/wazuh-fw-policy-test/probe.txt":
        pass
    else:
        return web.Response(status=204)
    if event.get("event") not in {"modified", "deleted"}:
        return web.Response(status=204)
    if not client.is_ready():
        raise web.HTTPServiceUnavailable()
    channel = client.get_channel(CHANNEL)
    if channel is None or channel.guild.id != GUILD:
        raise web.HTTPServiceUnavailable()
    request_id = uuid4().hex
    view = Approval(request_id, path, event["event"], event.get("timestamp"))
    view.message = await channel.send(
        embed=view.card("⏳ **승인 대기** · 승인하면 현재 설정 파일과 적용 룰셋을 조회합니다."),
        view=view,
        allowed_mentions=discord.AllowedMentions.none(),
    )
    requests[request_id] = view
    return web.Response(status=204)

class Bot(discord.Client):
    async def setup_hook(self):
        app = web.Application(client_max_size=16 * 1024)
        app.router.add_post("/events", receive)
        self.runner = web.AppRunner(app)
        await self.runner.setup()
        await web.TCPSite(self.runner, "127.0.0.1", 8786).start()

    async def close(self):
        if hasattr(self, "runner"):
            await self.runner.cleanup()
        await super().close()

client = Bot(intents=discord.Intents.default())
client.run(credentials["DISCORD_BOT_TOKEN"])