# chan-skills · TRAPI

这是 [chanjing-ai/chan-skills](https://github.com/chanjing-ai/chan-skills) 的 TRAPI 适配版。提供数字人定制、音色定制、独立 TTS 配音、文本口播视频，以及任务查询和结果下载。

```bash
npx skills add transiglobal/chan-skills --skill chanjing-trapi -y
```

需要 Python 3.9+。在运行环境中配置 `TRAPI_API_KEY`，使用 [TRAPI](https://lapi.transiglobal.com) 签发的 API Key。OpenClaw 可通过环境变量或 SecretRef 提供。网关需启用蝉镜插件，并给该 Key 开通对应模型权限。

[技能说明与命令示例](skills/chanjing-trapi/SKILL.md)

定制内容按当前账号的训练任务 ID 引用，TTS 也支持传入已知公共音色 ID。已移除定制数字人和定制音色列表。唇形同步、视频翻译、AI 创作和一键成片等功能请参阅上游项目。

```bash
python3 -m unittest discover -s tests -v
```
