---
name: chanjing-trapi
description: 通过 Transiglobal TRAPI 训练蝉镜数字人和音色、合成独立 TTS 配音、生成口播视频，并查询任务和下载结果。
metadata:
  openclaw:
    requires:
      bins: [python3]
      env: [TRAPI_API_KEY]
    primaryEnv: TRAPI_API_KEY
---

# 蝉镜数字人 · TRAPI

用 `python3 {baseDir}/scripts/chanjing.py` 执行下列子命令。Codex 里将 `{baseDir}` 替换为本技能目录。调用使用 `https://lapi.transiglobal.com`，从运行环境读取 `TRAPI_API_KEY`。缺少密钥时，请用户在自己的终端或 OpenClaw 的 SecretRef 中配置 TRAPI API Key，避免在对话里粘贴密钥。

- **数字人定制**：`create-person --file ./training.mp4 --name '我的数字人' --train-type both --language cn`。脚本向 TRAPI 请求上传地址，将本地文件 PUT 到签名地址，再提交训练并返回 `task_…`。`both` 同时训练音色，`figure` 仅训练形象。
- **音色定制**：`create-voice --url 'https://example.com/reference.wav' --name '我的音色' --language cn`。使用用户有权使用、蝉镜服务能访问的 HTTPS WAV、MP3 或 M4A 素材地址。返回音色训练的 `task_…`。
- **独立 TTS 配音**：`create-tts --voice-task-id <已完成的音色训练任务ID> --text '配音文案'`。也可用 `--public-voice-id <已知公共音色ID>`。`--speed` 为 `0.5` 至 `2`，`--pitch` 为 `-12` 至 `12`，可加 `--aigc-watermark`。提交返回配音任务 ID。用 `tts-status --id <配音任务ID>` 查完成状态、时长和字幕（接口有返回时）。`status=9` 且有 `full` 表示成功，有 `errMsg` 表示失败。成功后用 `download --id <配音任务ID> --type audio --output ./voiceover.wav` 下载。
- **查进度**：`status --id <task_id>`。使用当前账号提交后返回的任务 ID。`SUCCESS` 表示完成，`FAILURE` 表示失败。等待时用同一 ID 查进度，避免重复提交计费任务。
- **生成口播**：`create-video --person-task-id <数字人任务ID> --text '口播文案' --language cn`。数字人需已训练成功。需要指定单独训练的音色时加 `--voice-task-id <音色任务ID>`。数字人以 `figure` 训练时必须指定音色。文本为单段纯文本，`--speed` 可设为 `0.5` 至 `2`。
- **下载成片**：口播任务 `SUCCESS` 后执行 `download --id <口播任务ID> --output ./talking-video.mp4`。

定制数字人和音色通过当前账号的训练任务 ID 引用。缺少 ID 时询问用户，或在用户要求定制时用其授权素材创建新任务。此技能没有定制资源列表或按名称自动选取的入口。
