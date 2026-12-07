# -*- coding: utf-8 -*-
"""给 AstrBot 的 need_active_reply 加诊断日志（只加日志，不改逻辑）"""
import os
import shutil

P = '/opt/astrbot/astrbot/builtin_stars/astrbot/group_chat_context.py'
BK = '/opt/astrbot/local-backup/group_chat_context.py.bak'

src = open(P, encoding='utf-8').read()
if '[主动回复探针]' in src:
    print('ALREADY_PATCHED')
    raise SystemExit(0)

os.makedirs(os.path.dirname(BK), exist_ok=True)
if not os.path.exists(BK):
    shutil.copy2(P, BK)
    print('backup ->', BK)

OLD = '''    async def need_active_reply(self, event: AstrMessageEvent) -> bool:
        cfg = self.cfg(event)
        if not cfg["enable_active_reply"]:
            return False
        if event.get_message_type() != MessageType.GROUP_MESSAGE:
            return False
        if event.is_at_or_wake_command:
            return False
        if cfg["ar_whitelist"] and (
            event.unified_msg_origin not in cfg["ar_whitelist"]
            and (
                event.get_group_id() and event.get_group_id() not in cfg["ar_whitelist"]
            )
        ):
            return False
        match cfg["ar_method"]:
            case "possibility_reply":
                return random.random() < cfg["ar_possibility"]
        return False'''

NEW = '''    async def need_active_reply(self, event: AstrMessageEvent) -> bool:
        from astrbot import logger as _lg
        cfg = self.cfg(event)
        _gid = event.get_group_id()
        if not cfg["enable_active_reply"]:
            _lg.info("[主动回复探针] enable=False 直接跳过 group=%s" % _gid)
            return False
        if event.get_message_type() != MessageType.GROUP_MESSAGE:
            return False
        if event.is_at_or_wake_command:
            _lg.info("[主动回复探针] group=%s 是@/唤醒消息，不参与主动回复" % _gid)
            return False
        if cfg["ar_whitelist"] and (
            event.unified_msg_origin not in cfg["ar_whitelist"]
            and (
                event.get_group_id() and event.get_group_id() not in cfg["ar_whitelist"]
            )
        ):
            _lg.info("[主动回复探针] group=%s 不在白名单 %s" % (_gid, cfg["ar_whitelist"]))
            return False
        match cfg["ar_method"]:
            case "possibility_reply":
                _hit = random.random() < cfg["ar_possibility"]
                _lg.info(
                    "[主动回复探针] group=%s 非@消息 p=%s 掷骰=%s"
                    % (_gid, cfg["ar_possibility"], "接话" if _hit else "沉默")
                )
                return _hit
        _lg.info("[主动回复探针] group=%s method=%s 未匹配" % (_gid, cfg["ar_method"]))
        return False'''

if OLD not in src:
    print('PATTERN_NOT_FOUND')
    raise SystemExit(1)

src = src.replace(OLD, NEW, 1)
open(P, 'w', encoding='utf-8').write(src)
print('PATCHED_OK')
