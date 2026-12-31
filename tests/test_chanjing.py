import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error
from email.message import Message
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/chanjing-trapi/scripts"))
import chanjing

BASE = "https://lapi.transiglobal.com"
NATIVE = BASE + "/chanjing/open/v1"
KEY = "test-trapi-key"


def response(data, content_type="application/json", status=200, length=None):
    if isinstance(data, dict):
        data = json.dumps(data).encode("utf-8")
    stream = io.BytesIO(data)
    stream.status = status
    stream.headers = Message()
    stream.headers["Content-Type"] = content_type
    if length is not None:
        stream.headers["Content-Length"] = str(length)
    return stream


class ChanjingCLI(unittest.TestCase):
    def setUp(self):
        self.enter_patch(patch.dict(os.environ, {"TRAPI_API_KEY": KEY}))
        self.transport = self.enter_patch(patch.object(chanjing.HTTP, "open"))

    def enter_patch(self, patcher):
        patched = patcher.start()
        self.addCleanup(patcher.stop)
        return patched

    def run_cli(self, *args, code=0):
        stdout, stderr = io.StringIO(), io.StringIO()
        with patch.object(sys, "argv", ["chanjing.py", *args]):
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                try:
                    result = chanjing.main()
                except SystemExit as error:
                    result = error.code
        self.assertEqual(result, code, stderr.getvalue())
        return (stdout if code == 0 else stderr).getvalue().strip()

    def assert_trapi(self, request, method, url):
        self.assertEqual(request.get_method(), method)
        self.assertEqual(request.full_url, url)
        self.assertEqual(request.get_header("Authorization"), f"Bearer {KEY}")
        self.assertIsNone(request.get_header("Access_token"))

    def test_avatar_upload_and_submit_use_separate_credentials(self):
        signed = "https://uploads.example.net/object?signature=example"
        training = b"test media bytes"

        def exchange(request, timeout):
            if request.full_url == signed:
                self.assertEqual(request.get_method(), "PUT")
                self.assertIsNone(request.get_header("Authorization"))
                self.assertEqual(request.get_header("Content-type"), "video/mp4")
                self.assertEqual(request.get_header("Content-length"), str(len(training)))
                self.assertEqual(request.data.read(), training)
                return response(b"", status=204)
            if request.get_method() == "GET":
                self.assert_trapi(request, "GET", NATIVE + "/common/create_upload_url?service=customised_person&name=training+clip.mp4")
                return response({"code": 0, "data": {"sign_url": signed, "mime_type": "video/mp4", "file_id": "file_fixture"}})
            self.assert_trapi(request, "POST", NATIVE + "/create_customised_person")
            self.assertEqual(json.loads(request.data), {
                "name": "我的数字人", "file_id": "file_fixture", "train_type": "figure", "language": "en",
            })
            return response({"code": 0, "data": "task_avatar"})

        self.transport.side_effect = exchange
        with tempfile.TemporaryDirectory() as directory:
            media = Path(directory) / "training clip.mp4"
            media.write_bytes(training)
            task = self.run_cli("create-person", "--file", str(media), "--name", "我的数字人", "--train-type", "figure", "--language", "en")
        self.assertEqual(task, "task_avatar")
        self.assertEqual(self.transport.call_count, 3)

    def test_voice_then_video_use_trapi_task_ids(self):
        self.transport.side_effect = [
            response({"code": 0, "data": "task_voice"}),
            response({"task_id": "task_voice", "status": "SUCCESS", "progress": "100%"}),
            response({"code": 0, "data": "task_video"}),
        ]
        source = "https://assets.example.org/voice.wav?download=1"
        voice_id = self.run_cli("create-voice", "--name", "Voice", "--url", source)
        self.assertEqual(json.loads(self.run_cli("status", "--id", voice_id))["status"], "SUCCESS")
        video_id = self.run_cli("create-video", "--person-task-id", "task_avatar", "--voice-task-id", voice_id, "--text", "口播", "--speed", "1.2")
        self.assertEqual(video_id, "task_video")
        voice, query, video = [call.args[0] for call in self.transport.call_args_list]
        self.assert_trapi(voice, "POST", NATIVE + "/create_customised_audio")
        self.assertEqual(json.loads(voice.data), {"name": "Voice", "url": source, "model_type": "cicada2.0", "language": "cn"})
        self.assert_trapi(query, "GET", BASE + "/v1/tasks/task_voice")
        self.assert_trapi(video, "POST", NATIVE + "/create_video")
        self.assertEqual(json.loads(video.data), {
            "person_task_id": "task_avatar", "audio": {"type": "tts", "language": "cn", "tts": {"audio_man": "task_voice", "text": ["口播"], "speed": 1.2}},
        })

    def test_tts_submit_query_and_download_use_owner_authenticated_routes(self):
        audio_path = "/v1/tasks/task_speech/artifacts/audio/content"
        finished = {
            "id": "task_speech", "type": "tts", "status": 9,
            "full": {"url": audio_path, "duration": 1.25},
            "subtitles": [{"start_time": 0, "end_time": 1.25, "subtitle": "你好"}],
        }
        self.transport.side_effect = [
            response({"code": 0, "data": {"task_id": "task_speech"}}),
            response({"code": 0, "data": finished}),
            response(b"test speech", "audio/wav"),
        ]
        task = self.run_cli("create-tts", "--voice-task-id", "task_voice", "--text", "你好",
                            "--speed", "1.25", "--pitch", "-2")
        self.assertEqual(task, "task_speech")
        self.assertEqual(json.loads(self.run_cli("tts-status", "--id", task)), finished)
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "speech.wav"
            self.run_cli("download", "--id", task, "--type", "audio", "--output", str(output))
            self.assertEqual(output.read_bytes(), b"test speech")
        submit, query, download = [call.args[0] for call in self.transport.call_args_list]
        self.assert_trapi(submit, "POST", NATIVE + "/create_audio_task")
        self.assertEqual(json.loads(submit.data), {
            "audio_man": "task_voice", "text": {"text": "你好"}, "speed": 1.25, "pitch": -2,
        })
        self.assert_trapi(query, "POST", NATIVE + "/audio_task_state")
        self.assertEqual(json.loads(query.data), {"task_id": "task_speech"})
        self.assert_trapi(download, "GET", BASE + audio_path)

    def test_tts_accepts_an_explicit_public_voice_without_listing_voices(self):
        public_id = "a" * 32
        self.transport.return_value = response({"code": 0, "data": {"task_id": "task_public"}})
        self.assertEqual(
            self.run_cli("create-tts", "--public-voice-id", public_id, "--text", "Hello", "--aigc-watermark"),
            "task_public",
        )
        self.transport.assert_called_once()
        request = self.transport.call_args.args[0]
        self.assert_trapi(request, "POST", NATIVE + "/create_audio_task")
        self.assertEqual(json.loads(request.data)["audio_man"], public_id)
        self.assertIs(json.loads(request.data)["aigc_watermark"], True)

    def test_download_only_the_requested_video_and_reject_partial_content(self):
        clip = b"test video bytes"
        self.transport.side_effect = [
            response(clip, "video/mp4", length=len(clip)),
            response(clip, "video/mp4", length=len(clip)),
            response(clip, "video/mp4", length=len(clip) + 1),
        ]
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "out.mp4"
            partial = Path(directory) / "partial.mp4"
            self.run_cli("download", "--id", "task_video", "--output", str(output))
            self.run_cli("download", "--id", "task_video", "--output", str(output), code=1)
            self.assertEqual(output.read_bytes(), clip)
            self.run_cli("download", "--id", "task_video", "--output", str(partial), code=1)
            self.assertFalse(partial.exists())
        for call in self.transport.call_args_list:
            self.assert_trapi(call.args[0], "GET", BASE + "/v1/tasks/task_video/artifacts/video/content")

    def test_private_asset_ids_and_list_commands_are_rejected_before_network_io(self):
        for command in ("list-persons", "list-voices"):
            self.run_cli(command, code=2)
        self.run_cli("status", "--id", "C-private-avatar", code=2)
        self.run_cli("create-video", "--person-task-id", "task_avatar", "--voice-task-id", "C-Audio-private-voice", "--text", "Hello", code=2)
        self.run_cli("create-tts", "--public-voice-id", "C-Audio-private-voice", "--text", "Hello", code=2)
        self.run_cli("create-tts", "--voice-task-id", "C-Audio-private-voice", "--text", "Hello", code=2)
        self.transport.assert_not_called()

    def test_missing_token_and_unknown_tasks_never_fall_back_to_upstream(self):
        with patch.dict(os.environ, {"TRAPI_API_KEY": ""}):
            self.assertIn("TRAPI_API_KEY", self.run_cli("status", "--id", "task_unknown", code=1))
        self.transport.assert_not_called()
        self.transport.side_effect = urllib.error.HTTPError(BASE + "/v1/tasks/task_unknown", 404, "Not found", None, None)
        self.assertEqual(self.run_cli("status", "--id", "task_unknown", code=1), "Request failed (HTTP 404)")
        self.transport.assert_called_once()
        self.assert_trapi(self.transport.call_args.args[0], "GET", BASE + "/v1/tasks/task_unknown")

    def test_redirect_does_not_forward_bearer(self):
        request = chanjing.trapi_request("/v1/tasks/task_video")
        handler = chanjing.RejectRedirect()
        with self.assertRaisesRegex(chanjing.SkillError, "unexpected redirect"):
            handler.redirect_request(request, None, 302, "Found", {}, "https://uploads.example.net")


if __name__ == "__main__":
    unittest.main()
