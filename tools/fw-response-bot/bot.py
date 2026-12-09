import asyncio
import hmac
import json
import os
import re
import ssl
import time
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
POLICY = "/etc/nftables.conf"
HOSTS = {AGENT: "fw-1", "011": "fw-2"}
RECHECK_SECONDS = 600
deployments = {}
changes = {}


def utc_time(value):
    try:
        parsed = datetime.fromisoformat(str(value))
        return parsed if parsed.tzinfo is not None else None
    except ValueError:
        return None


def audit_value(event, *keys):
    value = event.get("audit")
    for key in keys:
        value = value.get(key) if isinstance(value, dict) else None
    return str(value) if isinstance(value, (str, int)) else ""


def attribution(event):
    detected = utc_time(event.get("timestamp"))
    pid = audit_value(event, "process", "id")
    sha = digest(event.get("sha256_after"))
    matches = []
    if detected and pid.isdecimal() and event.get("mode") == "whodata" and sha != "없음":
        for (_, agent), (_, record) in deployments.items():
            start = utc_time(record.get("write_started_at"))
            end = utc_time(record.get("finished_at"))
            if (
                agent == event["agent_id"] and record.get("status") == "success"
                and record.get("host") == HOSTS[agent]
                and record.get("path") == event["path"]
                and str(record.get("writer_pid")) == pid
                and record.get("sha256_after") == sha
                and start and end and start <= detected <= end + timedelta(seconds=5)
            ):
                matches.append(record)
    if len(matches) == 1:
        record = matches[0]
        return f"✅ 정상 배포 · 실행 ID `{record['run_id']}` · 커밋 `{record['git_commit'][:12]}`"
    login = audit_value(event, "login_user", "name")
    process = audit_value(event, "process", "name")
    if (
        not matches and event.get("mode") == "whodata" and login
        and audit_value(event, "process", "parent_name") == "/usr/bin/sudo"
        and process in {"/usr/bin/tee", "/usr/bin/rm"}
    ):
        return "⚠️ 직접 수정 정황 · sudo 실행 계정과 파일 변경 프로세스 확인"
    return "⏳ 판정 보류 · 일치하는 배포 기록 또는 변경 주체 확인 필요"


def expire_attribution_cache(now):
    for cache in (changes, deployments):
        for key, (created, _) in list(cache.items()):
            if now - created > RECHECK_SECONDS:
                del cache[key]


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
    def __init__(self, request_id, path, event, timestamp, source=None):
        super().__init__(timeout=300)
        self.request_id = request_id
        self.message = None
        self.source = source
        self.last_embed = None
        self.state = "pending"
        self.approver_id = None
        event_label = {"modified": "수정됨", "deleted": "삭제됨"}[event]
        self.summary = (
            f"`{path}`\n\n"
            f"**대상** {HOSTS[source['agent_id']] if source else 'fw-1'} (`{source['agent_id'] if source else AGENT}`) · **이벤트** {event_label}\n"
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
        if self.source:
            embed.add_field(name="변경 출처", value=attribution(self.source), inline=False)
            login = discord.utils.escape_markdown(audit_value(self.source, "login_user", "name")[:128])
            process = discord.utils.escape_markdown(audit_value(self.source, "process", "name")[:256])
            sha = digest(self.source.get("sha256_after"))
            embed.add_field(
                name="변경 근거",
                value=f"로그인 계정 {login or '미확인'} · 프로세스 {process or '미확인'}\nSHA-256 `{sha}`",
                inline=False,
            )
        embed.add_field(name="조사 상태", value=status, inline=False)
        if result is not None:
            embed.add_field(
                name="설정 파일 SHA-256", value=f"`{digest(result.get('file_sha256'))}`", inline=False
            )
            embed.add_field(
                name="적용 룰셋 SHA-256", value=f"`{digest(result.get('ruleset_sha256'))}`", inline=False
            )
        self.last_embed = embed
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
    agent = event.get("agent_id")
    if agent not in HOSTS:
        return web.Response(status=204)
    if event.get("rule") == "100163":
        if (
            not re.fullmatch(r"[a-f0-9-]{36}", str(event.get("run_id", "")))
            or not re.fullmatch(r"[a-f0-9]{40}", str(event.get("git_commit", "")))
        ):
            return web.Response(status=204)
        async with lock:
            now = time.monotonic()
            expire_attribution_cache(now)
            key = (event["run_id"], agent)
            deployments[key] = (now, event)
            for _, view in changes.values():
                if view.source["agent_id"] != agent:
                    continue
                embed = view.last_embed.copy()
                value = attribution(view.source)
                if embed.fields[0].value != value:
                    embed.set_field_at(0, name="변경 출처", value=value, inline=False)
                    await view.message.edit(embed=embed)
                    view.last_embed = embed
        return web.Response(status=204)
    if agent == AGENT and event.get("rule") == "100161":
        async with lock:
            view = requests.get(event.get("request_id"))
            if view and view.state in {"dispatching", "sent", "unknown"}:
                success = event.get("status") == "success"
                file_state = {"present": "있음", "missing": "없음"}.get(
                    event.get("file_state"), "미확인"
                )
                outcome = "✅ **조사 완료**" if success else "❌ **조사 실패**"
                color = discord.Color.green() if success else discord.Color.red()
                await view.message.edit(
                    embed=view.card(f"{outcome} · 설정 파일 {file_state}", color, event), view=None
                )
                view.state = "done"
        return web.Response(status=204)
    path = event.get("path")
    if event.get("rule") == "100160" and path == POLICY:
        pass
    elif agent == AGENT and TEST and event.get("rule") == "100162" and path == "/var/lib/wazuh-fw-policy-test/probe.txt":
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
    async with lock:
        now = time.monotonic()
        expire_attribution_cache(now)
        event_id = event.get("event_id")
        key = (agent, event_id) if isinstance(event_id, str) and event_id else None
        if key and key in changes:
            return web.Response(status=204)
        source = event if path == POLICY else None
        view = Approval(uuid4().hex, path, event["event"], event.get("timestamp"), source)
        can_investigate = agent == AGENT
        status = (
            "⏳ **승인 대기** · 승인하면 현재 설정 파일과 적용 룰셋을 조회합니다."
            if can_investigate else "이 Agent의 승인 기반 조사는 설정 전입니다."
        )
        view.message = await channel.send(
            embed=view.card(status),
            view=view if can_investigate else None,
            allowed_mentions=discord.AllowedMentions.none(),
        )
        if can_investigate:
            requests[view.request_id] = view
        if source and key:
            changes[key] = (now, view)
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