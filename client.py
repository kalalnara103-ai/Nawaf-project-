import asyncio
import io
import logging
import random
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Dict, Optional, Set

import aiohttp
import discord

from .rank_card import RankCardInput, render_rank_card
from .settings import get_settings, update_settings
from .xp import (
    award_xp,
    get_or_create_user,
    get_rank,
    get_rank_since,
    get_top_all_time,
    get_top_since,
    get_user,
    set_voice_join_at,
)

log = logging.getLogger("bot")

PREFIX = "#"
TEXT_COOLDOWN_MS = 60_000
TEXT_XP_MIN = 15
TEXT_XP_MAX = 25
VOICE_XP_PER_MINUTE = 10
VOICE_TICK_MS = 60_000

DEFAULT_FUCK_MESSAGES = [
    "روح نام {user} 😴",
    "اسكت {user} ولا فيه مين قاعد يسمعك",
    "{user} وش هالكلام يا حلو",
    "{user} انت عبقري بس بالعكس",
    "ابعد عني {user} 🙄",
]
FUCK_LOOP_DELAY = 1.5

text_cooldowns: Dict[str, float] = {}
active_fuck_loops: Dict[str, asyncio.Task] = {}
_owner_ids_cache: Optional[Set[str]] = None


def avatar_url_of(user: discord.abc.User) -> str:
    try:
        return user.display_avatar.replace(format="png", size=256).url
    except Exception:
        return str(user.display_avatar.url) if user.display_avatar else ""


async def get_owner_ids(client: discord.Client) -> Set[str]:
    global _owner_ids_cache
    if _owner_ids_cache is not None:
        return _owner_ids_cache
    ids: Set[str] = set()
    try:
        app_info = await client.application_info()
        if app_info.team is not None:
            for member in app_info.team.members:
                ids.add(str(member.id))
            if app_info.team.owner_id:
                ids.add(str(app_info.team.owner_id))
        elif app_info.owner is not None:
            ids.add(str(app_info.owner.id))
    except Exception as err:
        log.exception("Failed to fetch application owner: %s", err)
    _owner_ids_cache = ids
    return ids


def make_intents() -> discord.Intents:
    intents = discord.Intents.default()
    intents.guilds = True
    intents.guild_messages = True
    intents.message_content = True
    intents.voice_states = True
    intents.members = True
    return intents


def create_bot() -> discord.Client:
    intents = make_intents()
    client = discord.Client(intents=intents)

    @client.event
    async def on_ready():
        log.info("Discord bot ready as %s", client.user)
        client.loop.create_task(voice_loop(client))

    @client.event
    async def on_message(message: discord.Message):
        try:
            await handle_message(client, message)
        except Exception:
            log.exception("messageCreate handler failed")

    @client.event
    async def on_voice_state_update(
        member: discord.Member,
        before: discord.VoiceState,
        after: discord.VoiceState,
    ):
        try:
            await handle_voice_update(member, before, after)
        except Exception:
            log.exception("voiceStateUpdate handler failed")

    return client


