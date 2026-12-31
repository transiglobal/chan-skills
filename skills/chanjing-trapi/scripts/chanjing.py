#!/usr/bin/env python3
"""Train avatars and voices, synthesize speech, and render talking videos through TRAPI."""

import argparse
import http.client
import json
import os
import re
import shutil
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API_BASE = "https://lapi.transiglobal.com"
CHANJING = "/chanjing/open/v1"
TASK_ID = re.compile(r"task_[A-Za-z0-9_-]{1,123}")


class SkillError(Exception):
    pass


class RejectRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise SkillError(f"HTTP {code}: unexpected redirect")


HTTP = urllib.request.build_opener(RejectRedirect())


def trapi_request(path, body=None):
    key = os.environ.get("TRAPI_API_KEY", "").strip()
    if not key or not key.isascii() or any(not "!" <= char <= "~" for char in key):
        raise SkillError("Set TRAPI_API_KEY to a TRAPI API key in the environment")
    headers = {"Authorization": f"Bearer {key}"}
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    return urllib.request.Request(API_BASE + path, headers=headers, data=data)


def trapi_json(path, body=None):
    with HTTP.open(trapi_request(path, body), timeout=60) as response:
        if response.headers.get_content_type() != "application/json":
            raise SkillError(f"TRAPI returned a non-JSON response for {path.split('?')[0]}")
        result = json.load(response)
    if not isinstance(result, dict):
        raise SkillError("TRAPI returned an invalid JSON response")
    if path.startswith(CHANJING + "/"):
        if result.get("code") != 0 or "data" not in result:
            code = result.get("code")
            detail = f" (code {code})" if type(code) is int else ""
            raise SkillError(f"TRAPI rejected the Chanjing request{detail}")
        return result["data"]
    return result


def task_id(value):
    if not TASK_ID.fullmatch(value):
        raise argparse.ArgumentTypeError("use a TRAPI task ID (task_…)")
    return value


def public_voice_id(value):
    if value.lower().startswith(("task_", "c-audio-")) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", value):
        raise argparse.ArgumentTypeError("use a public Chanjing voice ID or select --voice-task-id")
    return value


def submit(path, body):
    value = trapi_json(CHANJING + path, body)
    if isinstance(value, dict):
        value = value.get("task_id")
    if not isinstance(value, str) or not TASK_ID.fullmatch(value):
        raise SkillError("TRAPI did not return a valid task ID")
    return value


def https_url(value):
    parts = urllib.parse.urlsplit(value)
    if (parts.scheme != "https" or not parts.hostname or parts.username is not None
            or parts.fragment or "\\" in value or any(char.isspace() for char in value)):
        raise ValueError("expected an HTTPS URL without credentials or a fragment")
    return parts


def create_person(args):
    with args.file.open("rb") as source:
        size = os.fstat(source.fileno()).st_size
        if size == 0:
            raise SkillError("The training file is empty")
        query = urllib.parse.urlencode({"service": "customised_person", "name": args.file.name})
        upload = trapi_json(CHANJING + "/common/create_upload_url?" + query)
        if not isinstance(upload, dict) or not all(
            isinstance(upload.get(field), str) and upload[field]
            for field in ("sign_url", "mime_type", "file_id")
        ):
            raise SkillError("TRAPI did not return valid upload instructions")
        https_url(upload["sign_url"])
        request = urllib.request.Request(
            upload["sign_url"], data=source, method="PUT",
            headers={"Content-Type": upload["mime_type"], "Content-Length": str(size)},
        )
        with HTTP.open(request, timeout=120) as response:
            if response.status not in (200, 201, 204):
                raise SkillError(f"Upload returned HTTP {response.status}")
    return submit("/create_customised_person", {
        "name": args.name, "file_id": upload["file_id"],
        "train_type": args.train_type, "language": args.language,
    })


def create_voice(args):
    path = https_url(args.url).path
    if Path(path).suffix.lower() not in (".wav", ".mp3", ".m4a"):
        raise SkillError("The reference URL must point to a WAV, MP3, or M4A file")
    return submit("/create_customised_audio", {
        "name": args.name, "url": args.url, "model_type": "cicada2.0", "language": args.language,
    })


def create_tts(args):
    if not 0.5 <= args.speed <= 2:
        raise SkillError("Speech speed must be between 0.5 and 2")
    if not -12 <= args.pitch <= 12:
        raise SkillError("Speech pitch must be between -12 and 12")
    body = {
        "audio_man": args.voice_task_id or args.public_voice_id,
        "text": {"text": args.text}, "speed": args.speed, "pitch": args.pitch,
    }
    if args.aigc_watermark:
        body["aigc_watermark"] = True
    return submit("/create_audio_task", body)


