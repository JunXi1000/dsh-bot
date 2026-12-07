# -*- coding: utf-8 -*-
"""把 /名片 /签名 无参数时的「清空」改成「查询」，避免误清空。"""
import py_compile
import shutil
import time

P = "/opt/astrbot/data/plugins/astrbot_plugin_yueying_kit/main.py"
src = open(P, encoding="utf-8").read()

OLD_CARD = '''        card = _strip_arg(event, "名片")[:20]
        ok, data = await self._api(
            event, "set_group_card", group_id=gid, user_id=self._bot_uin(event),
            card=card, _allow_empty=True,
        )
        yield event.plain_result((f"名片改成「{card}」了" if card else "名片清掉了") if ok else str(data))'''

NEW_CARD = '''        card = _strip_arg(event, "名片")[:20]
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
        yield event.plain_result(f"名片改成「{card}」了" if ok else str(data))'''

OLD_SIG = '''        sig = _strip_arg(event, "签名")
        ok, data = await self._api(event, "set_self_longnick", long_nick=sig[:80])
        yield event.plain_result(
            (f"签名换成「{sig}」了" if sig else "签名清空了") if ok else str(data)
        )'''

NEW_SIG = '''        sig = _strip_arg(event, "签名")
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
        yield event.plain_result(f"签名换成「{sig}」了" if ok else str(data))'''

changed = []
if OLD_CARD in src:
    src = src.replace(OLD_CARD, NEW_CARD, 1)
    changed.append("card")
if OLD_SIG in src:
    src = src.replace(OLD_SIG, NEW_SIG, 1)
    changed.append("signature")

if not changed:
    print("NO_MATCH（可能已经改过）")
    raise SystemExit(0)

bak = P + ".bak.queryfix." + time.strftime("%Y%m%d%H%M")
shutil.copy2(P, bak)
open(P, "w", encoding="utf-8").write(src)
py_compile.compile(P, doraise=True)
print("PATCHED", changed, "backup", bak)