async def handle_message(client: discord.Client, message: discord.Message) -> None:
    if message.guild is None:
        return
    if message.author.bot:
        return

    member = message.guild.get_member(message.author.id) or message.author
    username = getattr(member, "display_name", None) or message.author.name
    avatar = avatar_url_of(message.author)

    await get_or_create_user(
        guild_id=str(message.guild.id),
        user_id=str(message.author.id),
        username=username,
        avatar_url=avatar,
    )

    key = f"{message.guild.id}:{message.author.id}"
    last = text_cooldowns.get(key, 0.0)
    now = time.time() * 1000.0
    if now - last >= TEXT_COOLDOWN_MS:
        text_cooldowns[key] = now
        amount = random.randint(TEXT_XP_MIN, TEXT_XP_MAX)
        await award_xp(
            guild_id=str(message.guild.id),
            user_id=str(message.author.id),
            username=username,
            avatar_url=avatar,
            type_="text",
            amount=amount,
        )

    content = message.content.strip()
    if not content.startswith(PREFIX):
        return
    body = content[len(PREFIX):].strip()
    parts = re.split(r"\s+", body)
    cmd = (parts[0] if parts else "").lower()
    rest = parts[1:]
    arg = (rest[0] if rest else "").lower()

    if cmd in {"id", "rank", "lvl", "level"}:
        await handle_id(message)
    elif cmd in {"top", "leaderboard", "lb"}:
        await handle_top(message, arg)
    elif cmd in {"setavatar", "setpfp", "avatar"}:
        await handle_set_avatar(client, message, " ".join(rest).strip())
    elif cmd == "fuck":
        await handle_fuck(client, message)
    elif cmd in {"fuckstop", "unfuck"}:
        await handle_fuck_stop(client, message)
    elif cmd in {"fuckon", "fuckoff"}:
        await handle_fuck_toggle(client, message, on=cmd == "fuckon")
    elif cmd == "fuckrole":
        await handle_fuck_role(client, message)
    elif cmd == "fuckadmin":
        await handle_fuck_admin(client, message)
    elif cmd == "fuckadd":
        await handle_fuck_add(client, message, " ".join(rest).strip())
    elif cmd in {"fuckremove", "fuckdel"}:
        await handle_fuck_remove(client, message, arg)
    elif cmd == "fucklist":
        await handle_fuck_list(client, message)
    elif cmd == "fuckclear":
        await handle_fuck_clear(client, message)
    elif cmd == "fuckhelp":
        embed = discord.Embed(
            title="Fuck — Commands",
            color=0x2B2D31,
            description="\n".join([
                "`#fuck @user` — يرسل كل الرسايل ويمنشن الشخص بشكل متكرر",
                "`#fuckstop @user` — يوقف الرسايل على شخص محدد في القناة",
                "`#fuckstop` — يوقف كل الرسايل في القناة (للإدارة، أو شخص يوقف الي عليه)",
                "",
                "**إدارة الرسايل:**",
                "`#fuckadd <نص>` — يضيف رسالة (استخدم `{user}` مكان المنشن)",
                "`#fucklist` — يعرض كل الرسايل بأرقامها",
                "`#fuckremove <رقم>` — يحذف رسالة",
                "`#fuckclear` — يمسح كل الرسايل",
                "",
                "**الصلاحيات:**",
                "`#fuckrole @role` — يحدد الرول المسموح يستخدم الأمر",
                "`#fuckadmin @role` — (مالك السيرفر) يحدد رول الإدارة",
                "`#fuckon` / `#fuckoff` — تشغيل وإيقاف الأمر",
            ]),
        )
        await message.reply(embed=embed, allowed_mentions=discord.AllowedMentions.none())
    elif cmd in {"help", "commands"}:
        embed = discord.Embed(
            title="Just — Commands",
            color=0x2B2D31,
            description="\n".join([
                "`#id` — show your text & voice rank card",
                "`#top` — top 5 text & voice (all-time)",
                "`#top day` — top 5 today",
                "`#top week` — top 5 this week",
            ]),
        )
        await message.reply(embed=embed)


async def handle_id(message: discord.Message) -> None:
    assert message.guild is not None
    target = message.mentions[0] if message.mentions else message.author
    member = message.guild.get_member(target.id)
    username = (member.display_name if member else None) or target.name
    avatar = avatar_url_of(target)

    await get_or_create_user(
        guild_id=str(message.guild.id),
        user_id=str(target.id),
        username=username,
        avatar_url=avatar,
    )

    user = await get_user(str(message.guild.id), str(target.id))
    text_xp = int(user.text_xp) if user else 0
    voice_xp = int(user.voice_xp) if user else 0
    text_rank, voice_rank = await asyncio.gather(
        get_rank(str(message.guild.id), str(target.id), "text"),
        get_rank(str(message.guild.id), str(target.id), "voice"),
    )

    buf = await render_rank_card(RankCardInput(
        username=username,
        avatar_url=avatar,
        text_xp=text_xp,
        text_rank=text_rank,
        voice_xp=voice_xp,
        voice_rank=voice_rank,
    ))
    file = discord.File(io.BytesIO(buf), filename="rank.png")
    await message.reply(file=file)


