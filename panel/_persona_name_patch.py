# -*- coding: utf-8 -*-
"""把「名字」写进人格开头，并让插件的注入日志能自证。"""
import json
import sqlite3
import time

DB = "/opt/astrbot/data/data_v4.db"
MAIN = "/opt/astrbot/data/plugins/astrbot_plugin_yueying_kit/main.py"

PREFIX = (
    "名字\n"
    "你叫「鲸落」，这就是你现在的名字（QQ 昵称也是这个名字）。别人说「鲸落」、@鲸落，都是在叫你。\n"
    "「月影」是你以前用过的旧名字，已经改掉了，不要再用它自称，也不要把它当成另一个人。\n"
    "有人问你是谁、叫什么，就自然地说自己叫鲸落。\n"
)

c = sqlite3.connect(DB)
sp = c.execute("select system_prompt from personas where persona_id='dsh-sh'").fetchone()[0]
bak = f"/opt/astrbot/local-backup/persona_dsh-sh.{time.strftime('%Y%m%d%H%M')}.txt"
with open(bak, "w", encoding="utf-8") as f:
    f.write(sp)
print("BACKUP_PERSONA", bak, len(sp))

if sp.startswith("名字\n你叫「鲸落」"):
    print("PERSONA_ALREADY")
else:
    c.execute(
        "update personas set system_prompt=? where persona_id='dsh-sh'", (PREFIX + sp,)
    )
    c.commit()
    v = c.execute("select system_prompt from personas where persona_id='dsh-sh'").fetchone()[0]
    print("PERSONA_UPDATED", len(sp), "->", len(v), "| head:", v[:40].replace("\n", " / "))
c.close()

src = open(MAIN, encoding="utf-8").read()
old_log = 'logger.info(f"[月影工具箱] 身份校正已注入：当前「{nick}」，旧名 {former}")'
new_log = (
    'logger.info(\n'
    '                f"[月影工具箱] 身份校正已注入：当前「{nick}」，旧名 {former}，"\n'
    '                f"prompt 长度 {len(req.system_prompt)}，开头：{req.system_prompt[:38]!r}"\n'
    '            )'
)
if old_log in src:
    src = src.replace(old_log, new_log, 1)
    open(MAIN, "w", encoding="utf-8").write(src)
    import py_compile

    py_compile.compile(MAIN, doraise=True)
    print("LOG_PATCHED_OK")
else:
    print("LOG_ALREADY_OR_MISSING")
