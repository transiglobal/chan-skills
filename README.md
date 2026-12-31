# chan-skills · TRAPI

A TRAPI adaptation of [chanjing-ai/chan-skills](https://github.com/chanjing-ai/chan-skills) for avatar training, voice cloning, standalone text-to-speech, talking videos, and task status and downloads.

```bash
npx skills add transiglobal/chan-skills --skill chanjing-trapi -y
```

Requires Python 3.9+. Set `TRAPI_API_KEY` in the runtime environment using a key issued by [TRAPI](https://lapi.transiglobal.com). The key needs access to the Chanjing models used by the skill.

Custom avatars and voices are referenced by task IDs from your own training jobs. Text-to-speech also accepts a known public voice ID. This skill omits custom avatar and voice lists. See the upstream repository for other Chanjing features.

[中文说明](README.zh-CN.md) · [Skill instructions](skills/chanjing-trapi/SKILL.md)