async def handle_set_avatar(
    client: discord.Client, message: discord.Message, arg: str
) -> None:
    owners = await get_owner_ids(client)
    if str(message.author.id) not in owners:
        await message.reply("هذا الأمر للأونر فقط.")
        return
    if client.user is None:
        await message.reply("البوت غير جاهز.")
        return

    data: Optional[bytes] = None
    if message.attachments:
        attachment = message.attachments[0]
        try:
            data = await attachment.read()
        except Exception:
            await message.reply("ما قدرت اقرا الصورة المرفقة.")
            return
    elif arg and re.match(r"^https?://", arg, re.IGNORECASE):
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(arg, timeout=aiohttp.ClientTimeout(total=15)) as resp:
                    if resp.status != 200:
                        await message.reply("ما قدرت اجيب الصورة من الرابط.")
                        return
                    data = await resp.read()
        except Exception:
            await message.reply("ما قدرت اجيب الصورة من الرابط.")
            return
    else:
        await message.reply("ارفق صورة مع الأمر أو ارسل رابط صورة.")
        return

    try:
        await client.user.edit(avatar=data)
        await message.reply("تم تغيير صورة البوت.")
    except Exception:
        log.exception("setAvatar failed")
        await message.reply("فشل تغيير الصورة، جرب صورة ثانية أو انتظر شوي.")


def fuck_loop_key(channel_id: int, target_id: int) -> str:
    return f"{channel_id}:{target_id}"


async def is_guild_admin(client: discord.Client, message: discord.Message) -> bool:
    if message.guild is None or not isinstance(message.author, discord.Member):
        return False
    owners = await get_owner_ids(client)
    if str(message.author.id) in owners:
        return True
    if message.guild.owner_id == message.author.id:
        return True
    if message.author.guild_permissions.administrator:
        return True
    s = await get_settings(str(message.guild.id))
    if s.fuck_admin_role_id:
        try:
            role_id = int(s.fuck_admin_role_id)
        except ValueError:
            role_id = None
        if role_id and any(r.id == role_id for r in message.author.roles):
            return True
    return False


async def handle_fuck(client: discord.Client, message: discord.Message) -> None:
    if message.guild is None or not isinstance(message.author, discord.Member):
        return
    s = await get_settings(str(message.guild.id))
    if not s.fuck_enabled:
        await message.reply("الأمر موقوف حاليًا.")
        return

    owners = await get_owner_ids(client)
    is_owner = str(message.author.id) in owners
    is_admin = await is_guild_admin(client, message)
    if not is_owner and not is_admin and s.fuck_allowed_role_id:
        try:
            role_id = int(s.fuck_allowed_role_id)
        except ValueError:
            role_id = None
        if role_id is None or not any(r.id == role_id for r in message.author.roles):
            await message.reply("ما عندك صلاحية لاستخدام هالأمر.")
            return

    if not message.mentions:
        await message.reply("امنشن شخص مع الأمر.")
        return
    target = message.mentions[0]
    if client.user is not None and target.id == client.user.id:
        await message.reply("لا، أنا بريء 😇")
        return

    msg_list = s.fuck_messages if s.fuck_messages else DEFAULT_FUCK_MESSAGES

    key = fuck_loop_key(message.channel.id, target.id)
    if key in active_fuck_loops:
        await message.reply(
            f"فيه شغل قاعد على <@{target.id}> هنا. اكتب `#fuckstop` لإيقافه."
        )
        return

    channel = message.channel
    target_id = target.id

    async def loop():
        try:
            while True:
                for msg in msg_list:
                    text = msg.replace("{user}", f"<@{target_id}>")
                    if f"<@{target_id}>" not in text:
                        text = f"<@{target_id}> {text}"
                    try:
                        await channel.send(
                            content=text,
                            allowed_mentions=discord.AllowedMentions(users=[discord.Object(id=target_id)]),
                        )
                    except Exception:
                        log.exception("fuck loop send failed")
                        return
                    await asyncio.sleep(FUCK_LOOP_DELAY)
        except asyncio.CancelledError:
            return
        finally:
            active_fuck_loops.pop(key, None)

    task = asyncio.create_task(loop())
    active_fuck_loops[key] = task


