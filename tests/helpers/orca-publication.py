# /// script
# requires-python = ">=3.11"
# dependencies = ["fido2==2.3.0", "cryptography>=40,<50"]
# ///
"""Public HTTP acceptance checks for the fixed Orca publication candidate."""

import base64
import hashlib
import importlib.util
import json
import os
import secrets
import sqlite3
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from fido2.cose import ES256
from fido2.utils import websafe_encode
from fido2.webauthn import (
    AttestationObject,
    AttestedCredentialData,
    AuthenticatorData,
)

ROOT = Path(__file__).resolve().parents[2]
APP_DIR = ROOT / "private_dot_local/share/orca-publication"
sys.path.insert(0, str(APP_DIR))
import prepare

SERVER_PATH = ROOT / "private_dot_local/share/orca-publication/server.py"
SPEC = importlib.util.spec_from_file_location("orca_publication", SERVER_PATH)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("publication service module could not be loaded")
service = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(service)
CLEANUP_PATH = ROOT / "tests/helpers/orca-publication-test-cleanup.py"
CLEANUP_SPEC = importlib.util.spec_from_file_location("orca_publication_cleanup", CLEANUP_PATH)
if CLEANUP_SPEC is None or CLEANUP_SPEC.loader is None:
    raise RuntimeError("publication cleanup module could not be loaded")
cleanup = importlib.util.module_from_spec(CLEANUP_SPEC)
CLEANUP_SPEC.loader.exec_module(cleanup)


def p1363_signature(private_key, message):
    der = private_key.sign(message.encode("ascii"), ec.ECDSA(hashes.SHA256()))
    r, s = decode_dss_signature(der)
    return r.to_bytes(32, "big") + s.to_bytes(32, "big")


def cng_public_blob(private_key):
    point = private_key.public_key().public_numbers()
    return b"ECS1" + struct.pack("<I", 32) + point.x.to_bytes(32, "big") + point.y.to_bytes(32, "big")


class VirtualAuthenticator:
    """Create in-memory WebAuthn responses without touching a hardware key."""

    def __init__(self):
        self.private_key = None
        self.credential_id = secrets.token_bytes(32)

    def register(self, options, origin):
        self.private_key = ec.generate_private_key(ec.SECP256R1())
        credential = AttestedCredentialData.create(
            bytes(16),
            self.credential_id,
            ES256.from_cryptography_key(self.private_key.public_key()),
        )
        client_data = json.dumps(
            {
                "type": "webauthn.create",
                "challenge": options["publicKey"]["challenge"],
                "origin": origin,
                "crossOrigin": False,
            },
            separators=(",", ":"),
        ).encode()
        auth_data = AuthenticatorData.create(
            hashlib.sha256(b"localhost").digest(),
            AuthenticatorData.FLAG.UP
            | AuthenticatorData.FLAG.UV
            | AuthenticatorData.FLAG.AT,
            0,
            bytes(credential),
        )
        attestation = AttestationObject.create("none", auth_data, {})
        return {
            "id": websafe_encode(self.credential_id),
            "rawId": websafe_encode(self.credential_id),
            "type": "public-key",
            "response": {
                "clientDataJSON": websafe_encode(client_data),
                "attestationObject": websafe_encode(bytes(attestation)),
            },
        }

    def authenticate(self, options, origin, user_verified=True):
        client_data = json.dumps(
            {
                "type": "webauthn.get",
                "challenge": options["publicKey"]["challenge"],
                "origin": origin,
                "crossOrigin": False,
            },
            separators=(",", ":"),
        ).encode()
        flags = AuthenticatorData.FLAG.UP
        if user_verified:
            flags |= AuthenticatorData.FLAG.UV
        auth_data = AuthenticatorData.create(
            hashlib.sha256(b"localhost").digest(),
            flags,
            1,
        )
        signature = self.private_key.sign(
            bytes(auth_data) + hashlib.sha256(client_data).digest(),
            ec.ECDSA(hashes.SHA256()),
        )
        return {
            "id": websafe_encode(self.credential_id),
            "rawId": websafe_encode(self.credential_id),
            "type": "public-key",
            "response": {
                "clientDataJSON": websafe_encode(client_data),
                "authenticatorData": websafe_encode(bytes(auth_data)),
                "signature": websafe_encode(signature),
                "userHandle": None,
            },
        }


def make_candidate(conversation_id="conversation-720"):
    candidate = {
        "id": "",
        "destination": service.CANDIDATE["destination"],
        "repository": "treflebonbon/dotfiles",
        "requested_operation": "create",
        "operation": "create",
        "conversation_id": conversation_id,
        "worktree_id": "a" * 64,
        "branch": "feat/orca-publication-720",
        "target": "main",
        "target_head": "b" * 40,
        "head": "c" * 40,
        "history": [
            {
                "commit": "c" * 40,
                "title": "feat: verify dynamic publication candidates",
                "diff": "diff --git a/example b/example\n+approved content\n",
            }
        ],
        "diff": "diff --git a/example b/example\n+approved content\n",
        "pull_request": {
            "title": "feat: verify dynamic publication candidates",
            "body": "A candidate loaded from the trusted saved state.",
        },
        "pull_request_fields": {
            "title": {"action": "send", "reason": "create", "description": "新規 PR に設定"},
            "body": {"action": "send", "reason": "create", "description": "新規 PR に設定"},
        },
        "pull_request_auto_values": {
            "title": "feat: verify dynamic publication candidates",
            "body": "A candidate loaded from the trusted saved state.",
        },
        "existing_pull_request": {"state": "none"},
        "verification": {
            "status": "passed",
            "head": "c" * 40,
            "main": "b" * 40,
            "policy": "d" * 64,
        },
    }
    candidate["id"] = prepare.candidate_id(candidate)
    return candidate


