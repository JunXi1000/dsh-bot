# 月影工具箱

给 AstrBot 上的 QQ 机器人补上「自己动手」的能力。

## 能力

### 表情包
`stickers/` 下 10 张专属表情（AI 生成，同一角色）：

| 文件 | 情绪 |
|---|---|
| happy.png | 开心 |
| speechless.png | 无语 |
| shy.png | 害羞 |
| angry.png | 生气 |
| sleepy.png | 困了 |
| confused.png | 疑惑 |
| proud.png | 得意 |
| love.png | 喜欢 |
| cry.png | 委屈 |
| shocked.png | 震惊 |

- 模型通过 `send_sticker(mood)` 工具自己挑着发
- 回复后按 `sticker_auto_prob` 概率自动补一张（默认 15%，冷却 90 秒）

### QQ 资料（仅主人）
- `/改名 新昵称` → `set_qq_profile`
- `/签名 内容` → `set_self_longnick`
- `/头像 https://xxx.png` → `set_qq_avatar`

### QQ 操作
- `/名片 内容`（群聊）→ `set_group_card`
- `/头衔 内容`（群聊，需管理员）→ `set_group_special_title`
- `/状态 学习中` → `set_diy_online_status`
- `/戳` → `send_poke` / `friend_poke`
- `/赞` → `send_like`
- `/说说 内容` / `/看说说` → `send_qzone_msg` / `get_qzone_feeds`

对应 LLM 工具：`change_nickname`、`change_signature`、`change_avatar`、
`change_group_card`、`change_group_title`、`set_online_status`、`poke_user`、
`like_user`、`post_qzone`、`read_qzone`。

## 权限

写操作默认只有 `config.json` 里的 `owner_ids` 能触发，模型不能自作主张改账号。
`event.is_admin()` 也视为有权限。

改 `config.json` 后重启 AstrBot 生效。

## 依赖

无。仅用 AstrBot 内置模块。