async def handle_fuck_stop(client: discord.Client, message: discord.Message) -> None:
    if message.guild is None or not isinstance(message.author, discord.Member):
        return
    is_admin = await is_guild_admin(client, message)
    target = message.mentions[0] if message.mentions else None

    if target is not None:
        key = fuck_loop_key(message.channel.id, target.id)
        task = active_fuck_loops.get(key)
        if task is None:
            await message.reply("ما فيه شي شغال على هذا الشخص هنا.")
            return
        task.cancel()
        await message.reply(f"تم إيقاف الرسايل على <@{target.id}>.")
        return

    stopped = 0
    for key in list(active_fuck_loops.keys()):
        if not key.startswith(f"{message.channel.id}:"):
            continue
        target_id_str = key.split(":")[1]
        if is_admin or target_id_str == str(message.author.id):
            task = active_fuck_loops.get(key)
            if task is not None:
                task.cancel()
                stopped += 1
    await message.reply(
        f"تم إيقاف {stopped} عملية في هذه القناة." if stopped > 0
        else "ما فيه شي شغال هنا تقدر توقفه."
    )


async def handle_fuck_toggle(client: discord.Client, message: discord.Message, on: bool) -> None:
    if message.guild is None:
        return
    if not await is_guild_admin(client, message):
        await message.reply("ما عندك صلاحية.")
        return
    await update_settings(str(message.guild.id), fuck_enabled=on)
    await message.reply("تم التشغيل." if on else "تم الإيقاف.")


async def handle_fuck_role(client: discord.Client, message: discord.Message) -> None:
    if message.guild is None:
        return
    if not await is_guild_admin(client, message):
        await message.reply("ما عندك صلاحية.")
        return
    role = message.role_mentions[0] if message.role_mentions else None
    if role is None:
        s = await get_settings(str(message.guild.id))
        await message.reply(
            f"الرول الحالي المسموح: <@&{s.fuck_allowed_role_id}>. امنشن رول جديد للتغيير."
            if s.fuck_allowed_role_id
            else "ما فيه رول محدد (الكل يقدر). امنشن رول لتحديده.",
            allowed_mentions=discord.AllowedMentions.none(),
        )
        return
    await update_settings(str(message.guild.id), fuck_allowed_role_id=str(role.id))
    await message.reply(
        f"تم. الرول المسموح: <@&{role.id}>",
        allowed_mentions=discord.AllowedMentions.none(),
    )


async def handle_fuck_admin(client: discord.Client, message: discord.Message) -> None:
    if message.guild is None:
        return
    owners = await get_owner_ids(client)
    is_bot_owner = str(message.author.id) in owners
    is_server_owner = message.guild.owner_id == message.author.id
    if not is_bot_owner and not is_server_owner:
        await message.reply("هذا الأمر لمالك السيرفر فقط.")
        return
    role = message.role_mentions[0] if message.role_mentions else None
    if role is None:
        s = await get_settings(str(message.guild.id))
        await message.reply(
            f"رول الإدارة الحالي: <@&{s.fuck_admin_role_id}>. امنشن رول جديد للتغيير."
            if s.fuck_admin_role_id
            else "ما فيه رول إدارة محدد. امنشن رول لتحديده.",
            allowed_mentions=discord.AllowedMentions.none(),
        )
        return
    await update_settings(str(message.guild.id), fuck_admin_role_id=str(role.id))
    await message.reply(
        f"تم. رول الإدارة: <@&{role.id}>",
        allowed_mentions=discord.AllowedMentions.none(),
    )