class PublicationHttpTests(unittest.TestCase):
    def setUp(self):
        scratch = os.environ.get("BATS_TEST_TMPDIR", "/tmp/codex")
        self.state_dir = tempfile.TemporaryDirectory(prefix="publication.", dir=scratch)
        self.server = service.create_server(Path(self.state_dir.name))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base_url = f"http://localhost:{self.server.server_port}"
        self.candidate_id = service.CANDIDATE["id"]

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        self.state_dir.cleanup()

    def restart_service(self):
        candidate_state_home = self.server.app.candidate_state_home
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        self.server = service.create_server(
            Path(self.state_dir.name), self.candidate_id, candidate_state_home
        )
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base_url = f"http://localhost:{self.server.server_port}"

    def get_json(self, path):
        with urlopen(self.base_url + path, timeout=5) as response:
            return json.load(response)

    def post_json(self, path, body):
        request = Request(
            self.base_url + path,
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json", "Origin": self.base_url},
            method="POST",
        )
        try:
            with urlopen(request, timeout=5) as response:
                return json.load(response)
        except HTTPError as error:
            error.close()
            raise

    def post_expect_error(self, path, body, status):
        try:
            self.post_json(path, body)
        except HTTPError as error:
            try:
                self.assertEqual(error.code, status)
            finally:
                error.close()
        else:
            self.fail(f"expected HTTP {status} from {path}")

    def get_expect_error(self, path, status):
        try:
            self.get_json(path)
        except HTTPError as error:
            try:
                self.assertEqual(error.code, status)
            finally:
                error.close()
        else:
            self.fail(f"expected HTTP {status} from {path}")

    def register_test_device(self, identity=b"demo-windows-user"):
        pc_key = ec.generate_private_key(ec.SECP256R1())
        public_blob = cng_public_blob(pc_key)
        user_hash = hashlib.sha256(identity).hexdigest()
        key_name = service.KEY_NAME
        authenticator = VirtualAuthenticator()
        registration = self.post_json(
            "/api/registration/start",
            {
                "key_name": key_name,
                "windows_user_hash": user_hash,
                "windows_public_key": base64.b64encode(public_blob).decode(),
            },
        )
        proof = p1363_signature(pc_key, registration["signature_message"])
        registration_result = self.post_json(
            f"/api/registration/{registration['attempt_id']}/proof",
            {"signature": base64.b64encode(proof).decode()},
        )
        registration_page = self.get_text(registration_result["registration_url"])
        self.assertIn("登録", registration_page)
        self.assertIn("onclick", registration_page)
        options = self.get_json(
            f"/api/registration/{registration['attempt_id']}/options"
        )
        result = self.post_json(
            f"/api/registration/{registration['attempt_id']}/complete",
            authenticator.register(options, self.base_url),
        )
        self.assertEqual(result["state"], "registered")
        status = self.get_json("/api/registration/status")
        self.assertTrue(status["registered"])
        self.assertEqual(status["windows_user_hash"], user_hash)
        self.assertEqual(status["windows_public_key_hash"], hashlib.sha256(public_blob).hexdigest())
        return pc_key, public_blob, user_hash, key_name, authenticator

    def start_approval(self, pc_key, public_blob, user_hash, key_name):
        approval = self.post_json(
            "/api/approvals/start",
            {
                "candidate_id": self.candidate_id,
                "key_name": key_name,
                "windows_user_hash": user_hash,
                "windows_public_key_hash": hashlib.sha256(public_blob).hexdigest(),
            },
        )
        proof = p1363_signature(pc_key, approval["signature_message"])
        authorization = self.post_json(
            f"/api/approvals/{approval['request_id']}/proof",
            {"signature": base64.b64encode(proof).decode()},
        )
        return approval, authorization

    def confirm_approval(self, approval, pc_key, authenticator, options):
        request_id = approval["request_id"]
        result = self.post_json(
            f"/api/approvals/{request_id}/complete",
            authenticator.authenticate(options, self.base_url),
        )
        self.assertEqual(result["state"], "awaiting_windows_confirmation")
        confirmation = self.get_json(f"/api/approvals/{request_id}")
        signature = p1363_signature(pc_key, confirmation["signature_message"])
        return self.post_json(
            f"/api/approvals/{request_id}/confirm",
            {"signature": base64.b64encode(signature).decode()},
        )

    def interrupt_after_push(self, pc_key, authenticator, approval):
        options = self.get_json(f"/api/approvals/{approval['request_id']}/options")
        challenged = self.post_json(
            f"/api/approvals/{approval['request_id']}/complete",
            authenticator.authenticate(options, self.base_url),
        )
        self.assertEqual(challenged["state"], "awaiting_windows_confirmation")
        pending = self.get_json(f"/api/approvals/{approval['request_id']}")
        signature = p1363_signature(pc_key, pending["signature_message"])
        start_operation = self.server.app.start_send_operation

        def stop_before_pull_request(request_id, candidate, operation):
            if operation == "pull_request":
                raise service.HttpFailure(503, "test interruption before remaining operation")
            return start_operation(request_id, candidate, operation)

        with patch.object(
            self.server.app, "start_send_operation", side_effect=stop_before_pull_request
        ):
            self.post_expect_error(
                f"/api/approvals/{approval['request_id']}/confirm",
                {"signature": base64.b64encode(signature).decode()},
                503,
            )
        return approval

    def test_registered_windows_key_and_one_time_passkey_approval(self):
        pc_key, public_blob, user_hash, key_name, authenticator = self.register_test_device()
        candidate_response = self.get_json("/api/candidates/demo-0096")
        approval, authorization = self.start_approval(
            pc_key, public_blob, user_hash, key_name
        )
        candidate_body = candidate_response["candidate"]["pull_request"]["body"]
        self.assertNotIn(candidate_body, json.dumps(approval))
        auth_page = self.get_text(authorization["authorization_url"])
        self.assertIn("本人確認", auth_page)
        self.assertIn("onclick", auth_page)
        options = self.get_json(
            f"/api/approvals/{approval['request_id']}/options"
        )
        self.assertNotIn(candidate_body, json.dumps(options))
        confirmed = self.confirm_approval(approval, pc_key, authenticator, options)
        self.assertEqual(confirmed["state"], "confirmed")
        self.assertFalse(confirmed["sent"])
        self.post_expect_error(
            f"/api/approvals/{approval['request_id']}/complete",
            authenticator.authenticate(options, self.base_url),
            409,
        )

    def test_same_candidate_can_be_confirmed_again_with_the_registered_key(self):
        pc_key, public_blob, user_hash, key_name, authenticator = self.register_test_device()
        registration_id = self.get_json("/api/registration/status")["registration_id"]
        for _ in range(2):
            approval, _ = self.start_approval(
                pc_key, public_blob, user_hash, key_name
            )
            options = self.get_json(
                f"/api/approvals/{approval['request_id']}/options"
            )
            result = self.confirm_approval(approval, pc_key, authenticator, options)
            self.assertEqual(result["state"], "confirmed")
            self.assertFalse(result["sent"])
        self.assertEqual(
            self.get_json("/api/registration/status")["registration_id"], registration_id
        )

    def test_approval_signature_from_another_key_is_rejected(self):
        _, public_blob, user_hash, key_name, _ = self.register_test_device()
        approval = self.post_json(
            "/api/approvals/start",
            {
                "candidate_id": "demo-0096",
                "key_name": key_name,
                "windows_user_hash": user_hash,
                "windows_public_key_hash": hashlib.sha256(public_blob).hexdigest(),
            },
        )
        another_key = ec.generate_private_key(ec.SECP256R1())
        signature = p1363_signature(another_key, approval["signature_message"])
        self.post_expect_error(
            f"/api/approvals/{approval['request_id']}/proof",
            {"signature": base64.b64encode(signature).decode()},
            403,
        )
        self.assertEqual(
            self.get_json(f"/api/approvals/{approval['request_id']}")["state"],
            "rejected",
        )

    def test_fixed_demo_preflight_records_browser_access_without_registration(self):
        with tempfile.TemporaryDirectory() as scratch:
            server = service.create_server(
                Path(scratch) / "state", fixed_demo_test=True
            )
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base_url = f"http://localhost:{server.server_port}"
            try:
                start = Request(
                    base_url + "/api/preflight/start",
                    data=b"{}",
                    headers={"Content-Type": "application/json", "Origin": base_url},
                    method="POST",
                )
                with urlopen(start, timeout=5) as response:
                    preflight = json.load(response)
                self.assertRegex(preflight["code"], r"\A[A-HJ-NP-Z2-9]{6}\Z")
                self.assertFalse(
                    self._get_json(base_url, "/api/preflight/status")["seen"]
                )

                with urlopen(base_url + "/preflight", timeout=5) as response:
                    page = response.read().decode("utf-8")
                    self.assertEqual(response.headers.get_content_type(), "text/html")
                self.assertIn(preflight["code"], page)
                self.assertIn("認証・署名・候補表示・送信は始まりません", page)
                self.assertNotIn("navigator.credentials", page)
                self.assertTrue(
                    self._get_json(base_url, "/api/preflight/status")["seen"]
                )
                self.assertEqual(server.app.registrations, {})
                self.assertIsNone(server.app.registration())
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=5)

    def test_normal_service_has_no_fixed_demo_preflight(self):
        self.post_expect_error("/api/preflight/start", {}, 404)
        with self.assertRaises(HTTPError) as error:
            urlopen(self.base_url + "/preflight", timeout=5)
        self.assertEqual(error.exception.code, 404)
        error.exception.close()

    @staticmethod
    def _get_json(base_url, path):
        with urlopen(base_url + path, timeout=5) as response:
            return json.load(response)

    def test_test_session_uses_an_isolated_state_directory(self):
        with tempfile.TemporaryDirectory() as scratch:
            state_dir = Path(scratch) / "orca-publication-test.A1b2C3"
            state_dir.mkdir(mode=0o700)
            with (
                patch.object(service, "TEST_SESSION_ROOT", Path(scratch), create=True),
                patch.object(
                    service.os,
                    "uname",
                    return_value=SimpleNamespace(release="microsoft-standard-WSL2"),
                ),
                patch.dict(os.environ, {"WSL_INTEROP": "test"}),
                patch.object(service, "launch_windows_app") as launch,
            ):
                service.main(["--test-session", str(state_dir)])
            launch.assert_called_once()
            self.assertRegex(launch.call_args.args[0], r"\Ahttp://localhost:[0-9]{1,5}\Z")
            self.assertEqual(launch.call_args.args[1], service.CANDIDATE["id"])
            self.assertEqual(launch.call_args.kwargs["test_session_name"], state_dir.name)
            self.assertTrue((state_dir / "publication.sqlite3").is_file())

    def test_windows_app_launcher_waits_only_for_the_client_process(self):
        temp_dir = Path("/tmp/codex") / f"orca-publication-launch-test.{secrets.token_hex(8)}"
        self.assertFalse(temp_dir.exists())
        results = [
            subprocess.CompletedProcess([], 0, stdout=f"{temp_dir}\n"),
            subprocess.CompletedProcess([], 0),
        ]
        with (
            patch.object(service, "windows_path", side_effect=lambda path: f"C:\\{Path(path).name}"),
            patch.object(service.subprocess, "run", side_effect=results) as run,
        ):
            service.launch_windows_app("http://localhost:12345", service.CANDIDATE["id"])

        script = base64.b64decode(run.call_args.args[0][-1]).decode("utf-16le")
        self.assertIn("$process = Start-Process", script)
        self.assertRegex(script, r"Start-Process[^\r\n]*-PassThru")
        self.assertNotRegex(script, r"Start-Process[^\r\n]*-Wait(?:\s|$)")
        self.assertIn("$process.WaitForExit()", script)
        self.assertIn("exit $process.ExitCode", script)

    def test_test_session_sends_dynamic_candidate_to_its_isolated_dummy_receiver(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            state_dir = root / "orca-publication-test.A1b2C3"
            state_dir.mkdir(mode=0o700)
            candidate_state_home = root / "candidate-state"
            candidate_state_home.mkdir(mode=0o700)
            candidate = make_candidate("conversation-724-test-session")
            prepare.initialize_dummy_pull_requests(candidate_state_home)
            prepare.store_candidate(candidate, candidate_state_home)
            registration = {"root": "/home/ubuntu/orca/workspaces/dotfiles/orca-publication-724"}
            servers = []
            original_create_server = service.create_server
            prior_server = self.server
            prior_base_url = self.base_url
            prior_candidate_id = self.candidate_id

            def create_server(*args, **kwargs):
                server = original_create_server(*args, **kwargs)
                servers.append(server)
                return server

            def drive_client(origin, candidate_id, test_session_name=None):
                self.assertIsNone(test_session_name)
                self.server = servers[-1]
                self.base_url = origin
                self.candidate_id = candidate_id
                self.assertEqual(candidate_id, candidate["id"])
                pc_key, public_blob, user_hash, key_name, authenticator = self.register_test_device()
                response = self.get_json(f"/api/candidates/{candidate_id}")
                self.assertEqual(response["candidate"], candidate)
                approval, _ = self.start_approval(pc_key, public_blob, user_hash, key_name)
                options = self.get_json(f"/api/approvals/{approval['request_id']}/options")
                sent = self.confirm_approval(approval, pc_key, authenticator, options)
                self.assertEqual(sent["state"], "sent")
                self.assertEqual((sent["result"]["push_count"], sent["result"]["pull_request_count"]), (1, 1))

            try:
                with (
                    patch.object(service, "TEST_SESSION_ROOT", root),
                    patch.object(
                        service.os,
                        "uname",
                        return_value=SimpleNamespace(release="microsoft-standard-WSL2"),
                    ),
                    patch.dict(os.environ, {"WSL_INTEROP": "test"}),
                    patch.object(prepare, "state_home", return_value=candidate_state_home),
                    patch.object(prepare, "load_registration", return_value=registration),
                    patch.object(prepare, "prepare_for_conversation", return_value=candidate),
                    patch.object(service, "create_server", side_effect=create_server),
                    patch.object(service, "launch_windows_app", side_effect=drive_client) as launch,
                ):
                    service.main(["--test-session", str(state_dir), candidate["id"]])
                launch.assert_called_once_with(
                    servers[0].origin, candidate["id"], test_session_name=None
                )
            finally:
                self.server = prior_server
                self.base_url = prior_base_url
                self.candidate_id = prior_candidate_id

            with closing(sqlite3.connect(state_dir / "publication.sqlite3")) as connection:
                self.assertEqual(
                    connection.execute("SELECT COUNT(*) FROM registration").fetchone()[0],
                    1,
                )
                self.assertEqual(
                    connection.execute("SELECT COUNT(*) FROM publication_requests").fetchone()[0],
                    1,
                )
                self.assertEqual(
                    connection.execute("SELECT COUNT(*) FROM send_progress").fetchone()[0],
                    2,
                )
            with closing(sqlite3.connect(state_dir / "dummy-receiver.sqlite3")) as connection:
                self.assertEqual(
                    connection.execute(
                        "SELECT operation, COUNT(*) FROM receipts GROUP BY operation ORDER BY operation"
                    ).fetchall(),
                    [("pull_request", 1), ("push", 1)],
                )

            cleanup_result = subprocess.CompletedProcess([], 0, b"TEST_KEY_REMOVED\n", b"")
            with (
                patch.object(cleanup, "TEST_SESSION_ROOT", root),
                patch.object(cleanup.subprocess, "run", return_value=cleanup_result) as cleanup_run,
            ):
                self.assertEqual(cleanup.remove_test_session(state_dir), "TEST_KEY_REMOVED")
            cleanup_run.assert_called_once()
            self.assertFalse(state_dir.exists())
            self.assertTrue(candidate_state_home.exists())

    def test_normal_candidate_server_accepts_dynamic_update_candidates(self):
        candidate = make_candidate("conversation-724-update-server")
        candidate["operation"] = "update"
        candidate_state_home = Path("/trusted/candidate-state")
        app = SimpleNamespace(candidate=Mock(return_value=candidate))
        server = SimpleNamespace(
            app=app,
            origin="http://localhost:12345",
            server_port=12345,
            serve_forever=Mock(),
            server_close=Mock(),
            shutdown=Mock(),
        )
        wsl_os = SimpleNamespace(
            uname=lambda: SimpleNamespace(release="microsoft-standard-WSL2"),
            environ={"WSL_INTEROP": "test"},
            close=lambda _fd: None,
        )
        with (
            patch.object(prepare, "state_home", return_value=candidate_state_home),
            patch.object(service, "os", wsl_os),
            patch.object(service, "create_server", return_value=server) as create_server,
            patch.object(service.threading, "Timer") as timer,
            patch("builtins.print"),
        ):
            service.serve_candidate(candidate["id"])
        create_server.assert_called_once_with(
            candidate_state_home, candidate["id"], candidate_state_home
        )
        app.candidate.assert_called_once_with(candidate["id"])
        server.serve_forever.assert_called_once()
        server.server_close.assert_called_once()
        timer.assert_called_once_with(1800, server.shutdown)
        timer.return_value.start.assert_called_once()

    def test_default_start_does_not_reuse_persistent_home_state(self):
        with (
            patch.object(
                service.os,
                "uname",
                return_value=SimpleNamespace(release="microsoft-standard-WSL2"),
            ),
            patch.object(service.Path, "home", side_effect=AssertionError("HOME state must not be used")),
            patch.object(service, "launch_windows_app") as launch,
        ):
            with self.assertRaisesRegex(SystemExit, "--test-session"):
                service.main([])
        launch.assert_not_called()

    def test_test_cleanup_removes_only_the_matching_registration_and_directory(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            state_dir = root / "orca-publication-test.A1b2C3"
            state_dir.mkdir(mode=0o700)
            keep = root / "keep.txt"
            keep.write_text("keep", encoding="utf-8")
            db_path = state_dir / "publication.sqlite3"
            connection = sqlite3.connect(db_path)
            public_blob = cng_public_blob(ec.generate_private_key(ec.SECP256R1()))
            with connection:
                connection.execute(
                    "CREATE TABLE registration (singleton INTEGER PRIMARY KEY, key_name TEXT, windows_public_key BLOB)"
                )
                connection.execute(
                    "INSERT INTO registration VALUES (1, ?, ?)",
                    (service.KEY_NAME, public_blob),
                )
            connection.close()
            db_path.chmod(0o600)
            result = subprocess.CompletedProcess([], 0, b"TEST_KEY_REMOVED\n", b"")
            with (
                patch.object(cleanup, "TEST_SESSION_ROOT", root),
                patch.object(cleanup.subprocess, "run", return_value=result) as run_windows,
            ):
                self.assertEqual(cleanup.remove_test_session(state_dir), "TEST_KEY_REMOVED")
            run_windows.assert_called_once()
            script = base64.b64decode(run_windows.call_args.args[0][-1]).decode("utf-16le")
            self.assertIn("orca-publication-test.A1b2C3", script)
            self.assertIn(hashlib.sha256(public_blob).hexdigest(), script)
            self.assertIn("GetProperty('ECCCurveName'", script)
            self.assertIn("nistP256", script)
            self.assertIn("$blob.Length -ne 72", script)
            self.assertIn("[Text.Encoding]::ASCII.GetString($blob, 0, 4) -cne 'ECS1'", script)
            self.assertIn("[BitConverter]::ToUInt32($blob, 4) -ne 32", script)
            self.assertNotIn("$key.KeySize -ne 256", script)
            self.assertFalse(state_dir.exists())
            self.assertEqual(keep.read_text(encoding="utf-8"), "keep")

    def test_cleanup_after_wsl_reset_requires_missing_session_and_uses_local_record(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            missing_session = root / "orca-publication-test.A1b2C3"
            result = subprocess.CompletedProcess([], 0, b"TEST_KEY_REMOVED\n", b"")
            with (
                patch.object(cleanup, "TEST_SESSION_ROOT", root),
                patch.object(cleanup.subprocess, "run", return_value=result) as run_windows,
            ):
                self.assertEqual(
                    cleanup.remove_test_session_after_wsl_reset(missing_session),
                    "TEST_KEY_REMOVED",
                )
            run_windows.assert_called_once()
            encoded = run_windows.call_args.args[0][-1]
            script = base64.b64decode(encoded).decode("utf-16le")
            self.assertLess(
                script.index("Parser]::ParseInput"), script.index("Invoke-Expression")
            )
            self.assertIn("if ($parseErrors.Count -ne 0) { exit 65 }", script)
            self.assertIn("LocalApplicationData", script)
            self.assertIn(
                "OrcaPublicationTest714717724.orca-publication-test.A1b2C3.sha256",
                script,
            )
            self.assertIn("Microsoft Platform Crypto Provider", script)
            self.assertIn("ECCCurveName", script)
            self.assertIn("$blob.Length -ne 72", script)
            self.assertIn("[Text.Encoding]::ASCII.GetString($blob, 0, 4) -cne 'ECS1'", script)
            self.assertIn("[BitConverter]::ToUInt32($blob, 4) -ne 32", script)
            self.assertNotIn("$key.KeySize -ne 256", script)
            self.assertIn("TEST_KEY_REMOVED", script)
            self.assertIn("[IO.File]::Delete($recordPath)", script)

    def test_windows_cleanup_failure_does_not_expose_encoded_script_or_fingerprint(self):
        fingerprint = "0123456789abcdef" * 4
        result = subprocess.CompletedProcess([], 65, b"", fingerprint.encode("ascii"))
        with patch.object(cleanup.subprocess, "run", return_value=result) as run_windows:
            with self.assertRaisesRegex(RuntimeError, "cleanup failed") as error:
                cleanup.invoke_windows_cleanup("orca-publication-test.A1b2C3", fingerprint)
        self.assertNotIn(fingerprint, str(error.exception))
        self.assertNotIn(run_windows.call_args.args[0][-1], str(error.exception))

    def test_windows_cleanup_accepts_ascii_status_with_non_utf8_stderr(self):
        result = subprocess.CompletedProcess(
            [], 0, b"TEST_KEY_ABSENT\r\n", b"\xff\xfe"
        )
        with patch.object(cleanup.subprocess, "run", return_value=result) as run_windows:
            self.assertEqual(
                cleanup.invoke_windows_cleanup("orca-publication-test.A1b2C3"),
                "TEST_KEY_ABSENT",
            )
        self.assertTrue(run_windows.call_args.kwargs["capture_output"])
        self.assertFalse(run_windows.call_args.kwargs.get("text", False))
        self.assertNotIn("encoding", run_windows.call_args.kwargs)

    def test_windows_cleanup_rejects_success_status_when_process_fails(self):
        result = subprocess.CompletedProcess(
            [], 1, b"TEST_KEY_ABSENT\n", b"\xff"
        )
        with patch.object(cleanup.subprocess, "run", return_value=result):
            with self.assertRaisesRegex(RuntimeError, "cleanup failed"):
                cleanup.invoke_windows_cleanup("orca-publication-test.A1b2C3")

    def test_windows_cleanup_rejects_spoofed_or_ambiguous_status_output(self):
        outputs = (
            b"prefix TEST_KEY_ABSENT\n",
            b"TEST_KEY_ABSENT extra\n",
            b"noise\nTEST_KEY_ABSENT\n",
            b"TEST_KEY_ABSENT\n\n",
            b"TEST_KEY_ABSENT \n",
            b"\xffTEST_KEY_ABSENT\n",
        )
        for stdout in outputs:
            with self.subTest(stdout=stdout):
                result = subprocess.CompletedProcess([], 0, stdout, b"\xff")
                with patch.object(cleanup.subprocess, "run", return_value=result):
                    with self.assertRaisesRegex(RuntimeError, "recognized result"):
                        cleanup.invoke_windows_cleanup("orca-publication-test.A1b2C3")

    def test_empty_registration_table_has_no_database_fingerprint(self):
        with tempfile.TemporaryDirectory() as scratch:
            db_path = Path(scratch) / "publication.sqlite3"
            with closing(sqlite3.connect(db_path)) as connection, connection:
                connection.execute(
                    "CREATE TABLE registration (singleton INTEGER PRIMARY KEY, key_name TEXT, windows_public_key BLOB)"
                )
            self.assertIsNone(cleanup.registered_key_hash(db_path))
            script = cleanup.windows_cleanup_script(
                "orca-publication-test.A1b2C3"
            )
            self.assertIn("$databaseHash = ''", script)
            self.assertIn(
                "OrcaPublicationTest714717724.orca-publication-test.A1b2C3.sha256",
                script,
            )

    def test_cleanup_removes_empty_trial_state_after_key_and_record_were_removed(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            state_dir = root / "orca-publication-test.A1b2C3"
            state_dir.mkdir(mode=0o700)
            db_path = state_dir / "publication.sqlite3"
            with closing(sqlite3.connect(db_path)) as connection, connection:
                connection.execute(
                    "CREATE TABLE registration (singleton INTEGER PRIMARY KEY CHECK (singleton = 1), registration_id TEXT NOT NULL UNIQUE, key_name TEXT NOT NULL, windows_user_hash TEXT NOT NULL, windows_public_key BLOB NOT NULL, credential_data BLOB NOT NULL)"
                )
                connection.execute(
                    "CREATE TABLE send_progress (request_id TEXT NOT NULL, candidate_id TEXT NOT NULL, operation TEXT NOT NULL, fingerprint TEXT NOT NULL, status TEXT NOT NULL, PRIMARY KEY (request_id, operation))"
                )
                connection.execute(
                    "CREATE TABLE publication_requests (request_id TEXT PRIMARY KEY, candidate_id TEXT NOT NULL, registration_id TEXT NOT NULL, confirmed_at INTEGER NOT NULL, expires_at INTEGER NOT NULL)"
                )
            db_path.chmod(0o600)
            receiver_path = state_dir / "dummy-receiver.sqlite3"
            with closing(sqlite3.connect(receiver_path)) as connection, connection:
                connection.execute(
                    "CREATE TABLE receipts (candidate_id TEXT NOT NULL, operation TEXT NOT NULL, request_id TEXT NOT NULL, receipt_id TEXT NOT NULL UNIQUE, payload TEXT NOT NULL, received_at INTEGER NOT NULL, PRIMARY KEY (candidate_id, operation))"
                )
            receiver_path.chmod(0o600)
            result = subprocess.CompletedProcess([], 0, b"TEST_KEY_ABSENT\n", b"")
            with (
                patch.object(cleanup, "TEST_SESSION_ROOT", root),
                patch.object(cleanup.subprocess, "run", return_value=result) as run_windows,
            ):
                self.assertEqual(cleanup.remove_test_session(state_dir), "TEST_KEY_ABSENT")
            self.assertFalse(state_dir.exists())
            script = base64.b64decode(run_windows.call_args.args[0][-1]).decode("utf-16le")
            self.assertIn("if ($databaseHash -ne '' -or [Security.Cryptography.CngKey]::Exists", script)
            self.assertIn("Write-Output 'TEST_KEY_ABSENT'", script)

    def test_cleanup_rejects_nonempty_trial_state_when_key_and_record_are_unknown(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            state_dir = root / "orca-publication-test.A1b2C3"
            state_dir.mkdir(mode=0o700)
            db_path = state_dir / "publication.sqlite3"
            with closing(sqlite3.connect(db_path)) as connection, connection:
                connection.execute(
                    "CREATE TABLE registration (singleton INTEGER PRIMARY KEY, key_name TEXT, windows_public_key BLOB)"
                )
                connection.execute(
                    "CREATE TABLE send_progress (request_id TEXT, candidate_id TEXT, operation TEXT, fingerprint TEXT, status TEXT)"
                )
                connection.execute(
                    "CREATE TABLE publication_requests (request_id TEXT, candidate_id TEXT, registration_id TEXT, confirmed_at INTEGER, expires_at INTEGER)"
                )
                connection.execute(
                    "INSERT INTO publication_requests VALUES ('request', 'candidate', 'registration', 1, 2)"
                )
            db_path.chmod(0o600)
            with (
                patch.object(cleanup, "TEST_SESSION_ROOT", root),
                patch.object(cleanup.subprocess, "run") as run_windows,
            ):
                with self.assertRaisesRegex(ValueError, "空の専用試験 database"):
                    cleanup.remove_test_session(state_dir)
            run_windows.assert_not_called()
            self.assertTrue(db_path.is_file())

    def test_cleanup_after_wsl_reset_refuses_an_existing_or_unexpected_path(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            existing_session = root / "orca-publication-test.A1b2C3"
            existing_session.mkdir(mode=0o700)
            outside = Path(scratch) / "elsewhere"
            result = subprocess.CompletedProcess([], 0, b"TEST_KEY_REMOVED\n", b"")
            with (
                patch.object(cleanup, "TEST_SESSION_ROOT", root),
                patch.object(cleanup.subprocess, "run", return_value=result) as run_windows,
            ):
                with self.assertRaisesRegex(ValueError, "存在"):
                    cleanup.remove_test_session_after_wsl_reset(existing_session)
                with self.assertRaisesRegex(ValueError, "専用"):
                    cleanup.remove_test_session_after_wsl_reset(outside)
            run_windows.assert_not_called()

    def test_test_cleanup_refuses_a_state_directory_changed_while_deleting_the_windows_key(self):
        for mutation in ("added file", "replaced directory"):
            with self.subTest(mutation=mutation), tempfile.TemporaryDirectory() as scratch:
                root = Path(scratch)
                state_dir = root / "orca-publication-test.A1b2C3"
                state_dir.mkdir(mode=0o700)
                db_path = state_dir / "publication.sqlite3"
                with closing(sqlite3.connect(db_path)) as connection, connection:
                    connection.execute(
                        "CREATE TABLE registration (singleton INTEGER PRIMARY KEY, key_name TEXT, windows_public_key BLOB)"
                    )
                    connection.execute(
                        "INSERT INTO registration VALUES (1, ?, ?)",
                        (service.KEY_NAME, cng_public_blob(ec.generate_private_key(ec.SECP256R1()))),
                    )
                db_path.chmod(0o600)

                def change_state_during_key_deletion(*_args, **_kwargs):
                    if mutation == "added file":
                        (state_dir / "keep.txt").write_text("keep", encoding="utf-8")
                    else:
                        original = root / "original-session"
                        state_dir.rename(original)
                        state_dir.mkdir(mode=0o700)
                        (state_dir / "keep.txt").write_text("replacement", encoding="utf-8")
                    return subprocess.CompletedProcess([], 0, b"TEST_KEY_REMOVED\n", b"")

                with (
                    patch.object(cleanup, "TEST_SESSION_ROOT", root),
                    patch.object(cleanup.subprocess, "run", side_effect=change_state_during_key_deletion),
                ):
                    with self.assertRaisesRegex(ValueError, "変更"):
                        cleanup.remove_test_session(state_dir)

                self.assertEqual((state_dir / "keep.txt").read_text(encoding="utf-8"), "keep" if mutation == "added file" else "replacement")
                self.assertTrue(state_dir.is_dir())
                if mutation == "replaced directory":
                    self.assertTrue((root / "original-session/publication.sqlite3").is_file())

    def test_test_cleanup_refuses_unrelated_state_directory(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            state_dir = root / "unrelated"
            state_dir.mkdir(mode=0o700)
            marker = state_dir / "keep.txt"
            marker.write_text("keep", encoding="utf-8")
            with (
                patch.object(cleanup, "TEST_SESSION_ROOT", root),
                patch.object(cleanup.subprocess, "run") as run_windows,
            ):
                with self.assertRaises(ValueError):
                    cleanup.remove_test_session(state_dir)
            run_windows.assert_not_called()
            self.assertTrue(marker.is_file())

    def test_test_cleanup_refuses_an_unexpected_database_table(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            state_dir = root / "orca-publication-test.A1b2C3"
            state_dir.mkdir(mode=0o700)
            db_path = state_dir / "publication.sqlite3"
            with closing(sqlite3.connect(db_path)) as connection, connection:
                connection.execute(
                    "CREATE TABLE registration (singleton INTEGER PRIMARY KEY, key_name TEXT, windows_public_key BLOB)"
                )
                connection.execute(
                    "INSERT INTO registration VALUES (1, ?, ?)",
                    (service.KEY_NAME, cng_public_blob(ec.generate_private_key(ec.SECP256R1()))),
                )
                connection.execute("CREATE TABLE unrelated (value TEXT)")
            db_path.chmod(0o600)
            with (
                patch.object(cleanup, "TEST_SESSION_ROOT", root),
                patch.object(cleanup.subprocess, "run") as run_windows,
            ):
                with self.assertRaisesRegex(ValueError, "想定外の table"):
                    cleanup.remove_test_session(state_dir)
            run_windows.assert_not_called()
            self.assertTrue(state_dir.exists())

    def test_test_cleanup_refuses_an_unexpected_dummy_receiver_table(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            state_dir = root / "orca-publication-test.A1b2C3"
            state_dir.mkdir(mode=0o700)
            db_path = state_dir / "publication.sqlite3"
            with closing(sqlite3.connect(db_path)) as connection, connection:
                connection.execute(
                    "CREATE TABLE registration (singleton INTEGER PRIMARY KEY, key_name TEXT, windows_public_key BLOB)"
                )
                connection.execute(
                    "INSERT INTO registration VALUES (1, ?, ?)",
                    (service.KEY_NAME, cng_public_blob(ec.generate_private_key(ec.SECP256R1()))),
                )
            db_path.chmod(0o600)
            receiver_path = state_dir / "dummy-receiver.sqlite3"
            with closing(sqlite3.connect(receiver_path)) as connection, connection:
                connection.execute("CREATE TABLE receipts (receipt_id TEXT PRIMARY KEY)")
                connection.execute("CREATE TABLE unrelated (value TEXT)")
            receiver_path.chmod(0o600)
            with (
                patch.object(cleanup, "TEST_SESSION_ROOT", root),
                patch.object(cleanup.subprocess, "run") as run_windows,
            ):
                with self.assertRaisesRegex(ValueError, "receiver database に想定外の table"):
                    cleanup.remove_test_session(state_dir)
            run_windows.assert_not_called()
            self.assertTrue(state_dir.exists())

    def test_unregistered_windows_key_cannot_start_an_approval(self):
        pc_key = ec.generate_private_key(ec.SECP256R1())
        self.post_expect_error(
            "/api/approvals/start",
            {
                "candidate_id": "demo-0096",
                "key_name": service.KEY_NAME,
                "windows_user_hash": hashlib.sha256(b"unregistered").hexdigest(),
                "windows_public_key_hash": hashlib.sha256(
                    cng_public_blob(pc_key)
                ).hexdigest(),
            },
            403,
        )

    def test_duplicate_windows_registration_is_rejected(self):
        _, public_blob, user_hash, key_name, _ = self.register_test_device()
        self.post_expect_error(
            "/api/registration/start",
            {
                "key_name": key_name,
                "windows_user_hash": user_hash,
                "windows_public_key": base64.b64encode(public_blob).decode(),
            },
            409,
        )

    def test_invalid_windows_key_signature_cannot_start_passkey_registration(self):
        pc_key = ec.generate_private_key(ec.SECP256R1())
        public_blob = cng_public_blob(pc_key)
        registration = self.post_json(
            "/api/registration/start",
            {
                "key_name": service.KEY_NAME,
                "windows_user_hash": hashlib.sha256(b"demo-windows-user").hexdigest(),
                "windows_public_key": base64.b64encode(public_blob).decode(),
            },
        )
        invalid_signature = bytearray(p1363_signature(pc_key, registration["signature_message"]))
        invalid_signature[0] ^= 1
        self.post_expect_error(
            f"/api/registration/{registration['attempt_id']}/proof",
            {"signature": base64.b64encode(invalid_signature).decode()},
            403,
        )
        self.assertFalse(self.get_json("/api/registration/status")["registered"])

    def test_cancelled_and_invalid_passkey_proofs_never_confirm(self):
        pc_key, public_blob, user_hash, key_name, authenticator = self.register_test_device()
        request, authorization = self.start_approval(
            pc_key, public_blob, user_hash, key_name
        )
        page = self.get_text(authorization["authorization_url"])
        self.assertIn("本人確認を開始", page)
        cancelled = self.post_json(
            f"/api/approvals/{request['request_id']}/cancel", {}
        )
        self.assertEqual(cancelled["state"], "cancelled")
        self.assertFalse(cancelled["sent"])
        try:
            self.get_json(f"/api/approvals/{request['request_id']}/options")
        except HTTPError as error:
            try:
                self.assertEqual(error.code, 409)
            finally:
                error.close()
        else:
            self.fail("cancelled approval unexpectedly returned authenticator options")

        for origin, user_verified in (
            ("http://localhost:1", True),
            (self.base_url, False),
        ):
            request, _ = self.start_approval(pc_key, public_blob, user_hash, key_name)
            options = self.get_json(f"/api/approvals/{request['request_id']}/options")
            invalid = authenticator.authenticate(
                options, origin, user_verified=user_verified
            )
            self.post_expect_error(
                f"/api/approvals/{request['request_id']}/complete", invalid, 403
            )
            status = self.get_json(f"/api/approvals/{request['request_id']}")
            self.assertEqual(status["state"], "rejected")
            self.assertFalse(status["sent"])

    def get_text(self, path):
        with urlopen(self.base_url + path, timeout=5) as response:
            return response.read().decode()

    def test_opening_the_fixed_candidate_does_not_issue_authentication(self):
        response = self.get_json("/api/candidates/demo-0096")
        candidate = response["candidate"]
        self.assertEqual(candidate["id"], "demo-0096")
        self.assertIn("ダミー", candidate["destination"])
        self.assertEqual(candidate["repository"], "treflebonbon/dotfiles")
        self.assertTrue(candidate["history"])
        self.assertTrue(candidate["pull_request"]["title"])
        self.assertTrue(candidate["pull_request"]["body"])
        canonical = response["canonical_candidate"].encode("utf-8")
        self.assertEqual(json.loads(canonical), candidate)
        self.assertEqual(hashlib.sha256(canonical).hexdigest(), response["fingerprint"])
        self.assertNotIn("challenge", response)
        self.assertNotIn("options", response)
        registration = self.get_json("/api/registration/status")
        self.assertFalse(registration["registered"])
        self.assertNotIn("options", registration)

    def test_fixed_demo_does_not_load_dynamic_candidates(self):
        self.get_expect_error("/api/candidates/" + "a" * 64, 404)

    def test_candidate_fingerprint_covers_future_fields(self):
        candidate = dict(service.CANDIDATE)
        candidate["future_candidate_field"] = {"nested": ["bound", 1]}
        extended = service.canonical_candidate(candidate)
        self.assertEqual(extended, prepare.canonical_candidate(candidate))
        self.assertEqual(hashlib.sha256(extended).hexdigest(), service.candidate_fingerprint(candidate))
        self.assertNotEqual(service.candidate_fingerprint(candidate), service.candidate_fingerprint())

    def test_same_service_loads_another_fresh_candidate_by_id(self):
        scratch = os.environ.get("BATS_TEST_TMPDIR", "/tmp/codex")
        with tempfile.TemporaryDirectory(prefix="publication-candidates.", dir=scratch) as candidate_dir:
            candidate_state_home = Path(candidate_dir)
            prepare.initialize_dummy_pull_requests(candidate_state_home)
            first = make_candidate("conversation-716-first")
            second = make_candidate("conversation-716-second")
            prepare.store_candidate(first, candidate_state_home)
            prepare.store_candidate(second, candidate_state_home)
            self.server.app.candidate_id = first["id"]
            self.server.app.candidate_state_home = candidate_state_home
            registration = {"root": "/tmp/orca-publication-worktree"}

            with (
                patch.object(prepare, "load_registration", return_value=registration),
                patch.object(
                    prepare,
                    "prepare_for_conversation",
                    side_effect=lambda event, *_args: second
                    if event["session_id"] == second["conversation_id"]
                    else first,
                ),
            ):
                response = self.get_json(f"/api/candidates/{second['id']}")
                self.assertEqual(response["candidate"], second)
                self.post_expect_error(
                    "/api/approvals/start",
                    {
                        "candidate_id": second["id"],
                        "key_name": service.KEY_NAME,
                        "windows_user_hash": "a" * 64,
                        "windows_public_key_hash": "b" * 64,
                    },
                    403,
                )
                changed = dict(second, head="e" * 40)
                changed["id"] = prepare.candidate_id(changed)
                with patch.object(prepare, "prepare_for_conversation", return_value=changed):
                    self.get_expect_error(f"/api/candidates/{second['id']}", 409)

    def test_registration_can_be_explicitly_revoked_and_replaced_without_a_new_windows_key(self):
        pc_key, public_blob, user_hash, key_name, _authenticator = self.register_test_device()
        status = self.get_json("/api/registration/status")
        public_key_hash = hashlib.sha256(public_blob).hexdigest()
        revoke_message = (
            f"orca-registration-revoke-v1|{status['registration_id']}|"
            f"{user_hash}|{public_key_hash}"
        )
        wrong_key = ec.generate_private_key(ec.SECP256R1())
        self.post_expect_error(
            "/api/registration/revoke",
            {
                "registration_id": status["registration_id"],
                "windows_user_hash": user_hash,
                "windows_public_key_hash": public_key_hash,
                "signature": base64.b64encode(p1363_signature(wrong_key, revoke_message)).decode(),
            },
            403,
        )
        self.assertTrue(self.get_json("/api/registration/status")["registered"])

        approval, _authorization = self.start_approval(
            pc_key, public_blob, user_hash, key_name
        )
        self.get_json(f"/api/approvals/{approval['request_id']}/options")
        with closing(sqlite3.connect(self.server.app.db_path)) as connection, connection:
            connection.execute(
                "INSERT INTO publication_requests VALUES (?, ?, ?, ?, ?)",
                ("request-preserved", self.candidate_id, status["registration_id"], 1, 2),
            )
        revoked = self.post_json(
            "/api/registration/revoke",
            {
                "registration_id": status["registration_id"],
                "windows_user_hash": user_hash,
                "windows_public_key_hash": public_key_hash,
                "signature": base64.b64encode(p1363_signature(pc_key, revoke_message)).decode(),
            },
        )
        self.assertFalse(revoked["registered"])
        self.assertFalse(self.get_json("/api/registration/status")["registered"])
        self.assertEqual(
            cleanup.registered_key_hash(self.server.app.db_path), public_key_hash
        )
        self.get_expect_error(f"/api/approvals/{approval['request_id']}/options", 409)
        self.assertEqual(
            self.get_json(f"/api/approvals/{approval['request_id']}")["state"],
            "rejected",
        )

        authenticator = VirtualAuthenticator()
        registration = self.post_json(
            "/api/registration/start",
            {
                "key_name": key_name,
                "windows_user_hash": user_hash,
                "windows_public_key": base64.b64encode(public_blob).decode(),
            },
        )
        self.post_json(
            f"/api/registration/{registration['attempt_id']}/proof",
            {
                "signature": base64.b64encode(
                    p1363_signature(pc_key, registration["signature_message"])
                ).decode()
            },
        )
        # An interrupted replacement attempt must leave the cleanup proof intact.
        self.assertEqual(
            cleanup.registered_key_hash(self.server.app.db_path), public_key_hash
        )
        options = self.get_json(
            f"/api/registration/{registration['attempt_id']}/options"
        )
        self.post_json(
            f"/api/registration/{registration['attempt_id']}/complete",
            authenticator.register(options, self.base_url),
        )
        new_status = self.get_json("/api/registration/status")
        self.assertTrue(new_status["registered"])
        self.assertNotEqual(new_status["registration_id"], status["registration_id"])
        self.get_expect_error(f"/api/approvals/{approval['request_id']}/options", 409)
        with closing(sqlite3.connect(self.server.app.db_path)) as connection:
            self.assertEqual(
                connection.execute(
                    "SELECT registration_id FROM publication_requests WHERE request_id = ?",
                    ("request-preserved",),
                ).fetchone()[0],
                status["registration_id"],
            )

    def test_registration_revocation_invalidates_challenges_across_service_instances(self):
        stale_key = ec.generate_private_key(ec.SECP256R1())
        stale_blob = cng_public_blob(stale_key)
        stale_user_hash = hashlib.sha256(b"stale-registration").hexdigest()
        stale_attempt = self.post_json(
            "/api/registration/start",
            {
                "key_name": service.KEY_NAME,
                "windows_user_hash": stale_user_hash,
                "windows_public_key": base64.b64encode(stale_blob).decode(),
            },
        )
        self.post_json(
            f"/api/registration/{stale_attempt['attempt_id']}/proof",
            {
                "signature": base64.b64encode(
                    p1363_signature(stale_key, stale_attempt["signature_message"])
                ).decode()
            },
        )
        self.get_json(f"/api/registration/{stale_attempt['attempt_id']}/options")

        pc_key, public_blob, user_hash, key_name, _authenticator = self.register_test_device()
        approval, _authorization = self.start_approval(
            pc_key, public_blob, user_hash, key_name
        )
        status = self.server.app.registration_status()
        public_key_hash = hashlib.sha256(public_blob).hexdigest()
        message = (
            f"orca-registration-revoke-v1|{status['registration_id']}|"
            f"{user_hash}|{public_key_hash}"
        )
        other_service = service.PublicationService(
            self.server.app.db_path,
            self.base_url,
            self.candidate_id,
            self.server.app.candidate_state_home,
        )
        self.assertFalse(
            other_service.post(
                "/api/registration/revoke",
                {
                    "registration_id": status["registration_id"],
                    "windows_user_hash": user_hash,
                    "windows_public_key_hash": public_key_hash,
                    "signature": base64.b64encode(p1363_signature(pc_key, message)).decode(),
                },
            )["registered"]
        )

        self.assertEqual(
            self.get_json(f"/api/approvals/{approval['request_id']}")["state"],
            "rejected",
        )
        self.get_expect_error(
            f"/api/registration/{stale_attempt['attempt_id']}/options", 409
        )

    def test_saved_candidate_is_loaded_by_its_identifier(self):
        candidate = {
            "id": "",
            "destination": service.CANDIDATE["destination"],
            "repository": "treflebonbon/dotfiles",
            "requested_operation": "create",
            "operation": "create",
            "conversation_id": "conversation-720",
            "worktree_id": "a" * 64,
            "branch": "feat/orca-publication-720",
            "target": "main",
            "target_head": "b" * 40,
            "head": "c" * 40,
            "history": [
                {
                    "commit": "c" * 40,
                    "title": "feat: verify dynamic publication candidates",
                    "diff": "diff --git a/example b/example\n+approved content\n",
                }
            ],
            "diff": "diff --git a/example b/example\n+approved content\n",
            "pull_request": {
                "title": "feat: verify dynamic publication candidates",
                "body": "A candidate loaded from the trusted saved state.",
            },
            "pull_request_fields": {
                "title": {"action": "send", "reason": "create", "description": "新規 PR に設定"},
                "body": {"action": "send", "reason": "create", "description": "新規 PR に設定"},
            },
            "pull_request_auto_values": {
                "title": "feat: verify dynamic publication candidates",
                "body": "A candidate loaded from the trusted saved state.",
            },
            "existing_pull_request": {"state": "none"},
            "verification": {
                "status": "passed",
                "head": "c" * 40,
                "main": "b" * 40,
                "policy": "d" * 64,
            },
        }
        candidate["id"] = prepare.candidate_id(candidate)

        scratch = os.environ.get("BATS_TEST_TMPDIR", "/tmp/codex")
        with (
            tempfile.TemporaryDirectory(prefix="publication-test.", dir=scratch) as state_dir,
            tempfile.TemporaryDirectory(prefix="publication-candidates.", dir=scratch) as candidate_dir,
        ):
            prepare.store_candidate(candidate, Path(candidate_dir))
            server = service.create_server(
                Path(state_dir), candidate["id"], Path(candidate_dir)
            )
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                base_url = f"http://localhost:{server.server_port}"
                with (
                    patch.object(prepare, "load_registration", return_value={"root": "/tmp/worktree"}),
                    patch.object(prepare, "prepare_for_conversation", return_value=candidate),
                    urlopen(base_url + f"/api/candidates/{candidate['id']}", timeout=5) as response,
                ):
                    result = json.load(response)
                self.assertEqual(result["candidate"], candidate)
                self.assertEqual(
                    result["fingerprint"],
                    hashlib.sha256(prepare.canonical_candidate(candidate)).hexdigest(),
                )
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=5)

    def configure_dynamic_candidate(self, candidate, candidate_state_home):
        prepare.initialize_dummy_pull_requests(candidate_state_home)
        prepare.store_candidate(candidate, candidate_state_home)
        self.candidate_id = candidate["id"]
        self.server.app.candidate_id = candidate["id"]
        self.server.app.candidate_state_home = candidate_state_home
        registration = {
            "root": "/home/ubuntu/orca/workspaces/dotfiles/orca-publication-720"
        }
        return (
            patch.object(prepare, "load_registration", return_value=registration),
            patch.object(prepare, "prepare_for_conversation", return_value=candidate),
        )

    def test_link_approval_and_same_conversation_wait_receives_dummy_push_and_pr(self):
        scratch = os.environ.get("BATS_TEST_TMPDIR", "/tmp/codex")
        with tempfile.TemporaryDirectory(prefix="publication-candidate.", dir=scratch) as candidate_dir:
            candidate_state_home = Path(candidate_dir)
            candidate = make_candidate()
            registration_check, candidate_refresh = self.configure_dynamic_candidate(
                candidate, candidate_state_home
            )
            opened = threading.Event()

            def record_launch(_origin, _candidate_id):
                opened.set()

            with registration_check, candidate_refresh, patch.object(
                service, "launch_windows_app", side_effect=record_launch
            ) as launch:
                page = self.get_text(f"/open/{candidate['id']}")
                self.assertIn("認証も送信も始まりません", page)
                self.assertTrue(opened.wait(timeout=5))
                launch.assert_called_once_with(self.server.origin, candidate["id"])
                self.assertEqual(self.server.app.approvals, {})

                pc_key, public_blob, user_hash, key_name, authenticator = self.register_test_device()
                approval, _ = self.start_approval(pc_key, public_blob, user_hash, key_name)
                options = self.get_json(f"/api/approvals/{approval['request_id']}/options")
                sent = self.confirm_approval(approval, pc_key, authenticator, options)

                self.assertEqual(sent["state"], "sent")
                self.assertEqual(sent["result"]["push_count"], 1)
                self.assertEqual(sent["result"]["pull_request_count"], 1)
                query = urlencode(
                    {"conversation_id": candidate["conversation_id"], "timeout": "0"}
                )
                waited = self.get_json(f"/api/results/{candidate['id']}/wait?{query}")
                self.assertEqual(waited["state"], "sent")
                self.assertEqual(waited["conversation_id"], candidate["conversation_id"])
                self.assertTrue(waited["pull_request_id"].startswith("dummy-pull_request-"))
                self.assertEqual(waited["operation"], "create")
                self.assertEqual(waited["pull_request_fields"], candidate["pull_request_fields"])
                with closing(sqlite3.connect(self.server.app.receiver_db_path)) as connection:
                    received = connection.execute(
                        "SELECT operation, request_id, payload FROM receipts "
                        "WHERE candidate_id = ? ORDER BY operation",
                        (candidate["id"],),
                    ).fetchall()
                self.assertEqual(
                    [row[0] for row in received], ["pull_request", "push"]
                )
                self.assertTrue(all(row[1] == approval["request_id"] for row in received))
                received_payloads = {row[0]: json.loads(row[2]) for row in received}
                self.assertEqual(received_payloads["push"]["history"], candidate["history"])
                self.assertEqual(
                    received_payloads["pull_request"]["body"],
                    candidate["pull_request"]["body"],
                )
                self.assertEqual(
                    received_payloads["pull_request"]["conversation_id"],
                    candidate["conversation_id"],
                )
                dummy_pull_requests = prepare.load_dummy_pull_requests(
                    candidate_state_home
                )
                self.assertEqual(len(dummy_pull_requests), 1)
                self.assertEqual(dummy_pull_requests[0]["branch"], candidate["branch"])
                self.assertEqual(
                    dummy_pull_requests[0]["auto_values"], candidate["pull_request"]
                )

                other_conversation = urlencode(
                    {"conversation_id": "other-conversation", "timeout": "0"}
                )
                try:
                    self.get_json(
                        f"/api/results/{candidate['id']}/wait?{other_conversation}"
                    )
                except HTTPError as error:
                    try:
                        self.assertEqual(error.code, 404)
                    finally:
                        error.close()
                else:
                    self.fail("result wait was available to a different conversation")

    def test_confirmed_update_reuses_open_pr_and_reports_protected_fields(self):
        scratch = os.environ.get("BATS_TEST_TMPDIR", "/tmp/codex")
        with tempfile.TemporaryDirectory(prefix="publication-candidate.", dir=scratch) as candidate_dir:
            candidate_state_home = Path(candidate_dir)
            candidate = make_candidate("conversation-721-update")
            existing = {
                "id": "dummy-existing-pr-1",
                "branch": candidate["branch"],
                "target": candidate["target"],
                "state": "open",
                "head": "d" * 40,
                "pull_request": {
                    "title": "feat: verify dynamic publication candidates",
                    "body": "hand edited body",
                },
                "auto_values": {
                    "title": "feat: verify dynamic publication candidates",
                    "body": "previous automatic body",
                },
            }
            candidate.update(
                {
                    "requested_operation": "update",
                    "operation": "update",
                    "existing_pull_request": existing,
                    "pull_request": {
                        "title": "feat: update publication candidate",
                        "body": "hand edited body",
                    },
                    "pull_request_fields": {
                        "title": {
                            "action": "send", "reason": "unchanged",
                            "description": "前回の自動設定値と一致するため更新",
                        },
                        "body": {
                            "action": "keep", "reason": "manually_edited",
                            "description": "手編集済みのため保持",
                        },
                    },
                    "pull_request_auto_values": {
                        "title": "feat: update publication candidate",
                        "body": "previous automatic body",
                    },
                }
            )
            candidate["id"] = prepare.candidate_id(candidate)
            registration_check, candidate_refresh = self.configure_dynamic_candidate(
                candidate, candidate_state_home
            )
            with prepare.dummy_pull_request_transaction(candidate_state_home) as prs:
                prs.append(existing)

            with registration_check, candidate_refresh:
                pc_key, public_blob, user_hash, key_name, authenticator = self.register_test_device()
                approval, _ = self.start_approval(
                    pc_key, public_blob, user_hash, key_name
                )
                options = self.get_json(
                    f"/api/approvals/{approval['request_id']}/options"
                )
                sent = self.confirm_approval(approval, pc_key, authenticator, options)

                self.assertEqual(sent["state"], "sent")
                self.assertEqual(sent["result"]["pull_request_id"], existing["id"])
                self.assertEqual(
                    sent["result"]["pull_request_fields"], candidate["pull_request_fields"]
                )
                self.assertEqual(
                    sent["result"]["excluded_pull_request_fields"],
                    [{"field": "本文", "reason": "手編集済み"}],
                )
                self.assertNotIn("hand edited body", json.dumps(sent["result"]))
                query = urlencode(
                    {"conversation_id": candidate["conversation_id"], "timeout": "0"}
                )
                waited = self.get_json(
                    f"/api/results/{candidate['id']}/wait?{query}"
                )
                self.assertEqual(waited["operation"], "update")
                self.assertEqual(waited["pull_request_id"], existing["id"])
                self.assertEqual(
                    waited["excluded_pull_request_fields"],
                    [{"field": "本文", "reason": "手編集済み"}],
                )
                self.assertNotIn("hand edited body", json.dumps(waited))
                updated = prepare.load_dummy_pull_requests(candidate_state_home)
                self.assertEqual(len(updated), 1)
                self.assertEqual(updated[0]["id"], existing["id"])
                self.assertEqual(updated[0]["head"], candidate["head"])
                self.assertEqual(updated[0]["pull_request"], candidate["pull_request"])
                self.assertEqual(
                    updated[0]["auto_values"], candidate["pull_request_auto_values"]
                )
                with closing(sqlite3.connect(self.server.app.receiver_db_path)) as connection:
                    receipt_payload = json.loads(
                        connection.execute(
                            "SELECT payload FROM receipts WHERE candidate_id = ? AND operation = 'pull_request'",
                            (candidate["id"],),
                        ).fetchone()[0]
                    )
                self.assertEqual(receipt_payload["title"], "feat: update publication candidate")
                self.assertNotIn("body", receipt_payload)

    def test_pr_edit_after_candidate_confirmation_stops_before_push(self):
        scratch = os.environ.get("BATS_TEST_TMPDIR", "/tmp/codex")
        with tempfile.TemporaryDirectory(prefix="publication-candidate.", dir=scratch) as candidate_dir:
            candidate_state_home = Path(candidate_dir)
            candidate = make_candidate("conversation-721-stale")
            existing = {
                "id": "dummy-existing-pr-2",
                "branch": candidate["branch"],
                "target": candidate["target"],
                "state": "open",
                "head": "d" * 40,
                "pull_request": {"title": "old auto title", "body": "old auto body"},
                "auto_values": {"title": "old auto title", "body": "old auto body"},
            }
            candidate.update(
                {
                    "requested_operation": "update",
                    "operation": "update",
                    "existing_pull_request": existing,
                    "pull_request": {"title": "new title", "body": "new body"},
                    "pull_request_fields": {
                        "title": {
                            "action": "send", "reason": "unchanged",
                            "description": "前回の自動設定値と一致するため更新",
                        },
                        "body": {
                            "action": "send", "reason": "unchanged",
                            "description": "前回の自動設定値と一致するため更新",
                        },
                    },
                    "pull_request_auto_values": {"title": "new title", "body": "new body"},
                }
            )
            candidate["id"] = prepare.candidate_id(candidate)
            prepare.initialize_dummy_pull_requests(candidate_state_home)
            with prepare.dummy_pull_request_transaction(candidate_state_home) as prs:
                prs.append({
                    **existing,
                    "pull_request": {"title": "old auto title", "body": "edited after confirmation"},
                })
            self.server.app.candidate_state_home = candidate_state_home
            approval = {
                "state": "confirmed",
                "expires_at": time.time() + 60,
                "registration_id": "registration-721",
                "confirmed_at": int(time.time()),
            }

            with patch.object(self.server.app, "assert_send_allowed", return_value=candidate):
                with self.assertRaises(service.HttpFailure):
                    self.server.app.send_candidate("request-721-stale", approval)

            with closing(sqlite3.connect(self.server.app.receiver_db_path)) as connection:
                operations = connection.execute(
                    "SELECT operation FROM receipts WHERE candidate_id = ?",
                    (candidate["id"],),
                ).fetchall()
            self.assertEqual(operations, [])
            self.assertEqual(
                prepare.load_dummy_pull_requests(candidate_state_home)[0]["pull_request"]["body"],
                "edited after confirmation",
            )

    def test_sender_restart_after_push_receipt_resumes_without_a_duplicate(self):
        scratch = os.environ.get("BATS_TEST_TMPDIR", "/tmp/codex")
        with tempfile.TemporaryDirectory(prefix="publication-candidate.", dir=scratch) as candidate_dir:
            candidate_state_home = Path(candidate_dir)
            candidate = make_candidate("conversation-722-push-restart")
            registration_check, candidate_refresh = self.configure_dynamic_candidate(
                candidate, candidate_state_home
            )
            self.server.app._test_exit_after_operation = "push"
            with registration_check, candidate_refresh:
                pc_key, public_blob, user_hash, key_name, authenticator = self.register_test_device()
                approval, _ = self.start_approval(pc_key, public_blob, user_hash, key_name)
                options = self.get_json(f"/api/approvals/{approval['request_id']}/options")
                sent = self.confirm_approval(approval, pc_key, authenticator, options)

            self.assertEqual(sent["state"], "sent")
            self.assertEqual(sent["result"]["push_count"], 1)
            self.assertEqual(sent["result"]["pull_request_count"], 1)
            for _ in range(2):
                result = self.get_json(f"/api/results/{candidate['id']}")
                self.assertEqual(result["state"], "sent")
                self.assertEqual(result["push_count"], 1)
                self.assertEqual(result["pull_request_count"], 1)
            with closing(sqlite3.connect(self.server.app.receiver_db_path)) as connection:
                received = connection.execute(
                    "SELECT operation, request_id FROM receipts WHERE candidate_id = ? ORDER BY operation",
                    (candidate["id"],),
                ).fetchall()
            self.assertEqual([row[0] for row in received], ["pull_request", "push"])
            self.assertEqual({row[1] for row in received}, {approval["request_id"]})

    def test_sender_restart_after_pull_request_receipt_returns_the_same_result(self):
        scratch = os.environ.get("BATS_TEST_TMPDIR", "/tmp/codex")
        with tempfile.TemporaryDirectory(prefix="publication-candidate.", dir=scratch) as candidate_dir:
            candidate_state_home = Path(candidate_dir)
            candidate = make_candidate("conversation-722-pr-restart")
            registration_check, candidate_refresh = self.configure_dynamic_candidate(
                candidate, candidate_state_home
            )
            self.server.app._test_exit_after_operation = "pull_request"
            with registration_check, candidate_refresh:
                pc_key, public_blob, user_hash, key_name, authenticator = self.register_test_device()
                approval, _ = self.start_approval(pc_key, public_blob, user_hash, key_name)
                options = self.get_json(f"/api/approvals/{approval['request_id']}/options")
                sent = self.confirm_approval(approval, pc_key, authenticator, options)

            self.assertEqual(sent["state"], "sent")
            for _ in range(2):
                result = self.get_json(f"/api/results/{candidate['id']}")
                self.assertEqual(result["state"], "sent")
                self.assertEqual(result["push_count"], 1)
                self.assertEqual(result["pull_request_count"], 1)
                self.assertTrue(result["pull_request_id"].startswith("dummy-pull_request-"))
            with closing(sqlite3.connect(self.server.app.receiver_db_path)) as connection:
                received = connection.execute(
                    "SELECT operation, request_id FROM receipts WHERE candidate_id = ? ORDER BY operation",
                    (candidate["id"],),
                ).fetchall()
            self.assertEqual([row[0] for row in received], ["pull_request", "push"])
            self.assertEqual({row[1] for row in received}, {approval["request_id"]})

    def test_confirmation_remains_valid_until_600_seconds_after_confirmation(self):
        scratch = os.environ.get("BATS_TEST_TMPDIR", "/tmp/codex")
        started_at = int(time.time())
        clock = [started_at]
        with tempfile.TemporaryDirectory(prefix="publication-candidate.", dir=scratch) as candidate_dir:
            candidate_state_home = Path(candidate_dir)
            candidate = make_candidate("conversation-723-deadline-before")
            registration_check, candidate_refresh = self.configure_dynamic_candidate(
                candidate, candidate_state_home
            )
            with patch.object(service.time, "time", side_effect=lambda: clock[0]):
                with registration_check, candidate_refresh:
                    pc_key, public_blob, user_hash, key_name, authenticator = self.register_test_device()
                    approval, _ = self.start_approval(pc_key, public_blob, user_hash, key_name)
                    options = self.get_json(f"/api/approvals/{approval['request_id']}/options")
                    clock[0] = started_at + 120
                    start_operation = self.server.app.start_send_operation

                    def expire_before_remaining_operation(request_id, current, operation):
                        start_operation(request_id, current, operation)
                        if operation == "push":
                            clock[0] = started_at + 120 + service.APPROVAL_TTL - 1

                    with patch.object(
                        self.server.app,
                        "start_send_operation",
                        side_effect=expire_before_remaining_operation,
                    ):
                        sent = self.confirm_approval(approval, pc_key, authenticator, options)

            self.assertEqual(sent["state"], "sent")
            self.assertEqual(sent["result"]["push_count"], 1)
            self.assertEqual(sent["result"]["pull_request_count"], 1)

    def test_expired_confirmation_reconfirms_only_the_unfinished_operation(self):
        scratch = os.environ.get("BATS_TEST_TMPDIR", "/tmp/codex")
        started_at = int(time.time())
        clock = [started_at]
        with tempfile.TemporaryDirectory(prefix="publication-candidate.", dir=scratch) as candidate_dir:
            candidate_state_home = Path(candidate_dir)
            candidate = make_candidate("conversation-723-deadline-exact")
            registration_check, candidate_refresh = self.configure_dynamic_candidate(
                candidate, candidate_state_home
            )
            with patch.object(service.time, "time", side_effect=lambda: clock[0]):
                with registration_check, candidate_refresh:
                    pc_key, public_blob, user_hash, key_name, authenticator = self.register_test_device()
                    approval, _ = self.start_approval(pc_key, public_blob, user_hash, key_name)
                    options = self.get_json(f"/api/approvals/{approval['request_id']}/options")
                    clock[0] = started_at + 120
                    challenged = self.post_json(
                        f"/api/approvals/{approval['request_id']}/complete",
                        authenticator.authenticate(options, self.base_url),
                    )
                    self.assertEqual(challenged["state"], "awaiting_windows_confirmation")
                    pending = self.get_json(f"/api/approvals/{approval['request_id']}")
                    signature = p1363_signature(pc_key, pending["signature_message"])
                    start_operation = self.server.app.start_send_operation

                    def expire_at_boundary(request_id, current, operation):
                        start_operation(request_id, current, operation)
                        if operation == "push":
                            clock[0] = started_at + 120 + service.APPROVAL_TTL

                    with patch.object(
                        self.server.app,
                        "start_send_operation",
                        side_effect=expire_at_boundary,
                    ):
                        self.post_expect_error(
                            f"/api/approvals/{approval['request_id']}/confirm",
                            {"signature": base64.b64encode(signature).decode()},
                            410,
                        )

                    partial = self.get_json(f"/api/results/{candidate['id']}")
                    self.assertEqual(partial["state"], "partial")
                    self.assertEqual((partial["push_count"], partial["pull_request_count"]), (1, 0))
                    self.assertEqual(
                        self.get_json(f"/api/candidates/{candidate['id']}")["remaining_operations"],
                        ["pull_request"],
                    )

                    renewed, _ = self.start_approval(pc_key, public_blob, user_hash, key_name)
                    options = self.get_json(f"/api/approvals/{renewed['request_id']}/options")
                    sent = self.confirm_approval(renewed, pc_key, authenticator, options)

            self.assertEqual(sent["state"], "sent")
            self.assertEqual((sent["result"]["push_count"], sent["result"]["pull_request_count"]), (1, 1))

    def test_restart_revocation_and_reregistration_resume_only_the_remaining_operation(self):
        scratch = os.environ.get("BATS_TEST_TMPDIR", "/tmp/codex")
        with tempfile.TemporaryDirectory(prefix="publication-candidate.", dir=scratch) as candidate_dir:
            candidate_state_home = Path(candidate_dir)
            candidate = make_candidate("conversation-723-restart-revocation")
            registration_check, candidate_refresh = self.configure_dynamic_candidate(
                candidate, candidate_state_home
            )
            with registration_check, candidate_refresh:
                pc_key, public_blob, user_hash, key_name, authenticator = self.register_test_device()
                approval, _ = self.start_approval(pc_key, public_blob, user_hash, key_name)
                self.interrupt_after_push(pc_key, authenticator, approval)
                self.assertEqual(
                    self.get_json(f"/api/results/{candidate['id']}")["state"], "partial"
                )

                pending, _ = self.start_approval(pc_key, public_blob, user_hash, key_name)
                with closing(self.server.app.connect()) as connection:
                    with connection:
                        connection.execute("DELETE FROM registration WHERE singleton = 1")
                self.get_expect_error(
                    f"/api/approvals/{pending['request_id']}/options", 403
                )
                self.assertEqual(
                    self.get_json(f"/api/approvals/{pending['request_id']}")["state"],
                    "rejected",
                )

                self.restart_service()
                self.assertEqual(
                    self.get_json(f"/api/results/{candidate['id']}")["state"], "partial"
                )
                self.assertEqual(
                    self.get_json(f"/api/candidates/{candidate['id']}")["remaining_operations"],
                    ["pull_request"],
                )
                self.post_expect_error(
                    "/api/approvals/start",
                    {
                        "candidate_id": candidate["id"],
                        "key_name": key_name,
                        "windows_user_hash": user_hash,
                        "windows_public_key_hash": hashlib.sha256(public_blob).hexdigest(),
                    },
                    403,
                )

                new_pc_key, new_public_blob, new_user_hash, new_key_name, new_authenticator = (
                    self.register_test_device(b"demo-windows-user-reregistered")
                )
                renewed, _ = self.start_approval(
                    new_pc_key, new_public_blob, new_user_hash, new_key_name
                )
                options = self.get_json(f"/api/approvals/{renewed['request_id']}/options")
                sent = self.confirm_approval(
                    renewed, new_pc_key, new_authenticator, options
                )

                self.assertEqual(sent["state"], "sent")
                self.assertEqual(
                    (sent["result"]["push_count"], sent["result"]["pull_request_count"]),
                    (1, 1),
                )
                with closing(sqlite3.connect(self.server.app.receiver_db_path)) as connection:
                    received = connection.execute(
                        "SELECT operation, request_id FROM receipts WHERE candidate_id = ? ORDER BY operation",
                        (candidate["id"],),
                    ).fetchall()
                self.assertEqual([row[0] for row in received], ["pull_request", "push"])
                self.assertEqual(received[0][1], renewed["request_id"])
                self.assertEqual(received[1][1], approval["request_id"])
                with closing(self.server.app.connect()) as connection:
                    record = connection.execute(
                        "SELECT * FROM publication_requests WHERE request_id = ?",
                        (approval["request_id"],),
                    ).fetchone()
                self.assertEqual(len(record), 5)
                self.assertNotIn(candidate["diff"], json.dumps(record))
                self.assertNotIn(candidate["pull_request"]["body"], json.dumps(record))

    def test_missing_receipt_after_restart_is_unknown_and_blocks_reauthorization(self):
        scratch = os.environ.get("BATS_TEST_TMPDIR", "/tmp/codex")
        with tempfile.TemporaryDirectory(prefix="publication-candidate.", dir=scratch) as candidate_dir:
            candidate_state_home = Path(candidate_dir)
            candidate = make_candidate("conversation-723-missing-receipt")
            registration_check, candidate_refresh = self.configure_dynamic_candidate(
                candidate, candidate_state_home
            )
            with registration_check, candidate_refresh:
                pc_key, public_blob, user_hash, key_name, authenticator = self.register_test_device()
                approval, _ = self.start_approval(pc_key, public_blob, user_hash, key_name)
                self.interrupt_after_push(pc_key, authenticator, approval)
                with closing(sqlite3.connect(self.server.app.receiver_db_path)) as connection:
                    with connection:
                        connection.execute(
                            "DELETE FROM receipts WHERE candidate_id = ? AND operation = 'push'",
                            (candidate["id"],),
                        )
                self.restart_service()

                self.assertEqual(
                    self.get_json(f"/api/results/{candidate['id']}")["state"], "unknown"
                )
                self.post_expect_error(
                    "/api/approvals/start",
                    {
                        "candidate_id": candidate["id"],
                        "key_name": key_name,
                        "windows_user_hash": user_hash,
                        "windows_public_key_hash": hashlib.sha256(public_blob).hexdigest(),
                    },
                    409,
                )
                with closing(sqlite3.connect(self.server.app.receiver_db_path)) as connection:
                    self.assertEqual(
                        connection.execute(
                            "SELECT operation FROM receipts WHERE candidate_id = ?",
                            (candidate["id"],),
                        ).fetchall(),
                        [],
                    )

    def test_mismatched_receipt_after_restart_is_unknown_and_blocks_reauthorization(self):
        scratch = os.environ.get("BATS_TEST_TMPDIR", "/tmp/codex")
        with tempfile.TemporaryDirectory(prefix="publication-candidate.", dir=scratch) as candidate_dir:
            candidate_state_home = Path(candidate_dir)
            candidate = make_candidate("conversation-723-mismatched-receipt")
            registration_check, candidate_refresh = self.configure_dynamic_candidate(
                candidate, candidate_state_home
            )
            with registration_check, candidate_refresh:
                pc_key, public_blob, user_hash, key_name, authenticator = self.register_test_device()
                approval, _ = self.start_approval(pc_key, public_blob, user_hash, key_name)
                self.interrupt_after_push(pc_key, authenticator, approval)
                with closing(sqlite3.connect(self.server.app.receiver_db_path)) as connection:
                    with connection:
                        connection.execute(
                            "UPDATE receipts SET payload = '{}' WHERE candidate_id = ? AND operation = 'push'",
                            (candidate["id"],),
                        )
                self.restart_service()

                self.assertEqual(
                    self.get_json(f"/api/results/{candidate['id']}")["state"], "unknown"
                )
                self.post_expect_error(
                    "/api/approvals/start",
                    {
                        "candidate_id": candidate["id"],
                        "key_name": key_name,
                        "windows_user_hash": user_hash,
                        "windows_public_key_hash": hashlib.sha256(public_blob).hexdigest(),
                    },
                    409,
                )
                with closing(sqlite3.connect(self.server.app.receiver_db_path)) as connection:
                    received = connection.execute(
                        "SELECT operation, payload FROM receipts WHERE candidate_id = ?",
                        (candidate["id"],),
                    ).fetchall()
                self.assertEqual(received, [("push", "{}")])

    def test_web_authn_confirmation_requires_a_final_windows_signature(self):
        scratch = os.environ.get("BATS_TEST_TMPDIR", "/tmp/codex")
        with tempfile.TemporaryDirectory(prefix="publication-candidate.", dir=scratch) as candidate_dir:
            candidate_state_home = Path(candidate_dir)
            candidate = make_candidate("conversation-723-final-signature")
            registration_check, candidate_refresh = self.configure_dynamic_candidate(
                candidate, candidate_state_home
            )
            with registration_check, candidate_refresh:
                pc_key, public_blob, user_hash, key_name, authenticator = self.register_test_device()
                approval, _ = self.start_approval(pc_key, public_blob, user_hash, key_name)
                options = self.get_json(f"/api/approvals/{approval['request_id']}/options")
                challenged = self.post_json(
                    f"/api/approvals/{approval['request_id']}/complete",
                    authenticator.authenticate(options, self.base_url),
                )
                self.assertEqual(challenged["state"], "awaiting_windows_confirmation")
                with closing(sqlite3.connect(self.server.app.receiver_db_path)) as connection:
                    self.assertEqual(
                        connection.execute(
                            "SELECT COUNT(*) FROM receipts WHERE candidate_id = ?",
                            (candidate["id"],),
                        ).fetchone()[0],
                        0,
                    )

                pending = self.get_json(f"/api/approvals/{approval['request_id']}")
                confirmation_message = pending["signature_message"]
                fields = confirmation_message.split("|")
                self.assertEqual(fields[0], "orca-approval-confirm-v1")
                self.assertEqual(fields[1:4], [approval["request_id"], candidate["id"], service.candidate_fingerprint(candidate)])
                self.assertEqual(int(fields[10]) - int(fields[9]), service.APPROVAL_TTL)
                self.post_expect_error(
                    f"/api/approvals/{approval['request_id']}/confirm",
                    {"signature": base64.b64encode(
                        p1363_signature(pc_key, confirmation_message + "x")
                    ).decode()},
                    403,
                )
                sent = self.post_json(
                    f"/api/approvals/{approval['request_id']}/confirm",
                    {"signature": base64.b64encode(
                        p1363_signature(pc_key, confirmation_message)
                    ).decode()},
                )

            self.assertEqual(sent["state"], "sent")
            self.assertEqual(sent["result"]["push_count"], 1)
            self.assertEqual(sent["result"]["pull_request_count"], 1)

    def test_same_conversation_wait_returns_cancelled_and_expired_states(self):
        scratch = os.environ.get("BATS_TEST_TMPDIR", "/tmp/codex")
        with tempfile.TemporaryDirectory(prefix="publication-candidate.", dir=scratch) as candidate_dir:
            candidate_state_home = Path(candidate_dir)
            candidate = make_candidate("conversation-720-cancel")
            registration_check, candidate_refresh = self.configure_dynamic_candidate(
                candidate, candidate_state_home
            )
            with registration_check, candidate_refresh:
                pc_key, public_blob, user_hash, key_name, _ = self.register_test_device()
                approval, _ = self.start_approval(pc_key, public_blob, user_hash, key_name)
                self.post_json(f"/api/approvals/{approval['request_id']}/cancel", {})
                query = urlencode(
                    {"conversation_id": candidate["conversation_id"], "timeout": "0"}
                )
                cancelled = self.get_json(f"/api/results/{candidate['id']}/wait?{query}")
                self.assertEqual(cancelled["state"], "cancelled")

                approval, _ = self.start_approval(pc_key, public_blob, user_hash, key_name)
                self.server.app.approvals[approval["request_id"]]["expires_at"] = (
                    time.time() - 1
                )
                expired = self.get_json(f"/api/results/{candidate['id']}/wait?{query}")
                self.assertEqual(expired["state"], "expired")


if __name__ == "__main__":
    unittest.main()
