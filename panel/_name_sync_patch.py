# -*- coding: utf-8 -*-
"""给 yueying_kit 加「自我昵称同步 + 身份注入」：bot 改名后自动知道自己是谁。"""
import py_compile
import shutil
import time

P = "/opt/astrbot/data/plugins/astrbot_plugin_yueying_kit/main.py"
src = open(P, encoding="utf-8").read()

if "身份校正" in src:
    print("ALREADY_PATCHED")
    raise SystemExit(0)

bak = P + ".bak.namesync." + time.strftime("%Y%m%d%H%M")
shutil.copy2(P, bak)
print("BACKUP", bak)

# 1) 常量
anchor_const = 'FACES_PATH = os.path.join(PLUGIN_DIR, "faces.json")'
add_const = (
    anchor_const
    + "\nNAME_STATE_DIR = os.path.abspath("
    + '\n    os.path.join(PLUGIN_DIR, "..", "..", "plugin_data", "astrbot_plugin_yueying_kit")\n)'
)
if anchor_const not in src:
    raise SystemExit("ANCHOR_CONST_MISSING")
src = src.replace(anchor_const, add_const, 1)

# 2) 默认配置
cfg_anchor = '    "collect_max_kb": 3000,'
cfg_add = cfg_anchor + '\n    "self_name": "鲸落",\n    "former_names": ["月影"],'
if cfg_anchor not in src:
    raise SystemExit("ANCHOR_CFG_MISSING")
src = src.replace(cfg_anchor, cfg_add, 1)

BLOCK = '''    # ------------------------------------------------------- 身份校正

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
                "[身份校正 · 最高优先级]\\n"
                f"你现在在 QQ 上的昵称是「{nick}」。别人说「{nick}」、@{nick}、提到「{nick}」，说的都是你。\\n"
            )
            if former:
                old = "」「".join(former)
                tail = (
                    f"「{old}」是你以前用过的旧名字，已经改掉了，不再是你的名字。\\n"
                    f"群聊历史或记忆里出现旧名字时，不要当成另一个人，也不要用它自称；"
                    f"被问到名字，只回答现在叫「{nick}」。\\n"
                )
            else:
                tail = "群聊历史里出现的其他名字都是别人的昵称，不要拿来当自己的名字。\\n"
            req.system_prompt = head + tail + "\\n" + sp
            logger.info(f"[月影工具箱] 身份校正已注入：当前「{nick}」，旧名 {former}")
        except Exception as e:
            logger.warning(f"[月影工具箱] 身份注入失败: {e}")

'''

anchor = "    # ------------------------------------------------------- 自动表情包"
if anchor not in src:
    raise SystemExit("ANCHOR_METHOD_MISSING")
src = src.replace(anchor, BLOCK + anchor, 1)

open(P, "w", encoding="utf-8").write(src)
py_compile.compile(P, doraise=True)
print("PATCHED_OK", len(src))