async def handle_fuck_add(client: discord.Client, message: discord.Message, text: str) -> None:
    if message.guild is None:
        return
    if not await is_guild_admin(client, message):
        await message.reply("ما عندك صلاحية.")
        return
    if not text:
        await message.reply("اكتب الرسالة بعد الأمر. استخدم {user} مكان المنشن.")
        return
    s = await get_settings(str(message.guild.id))
    next_list = list(s.fuck_messages) + [text]
    await update_settings(str(message.guild.id), fuck_messages=next_list)
    await message.reply(f"تم. عدد الرسايل الحين: {len(next_list)}.")


async def handle_fuck_remove(client: discord.Client, message: discord.Message, arg: str) -> None:
    if message.guild is None:
        return
    if not await is_guild_admin(client, message):
        await message.reply("ما عندك صلاحية.")
        return
    s = await get_settings(str(message.guild.id))
    msgs = list(s.fuck_messages)
    try:
        idx = int(arg)
    except (ValueError, TypeError):
        idx = 0
    if not (1 <= idx <= len(msgs)):
        await message.reply(f"اكتب رقم صحيح بين 1 و {len(msgs)}.")
        return
    next_list = [m for i, m in enumerate(msgs) if i != idx - 1]
    await update_settings(str(message.guild.id), fuck_messages=next_list)
    await message.reply(f"تم الحذف. باقي {len(next_list)} رسالة.")


async def handle_fuck_list(client: discord.Client, message: discord.Message) -> None:
    if message.guild is None:
        return
    if not await is_guild_admin(client, message):
        await message.reply("ما عندك صلاحية.")
        return
    s = await get_settings(str(message.guild.id))
    msgs = list(s.fuck_messages)
    if not msgs:
        await message.reply("القائمة فاضية، يستخدم القائمة الافتراضية. أضف رسالة بـ `#fuckadd`.")
        return
    desc = "\n".join(f"**{i + 1}.** {m}" for i, m in enumerate(msgs))[:3900]
    embed = discord.Embed(title=f"الرسايل ({len(msgs)})", color=0x2B2D31, description=desc)
    await message.reply(embed=embed, allowed_mentions=discord.AllowedMentions.none())


async def handle_fuck_clear(client: discord.Client, message: discord.Message) -> None:
    if message.guild is None:
        return
    if not await is_guild_admin(client, message):
        await message.reply("ما عندك صلاحية.")
        return
    await update_settings(str(message.guild.id), fuck_messages=[])
    await message.reply("تم مسح كل الرسايل، رجعت للقائمة الافتراضية.")


def start_of_day() -> datetime:
    now = datetime.now(timezone.utc)
    return now.replace(hour=0, minute=0, second=0, microsecond=0)


def start_of_week() -> datetime:
    return datetime.now(timezone.utc) - timedelta(days=7)