def create_video(args):
    if not 0.5 <= args.speed <= 2:
        raise SkillError("Speech speed must be between 0.5 and 2")
    tts = {"text": [args.text], "speed": args.speed}
    if args.voice_task_id:
        tts["audio_man"] = args.voice_task_id
    return submit("/create_video", {
        "person_task_id": args.person_task_id,
        "audio": {"type": "tts", "language": args.language, "tts": tts},
    })


def status(args):
    result = trapi_json(f"/v1/tasks/{args.id}")
    if result.get("task_id") != args.id or not isinstance(result.get("status"), str):
        raise SkillError("TRAPI did not return the requested task status")
    fields = ("task_id", "status", "progress", "fail_reason")
    return json.dumps({key: result[key] for key in fields if key in result}, ensure_ascii=False)


def tts_status(args):
    result = trapi_json(CHANJING + "/audio_task_state", {"task_id": args.id})
    if not isinstance(result, dict) or result.get("id") != args.id or result.get("type") != "tts":
        raise SkillError("TRAPI did not return the requested TTS task status")
    return json.dumps(result, ensure_ascii=False)


def download(args):
    path = f"/v1/tasks/{args.id}/artifacts/{args.type}/content"
    with HTTP.open(trapi_request(path), timeout=120) as response:
        mime = response.headers.get_content_type()
        if not mime.startswith(f"{args.type}/") and mime != "application/octet-stream":
            raise SkillError(f"TRAPI did not return {args.type} content")
        output = args.output.open("xb")
        try:
            with output:
                shutil.copyfileobj(response, output)
                size = output.tell()
                length = response.headers.get("Content-Length")
                if not size or (length is not None and size != int(length)):
                    raise SkillError(f"The {args.type} download is incomplete")
        except BaseException:
            args.output.unlink()
            raise
    return str(args.output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    person = commands.add_parser("create-person", help="upload and train a digital human")
    person.add_argument("--file", required=True, type=Path)
    person.add_argument("--name", required=True)
    person.add_argument("--train-type", choices=("both", "figure"), default="both")
    person.add_argument("--language", choices=("cn", "en"), default="cn")
    person.set_defaults(run=create_person)

    voice = commands.add_parser("create-voice", help="train a voice from an HTTPS audio URL")
    voice.add_argument("--url", required=True)
    voice.add_argument("--name", required=True)
    voice.add_argument("--language", choices=("cn", "en"), default="cn")
    voice.set_defaults(run=create_voice)

    tts = commands.add_parser("create-tts", help="synthesize standalone speech from text")
    voices = tts.add_mutually_exclusive_group(required=True)
    voices.add_argument("--voice-task-id", type=task_id)
    voices.add_argument("--public-voice-id", type=public_voice_id)
    tts.add_argument("--text", required=True)
    tts.add_argument("--speed", type=float, default=1.0)
    tts.add_argument("--pitch", type=float, default=0.0)
    tts.add_argument("--aigc-watermark", action="store_true")
    tts.set_defaults(run=create_tts)

    video = commands.add_parser("create-video", help="generate a talking video from text")
    video.add_argument("--person-task-id", required=True, type=task_id)
    video.add_argument("--voice-task-id", type=task_id)
    video.add_argument("--text", required=True)
    video.add_argument("--language", default="cn")
    video.add_argument("--speed", type=float, default=1.0)
    video.set_defaults(run=create_video)

    query = commands.add_parser("status", help="query one of your tasks")
    query.add_argument("--id", required=True, type=task_id)
    query.set_defaults(run=status)

    tts_query = commands.add_parser("tts-status", help="query speech status, duration, and subtitles")
    tts_query.add_argument("--id", required=True, type=task_id)
    tts_query.set_defaults(run=tts_status)

    result = commands.add_parser("download", help="save a completed audio or video result")
    result.add_argument("--id", required=True, type=task_id)
    result.add_argument("--type", choices=("video", "audio"), default="video")
    result.add_argument("--output", required=True, type=Path)
    result.set_defaults(run=download)

    args = parser.parse_args()
    try:
        print(args.run(args))
    except urllib.error.HTTPError as error:
        error.close()
        print(f"Request failed (HTTP {error.code})", file=sys.stderr)
        return 1
    except (urllib.error.URLError, http.client.HTTPException, TimeoutError):
        print("Could not complete the network request", file=sys.stderr)
        return 1
    except UnicodeError:
        print("TRAPI returned invalid text encoding", file=sys.stderr)
        return 1
    except json.JSONDecodeError:
        print("TRAPI returned invalid JSON", file=sys.stderr)
        return 1
    except (SkillError, ValueError, OSError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
