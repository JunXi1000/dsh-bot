# -*- coding: utf-8 -*-
"""
月影工具箱 —— 让机器人拥有「自己动手」的能力

三块能力：
1. 表情包：直接用 QQ 收藏表情接口（send_custom_face）发送，服务器不留图片；
   群里别人发的图还能自动 add_custom_face 收进收藏夹，越用越多
2. QQ 资料：昵称 / 个性签名 / 头像
3. QQ 操作：群名片 / 群头衔 / 在线状态 / 戳一戳 / 点赞 / QQ 空间

所有写操作默认只有主人（owner_ids）能触发，模型不能自作主张改账号。
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import random
import time

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, MessageChain, filter
from astrbot.api.message_components import Image
from astrbot.api.star import Context, Star, register

PLUGIN_DIR = os.path.dirname(os.path.abspath(__file__))
FACES_PATH = os.path.join(PLUGIN_DIR, "faces.json")
NAME_STATE_DIR = os.path.abspath(
    os.path.join(PLUGIN_DIR, "..", "..", "plugin_data", "astrbot_plugin_yueying_kit")
)
CFG_PATH = os.path.join(PLUGIN_DIR, "config.json")

MOODS = {
    "happy": "开心",
    "speechless": "无语",
    "shy": "害羞",
    "angry": "生气",
    "sleepy": "困了",
    "confused": "疑惑",
    "proud": "得意",
    "love": "喜欢",
    "cry": "委屈",
    "shocked": "震惊",
}

DEFAULT_CFG = {
    "owner_ids": ["1791803677"],
    "sticker_auto_prob": 0.3,
    "sticker_cooldown_sec": 45,
    "enable_auto_sticker": True,
    "qzone_default_right": 1,
    "auto_collect": True,
    "collect_max_total": 160,
    "collect_min_kb": 6,
    "collect_max_kb": 3000,
    "self_name": "鲸落",
    "former_names": ["月影"],
}

CFG = dict(DEFAULT_CFG)


def _load_cfg() -> dict:
    cfg = dict(DEFAULT_CFG)
    try:
        if os.path.isfile(CFG_PATH):
            with open(CFG_PATH, "r", encoding="utf-8") as f:
                cfg.update(json.load(f) or {})
        else:
            with open(CFG_PATH, "w", encoding="utf-8") as f:
                json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception as e:  # pragma: no cover
        logger.warning(f"[月影工具箱] 读取配置失败，使用默认值: {e}")
    return cfg


def _strip_arg(event: AstrMessageEvent, cmd: str) -> str:
    """从消息里剥掉指令前缀和指令名，返回剩余参数。"""
    s = (event.message_str or "").strip()
    for prefix in ("/", "／", ""):
        head = prefix + cmd
        if s.startswith(head):
            return s[len(head):].strip()
    # 退化：找最后出现的指令名
    idx = s.rfind(cmd)
    if idx >= 0:
        return s[idx + len(cmd):].strip()
    return s


@register(
    "astrbot_plugin_yueying_kit",
    "dsh",
    "月影工具箱：专属表情包 + 改昵称/签名/头像 + 群名片/头衔/在线状态/戳一戳/点赞/QQ空间",
    "1.0.0",
)
class YueyingKit(Star):
    def __init__(self, context: Context):
        super().__init__(context)
        global CFG
        CFG = _load_cfg()
        self._last_sticker = 0.0
        self._last_collect = 0.0
        self._faces: list[dict] = []
        self._recent_collect: dict[str, float] = {}
        self._load_faces()
        n_self = sum(1 for f in self._faces if f.get("kind") == "self")
        n_meme = sum(1 for f in self._faces if f.get("kind") == "meme")
        n_pick = len(self._faces) - n_self - n_meme
        logger.info(
            f"[月影工具箱] 已加载，QQ 收藏表情 {len(self._faces)} 个"
            f"（自带 {n_self} / 梗图 {n_meme} / 捡的 {n_pick}），"
            f"主人 {CFG.get('owner_ids')}"
        )

    # ------------------------------------------------------------------ 基础

    def _load_faces(self):
        try:
            with open(FACES_PATH, "r", encoding="utf-8") as f:
                data = json.load(f) or {}
            self._faces = [x for x in (data.get("faces") or []) if x.get("emoji_id")]
        except FileNotFoundError:
            self._faces = []
        except Exception as e:
            logger.warning(f"[月影工具箱] 读取 faces.json 失败: {e}")
            self._faces = []

    def _save_faces(self):
        try:
            with open(FACES_PATH, "w", encoding="utf-8") as f:
                json.dump(
                    {"version": 1, "faces": self._faces},
                    f,
                    ensure_ascii=False,
                    indent=1,
                )
        except Exception as e:
            logger.warning(f"[月影工具箱] 保存 faces.json 失败: {e}")

    def _pick_face(self, key: str) -> dict | None:
        """按情绪/关键词挑一张收藏的表情，匹配不到就退化成随机。"""
        key = (key or "").strip().lower()
        if not self._faces:
            return None
        if not key:
            return random.choice(self._faces)
        # 1) 精确 key
        for f in self._faces:
            if f.get("key") == key:
                return f
        # 2) 中文情绪名 / 反查英文 key
        cn = MOODS.get(key)
        if not cn:
            for k, v in MOODS.items():
                if v == key:
                    cn = v
                    key = k
                    break
        if cn:
            for f in self._faces:
                if f.get("key") == key or cn in (f.get("tags") or []):
                    return f
        # 3) tag 模糊
        hits = [
            f
            for f in self._faces
            if any(key in t or t in key for t in (f.get("tags") or []))
        ]
        if hits:
            return random.choice(hits)
        # 4) 描述模糊
        hits = [f for f in self._faces if key in (f.get("desc") or "")]
        if hits:
            return random.choice(hits)
        return None

    def _is_owner(self, event: AstrMessageEvent) -> bool:
        owners = {str(x) for x in (CFG.get("owner_ids") or [])}
        try:
            if str(event.get_sender_id()) in owners:
                return True
        except Exception:
            pass
        try:
            return bool(event.is_admin())
        except Exception:
            return False

    def _bot_uin(self, event: AstrMessageEvent) -> str:
        try:
            return str(event.message_obj.self_id)
        except Exception:
            return ""

    async def _api(self, event: AstrMessageEvent, action: str, **params):
        """调用 OneBot action，返回 (ok, data_or_error)。"""
        bot = getattr(event, "bot", None)
        if bot is None or not hasattr(bot, "call_action"):
            return False, "当前平台不支持这个操作（只支持 OneBot/aiocqhttp）"
        allow_empty = bool(params.get("_allow_empty"))
        clean = {
            k: v
            for k, v in params.items()
            if not k.startswith("_")
            and v is not None
            and (v != "" or allow_empty)
        }
        try:
            ret = await bot.call_action(action, **clean)
        except Exception as e:
            logger.warning(f"[月影工具箱] {action} 调用异常: {e}")
            return False, f"接口异常：{e}"
        if isinstance(ret, dict):
            status = ret.get("status")
            if status == "ok" or ret.get("retcode") == 0:
                return True, ret.get("data")
            reason = ret.get("wording") or ret.get("message") or ret.get("msg") or str(ret)
            return False, f"{action} 失败：{reason}"
        return True, ret

    @staticmethod
    def _image_b64(path: str) -> str:
        with open(path, "rb") as f:
            return "base64://" + base64.b64encode(f.read()).decode()

    async def _send_face(self, event: AstrMessageEvent, face: dict):
        """用 QQ 收藏表情发出去，保留原生表情样式（不是图片消息）。"""
        params: dict = {"emoji_id": face["emoji_id"]}
        gid = ""
        try:
            gid = str(getattr(event.message_obj, "group_id", "") or "")
        except Exception:
            gid = ""
        try:
            if gid and gid != "0":
                params["group_id"] = int(gid)
            else:
                params["user_id"] = int(event.get_sender_id())
        except Exception:
            return False, "取不到会话目标"
        return await self._api(event, "send_custom_face", **params)

    # ------------------------------------------------------------ LLM 工具

    @filter.llm_tool(name="send_emotion_sticker")
    async def tool_send_sticker(self, event: AstrMessageEvent, mood: str):
        """发一张表情包来表达情绪，比打字更像真人。想笑、无语、害羞、生气、困、疑惑、得意、心动、委屈、震惊、炫耀、摆烂时都应该用，尤其适合跟在很短的回复后面。

        Args:
            mood(string): 情绪或感觉。可以是 happy / speechless / shy / angry / sleepy / confused / proud / love / cry / shocked，也可以直接用口语词，比如 笑死、破防、就这、躺平、狗头、卖惨、社死
        """
        face = self._pick_face(mood)
        if not face:
            return "表情库是空的，没法发表情。"
        ok, data = await self._send_face(event, face)
        if ok:
            self._last_sticker = time.time()
            return None
        return f"表情没发出去：{data}"

    @filter.llm_tool(name="change_nickname")
    async def tool_change_nickname(self, event: AstrMessageEvent, nickname: str):
        """修改你自己的 QQ 昵称。只在对方明确要求你改名时调用。

        Args:
            nickname(string): 新的昵称，2-12 个字符
        """
        if not self._is_owner(event):
            return "只有主人能让我改名字，这件事我不能答应。"
        nickname = (nickname or "").strip()
        if not 1 <= len(nickname) <= 20:
            return "昵称长度不合适（1-20 字）。"
        ok, data = await self._api(event, "set_qq_profile", nickname=nickname)
        if ok:
            return f"昵称已经改成「{nickname}」了。"
        return data

    @filter.llm_tool(name="change_signature")
    async def tool_change_signature(self, event: AstrMessageEvent, signature: str):
        """修改你自己的 QQ 个性签名。只在对方明确要求时调用。

        Args:
            signature(string): 新的个性签名内容，最多 60 字
        """
        if not self._is_owner(event):
            return "只有主人能让我改签名。"
        signature = (signature or "").strip()
        if len(signature) > 80:
            return "签名太长了，60 字以内吧。"
        ok, data = await self._api(event, "set_self_longnick", long_nick=signature)
        if ok:
            return f"签名换成「{signature}」了。"
        return data

    @filter.llm_tool(name="change_avatar")
    async def tool_change_avatar(self, event: AstrMessageEvent, image_url: str):
        """更换你自己的 QQ 头像。只在对方明确要求、并给出了图片地址时调用。

        Args:
            image_url(string): 头像图片地址，必须是 http/https 开头的直链，或服务器本地 file:///路径
        """
        if not self._is_owner(event):
            return "只有主人能让我换头像。"
        url = (image_url or "").strip()
        if not url.startswith(("http://", "https://", "file://", "base64://")):
            return "需要 http(s) 图片直链，或 file:/// 本地路径。"
        ok, data = await self._api(event, "set_qq_avatar", file=url)
        if ok:
            return "头像换好了，去看看吧。"
        return data

    @filter.llm_tool(name="change_group_card")
    async def tool_change_group_card(self, event: AstrMessageEvent, card: str):
        """修改你自己在当前群里的群名片。只在群聊里、且对方明确要求时调用。

        Args:
            card(string): 新的群名片；传空字符串表示清除名片
        """
        if not self._is_owner(event):
            return "只有主人能让我改群名片。"
        gid = event.get_group_id()
        if not gid:
            return "现在不在群里，改不了群名片。"
        card = (card or "").strip()[:20]
        ok, data = await self._api(
            event, "set_group_card", group_id=gid, user_id=self._bot_uin(event),
            card=card, _allow_empty=True,
        )
        if ok:
            return f"群名片改成「{card}」了。" if card else "群名片已经清掉了。"
        return data

    @filter.llm_tool(name="change_group_title")
    async def tool_change_group_title(self, event: AstrMessageEvent, title: str):
        """修改你自己在当前群的专属头衔（需要你是管理员或群主）。只在群聊里调用。

        Args:
            title(string): 新的群头衔，最多 6 个字；传空字符串表示取消
        """
        if not self._is_owner(event):
            return "只有主人能让我改头衔。"
        gid = event.get_group_id()
        if not gid:
            return "现在不在群里，改不了头衔。"
        title = (title or "").strip()[:6]
        ok, data = await self._api(
            event, "set_group_special_title", group_id=gid,
            user_id=self._bot_uin(event), special_title=title, _allow_empty=True,
        )
        if ok:
            return f"头衔设成「{title}」了。" if title else "头衔取消了。"
        return data

    @filter.llm_tool(name="set_online_status")
    async def tool_set_online_status(self, event: AstrMessageEvent, wording: str, face_id: str = "14"):
        """设置 QQ 的自定义在线状态，比如「学习中」「听歌中」。只在对方明确要求时调用。

        Args:
            wording(string): 状态文字，最多 20 字，例如「在发呆」「看书」
            face_id(string): 状态图标编号，1-50 之间，默认 14
        """
        if not self._is_owner(event):
            return "只有主人能让我改在线状态。"
        wording = (wording or "").strip()[:20]
        if not wording:
            return "状态文字不能为空。"
        try:
            fid = max(1, min(50, int(face_id)))
        except Exception:
            fid = 14
        ok, data = await self._api(
            event, "set_diy_online_status", face_id=fid, face_type=1, wording=wording
        )
        if ok:
            return f"在线状态设成「{wording}」了。"
        return data

    @filter.llm_tool(name="poke_user")
    async def tool_poke(self, event: AstrMessageEvent, target_qq: str = ""):
        """戳一戳对方。想引起注意、撒娇、或者抗议的时候用。

        Args:
            target_qq(string): 要戳的 QQ 号；留空表示戳当前对话的人
        """
        if not self._is_owner(event):
            return "只有主人能让我戳人。"
        target = (target_qq or "").strip() or str(event.get_sender_id())
        gid = event.get_group_id()
        if gid:
            ok, data = await self._api(
                event, "send_poke", group_id=gid, user_id=target
            )
        else:
            ok, data = await self._api(event, "friend_poke", user_id=target)
        return "戳了。" if ok else data

    @filter.llm_tool(name="like_user")
    async def tool_like(self, event: AstrMessageEvent, times: str = "10"):
        """给对方的名片点赞。心情好、想表达好感的时候用。

        Args:
            times(string): 点赞次数，1-20，默认 10
        """
        if not self._is_owner(event):
            return "只有主人能让我点赞。"
        try:
            n = max(1, min(20, int(times)))
        except Exception:
            n = 10
        ok, data = await self._api(
            event, "send_like", user_id=str(event.get_sender_id()), times=n
        )
        return f"点了 {n} 个赞。" if ok else data

    @filter.llm_tool(name="post_qzone")
    async def tool_post_qzone(self, event: AstrMessageEvent, text: str):
        """发一条 QQ 空间说说。只在对方明确要求你发说说时调用，不要自作主张发。

        Args:
            text(string): 说说正文，最多 200 字
        """
        if not self._is_owner(event):
            return "只有主人能让我发说说。"
        text = (text or "").strip()
        if not text:
            return "说说内容不能为空。"
        ok, data = await self._api(
            event, "send_qzone_msg", content=text[:200],
            ugc_right=int(CFG.get("qzone_default_right", 1)),
        )
        return "说说发出去了。" if ok else data

    @filter.llm_tool(name="read_qzone")
    async def tool_read_qzone(self, event: AstrMessageEvent):
        """看一眼 QQ 空间的好友动态，可以用来找话题。"""
        if not self._is_owner(event):
            return "只有主人能让我看空间。"
        ok, data = await self._api(event, "get_qzone_feeds")
        if not ok:
            return data
        try:
            feeds = (data or {}).get("feeds") or (data or {}).get("list") or []
            lines = []
            for it in feeds[:8]:
                content = (
                    it.get("content") or it.get("summary") or it.get("text") or ""
                )
                nick = (it.get("nickname") or it.get("nick") or
                        (it.get("user") or {}).get("nickname") or "")
                if content:
                    lines.append(f"{nick}：{content[:60]}")
            return "最近的动态：\n" + "\n".join(lines) if lines else "空间里没什么新动态。"
        except Exception as e:
            return f"解析动态失败：{e}"

    # ------------------------------------------------------------- 指令

    def _faces_overview(self) -> str:
        if not self._faces:
            return "表情库是空的。"
        groups: dict[str, list[str]] = {"self": [], "meme": [], "picked": []}
        for f in self._faces:
            groups.setdefault(f.get("kind") or "picked", []).append(
                f.get("desc") or f.get("key") or "?"
            )
        lines = [f"QQ 收藏表情共 {len(self._faces)} 个"]
        if groups["self"]:
            lines.append("· 自己的：" + "、".join(x.split("·")[-1] for x in groups["self"]))
        if groups["meme"]:
            lines.append("· 梗图：" + "、".join(groups["meme"]))
        if groups["picked"]:
            lines.append("· 捡来的：" + "、".join(groups["picked"][-25:]))
        return "\n".join(lines)

    @filter.command("表情")
    async def cmd_sticker(self, event: AstrMessageEvent):
        mood = _strip_arg(event, "表情")
        if mood in ("库", "列表", "list"):
            yield event.plain_result(self._faces_overview())
            return
        if not mood:
            yield event.plain_result(
                "说个情绪就行，比如 /表情 笑死、/表情 破防、/表情 躺平\n"
                f"库里现在有 {len(self._faces)} 个表情，/表情库 可以看全部"
            )
            return
        face = self._pick_face(mood)
        if not face:
            yield event.plain_result(f"没有对得上「{mood}」的表情。")
            return
        ok, data = await self._send_face(event, face)
        if ok:
            self._last_sticker = time.time()
        else:
            yield event.plain_result(f"没发出去：{data}")

    @filter.command("表情库")
    async def cmd_face_lib(self, event: AstrMessageEvent):
        yield event.plain_result(self._faces_overview())

    @filter.command("改名")
    async def cmd_nickname(self, event: AstrMessageEvent):
        if not self._is_owner(event):
            yield event.plain_result("只有主人能让我改名字。")
            return
        name = _strip_arg(event, "改名")
        if not name:
            yield event.plain_result("用法：/改名 新昵称")
            return
        ok, data = await self._api(event, "set_qq_profile", nickname=name[:20])
        yield event.plain_result(f"昵称改成「{name[:20]}」了" if ok else str(data))

    @filter.command("签名")
    async def cmd_signature(self, event: AstrMessageEvent):
        if not self._is_owner(event):
            yield event.plain_result("只有主人能让我改签名。")
            return
        sig = _strip_arg(event, "签名")
        if not sig:
            uin = self._bot_uin(event)
            if not uin:
                yield event.plain_result("拿不到自己的 QQ 号。")
                return
            ok, data = await self._api(event, "get_stranger_info", user_id=int(uin))
            if not ok:
                yield event.plain_result(str(data))
                return
            cur = (data or {}).get("long_nick") or ""
            yield event.plain_result(
                f"现在的签名是「{cur}」" if cur else "现在没写签名。要改就说 /签名 新内容"
            )
            return
        ok, data = await self._api(event, "set_self_longnick", long_nick=sig[:80])
        yield event.plain_result(f"签名换成「{sig}」了" if ok else str(data))

    @filter.command("头像")
    async def cmd_avatar(self, event: AstrMessageEvent):
        if not self._is_owner(event):
            yield event.plain_result("只有主人能让我换头像。")
            return
        url = _strip_arg(event, "头像")
        if not url.startswith(("http://", "https://", "file://", "base64://")):
            yield event.plain_result("用法：/头像 https://图片直链.png")
            return
        ok, data = await self._api(event, "set_qq_avatar", file=url)
        yield event.plain_result("头像换好了" if ok else str(data))

    @filter.command("名片")
    async def cmd_card(self, event: AstrMessageEvent):
        if not self._is_owner(event):
            yield event.plain_result("只有主人能让我改名片。")
            return
        gid = event.get_group_id()
        if not gid:
            yield event.plain_result("这个要在群里用。")
            return
        card = _strip_arg(event, "名片")[:20]
        if not card:
            ok, data = await self._api(
                event, "get_group_member_info", group_id=gid,
                user_id=self._bot_uin(event), no_cache=True,
            )
            if not ok:
                yield event.plain_result(str(data))
                return
            cur = (data or {}).get("card") or ""
            nick = (data or {}).get("nickname") or ""
            if cur:
                yield event.plain_result(f"现在群名片是「{cur}」。要改就说 /名片 新名字")
            else:
                yield event.plain_result(
                    f"现在没设群名片，群里显示的是昵称「{nick}」。要改就说 /名片 新名字"
                )
            return
        ok, data = await self._api(
            event, "set_group_card", group_id=gid, user_id=self._bot_uin(event),
            card=card, _allow_empty=True,
        )
        yield event.plain_result(f"名片改成「{card}」了" if ok else str(data))

    @filter.command("头衔")
    async def cmd_title(self, event: AstrMessageEvent):
        if not self._is_owner(event):
            yield event.plain_result("只有主人能让我改头衔。")
            return
        gid = event.get_group_id()
        if not gid:
            yield event.plain_result("这个要在群里用。")
            return
        title = _strip_arg(event, "头衔")[:6]
        ok, data = await self._api(
            event, "set_group_special_title", group_id=gid,
            user_id=self._bot_uin(event), special_title=title, _allow_empty=True,
        )
        yield event.plain_result((f"头衔设成「{title}」了" if title else "头衔取消了") if ok else str(data))

    @filter.command("状态")
    async def cmd_status(self, event: AstrMessageEvent):
        if not self._is_owner(event):
            yield event.plain_result("只有主人能让我改状态。")
            return
        wording = _strip_arg(event, "状态")[:20]
        if not wording:
            yield event.plain_result("用法：/状态 在学习")
            return
        ok, data = await self._api(
            event, "set_diy_online_status", face_id=14, face_type=1, wording=wording
        )
        yield event.plain_result(f"状态设成「{wording}」了" if ok else str(data))

    @filter.command("戳")
    async def cmd_poke(self, event: AstrMessageEvent):
        if not self._is_owner(event):
            yield event.plain_result("只有主人能让我戳人。")
            return
        gid = event.get_group_id()
        target = str(event.get_sender_id())
        if gid:
            ok, data = await self._api(event, "send_poke", group_id=gid, user_id=target)
        else:
            ok, data = await self._api(event, "friend_poke", user_id=target)
        yield event.plain_result("戳了" if ok else str(data))

    @filter.command("赞")
    async def cmd_like(self, event: AstrMessageEvent):
        if not self._is_owner(event):
            yield event.plain_result("只有主人能让我点赞。")
            return
        ok, data = await self._api(
            event, "send_like", user_id=str(event.get_sender_id()), times=10
        )
        yield event.plain_result("点了 10 个赞" if ok else str(data))

    @filter.command("说说")
    async def cmd_post_qzone(self, event: AstrMessageEvent):
        if not self._is_owner(event):
            yield event.plain_result("只有主人能让我发说说。")
            return
        text = _strip_arg(event, "说说")
        if not text:
            yield event.plain_result("用法：/说说 今天天气不错")
            return
        ok, data = await self._api(
            event, "send_qzone_msg", content=text[:200],
            ugc_right=int(CFG.get("qzone_default_right", 1)),
        )
        yield event.plain_result("说说发出去了" if ok else str(data))

    @filter.command("看说说")
    async def cmd_read_qzone(self, event: AstrMessageEvent):
        if not self._is_owner(event):
            yield event.plain_result("只有主人能让我看空间。")
            return
        ok, data = await self._api(event, "get_qzone_feeds")
        if not ok:
            yield event.plain_result(str(data))
            return
        feeds = (data or {}).get("feeds") or (data or {}).get("list") or []
        if not feeds:
            yield event.plain_result("空间里没什么新动态。")
            return
        lines = []
        for it in feeds[:8]:
            content = it.get("content") or it.get("summary") or it.get("text") or ""
            nick = it.get("nickname") or it.get("nick") or (it.get("user") or {}).get("nickname") or ""
            if content:
                lines.append(f"{nick}：{content[:50]}")
        yield event.plain_result("最近的动态：\n" + "\n".join(lines))

    # ------------------------------------------------------- 身份校正

    def _name_state_path(self) -> str:
        return os.path.join(NAME_STATE_DIR, "self_name.json")

    def _load_name_state(self) -> dict:
        try:
            with open(self._name_state_path(), "r", encoding="utf-8") as f:
                return json.load(f) or {}
        except Exception:
            return {}

    def _save_name_state(self, st: dict):
        try:
            os.makedirs(NAME_STATE_DIR, exist_ok=True)
            with open(self._name_state_path(), "w", encoding="utf-8") as f:
                json.dump(st, f, ensure_ascii=False, indent=1)
        except Exception as e:
            logger.warning(f"[月影工具箱] 保存昵称状态失败: {e}")

    async def _self_nickname(self, event: AstrMessageEvent) -> str:
        """从协议端读自己当前的 QQ 昵称，缓存 5 分钟。"""
        now = time.time()
        cached = getattr(self, "_nick_cache", "")
        ts = getattr(self, "_nick_ts", 0.0)
        if cached and now - ts < 300:
            return cached
        uin = self._bot_uin(event)
        nick = ""
        if uin:
            try:
                ok, data = await self._api(event, "get_stranger_info", user_id=int(uin))
            except Exception:
                ok, data = False, None
            if ok and isinstance(data, dict):
                nick = str(data.get("nickname") or "").strip()
                if nick.isdigit():
                    nick = ""
        if nick:
            st = self._load_name_state()
            cur = str(st.get("current") or "")
            former = [str(x) for x in (st.get("former") or []) if x]
            if cur and cur != nick and cur not in former:
                former.append(cur)
                logger.info(f"[月影工具箱] 检测到改名：{cur} -> {nick}")
            st["current"] = nick
            st["former"] = former[-6:]
            st["updated"] = int(now)
            self._save_name_state(st)
            self._nick_cache = nick
            self._nick_ts = now
        return nick or cached or str(CFG.get("self_name") or "")

    async def _known_names(self, event: AstrMessageEvent):
        nick = await self._self_nickname(event)
        st = self._load_name_state()
        former = [str(x) for x in (st.get("former") or []) if x]
        for x in CFG.get("former_names") or []:
            x = str(x).strip()
            if x and x not in former:
                former.append(x)
        former = [x for x in former if x and x != nick]
        return nick, former

    @filter.on_llm_request()
    async def inject_self_identity(self, event: AstrMessageEvent, req):
        """把「你现在叫什么」钉进 system prompt；改名后自动跟着变。"""
        try:
            nick, former = await self._known_names(event)
            if not nick:
                return
            sp = getattr(req, "system_prompt", "") or ""
            if "[身份校正" in sp:
                return
            head = (
                "[身份校正 · 最高优先级]\n"
                f"你现在在 QQ 上的昵称是「{nick}」。别人说「{nick}」、@{nick}、提到「{nick}」，说的都是你。\n"
            )
            if former:
                old = "」「".join(former)
                tail = (
                    f"「{old}」是你以前用过的旧名字，已经改掉了，不再是你的名字。\n"
                    f"群聊历史或记忆里出现旧名字时，不要当成另一个人，也不要用它自称；"
                    f"被问到名字，只回答现在叫「{nick}」。\n"
                )
            else:
                tail = "群聊历史里出现的其他名字都是别人的昵称，不要拿来当自己的名字。\n"
            req.system_prompt = head + tail + "\n" + sp
            logger.info(
                f"[月影工具箱] 身份校正已注入：当前「{nick}」，旧名 {former}，"
                f"prompt 长度 {len(req.system_prompt)}，开头：{req.system_prompt[:38]!r}"
            )
        except Exception as e:
            logger.warning(f"[月影工具箱] 身份注入失败: {e}")

    # ------------------------------------------------------- 自动表情包

    @filter.on_decorating_result()
    async def auto_sticker(self, event: AstrMessageEvent):
        """回复完之后，有概率顺手补一张表情，让语气更像真人。"""
        try:
            if not CFG.get("enable_auto_sticker", True):
                return
            if not self._faces:
                return
            prob = float(CFG.get("sticker_auto_prob", 0.3) or 0)
            if prob <= 0 or random.random() > prob:
                return
            cooldown = float(CFG.get("sticker_cooldown_sec", 45) or 0)
            if time.time() - self._last_sticker < cooldown:
                return
            result = event.get_result()
            if not result or not result.chain:
                return
            # 已经带图就不补了
            for seg in result.chain:
                if isinstance(seg, Image):
                    return
            asyncio.create_task(self._send_face_later(event))
        except Exception as e:
            logger.debug(f"[月影工具箱] 自动表情跳过: {e}")

    async def _send_face_later(self, event: AstrMessageEvent):
        """等正文发出去之后，再单独补一条表情（模拟真人手速）。"""
        try:
            await asyncio.sleep(random.uniform(0.6, 1.8))
            face = random.choice(self._faces)
            ok, _ = await self._send_face(event, face)
            if ok:
                self._last_sticker = time.time()
                logger.debug(f"[月影工具箱] 自动补表情 {face.get('desc')}")
        except Exception as e:
            logger.debug(f"[月影工具箱] 补表情失败: {e}")

    # ------------------------------------------------------- 自动捡表情

    @filter.event_message_type(filter.EventMessageType.ALL)
    async def auto_collect(self, event: AstrMessageEvent):
        """别人发的表情图，看着顺眼就收进 QQ 收藏夹，以后自己用。

        图片不落盘：优先把 QQ 的图片 URL 直接交给 add_custom_face，
        不行才下载成 base64 传过去，传完即弃。
        """
        try:
            if not CFG.get("auto_collect", True):
                return
            limit = int(CFG.get("collect_max_total", 160) or 160)
            if len(self._faces) >= limit:
                return
            # 冷却：20 秒内最多收一张，避免刷图把账号搞到风控
            if time.time() - self._last_collect < 20:
                return
            msgs = getattr(event.message_obj, "message", None) or []
            for seg in msgs:
                if not isinstance(seg, Image):
                    continue
                url = getattr(seg, "url", None) or getattr(seg, "file", None) or ""
                url = str(url)
                if not url.startswith("http"):
                    continue
                if url in self._recent_collect:
                    continue
                self._recent_collect[url] = time.time()
                if len(self._recent_collect) > 200:
                    now = time.time()
                    self._recent_collect = {
                        k: v for k, v in self._recent_collect.items() if now - v < 86400
                    }
                ok, data = await self._api(event, "add_custom_face", file=url)
                eid = data.get("emoji_id") if isinstance(data, dict) else None
                if not eid:
                    ok2, data = await self._collect_via_download(event, url)
                    eid = data.get("emoji_id") if (ok2 and isinstance(data, dict)) else None
                if eid:
                    self._last_collect = time.time()
                    self._faces.append(
                        {
                            "key": "picked_%d" % int(time.time() * 1000),
                            "kind": "picked",
                            "desc": "捡来的表情",
                            "tags": [],
                            "emoji_id": eid,
                        }
                    )
                    self._save_faces()
                    logger.info(
                        f"[月影工具箱] 捡到一个表情，现在共 {len(self._faces)} 个"
                    )
                elif data:
                    logger.debug(f"[月影工具箱] 收图失败: {data}")
                break  # 一条消息只收一张
        except Exception as e:
            logger.debug(f"[月影工具箱] 收图跳过: {e}")

    async def _collect_via_download(self, event: AstrMessageEvent, url: str):
        """URL 直传失败时的兜底：内存里转 base64，不落盘。"""
        try:
            import httpx

            async with httpx.AsyncClient(timeout=20, follow_redirects=True) as cli:
                r = await cli.get(url)
                if r.status_code != 200:
                    return False, f"下载失败 HTTP {r.status_code}"
                raw = r.content
        except Exception as e:
            return False, f"下载失败 {e}"
        kb = len(raw) / 1024.0
        lo = float(CFG.get("collect_min_kb", 6) or 0)
        hi = float(CFG.get("collect_max_kb", 3000) or 3000)
        if kb < lo:
            return False, f"图太小 {kb:.0f}KB"
        if kb > hi:
            return False, f"图太大 {kb:.0f}KB"
        b64 = "base64://" + base64.b64encode(raw).decode()
        ok, data = await self._api(event, "add_custom_face", file=b64)
        return ok, data

    async def terminate(self):
        logger.info("[月影工具箱] 已卸载")