async def handle_top(message: discord.Message, arg: str) -> None:
    if message.guild is None:
        return
    guild_id = str(message.guild.id)
    user_id = str(message.author.id)

    if arg in {"day", "today", "يوم", "اليوم"}:
        mode = "day"
    elif arg in {"week", "weekly", "اسبوع", "أسبوع"}:
        mode = "week"
    else:
        mode = "all"

    if mode == "all":
        text_top, voice_top = await asyncio.gather(
            get_top_all_time(guild_id, "text"),
            get_top_all_time(guild_id, "voice"),
        )
        me, tr, vr = await asyncio.gather(
            get_user(guild_id, user_id),
            get_rank(guild_id, user_id, "text"),
            get_rank(guild_id, user_id, "voice"),
        )
        text_mine = {"rank": tr, "xp": int(me.text_xp) if me else 0}
        voice_mine = {"rank": vr, "xp": int(me.voice_xp) if me else 0}
        title = "Guild Score Leaderboards"
        hint_text_arg = ""
        hint_voice_arg = ""
    else:
        since = start_of_day() if mode == "day" else start_of_week()
        text_top, voice_top, text_mine, voice_mine = await asyncio.gather(
            get_top_since(guild_id, "text", since),
            get_top_since(guild_id, "voice", since),
            get_rank_since(guild_id, user_id, "text", since),
            get_rank_since(guild_id, user_id, "voice", since),
        )
        title = f"Guild Score Leaderboards — {'Today' if mode == 'day' else 'This Week'}"
        hint_text_arg = f" {mode}"
        hint_voice_arg = f" {mode}"

    member = message.guild.get_member(message.author.id)
    me_name = (member.display_name if member else None) or message.author.name

    def render_list(entries) -> str:
        if not entries:
            return "_No data yet_"
        return "\n".join(
            f"**#{i + 1}** | <@{e.user_id if hasattr(e, 'user_id') else e['user_id']}> XP: `{e.xp if hasattr(e, 'xp') else e['xp']}`"
            for i, e in enumerate(entries)
        )

    embed = discord.Embed(color=0x2B2D31)
    icon_url = message.guild.icon.url if message.guild.icon else None
    embed.set_author(name=title, icon_url=icon_url)
    embed.add_field(
        name="💬  TOP 5 TEXT",
        value=(
            render_list(text_top)
            + f"\n\n**#{text_mine['rank']}** | <@{user_id}> XP: **{text_mine['xp']}**"
            + f"\n✨ More? `/top text{hint_text_arg}`"
        ),
        inline=False,
    )
    embed.add_field(
        name="🎤  TOP 5 VOICE",
        value=(
            render_list(voice_top)
            + f"\n\n**#{voice_mine['rank']}** | <@{user_id}> XP: **{voice_mine['xp']}**"
            + f"\n✨ More? `/top voice{hint_voice_arg}`"
        ),
        inline=False,
    )
    embed.set_footer(
        text=f"{me_name} | {datetime.now().strftime('%I:%M %p')}",
        icon_url=avatar_url_of(message.author),
    )

    await message.reply(embed=embed, allowed_mentions=discord.AllowedMentions.none())


async def handle_voice_update(
    member: discord.Member,
    before: discord.VoiceState,
    after: discord.VoiceState,
) -> None:
    if member.bot:
        return
    guild_id = str(member.guild.id)
    user_id = str(member.id)
    username = member.display_name
    avatar = avatar_url_of(member)

    was_in_voice = before.channel is not None
    is_in_voice = after.channel is not None

    if not was_in_voice and is_in_voice:
        await set_voice_join_at(guild_id, user_id, username, avatar, datetime.now(timezone.utc))
        return

    if was_in_voice and not is_in_voice:
        await flush_voice(guild_id, user_id, username, avatar)
        return


async def flush_voice(
    guild_id: str, user_id: str, username: str, avatar: str
) -> None:
    user = await get_user(guild_id, user_id)
    if user is None or user.voice_join_at is None:
        await set_voice_join_at(guild_id, user_id, username, avatar, None)
        return
    now = datetime.now(timezone.utc)
    delta = now - user.voice_join_at
    minutes = int(delta.total_seconds() // 60)
    if minutes > 0:
        await award_xp(
            guild_id=guild_id,
            user_id=user_id,
            username=username,
            avatar_url=avatar,
            type_="voice",
            amount=minutes * VOICE_XP_PER_MINUTE,
        )
    await set_voice_join_at(guild_id, user_id, username, avatar, None)


async def voice_loop(client: discord.Client) -> None:
    interval = VOICE_TICK_MS / 1000.0
    while not client.is_closed():
        try:
            for guild in client.guilds:
                for channel in guild.voice_channels:
                    for member in channel.members:
                        if member.bot:
                            continue
                        username = member.display_name
                        avatar = avatar_url_of(member)
                        await award_xp(
                            guild_id=str(guild.id),
                            user_id=str(member.id),
                            username=username,
                            avatar_url=avatar,
                            type_="voice",
                            amount=VOICE_XP_PER_MINUTE,
                        )
                        await set_voice_join_at(
                            str(guild.id),
                            str(member.id),
                            username,
                            avatar,
                            datetime.now(timezone.utc),
                        )
        except Exception:
            log.exception("voice loop failed")
        await asyncio.sleep(interval)
