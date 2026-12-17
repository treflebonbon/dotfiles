# /// script
# requires-python = ">=3.11"
# dependencies = ["fido2==2.3.0", "cryptography>=40,<50"]
# ///
"""WSL2 localhost service for candidate confirmation and dummy delivery."""

import base64
import hashlib
import json
import os
import re
import secrets
import shutil
import socket
import sqlite3
import subprocess
import sys
import threading
import time
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import prepare as publication_prepare
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from fido2.server import Fido2Server
from fido2.webauthn import (
    AttestedCredentialData,
    AuthenticationResponse,
    PublicKeyCredentialRpEntity,
    PublicKeyCredentialUserEntity,
    RegistrationResponse,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

CNG_BLOB_HEADER = b"ECS1\x20\x00\x00\x00"
KEY_NAME = "OrcaPublicationTest714717724"
REVOKED_REGISTRATION_PREFIX = "revoked:"
TEST_SESSION_ROOT = Path("/tmp/codex")
TEST_SESSION_NAME = re.compile(r"orca-publication-test\.[A-Za-z0-9]{6}\Z")
REGISTRATION_TTL = 180
APPROVAL_TTL = 600
MAX_BODY_BYTES = 1024 * 1024

CANDIDATE = {
    "id": "demo-0096",
    "destination": "ローカルのダミー受信先（GitHub への送信なし）",
    "repository": "treflebonbon/dotfiles",
    "branch": "feat/orca-publication-714",
    "target": "main",
    "head": "694b6ef76170866513d45def13ee3116180915a3",
    "history": [
        {
            "commit": "694b6ef76170866513d45def13ee3116180915a3",
            "title": "docs(adr): define publication safeguards and recovery limits for Orca",
            "diff": "ローカルでの本人確認に使う固定の表示用履歴です。",
        }
    ],
    "pull_request": {
        "title": "feat: confirm a fixed publication candidate with a passkey",
        "body": (
            "これは本人確認の表示確認に使う固定候補です。\n\n"
            "WSL2 サービスが登録済み Windows key とパスキーを検証します。"
            "この候補を GitHub や他の外部送信先へ送ることはありません。"
        ),
    },
}


class HttpFailure(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def candidate_fingerprint(candidate=None):
    return hashlib.sha256(canonical_candidate(candidate)).hexdigest()


def canonical_candidate(candidate=None):
    if candidate is None:
        candidate = CANDIDATE
    return publication_prepare.canonical_candidate(candidate)


def secure_state_dir(path):
    path = Path(path).expanduser()
    previous_umask = os.umask(0o077)
    try:
        path.mkdir(parents=True, mode=0o700, exist_ok=True)
    finally:
        os.umask(previous_umask)
    metadata = path.lstat()
    if (
        path.is_symlink()
        or not path.is_dir()
        or metadata.st_uid != os.getuid()
        or metadata.st_mode & 0o077
    ):
        raise ValueError("publication state directory must be private and user-owned")

    db_path = path / "publication.sqlite3"
    for database in (db_path, path / "dummy-receiver.sqlite3"):
        secure_database_file(database)
    return db_path


def secure_database_file(db_path):
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(db_path, flags, 0o600)
    except FileExistsError:
        metadata = db_path.lstat()
        if (
            db_path.is_symlink()
            or not db_path.is_file()
            or metadata.st_uid != os.getuid()
            or metadata.st_mode & 0o077
        ):
            raise ValueError("publication state file must be private and user-owned")
    else:
        os.close(descriptor)


def test_session_dir(path):
    path = Path(path)
    root = TEST_SESSION_ROOT
    try:
        root_info = root.lstat()
        path_info = path.lstat()
    except OSError as error:
        raise ValueError("専用試験 directory を確認できません") from error
    if (
        root.is_symlink()
        or not root.is_dir()
        or root_info.st_uid != os.getuid()
        or root_info.st_mode & 0o077
        or path.parent != root
        or not TEST_SESSION_NAME.fullmatch(path.name)
        or path.is_symlink()
        or not path.is_dir()
        or path_info.st_uid != os.getuid()
        or path_info.st_mode & 0o077
    ):
        raise ValueError("専用試験 directory は /tmp/codex の本人専用 directory に限定してください")
    allowed = {
        "publication.sqlite3",
        "publication.sqlite3-journal",
        "publication.sqlite3-shm",
        "publication.sqlite3-wal",
        "dummy-receiver.sqlite3",
        "dummy-receiver.sqlite3-journal",
        "dummy-receiver.sqlite3-shm",
        "dummy-receiver.sqlite3-wal",
    }
    for entry in path.iterdir():
        metadata = entry.lstat()
        if (
            entry.name not in allowed
            or entry.is_symlink()
            or not entry.is_file()
            or metadata.st_uid != os.getuid()
        ):
            raise ValueError("専用試験 directory に想定外の内容があります")
    return path


def windows_public_key(public_blob):
    if len(public_blob) != 72 or public_blob[:8] != CNG_BLOB_HEADER:
        raise ValueError("expected an ECDSA P-256 CNG public key")
    return ec.EllipticCurvePublicKey.from_encoded_point(
        ec.SECP256R1(), b"\x04" + public_blob[8:]
    )


def decode_base64(value, size=None):
    if not isinstance(value, str):
        raise ValueError("expected base64 text")
    decoded = base64.b64decode(value, validate=True)
    if size is not None and len(decoded) != size:
        raise ValueError("invalid base64 length")
    return decoded


def verify_windows_signature(public_blob, signature, message):
    if len(signature) != 64:
        raise ValueError("invalid Windows signature length")
    public_key = windows_public_key(public_blob)
    der = encode_dss_signature(
        int.from_bytes(signature[:32], "big"),
        int.from_bytes(signature[32:], "big"),
    )
    public_key.verify(der, message.encode("ascii"), ec.ECDSA(hashes.SHA256()))


class PublicationService:
    def __init__(
        self, db_path, origin, candidate_id=None, candidate_state_home=None,
        fixed_demo_test=False,
    ):
        if fixed_demo_test and candidate_id is not None:
            raise ValueError("the fixed demo preflight cannot be used for a dynamic candidate")
        self.db_path = db_path
        self.origin = origin
        self.candidate_id = candidate_id
        self.fixed_demo_test = fixed_demo_test
        self.preflight_code = None
        self.preflight_seen = False
        self.candidate_state_home = (
            Path(candidate_state_home)
            if candidate_state_home is not None
            else publication_prepare.state_home()
        )
        self.receiver_db_path = Path(db_path).with_name("dummy-receiver.sqlite3")
        self.lock = threading.RLock()
        self.registrations = {}
        self.approvals = {}
        self.client_running = False
        self.client_state = "not_opened"
        self.changed = threading.Condition(self.lock)
        with closing(self.connect()) as connection:
            with connection:
                connection.execute("PRAGMA journal_mode=DELETE")
                connection.execute(
                    """CREATE TABLE IF NOT EXISTS registration (
                        singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
                        registration_id TEXT NOT NULL UNIQUE,
                        key_name TEXT NOT NULL,
                        windows_user_hash TEXT NOT NULL,
                        windows_public_key BLOB NOT NULL,
                        credential_data BLOB NOT NULL
                    )"""
                )
                connection.execute(
                    """CREATE TABLE IF NOT EXISTS send_progress (
                        request_id TEXT NOT NULL,
                        candidate_id TEXT NOT NULL,
                        operation TEXT NOT NULL CHECK (operation IN ('push', 'pull_request')),
                        fingerprint TEXT NOT NULL,
                        status TEXT NOT NULL CHECK (status IN ('started', 'accepted')),
                        PRIMARY KEY (request_id, operation)
                    )"""
                )
                connection.execute(
                    """CREATE TABLE IF NOT EXISTS publication_requests (
                        request_id TEXT PRIMARY KEY,
                        candidate_id TEXT NOT NULL,
                        registration_id TEXT NOT NULL,
                        confirmed_at INTEGER NOT NULL,
                        expires_at INTEGER NOT NULL
                    )"""
                )
        with closing(sqlite3.connect(self.receiver_db_path, timeout=5)) as connection:
            with connection:
                connection.execute(
                    """CREATE TABLE IF NOT EXISTS receipts (
                        candidate_id TEXT NOT NULL,
                        operation TEXT NOT NULL,
                        request_id TEXT NOT NULL,
                        receipt_id TEXT NOT NULL UNIQUE,
                        payload TEXT NOT NULL,
                        received_at INTEGER NOT NULL,
                        PRIMARY KEY (candidate_id, operation)
                    )"""
                )

    def connect(self):
        return sqlite3.connect(self.db_path, timeout=5)

    def fido_server(self):
        server = Fido2Server(
            PublicKeyCredentialRpEntity(id="localhost", name="Orca Publication Demo"),
            verify_origin=lambda origin: origin == self.origin,
            verify_top_origin=lambda origin, top_origin: top_origin is None
            or origin == top_origin,
        )
        server.timeout = 120000
        return server

    def registration(self):
        with closing(self.connect()) as connection:
            with connection:
                row = connection.execute(
                    """SELECT registration_id, key_name, windows_user_hash,
                              windows_public_key, credential_data
                       FROM registration WHERE singleton = 1"""
                ).fetchone()
        if row is None or row[0].startswith(REVOKED_REGISTRATION_PREFIX):
            return None
        return {
            "registration_id": row[0],
            "key_name": row[1],
            "windows_user_hash": row[2],
            "windows_public_key": bytes(row[3]),
            "credential": AttestedCredentialData(bytes(row[4])),
        }

    def registration_matches_approval(self, approval):
        registration = self.registration()
        return (
            registration is not None
            and registration["registration_id"] == approval["registration_id"]
            and registration["windows_user_hash"] == approval["windows_user_hash"]
            and registration["windows_public_key"] == approval["windows_public_key"]
        )

    def registration_status(self):
        registration = self.registration()
        if registration is None:
            return {"registered": False}
        return {
            "registered": True,
            "registration_id": registration["registration_id"],
            "windows_user_hash": registration["windows_user_hash"],
            "windows_public_key_hash": hashlib.sha256(
                registration["windows_public_key"]
            ).hexdigest(),
        }

    def preflight_start(self):
        if not self.fixed_demo_test:
            raise HttpFailure(404, "not found")
        alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
        with self.lock:
            self.preflight_code = "".join(secrets.choice(alphabet) for _ in range(6))
            self.preflight_seen = False
            return {"code": self.preflight_code}

    def preflight_status(self):
        if not self.fixed_demo_test or self.preflight_code is None:
            raise HttpFailure(404, "not found")
        with self.lock:
            return {"seen": self.preflight_seen, "code": self.preflight_code}

    def preflight_page(self):
        if not self.fixed_demo_test or self.preflight_code is None:
            raise HttpFailure(404, "not found")
        with self.lock:
            self.preflight_seen = True
            code = self.preflight_code
        return f"""<!doctype html><html lang="ja"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Orca 接続確認</title><main><h1>WSL2 確認サービスへの接続を確認しました</h1>
<p>照合コード: <strong>{code}</strong></p>
<p>接続確認だけです。認証・署名・候補表示・送信は始まりません。</p>
<p>このコードが Windows アプリと一致することを確認し、アプリへ戻ってください。</p>
</main></html>"""

    def registration_generation(self, connection=None):
        if connection is not None:
            return connection.execute("PRAGMA user_version").fetchone()[0]
        with closing(self.connect()) as connection:
            return self.registration_generation(connection)

    @staticmethod
    def registration_revoke_message(registration_id, windows_user_hash, public_key_hash):
        return (
            f"orca-registration-revoke-v1|{registration_id}|"
            f"{windows_user_hash}|{public_key_hash}"
        )

    def candidate(self, candidate_id=None):
        candidate_id = self.candidate_id if candidate_id is None else candidate_id
        if self.candidate_id is None:
            if candidate_id in (None, CANDIDATE["id"]):
                return CANDIDATE
            raise HttpFailure(404, "candidate not found")
        try:
            candidate = publication_prepare.load_candidate(
                candidate_id, self.candidate_state_home
            )
        except (OSError, publication_prepare.PreparationError):
            raise HttpFailure(404, "candidate not found") from None
        if candidate is None:
            raise HttpFailure(404, "candidate not found")
        return candidate

    def current_candidate(self, candidate_id=None):
        candidate = self.candidate(candidate_id)
        if self.candidate_id is None:
            return candidate
        try:
            registration = publication_prepare.load_registration(
                self.candidate_state_home
            )
            if registration is None:
                raise HttpFailure(409, "worktree registration is missing")
            current = publication_prepare.prepare_for_conversation(
                {
                    "cwd": registration["root"],
                    "session_id": candidate["conversation_id"],
                },
                registration,
                self.candidate_state_home,
                candidate["requested_operation"],
            )
        except HttpFailure:
            raise
        except (OSError, KeyError, ValueError, publication_prepare.PreparationError):
            raise HttpFailure(409, "current candidate could not be verified") from None
        if current["id"] != candidate["id"]:
            raise HttpFailure(409, "candidate changed; prepare a new candidate")
        return current

    def candidate_result(self, candidate_id=None):
        candidate = self.candidate(candidate_id)
        with closing(
            sqlite3.connect(
                f"{self.receiver_db_path.as_uri()}?mode=ro", uri=True, timeout=5
            )
        ) as connection:
            rows = connection.execute(
                """SELECT operation, receipt_id, payload
                   FROM receipts WHERE candidate_id = ? ORDER BY operation""",
                (candidate["id"],),
            ).fetchall()
        try:
            receipts = self.reconciled_candidate_receipts(candidate)
            unknown = False
        except HttpFailure:
            receipts = set()
            unknown = True
        payloads = {}
        for operation, _receipt_id, encoded in rows:
            try:
                payloads[operation] = json.loads(encoded)
            except (TypeError, ValueError):
                unknown = True
        receipt_ids = {row[0]: row[1] for row in rows}
        fields = (
            candidate.get("pull_request_fields", {})
            if unknown
            else payloads.get("pull_request", {}).get(
                "pull_request_fields", candidate.get("pull_request_fields", {})
            )
        )
        excluded_fields = [
            {
                "field": "タイトル" if name == "title" else "本文",
                "reason": "手編集済み" if value["reason"] == "manually_edited" else "前回値不明",
            }
            for name, value in fields.items()
            if value.get("action") == "keep"
        ]
        if unknown:
            state = "unknown"
            receipts = set()
        elif receipts == {"push", "pull_request"}:
            state = "sent"
        elif receipts:
            state = "partial"
        else:
            state = self.client_state
            with self.lock:
                candidate_approvals = [
                    approval
                    for approval in self.approvals.values()
                    if approval["candidate_id"] == candidate["id"]
                ]
                if candidate_approvals:
                    latest = candidate_approvals[-1]
                    latest_state = latest["state"]
                    if (
                        latest_state in (
                            "awaiting_pc_proof",
                            "awaiting_passkey",
                            "awaiting_windows_confirmation",
                            "confirmed",
                        )
                        and time.time() >= latest["expires_at"]
                    ):
                        latest_state = "expired"
                    state = {
                        "awaiting_pc_proof": "awaiting_windows_proof",
                        "awaiting_passkey": "awaiting_passkey",
                        "awaiting_windows_confirmation": "awaiting_windows_confirmation",
                        "confirmed": "confirmed",
                        "cancelled": "cancelled",
                        "expired": "expired",
                        "rejected": "failed",
                        "failed": "failed",
                    }.get(latest_state, state)
        return {
            "state": state,
            "candidate_id": candidate["id"],
            "conversation_id": candidate.get("conversation_id"),
            "destination": candidate["destination"],
            "push_count": int("push" in receipts),
            "pull_request_count": int("pull_request" in receipts),
            "pull_request_id": (
                payloads.get("pull_request", {}).get(
                    "pull_request_id", receipt_ids.get("pull_request")
                )
                if not unknown
                else None
            ),
            "requested_operation": candidate.get(
                "requested_operation", candidate.get("operation", "create")
            ),
            "operation": candidate.get("operation", "create"),
            "pull_request_fields": fields,
            "excluded_pull_request_fields": excluded_fields,
        }

    def wait_for_result(self, candidate_id, conversation_id, timeout):
        candidate = self.candidate(candidate_id)
        if conversation_id != candidate["conversation_id"]:
            raise HttpFailure(404, "result not found")
        deadline = time.monotonic() + timeout
        with self.changed:
            while True:
                result = self.candidate_result(candidate_id)
                if result["state"] in (
                    "sent",
                    "partial",
                    "unknown",
                    "cancelled",
                    "expired",
                    "failed",
                ):
                    return result
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return {**result, "state": "pending"}
                self.changed.wait(remaining)

    def open_candidate(self, candidate_id):
        candidate = self.current_candidate(candidate_id)
        with self.changed:
            if self.client_running:
                raise HttpFailure(409, "candidate confirmation is already open")
            result = self.candidate_result(candidate["id"])
            if result["state"] in ("sent", "unknown") or (
                self.candidate_has_send_progress(candidate["id"])
                and result["state"] != "partial"
            ):
                raise HttpFailure(409, "candidate was already sent")
            self.client_running = True
            self.client_state = "awaiting_confirmation"
            self.changed.notify_all()

        def run_client():
            try:
                launch_windows_app(self.origin, candidate["id"])
            except (OSError, subprocess.SubprocessError, RuntimeError):
                with self.changed:
                    if self.client_state == "awaiting_confirmation":
                        self.client_state = "failed"
                    self.client_running = False
                    self.changed.notify_all()
                return
            with self.changed:
                if self.client_state == "awaiting_confirmation":
                    self.client_state = "cancelled"
                self.client_running = False
                self.changed.notify_all()

        threading.Thread(target=run_client, daemon=True).start()
        return {"state": "opened", "candidate_id": candidate["id"]}

    def get(self, path):
        if path == "/api/preflight/status":
            return self.preflight_status()
        match = re.fullmatch(r"/api/candidates/([0-9a-f]{64})", path)
        if match or (self.candidate_id is None and path == f"/api/candidates/{CANDIDATE['id']}"):
            candidate = self.current_candidate(match[1] if match else None)
            return {
                "candidate": candidate,
                "canonical_candidate": canonical_candidate(candidate).decode("utf-8"),
                "fingerprint": candidate_fingerprint(candidate),
                "remaining_operations": self.remaining_operations(candidate),
            }
        match = re.fullmatch(r"/api/results/([0-9a-f]{64})", path)
        if match or (self.candidate_id is None and path == f"/api/results/{CANDIDATE['id']}"):
            return self.candidate_result(match[1] if match else None)
        if path == "/api/registration/status":
            return self.registration_status()
        match = re.fullmatch(r"/api/registration/([A-Za-z0-9_-]{16,64})", path)
        if match:
            attempt = self.registrations.get(match[1])
            if attempt is None:
                raise HttpFailure(404, "registration request not found")
            return {"state": attempt["state"]}
        match = re.fullmatch(r"/api/registration/([A-Za-z0-9_-]{16,64})/options", path)
        if match:
            return self.registration_options(match[1])
        match = re.fullmatch(r"/api/approvals/([A-Za-z0-9_-]{16,64})", path)
        if match:
            return self.approval_status(match[1])
        match = re.fullmatch(r"/api/approvals/([A-Za-z0-9_-]{16,64})/options", path)
        if match:
            return self.approval_options(match[1])
        raise HttpFailure(404, "not found")

    def post(self, path, data):
        if not isinstance(data, dict):
            raise HttpFailure(400, "JSON object required")
        if path == "/api/preflight/start":
            if data:
                raise HttpFailure(400, "preflight request rejected")
            return self.preflight_start()
        if path == "/api/registration/start":
            return self.registration_start(data)
        if path == "/api/registration/revoke":
            return self.registration_revoke(data)
        match = re.fullmatch(r"/api/registration/([A-Za-z0-9_-]{16,64})/proof", path)
        if match:
            return self.registration_proof(match[1], data)
        match = re.fullmatch(r"/api/registration/([A-Za-z0-9_-]{16,64})/complete", path)
        if match:
            return self.registration_complete(match[1], data)
        match = re.fullmatch(r"/api/registration/([A-Za-z0-9_-]{16,64})/cancel", path)
        if match:
            return self.registration_cancel(match[1])
        if path == "/api/approvals/start":
            return self.approval_start(data)
        match = re.fullmatch(r"/api/approvals/([A-Za-z0-9_-]{16,64})/proof", path)
        if match:
            return self.approval_proof(match[1], data)
        match = re.fullmatch(r"/api/approvals/([A-Za-z0-9_-]{16,64})/complete", path)
        if match:
            return self.approval_complete(match[1], data)
        match = re.fullmatch(r"/api/approvals/([A-Za-z0-9_-]{16,64})/confirm", path)
        if match:
            return self.approval_confirm(match[1], data)
        match = re.fullmatch(r"/api/approvals/([A-Za-z0-9_-]{16,64})/cancel", path)
        if match:
            return self.approval_cancel(match[1])
        raise HttpFailure(404, "not found")

    def registration_start(self, data):
        if set(data) != {"key_name", "windows_user_hash", "windows_public_key"}:
            raise HttpFailure(400, "invalid registration fields")
        if data["key_name"] != KEY_NAME or not re.fullmatch(
            r"[0-9a-f]{64}", data["windows_user_hash"]
        ):
            raise HttpFailure(400, "invalid Windows registration")
        try:
            public_blob = decode_base64(data["windows_public_key"], 72)
            windows_public_key(public_blob)
        except (TypeError, ValueError):
            raise HttpFailure(400, "invalid Windows public key") from None
        if self.registration() is not None:
            raise HttpFailure(409, "a Windows registration already exists")

        attempt_id = secrets.token_urlsafe(24)
        generation = self.registration_generation()
        issued_at = int(time.time())
        expires_at = issued_at + REGISTRATION_TTL
        public_key_hash = hashlib.sha256(public_blob).hexdigest()
        nonce = secrets.token_hex(32)
        message = (
            f"orca-register-v1|{attempt_id}|{KEY_NAME}|{data['windows_user_hash']}|"
            f"{public_key_hash}|{issued_at}|{expires_at}|{nonce}"
        )
        with self.lock:
            self.registrations[attempt_id] = {
                "state": "awaiting_pc_proof",
                "key_name": KEY_NAME,
                "windows_user_hash": data["windows_user_hash"],
                "windows_public_key": public_blob,
                "signature_message": message,
                "expires_at": expires_at,
                "generation": generation,
            }
        return {"attempt_id": attempt_id, "signature_message": message}

    def registration_revoke(self, data):
        expected = {
            "registration_id",
            "windows_user_hash",
            "windows_public_key_hash",
            "signature",
        }
        if (
            set(data) != expected
            or not isinstance(data["registration_id"], str)
            or not re.fullmatch(r"[A-Za-z0-9_-]{16,64}", data["registration_id"])
            or not isinstance(data["windows_user_hash"], str)
            or not re.fullmatch(r"[0-9a-f]{64}", data["windows_user_hash"])
            or not isinstance(data["windows_public_key_hash"], str)
            or not re.fullmatch(r"[0-9a-f]{64}", data["windows_public_key_hash"])
        ):
            raise HttpFailure(400, "invalid registration revocation")

        registration_id = data["registration_id"]
        with self.lock, closing(self.connect()) as connection:
            try:
                connection.execute("BEGIN IMMEDIATE")
                row = connection.execute(
                    """SELECT registration_id, windows_user_hash, windows_public_key
                       FROM registration WHERE singleton = 1"""
                ).fetchone()
                if row is None or row[0] != registration_id:
                    raise HttpFailure(409, "Windows registration changed")
                public_key = bytes(row[2])
                public_key_hash = hashlib.sha256(public_key).hexdigest()
                if (
                    row[1] != data["windows_user_hash"]
                    or public_key_hash != data["windows_public_key_hash"]
                ):
                    raise HttpFailure(403, "Windows registration does not match")
                message = self.registration_revoke_message(
                    registration_id, row[1], public_key_hash
                )
                try:
                    verify_windows_signature(
                        public_key, decode_base64(data["signature"], 64), message
                    )
                except (InvalidSignature, TypeError, ValueError):
                    raise HttpFailure(403, "Windows registration proof rejected") from None
                generation = self.registration_generation(connection)
                if type(generation) is not int or not 0 <= generation < 0xFFFFFFFF:
                    raise HttpFailure(503, "registration generation is unavailable")
                connection.execute(f"PRAGMA user_version = {generation + 1}")
                connection.execute(
                    """UPDATE registration
                       SET registration_id = ?, credential_data = ?
                       WHERE singleton = 1 AND registration_id = ?""",
                    (
                        REVOKED_REGISTRATION_PREFIX + registration_id,
                        b"",
                        registration_id,
                    ),
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise

            for approval in self.approvals.values():
                if (
                    approval["registration_id"] == registration_id
                    and approval["state"]
                    not in ("sent", "partial", "failed", "expired", "cancelled", "rejected")
                ):
                    approval["state"] = "rejected"
                    approval["options"] = None
                    approval["fido_state"] = None
                    approval["confirmation_message"] = None
            for attempt in self.registrations.values():
                if attempt.get("generation", generation) < generation and attempt["state"] in (
                    "awaiting_pc_proof",
                    "awaiting_passkey",
                ):
                    attempt["state"] = "cancelled"
                    attempt["options"] = None
                    attempt["fido_state"] = None
            self.changed.notify_all()
        return {"registered": False}

    def registration_proof(self, attempt_id, data):
        if set(data) != {"signature"}:
            raise HttpFailure(400, "invalid registration proof fields")
        with self.lock:
            attempt = self.registrations.get(attempt_id)
            if attempt is None or attempt["state"] != "awaiting_pc_proof":
                raise HttpFailure(409, "registration request is not pending")
            if time.time() >= attempt["expires_at"]:
                attempt["state"] = "expired"
                raise HttpFailure(410, "registration request expired")
            if self.registration_generation() != attempt["generation"]:
                attempt["state"] = "cancelled"
                attempt["options"] = None
                attempt["fido_state"] = None
                raise HttpFailure(409, "registration request was invalidated")
            try:
                verify_windows_signature(
                    attempt["windows_public_key"],
                    decode_base64(data["signature"], 64),
                    attempt["signature_message"],
                )
            except (InvalidSignature, TypeError, ValueError):
                attempt["state"] = "rejected"
                raise HttpFailure(403, "Windows key proof rejected") from None

            verifier = self.fido_server()
            options, state = verifier.register_begin(
                PublicKeyCredentialUserEntity(
                    id=bytes.fromhex(attempt["windows_user_hash"]),
                    name="registered-windows-user",
                    display_name="登録済み Windows 利用者",
                ),
                resident_key_requirement=ResidentKeyRequirement.REQUIRED,
                user_verification=UserVerificationRequirement.REQUIRED,
            )
            attempt.update(
                state="awaiting_passkey",
                verifier=verifier,
                fido_state=state,
                options=dict(options),
            )
        return {"registration_url": f"/register/{attempt_id}"}

    def registration_options(self, attempt_id):
        with self.lock:
            attempt = self.registrations.get(attempt_id)
            if attempt is None or attempt["state"] != "awaiting_passkey":
                raise HttpFailure(409, "registration is not waiting for a passkey")
            if time.time() >= attempt["expires_at"]:
                attempt["state"] = "expired"
                raise HttpFailure(410, "registration request expired")
            if self.registration_generation() != attempt["generation"]:
                attempt["state"] = "cancelled"
                attempt["options"] = None
                attempt["fido_state"] = None
                raise HttpFailure(409, "registration request was invalidated")
            return attempt["options"]

    def registration_complete(self, attempt_id, data):
        with self.lock:
            attempt = self.registrations.get(attempt_id)
            if attempt is None or attempt["state"] != "awaiting_passkey":
                raise HttpFailure(409, "registration is not waiting for a passkey")
            if time.time() >= attempt["expires_at"]:
                attempt["state"] = "expired"
                raise HttpFailure(410, "registration request expired")
            if self.registration_generation() != attempt["generation"]:
                attempt["state"] = "cancelled"
                attempt["options"] = None
                attempt["fido_state"] = None
                raise HttpFailure(409, "registration request was invalidated")
            try:
                response = RegistrationResponse.from_dict(data)
                result = attempt["verifier"].register_complete(
                    attempt["fido_state"], response
                )
                credential = result.credential_data
                if credential is None or not result.is_user_verified:
                    raise ValueError("passkey registration requires UV")
            except (ValueError, TypeError, KeyError, InvalidSignature):
                attempt["state"] = "rejected"
                raise HttpFailure(400, "passkey registration rejected") from None

            registration_id = secrets.token_urlsafe(24)
            try:
                with closing(self.connect()) as connection:
                    with connection:
                        connection.execute("BEGIN IMMEDIATE")
                        if self.registration_generation(connection) != attempt["generation"]:
                            attempt["state"] = "cancelled"
                            attempt["options"] = None
                            attempt["fido_state"] = None
                            raise HttpFailure(409, "registration request was invalidated")
                        existing = connection.execute(
                            "SELECT registration_id FROM registration WHERE singleton = 1"
                        ).fetchone()
                        if existing and not existing[0].startswith(REVOKED_REGISTRATION_PREFIX):
                            raise HttpFailure(409, "a Windows registration already exists")
                        if existing:
                            connection.execute(
                                """UPDATE registration SET
                                   registration_id = ?, key_name = ?, windows_user_hash = ?,
                                   windows_public_key = ?, credential_data = ?
                                   WHERE singleton = 1""",
                                (
                                    registration_id,
                                    attempt["key_name"],
                                    attempt["windows_user_hash"],
                                    attempt["windows_public_key"],
                                    bytes(credential),
                                ),
                            )
                        else:
                            connection.execute(
                                """INSERT INTO registration
                                   (singleton, registration_id, key_name, windows_user_hash,
                                    windows_public_key, credential_data)
                                   VALUES (1, ?, ?, ?, ?, ?)""",
                                (
                                    registration_id,
                                    attempt["key_name"],
                                    attempt["windows_user_hash"],
                                    attempt["windows_public_key"],
                                    bytes(credential),
                                ),
                            )
            except sqlite3.Error:
                attempt["state"] = "rejected"
                raise HttpFailure(500, "registration could not be stored") from None
            for approval in self.approvals.values():
                if approval["registration_id"] != registration_id and approval["state"] not in (
                    "sent",
                    "partial",
                    "failed",
                    "expired",
                    "cancelled",
                    "rejected",
                ):
                    approval["state"] = "rejected"
                    approval["options"] = None
                    approval["fido_state"] = None
                    approval["confirmation_message"] = None
            attempt["state"] = "registered"
            return {
                "state": "registered",
                "registration_id": registration_id,
                "windows_public_key_hash": hashlib.sha256(
                    attempt["windows_public_key"]
                ).hexdigest(),
            }

    def registration_cancel(self, attempt_id):
        with self.lock:
            attempt = self.registrations.get(attempt_id)
            if attempt is None or attempt["state"] not in (
                "awaiting_pc_proof",
                "awaiting_passkey",
            ):
                raise HttpFailure(409, "registration cannot be cancelled")
            attempt["state"] = "cancelled"
            return {"state": "cancelled"}

    def approval_start(self, data):
        expected = {
            "candidate_id",
            "key_name",
            "windows_user_hash",
            "windows_public_key_hash",
        }
        valid_candidate_id = (
            data.get("candidate_id") == CANDIDATE["id"]
            if self.candidate_id is None
            else isinstance(data.get("candidate_id"), str)
            and re.fullmatch(r"[0-9a-f]{64}", data["candidate_id"]) is not None
        )
        if set(data) != expected or not valid_candidate_id:
            raise HttpFailure(400, "invalid candidate request")
        if not re.fullmatch(r"[0-9a-f]{64}", data["windows_user_hash"]):
            raise HttpFailure(400, "invalid Windows identity")
        candidate = self.current_candidate(data["candidate_id"])
        result = self.candidate_result(candidate["id"])
        if result["state"] in ("sent", "unknown") or (
            self.candidate_has_send_progress(candidate["id"])
            and result["state"] != "partial"
        ):
            raise HttpFailure(409, "candidate was already sent")
        registration = self.registration()
        if (
            registration is None
            or data["key_name"] != registration["key_name"]
            or data["windows_user_hash"] != registration["windows_user_hash"]
            or data["windows_public_key_hash"]
            != hashlib.sha256(registration["windows_public_key"]).hexdigest()
        ):
            raise HttpFailure(403, "Windows registration does not match")

        request_id = secrets.token_urlsafe(24)
        issued_at = int(time.time())
        expires_at = issued_at + APPROVAL_TTL
        fingerprint = candidate_fingerprint(candidate)
        verifier = self.fido_server()
        options, fido_state = verifier.authenticate_begin(
            [registration["credential"]],
            user_verification=UserVerificationRequirement.REQUIRED,
            challenge=secrets.token_bytes(32),
        )
        challenge = fido_state["challenge"]
        pc_id = hashlib.sha256(registration["windows_public_key"]).hexdigest()
        nonce = secrets.token_hex(32)
        conversation_id = candidate.get("conversation_id", "demo-chat-0096")
        worktree_id = candidate.get("worktree_id", "demo-task-0096")
        message = (
            f"orca-approval-v1|{request_id}|{candidate['id']}|{fingerprint}|"
            f"{registration['registration_id']}|{registration['windows_user_hash']}|"
            f"{pc_id}|{conversation_id}|{worktree_id}|"
            f"{issued_at}|{expires_at}|"
            f"{challenge}|{nonce}"
        )
        with self.lock:
            self.approvals[request_id] = {
                "candidate_id": candidate["id"],
                "state": "awaiting_pc_proof",
                "registration_id": registration["registration_id"],
                "windows_user_hash": registration["windows_user_hash"],
                "windows_public_key": registration["windows_public_key"],
                "credential": registration["credential"],
                "signature_message": message,
                "windows_signature": None,
                "fingerprint": fingerprint,
                "issued_at": issued_at,
                "expires_at": expires_at,
                "challenge": challenge,
                "nonce": nonce,
                "verifier": verifier,
                "fido_state": fido_state,
                "options": dict(options),
            }
            self.changed.notify_all()
        return {
            "request_id": request_id,
            "signature_message": message,
            "candidate_fingerprint": fingerprint,
            "expires_at": expires_at,
        }

    def approval_proof(self, request_id, data):
        if set(data) != {"signature"}:
            raise HttpFailure(400, "invalid Windows proof fields")
        with self.lock:
            approval = self.approvals.get(request_id)
            if approval is None or approval["state"] != "awaiting_pc_proof":
                raise HttpFailure(409, "approval is not waiting for a Windows key")
            if time.time() >= approval["expires_at"]:
                approval["state"] = "expired"
                raise HttpFailure(410, "approval expired")
            try:
                candidate = self.current_candidate(approval["candidate_id"])
            except HttpFailure:
                approval["state"] = "rejected"
                raise
            if (
                not self.registration_matches_approval(approval)
                or candidate_fingerprint(candidate) != approval["fingerprint"]
            ):
                approval["state"] = "rejected"
                raise HttpFailure(403, "approval registration or candidate changed")
            try:
                signature = decode_base64(data["signature"], 64)
                verify_windows_signature(
                    approval["windows_public_key"],
                    signature,
                    approval["signature_message"],
                )
            except (InvalidSignature, TypeError, ValueError):
                approval["state"] = "rejected"
                raise HttpFailure(403, "Windows key proof rejected") from None
            approval["windows_signature"] = signature
            approval["state"] = "awaiting_passkey"
            self.changed.notify_all()
        return {"authorization_url": f"/authorize/{request_id}"}

    def approval_options(self, request_id):
        with self.lock:
            approval = self.approvals.get(request_id)
            if approval is None or approval["state"] != "awaiting_passkey":
                raise HttpFailure(409, "approval is not waiting for a passkey")
            if time.time() >= approval["expires_at"]:
                approval["state"] = "expired"
                raise HttpFailure(410, "approval expired")
            if not self.registration_matches_approval(approval):
                approval["state"] = "rejected"
                approval["options"] = None
                approval["fido_state"] = None
                raise HttpFailure(403, "approval registration changed")
            return approval["options"]

    def approval_complete(self, request_id, data):
        with self.lock:
            approval = self.approvals.get(request_id)
            if approval is None or approval["state"] != "awaiting_passkey":
                raise HttpFailure(409, "approval is not waiting for a passkey")
            if time.time() >= approval["expires_at"]:
                approval["state"] = "expired"
                raise HttpFailure(410, "approval expired")
            try:
                candidate = self.current_candidate(approval["candidate_id"])
            except HttpFailure:
                approval["state"] = "rejected"
                raise
            if (
                not self.registration_matches_approval(approval)
                or candidate_fingerprint(candidate) != approval["fingerprint"]
            ):
                approval["state"] = "rejected"
                raise HttpFailure(403, "approval registration or candidate changed")
            try:
                verify_windows_signature(
                    approval["windows_public_key"],
                    approval["windows_signature"],
                    approval["signature_message"],
                )
                response = AuthenticationResponse.from_dict(data)
                credential = approval["verifier"].authenticate_complete(
                    approval["fido_state"], [approval["credential"]], response
                )
                if bytes(credential) != bytes(approval["credential"]):
                    raise ValueError("credential changed")
            except (InvalidSignature, TypeError, ValueError, KeyError):
                approval["state"] = "rejected"
                raise HttpFailure(403, "Windows or passkey verification rejected") from None
            approval["confirmed_at"] = int(time.time())
            approval["expires_at"] = approval["confirmed_at"] + APPROVAL_TTL
            pc_id = hashlib.sha256(approval["windows_public_key"]).hexdigest()
            approval["confirmation_message"] = (
                f"orca-approval-confirm-v1|{request_id}|{candidate['id']}|"
                f"{approval['fingerprint']}|{approval['registration_id']}|"
                f"{approval['windows_user_hash']}|{pc_id}|"
                f"{candidate.get('conversation_id', 'demo-chat-0096')}|"
                f"{candidate.get('worktree_id', 'demo-task-0096')}|"
                f"{approval['confirmed_at']}|{approval['expires_at']}|"
                f"{approval['challenge']}|{approval['nonce']}"
            )
            approval["windows_signature"] = None
            approval["options"] = None
            approval["fido_state"] = None
            approval["verifier"] = None
            approval["state"] = "awaiting_windows_confirmation"
            self.changed.notify_all()
            return {"state": "awaiting_windows_confirmation", "request_id": request_id}

    def approval_confirm(self, request_id, data):
        if set(data) != {"signature"}:
            raise HttpFailure(400, "invalid Windows confirmation fields")
        with self.lock:
            approval = self.approvals.get(request_id)
            if approval is None or approval["state"] != "awaiting_windows_confirmation":
                raise HttpFailure(409, "approval is not waiting for Windows confirmation")
            if time.time() >= approval["expires_at"]:
                approval["state"] = "expired"
                approval["confirmation_message"] = None
                raise HttpFailure(410, "approval expired")
            if not self.registration_matches_approval(approval):
                approval["state"] = "rejected"
                approval["confirmation_message"] = None
                raise HttpFailure(403, "approval registration changed")
            try:
                candidate = self.current_candidate(approval["candidate_id"])
            except HttpFailure:
                approval["state"] = "rejected"
                approval["confirmation_message"] = None
                raise
            if candidate_fingerprint(candidate) != approval["fingerprint"]:
                approval["state"] = "rejected"
                approval["confirmation_message"] = None
                raise HttpFailure(403, "approval candidate changed")
            try:
                signature = decode_base64(data["signature"], 64)
                verify_windows_signature(
                    approval["windows_public_key"],
                    signature,
                    approval["confirmation_message"],
                )
            except (InvalidSignature, TypeError, ValueError):
                raise HttpFailure(403, "Windows confirmation rejected") from None
            approval["windows_confirmation_signature"] = signature
            approval["state"] = "confirmed"
            if self.candidate_id is not None:
                try:
                    with closing(self.connect()) as connection:
                        with connection:
                            connection.execute(
                                """INSERT INTO publication_requests
                                   (request_id, candidate_id, registration_id, confirmed_at, expires_at)
                                   VALUES (?, ?, ?, ?, ?)""",
                                (
                                    request_id,
                                    approval["candidate_id"],
                                    approval["registration_id"],
                                    approval["confirmed_at"],
                                    approval["expires_at"],
                                ),
                            )
                except sqlite3.Error:
                    approval["state"] = "failed"
                    raise HttpFailure(503, "publication confirmation could not be recorded") from None
            self.changed.notify_all()
            if self.candidate_id is None:
                return {"state": "confirmed", "request_id": request_id, "sent": False}
        try:
            result = self.send_candidate(request_id, approval)
        except HttpFailure:
            with self.lock:
                receipts = self.candidate_result(approval["candidate_id"])
                approval["state"] = (
                    "partial"
                    if receipts["push_count"] or receipts["pull_request_count"]
                    else "failed"
                )
                self.changed.notify_all()
            raise
        with self.lock:
            approval["state"] = "sent"
            approval["result"] = result
            self.client_state = "sent"
            self.changed.notify_all()
        return {"state": "sent", "request_id": request_id, "sent": True, "result": result}

    def assert_send_allowed(self, approval):
        if approval["state"] != "confirmed":
            raise HttpFailure(409, "publication approval is not confirmed")
        if time.time() >= approval["expires_at"]:
            approval["state"] = "expired"
            raise HttpFailure(410, "publication approval expired")
        try:
            candidate = self.current_candidate(approval["candidate_id"])
        except HttpFailure:
            approval["state"] = "rejected"
            raise
        if (
            not self.registration_matches_approval(approval)
            or candidate_fingerprint(candidate) != approval["fingerprint"]
        ):
            approval["state"] = "rejected"
            raise HttpFailure(403, "publication approval or candidate changed")
        return candidate

    def candidate_operation_payload(self, candidate, operation):
        if operation == "push":
            return {
                "candidate_fingerprint": candidate_fingerprint(candidate),
                "repository": candidate["repository"],
                "branch": candidate["branch"],
                "target": candidate["target"],
                "head": candidate["head"],
                "history": candidate["history"],
            }
        existing = candidate.get("existing_pull_request", {})
        fields = candidate.get("pull_request_fields", {})
        payload = {
            "candidate_fingerprint": candidate_fingerprint(candidate),
            "repository": candidate["repository"],
            "branch": candidate["branch"],
            "target": candidate["target"],
            "head": candidate["head"],
            "operation": candidate.get("operation", "create"),
            "pull_request_id": existing.get("id")
            or f"dummy-pull_request-{candidate['id'][:12]}",
            "pull_request_fields": fields,
        }
        for field in ("title", "body"):
            if payload["operation"] == "create" or fields.get(field, {}).get("action") == "send":
                payload[field] = candidate["pull_request"][field]
        return payload

    def reconciled_receipts(self, request_id, approval, candidate):
        with closing(
            sqlite3.connect(
                f"{self.receiver_db_path.as_uri()}?mode=ro", uri=True, timeout=5
            )
        ) as connection:
            rows = connection.execute(
                """SELECT operation, request_id, receipt_id, payload
                   FROM receipts WHERE candidate_id = ? AND request_id = ?
                   ORDER BY CASE operation WHEN 'push' THEN 0 ELSE 1 END""",
                (candidate["id"], request_id),
            ).fetchall()
        with closing(self.connect()) as connection:
            progress = connection.execute(
                """SELECT request_id, operation, candidate_id, fingerprint, status
                   FROM send_progress WHERE candidate_id = ? AND request_id = ?
                   ORDER BY CASE operation WHEN 'push' THEN 0 ELSE 1 END""",
                (candidate["id"], request_id),
            ).fetchall()
        operations = ("push", "pull_request")
        fingerprint = candidate_fingerprint(candidate)
        progress_operations = [item[1] for item in progress]
        if (
            len(rows) > len(operations)
            or len(progress) > len(operations)
            or progress_operations != [
                operation for operation in operations if operation in progress_operations
            ]
        ):
            raise HttpFailure(409, "dummy receiver progress is inconsistent")
        for index, item in enumerate(progress):
            if (
                item[0] != request_id
                or item[1] not in operations
                or item[2] != candidate["id"]
                or item[3] != fingerprint
                or item[4] not in ("started", "accepted")
            ):
                raise HttpFailure(409, "send progress does not match approval")
        if len(rows) != len(progress):
            raise HttpFailure(409, "send outcome is unknown")
        expected_metadata = {
            "request_id": request_id,
            "registration_id": approval["registration_id"],
            "conversation_id": candidate["conversation_id"],
            "worktree_id": candidate["worktree_id"],
            "confirmed_at": approval["confirmed_at"],
            "expires_at": approval["expires_at"],
        }
        received = []
        for index, (operation, received_request, receipt_id, encoded) in enumerate(rows):
            expected_operation = progress_operations[index]
            expected_receipt = f"dummy-{expected_operation}-{candidate['id'][:12]}"
            try:
                payload = json.loads(encoded)
            except (TypeError, ValueError):
                raise HttpFailure(409, "dummy receiver receipt is invalid") from None
            expected_payload = {
                **self.candidate_operation_payload(candidate, expected_operation),
                **expected_metadata,
            }
            if (
                operation != expected_operation
                or received_request != request_id
                or receipt_id != expected_receipt
                or payload != expected_payload
            ):
                raise HttpFailure(409, "dummy receiver receipt does not match approval")
            received.append(operation)
        with closing(self.connect()) as connection:
            with connection:
                connection.executemany(
                    """UPDATE send_progress SET status = 'accepted'
                       WHERE request_id = ? AND operation = ? AND status = 'started'""",
                    ((request_id, operation) for operation in received),
                )
        return received

    def reconciled_candidate_receipts(self, candidate):
        with closing(self.connect()) as connection:
            progress = connection.execute(
                """SELECT request_id, operation FROM send_progress
                   WHERE candidate_id = ? ORDER BY request_id, operation""",
                (candidate["id"],),
            ).fetchall()
        with closing(
            sqlite3.connect(
                f"{self.receiver_db_path.as_uri()}?mode=ro", uri=True, timeout=5
            )
        ) as connection:
            rows = connection.execute(
                """SELECT request_id, operation FROM receipts
                   WHERE candidate_id = ? ORDER BY request_id, operation""",
                (candidate["id"],),
            ).fetchall()
        if len(progress) != len(rows):
            raise HttpFailure(409, "dummy receiver progress is unknown")

        received = set()
        request_ids = {item[0] for item in progress}
        with closing(self.connect()) as connection:
            for request_id in request_ids:
                row = connection.execute(
                    """SELECT candidate_id, registration_id, confirmed_at, expires_at
                       FROM publication_requests WHERE request_id = ?""",
                    (request_id,),
                ).fetchone()
                if row is None or row[0] != candidate["id"]:
                    raise HttpFailure(409, "publication query record is unavailable")
                approval = {
                    "registration_id": row[1],
                    "confirmed_at": row[2],
                    "expires_at": row[3],
                }
                received.update(
                    (request_id, operation)
                    for operation in self.reconciled_receipts(
                        request_id, approval, candidate
                    )
                )
        if set(rows) != received:
            raise HttpFailure(409, "dummy receiver receipt does not match progress")
        return {operation for _request_id, operation in received}

    def remaining_operations(self, candidate):
        if self.candidate_id is None:
            return []
        completed = self.reconciled_candidate_receipts(candidate)
        return [
            operation
            for operation in ("push", "pull_request")
            if operation not in completed
        ]

    def start_send_operation(self, request_id, candidate, operation):
        with closing(self.connect()) as connection:
            try:
                with connection:
                    connection.execute(
                        """INSERT INTO send_progress
                           (request_id, candidate_id, operation, fingerprint, status)
                           VALUES (?, ?, ?, ?, 'started')""",
                        (
                            request_id,
                            candidate["id"],
                            operation,
                            candidate_fingerprint(candidate),
                        ),
                    )
            except sqlite3.IntegrityError:
                raise HttpFailure(409, "send operation was already started") from None

    def candidate_has_send_progress(self, candidate_id):
        with closing(self.connect()) as connection:
            return connection.execute(
                "SELECT 1 FROM send_progress WHERE candidate_id = ? LIMIT 1",
                (candidate_id,),
            ).fetchone() is not None

    def receive_dummy_operation(self, request_id, approval, candidate, operation, payload):
        receipt_id = f"dummy-{operation}-{candidate['id'][:12]}"
        record = {
            **payload,
            "request_id": request_id,
            "registration_id": approval["registration_id"],
            "conversation_id": candidate["conversation_id"],
            "worktree_id": candidate["worktree_id"],
            "confirmed_at": approval["confirmed_at"],
            "expires_at": approval["expires_at"],
        }
        encoded = json.dumps(
            record, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )
        if operation == "pull_request":
            try:
                pull_request = publication_prepare.apply_dummy_pull_request(
                    self.candidate_state_home, candidate, receipt_id
                )
            except publication_prepare.PreparationError as error:
                raise HttpFailure(409, str(error)) from None
            record["pull_request_id"] = pull_request["id"]
            record["pull_request_fields"] = candidate["pull_request_fields"]
            encoded = json.dumps(
                record, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            )

        with closing(sqlite3.connect(self.receiver_db_path, timeout=5)) as connection:
            try:
                with connection:
                    connection.execute(
                        """INSERT INTO receipts
                       (candidate_id, operation, request_id, receipt_id, payload, received_at)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                        (
                            candidate["id"],
                            operation,
                            request_id,
                            receipt_id,
                            encoded,
                            int(time.time()),
                        ),
                    )
            except sqlite3.IntegrityError:
                raise HttpFailure(409, "dummy receiver already accepted this operation") from None

    def send_candidate(self, request_id, approval):
        candidate = self.assert_send_allowed(approval)
        completed = self.reconciled_candidate_receipts(candidate)
        for operation in ("push", "pull_request"):
            if operation in completed:
                continue
            candidate = self.assert_send_allowed(approval)
            if operation == "push":
                try:
                    publication_prepare.assert_dummy_pull_request_unchanged(
                        self.candidate_state_home, candidate
                    )
                except publication_prepare.PreparationError as error:
                    raise HttpFailure(409, str(error)) from None
            self.start_send_operation(request_id, candidate, operation)
            job = {
                "state_dir": str(Path(self.db_path).parent),
                "candidate_state_home": str(self.candidate_state_home),
                "candidate_id": candidate["id"],
                "request_id": request_id,
                "approval": {
                    "state": "confirmed",
                    "candidate_id": approval["candidate_id"],
                    "registration_id": approval["registration_id"],
                    "windows_user_hash": approval["windows_user_hash"],
                    "windows_public_key": base64.b64encode(
                        approval["windows_public_key"]
                    ).decode("ascii"),
                    "fingerprint": approval["fingerprint"],
                    "expires_at": approval["expires_at"],
                    "confirmed_at": approval["confirmed_at"],
                },
                "operation": operation,
            }
            test_exit_after_operation = getattr(self, "_test_exit_after_operation", None)
            if test_exit_after_operation is not None:
                job["test_exit_after_operation"] = test_exit_after_operation
            parent_socket, worker_socket = socket.socketpair()
            worker_env = {
                "HOME": os.environ.get("HOME", str(Path.home())),
                "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
                "LANG": os.environ.get("LANG", "C.UTF-8"),
                "PYTHONPATH": os.pathsep.join(path for path in sys.path if path),
                "PYTHONNOUSERSITE": "1",
                "ORCA_PUBLICATION_SEND_FD": str(worker_socket.fileno()),
            }
            for name in ("TMPDIR", "WSL_INTEROP", "WSL_DISTRO_NAME"):
                if name in os.environ:
                    worker_env[name] = os.environ[name]
            try:
                worker = subprocess.Popen(
                    [
                        sys.executable,
                        "-s",
                        str(Path(__file__).resolve()),
                        "--send-operation",
                    ],
                    env=worker_env,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    pass_fds=(worker_socket.fileno(),),
                )
            except OSError:
                parent_socket.close()
                worker_socket.close()
                raise HttpFailure(503, "publication sender could not start") from None
            worker_socket.close()
            parent_socket.sendall(
                json.dumps(job, ensure_ascii=False, separators=(",", ":")).encode(
                    "utf-8"
                )
            )
            parent_socket.shutdown(socket.SHUT_WR)
            worker.wait()
            parent_socket.close()
            completed = self.reconciled_candidate_receipts(candidate)
            if operation not in completed:
                raise HttpFailure(409, "send outcome is unknown")
        return self.candidate_result(candidate["id"])

    def approval_status(self, request_id):
        with self.lock:
            approval = self.approvals.get(request_id)
            if approval is None:
                raise HttpFailure(404, "approval request not found")
            state = approval["state"]
            if state in (
                "awaiting_pc_proof",
                "awaiting_passkey",
                "awaiting_windows_confirmation",
                "confirmed",
            ) and not self.registration_matches_approval(approval):
                state = approval["state"] = "rejected"
                approval["options"] = None
                approval["fido_state"] = None
                approval["confirmation_message"] = None
            elif state in (
                "awaiting_pc_proof",
                "awaiting_passkey",
                "awaiting_windows_confirmation",
                "confirmed",
            ) and time.time() >= approval["expires_at"]:
                state = approval["state"] = "expired"
                approval["confirmation_message"] = None
            result = {
                "state": state,
                "request_id": request_id,
                "sent": state == "sent",
                "result": approval.get("result")
                or (
                    self.candidate_result(approval["candidate_id"])
                    if state == "partial"
                    else None
                ),
            }
            if state == "awaiting_windows_confirmation":
                result["signature_message"] = approval["confirmation_message"]
            return result

    def approval_cancel(self, request_id):
        with self.lock:
            approval = self.approvals.get(request_id)
            if approval is None or approval["state"] not in (
                "awaiting_pc_proof",
                "awaiting_passkey",
                "awaiting_windows_confirmation",
            ):
                raise HttpFailure(409, "approval cannot be cancelled")
            approval["state"] = "cancelled"
            approval["windows_signature"] = None
            approval["options"] = None
            approval["fido_state"] = None
            approval["confirmation_message"] = None
            self.client_state = "cancelled"
            self.changed.notify_all()
            return {"state": "cancelled", "sent": False}


def send_operation_worker(job):
    required = {
        "state_dir",
        "candidate_state_home",
        "candidate_id",
        "request_id",
        "approval",
        "operation",
    }
    if not isinstance(job, dict) or not required <= set(job) or set(job) - (
        required | {"test_exit_after_operation"}
    ):
        raise ValueError("invalid sender job")
    candidate_id = job["candidate_id"]
    request_id = job["request_id"]
    operation = job["operation"]
    if (
        not isinstance(candidate_id, str)
        or not re.fullmatch(r"[0-9a-f]{64}", candidate_id)
        or not isinstance(request_id, str)
        or not re.fullmatch(r"[A-Za-z0-9_-]{16,64}", request_id)
        or operation not in ("push", "pull_request")
    ):
        raise ValueError("invalid sender job identity")
    approval = job["approval"]
    if not isinstance(approval, dict) or set(approval) != {
        "state",
        "candidate_id",
        "registration_id",
        "windows_user_hash",
        "windows_public_key",
        "fingerprint",
        "expires_at",
        "confirmed_at",
    }:
        raise ValueError("invalid sender approval")
    approval["windows_public_key"] = decode_base64(approval["windows_public_key"])
    service = PublicationService(
        secure_state_dir(job["state_dir"]),
        "http://localhost",
        candidate_id,
        job["candidate_state_home"],
    )
    candidate = service.candidate(candidate_id)
    registration = service.registration()
    if (
        approval["state"] != "confirmed"
        or time.time() >= approval["expires_at"]
        or registration is None
        or approval["candidate_id"] != candidate_id
        or approval["registration_id"] != registration["registration_id"]
        or approval["windows_user_hash"] != registration["windows_user_hash"]
        or approval["windows_public_key"] != registration["windows_public_key"]
        or approval["fingerprint"] != candidate_fingerprint(candidate)
    ):
        raise HttpFailure(403, "publication approval or candidate changed")
    with closing(service.connect()) as connection:
        progress = connection.execute(
            """SELECT candidate_id, fingerprint, status FROM send_progress
               WHERE request_id = ? AND operation = ?""",
            (request_id, operation),
        ).fetchone()
    if progress != (candidate_id, approval["fingerprint"], "started"):
        raise HttpFailure(409, "send operation is not authorized by the supervisor")
    service.receive_dummy_operation(
        request_id,
        approval,
        candidate,
        operation,
        service.candidate_operation_payload(candidate, operation),
    )
    if job.get("test_exit_after_operation") == operation:
        os._exit(71)
    return {"sent": True}


def run_send_operation():
    try:
        descriptor = int(os.environ.pop("ORCA_PUBLICATION_SEND_FD"))
        with socket.socket(fileno=descriptor) as channel:
            message = bytearray()
            while chunk := channel.recv(65536):
                message.extend(chunk)
                if len(message) > 1024 * 1024:
                    raise ValueError("sender job is too large")
        job = json.loads(message, object_pairs_hook=unique_object)
        result = send_operation_worker(job)
    except HttpFailure as error:
        result = {"error": error.message, "status": error.status}
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error):
        return 1
    print(json.dumps(result, ensure_ascii=False, separators=(",", ":")), flush=True)
    return 0


class PublicationHandler(BaseHTTPRequestHandler):
    server_version = "OrcaPublication/1"
    sys_version = ""

    def log_message(self, _format, *_args):
        return

    def send_value(self, status, value, content_type="application/json; charset=utf-8"):
        if isinstance(value, bytes):
            body = value
        else:
            body = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode(
                "utf-8"
            )
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
            "connect-src 'self'; base-uri 'none'; frame-ancestors 'none'",
        )
        self.end_headers()
        self.wfile.write(body)

    def send_failure(self, error):
        self.send_value(error.status, {"error": error.message})

    def do_GET(self):
        if self.headers.get("Host") != self.server.host_header:
            return self.send_value(403, {"error": "host rejected"})
        path = urlsplit(self.path).path
        try:
            if path == "/preflight":
                return self.send_value(
                    200,
                    self.server.app.preflight_page().encode("utf-8"),
                    "text/html; charset=utf-8",
                )
            match = re.fullmatch(r"/register/([A-Za-z0-9_-]{16,64})", path)
            if match:
                return self.send_value(
                    200, registration_page(match[1]).encode(), "text/html; charset=utf-8"
                )
            match = re.fullmatch(r"/authorize/([A-Za-z0-9_-]{16,64})", path)
            if match:
                self.server.app.approval_options(match[1])
                return self.send_value(
                    200, authorization_page(match[1]).encode(), "text/html; charset=utf-8"
                )
            match = re.fullmatch(r"/open/([0-9a-f]{64})", path)
            if match:
                self.server.app.open_candidate(match[1])
                return self.send_value(
                    200,
                    (
                        "<!doctype html><html lang=\"ja\"><meta charset=\"utf-8\">"
                        "<title>Orca 公開候補</title><p>確認アプリを起動しました。"
                        "このリンクだけでは認証も送信も始まりません。</p>"
                    ).encode(),
                    "text/html; charset=utf-8",
                )
            match = re.fullmatch(r"/api/results/([0-9a-f]{64})/wait", path)
            if match:
                try:
                    query = parse_qs(urlsplit(self.path).query, strict_parsing=True)
                except ValueError:
                    raise HttpFailure(400, "invalid result wait request") from None
                if set(query) != {"conversation_id", "timeout"} or any(
                    len(values) != 1 for values in query.values()
                ):
                    raise HttpFailure(400, "invalid result wait request")
                try:
                    timeout = int(query["timeout"][0])
                except ValueError:
                    raise HttpFailure(400, "invalid result wait timeout") from None
                if not 0 <= timeout <= 30:
                    raise HttpFailure(400, "result wait timeout is out of range")
                return self.send_value(
                    200,
                    self.server.app.wait_for_result(
                        match[1], query["conversation_id"][0], timeout
                    ),
                )
            return self.send_value(200, self.server.app.get(path))
        except HttpFailure as error:
            return self.send_failure(error)

    def do_POST(self):
        if (
            self.headers.get("Host") != self.server.host_header
            or self.headers.get("Origin") != self.server.origin
            or self.headers.get("Content-Type", "").split(";", 1)[0]
            != "application/json"
            or self.headers.get("Transfer-Encoding") is not None
        ):
            return self.send_value(403, {"error": "request rejected"})
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= MAX_BODY_BYTES:
                raise HttpFailure(413, "request body rejected")
            data = json.loads(
                self.rfile.read(size), object_pairs_hook=unique_object
            )
            result = self.server.app.post(urlsplit(self.path).path, data)
            return self.send_value(200, result)
        except HttpFailure as error:
            return self.send_failure(error)
        except (ValueError, TypeError, KeyError, sqlite3.Error):
            return self.send_value(400, {"error": "request rejected"})


def registration_page(attempt_id):
    return f"""<!doctype html><html lang="ja"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>パスキー登録 · Orca</title>
<style>body{{max-width:42rem;margin:6vh auto;padding:0 1rem;font:17px/1.6 system-ui;color:#1a293c}}button{{font:inherit;padding:.7rem 1rem;margin:.3rem}}output{{display:block;margin:1rem 0;white-space:pre-wrap}}</style>
<h1>この Windows 利用者のパスキーを登録</h1>
<p>認証先はこの PC の localhost です。登録後も公開候補を送信しません。スマートフォンを優先して表示します。</p>
<button id="register">パスキー登録を開始</button>
<button id="cancel">中止</button>
<output id="status" aria-live="polite">「パスキー登録を開始」を押すまで認証器は起動しません。</output>
<script>
const attempt = {json.dumps(attempt_id)};
const status = document.getElementById('status');
async function send(path, body) {{
  const response = await fetch(path, {{method:'POST', headers:{{'Content-Type':'application/json'}}, body:JSON.stringify(body)}});
  if (!response.ok) throw new Error('登録できませんでした。WSL2 の画面に戻って状態を確認してください。');
  return response.json();
}}
document.getElementById('register').onclick = async () => {{
  document.getElementById('register').disabled = true;
  status.textContent = 'パスキー登録を待っています…';
  try {{
    const options = await fetch('/api/registration/' + attempt + '/options', {{cache:'no-store'}}).then(r => r.json());
    const publicKey = PublicKeyCredential.parseCreationOptionsFromJSON(options.publicKey);
    publicKey.hints = ['hybrid'];
    const credential = await navigator.credentials.create({{publicKey}});
    await send('/api/registration/' + attempt + '/complete', credential.toJSON());
    status.textContent = '登録が完了しました。このタブを閉じて Windows アプリに戻ってください。';
  }} catch (_) {{
    try {{ await send('/api/registration/' + attempt + '/cancel', {{}}); }} catch (_) {{}}
    status.textContent = '登録を中止しました。登録は完了していません。';
  }}
}};
document.getElementById('cancel').onclick = async () => {{
  try {{ await send('/api/registration/' + attempt + '/cancel', {{}}); }} catch (_) {{}}
  status.textContent = '登録を中止しました。登録は完了していません。';
}};
</script></html>"""


def authorization_page(request_id):
    return f"""<!doctype html><html lang="ja"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>パスキー本人確認 · Orca</title>
<style>body{{max-width:42rem;margin:6vh auto;padding:0 1rem;font:17px/1.6 system-ui;color:#1a293c}}button{{font:inherit;padding:.7rem 1rem;margin:.3rem}}output{{display:block;margin:1rem 0;white-space:pre-wrap}}</style>
<h1>パスキーで本人確認</h1>
<p>Windows アプリで確認した候補を WSL2 側で照合します。候補の差分と本文は認証器へ渡しません。パスキー確認後、Windows アプリが確定時刻と期限にも署名した場合だけ、ローカルのダミー受信先へ送ります。GitHub には書き込みません。</p>
<button id="authenticate">本人確認を開始</button>
<button id="cancel">中止</button>
<output id="status" aria-live="polite">「本人確認を開始」を押すまで認証器は起動しません。</output>
<script>
const requestId = {json.dumps(request_id)};
const status = document.getElementById('status');
async function post(path, body) {{
  const response = await fetch(path, {{method:'POST', headers:{{'Content-Type':'application/json'}}, body:JSON.stringify(body)}});
  if (!response.ok) throw new Error('本人確認できませんでした。Windows アプリからやり直してください。');
  return response.json();
}}
document.getElementById('authenticate').onclick = async () => {{
  document.getElementById('authenticate').disabled = true;
  status.textContent = '本人確認を待っています…';
  try {{
    const options = await fetch('/api/approvals/' + requestId + '/options', {{cache:'no-store'}}).then(r => r.json());
    const publicKey = PublicKeyCredential.parseRequestOptionsFromJSON(options.publicKey);
    publicKey.hints = ['hybrid'];
    const credential = await navigator.credentials.get({{publicKey}});
    const result = await post('/api/approvals/' + requestId + '/complete', credential.toJSON());
    status.textContent = result.state === 'awaiting_windows_confirmation' ? 'パスキー確認が完了しました。Windows アプリが確定時刻と期限を確認しています。' : result.state === 'sent' ? '本人確認とダミー送信が完了しました。GitHub には書き込んでいません。' : '確認結果を照会してください。';
  }} catch (_) {{
    try {{
      const result = await fetch('/api/approvals/' + requestId, {{cache:'no-store'}}).then(r => r.json());
      if (result.state === 'sent') {{ status.textContent = '本人確認とダミー送信が完了しました。GitHub には書き込んでいません。'; return; }}
      if (result.state === 'awaiting_windows_confirmation') {{ status.textContent = 'パスキー確認が完了しました。Windows アプリで確定状態を確認してください。'; return; }}
      try {{ await post('/api/approvals/' + requestId + '/cancel', {{}}); }} catch (_) {{}}
      status.textContent = '本人確認を中止しました（' + result.state + '）。状態は Windows アプリで確認してください。';
    }} catch (_) {{ status.textContent = '本人確認を完了できません。Windows アプリで状態を確認してください。'; }}
  }}
}};
document.getElementById('cancel').onclick = async () => {{
  try {{ await post('/api/approvals/' + requestId + '/cancel', {{}}); }} catch (_) {{}}
  status.textContent = '本人確認を中止しました。候補は送信されていません。';
}};
</script></html>"""


def create_server(
    state_dir, candidate_id=None, candidate_state_home=None, fixed_demo_test=False
):
    if fixed_demo_test and candidate_id is not None:
        raise ValueError("the fixed demo preflight cannot be used for a dynamic candidate")
    db_path = secure_state_dir(state_dir)
    server = ThreadingHTTPServer(("127.0.0.1", 0), PublicationHandler)
    server.daemon_threads = True
    server.origin = f"http://localhost:{server.server_port}"
    server.host_header = f"localhost:{server.server_port}"
    server.app = PublicationService(
        db_path, server.origin, candidate_id, candidate_state_home, fixed_demo_test
    )
    server.fixed_demo_test = fixed_demo_test
    return server


def serve_candidate(candidate_id):
    if "microsoft" not in os.uname().release.lower() or not os.environ.get("WSL_INTEROP"):
        raise SystemExit("このコマンドは WSL2 の Orca からのみ起動できます。")
    state_home = publication_prepare.state_home()
    server = create_server(state_home, candidate_id, state_home)
    try:
        candidate = server.app.candidate(candidate_id)
        if candidate.get("operation") not in ("create", "update"):
            raise HttpFailure(409, "candidate operation is not supported")
    except HttpFailure as error:
        server.server_close()
        raise SystemExit(error.message) from None
    print(
        json.dumps(
            {"candidate_id": candidate_id, "origin": server.origin},
            separators=(",", ":"),
        ),
        flush=True,
    )
    os.close(sys.stdout.fileno())
    expiry = threading.Timer(1800, server.shutdown)
    expiry.daemon = True
    expiry.start()
    try:
        server.serve_forever()
    finally:
        server.server_close()


def windows_path(path):
    result = subprocess.run(
        ["wslpath", "-w", str(path)], capture_output=True, text=True, check=True
    )
    return result.stdout.rstrip("\n")


def launch_windows_app(origin, candidate_id, test_session_name=None):
    if test_session_name is not None and (
        candidate_id != CANDIDATE["id"]
        or not TEST_SESSION_NAME.fullmatch(test_session_name)
    ):
        raise RuntimeError("fixed demo test session arguments are invalid")
    scratch = Path("/tmp/codex")
    metadata = scratch.lstat()
    if (
        scratch.is_symlink()
        or not scratch.is_dir()
        or metadata.st_uid != os.getuid()
        or metadata.st_mode & 0o077
    ):
        raise RuntimeError("/tmp/codex must be a private directory owned by this user")
    result = subprocess.run(
        ["mktemp", "-d", str(scratch / "orca-publication.XXXXXX")],
        capture_output=True,
        text=True,
        check=True,
    )
    temp_dir = Path(result.stdout.strip())
    if temp_dir.parent != scratch or temp_dir.is_symlink():
        raise RuntimeError("temporary app directory escaped /tmp/codex")
    try:
        source = windows_path(Path(__file__).with_name("WindowsClient.cs"))
        peer_source = windows_path(Path(__file__).with_name("WindowsBoundaryPeer.cs"))
        executable = windows_path(temp_dir / "OrcaPublication.exe")
        peer_executable = windows_path(temp_dir / "OrcaPublicationPeer.exe")
        values = [
            source, peer_source, executable, peer_executable, origin, candidate_id,
            test_session_name or "",
        ]
        encoded = [
            base64.b64encode(value.encode("utf-8")).decode("ascii")
            for value in values
        ]
        script = f"""
$ErrorActionPreference = 'Stop'
$values = @({', '.join("[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('" + value + "'))" for value in encoded)})
$source, $peerSource, $executable, $peerExecutable, $origin, $candidate, $testSessionName = $values
$compiler = @(
  "$env:WINDIR\\Microsoft.NET\\Framework64\\v4.0.30319\\csc.exe",
  "$env:WINDIR\\Microsoft.NET\\Framework\\v4.0.30319\\csc.exe"
) | Where-Object {{ Test-Path -LiteralPath $_ }} | Select-Object -First 1
if (-not $compiler) {{ throw 'Windows .NET Framework C# compiler is unavailable.' }}
& $compiler /nologo /codepage:65001 /target:winexe /out:$executable /r:System.Core.dll /r:System.Windows.Forms.dll /r:System.Drawing.dll /r:System.Web.Extensions.dll $source
if ($LASTEXITCODE -ne 0) {{ exit $LASTEXITCODE }}
& $compiler /nologo /codepage:65001 /target:exe /out:$peerExecutable /r:System.Core.dll $peerSource
if ($LASTEXITCODE -ne 0) {{ exit $LASTEXITCODE }}
$arguments = @($origin, $candidate, $peerExecutable)
if ($testSessionName -ne '') {{ $arguments += @('--fixed-demo-test', $testSessionName) }}
$process = Start-Process -FilePath $executable -ArgumentList $arguments -PassThru
$process.WaitForExit()
exit $process.ExitCode
"""
        encoded_script = base64.b64encode(script.encode("utf-16le")).decode("ascii")
        environment = {
            key: os.environ[key]
            for key in ("PATH", "WSL_INTEROP", "WSL_DISTRO_NAME", "LANG")
            if key in os.environ
        }
        subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded_script],
            env=environment,
            check=True,
        )
    finally:
        if (
            temp_dir.parent == scratch
            and not temp_dir.is_symlink()
            and temp_dir.is_dir()
            and temp_dir.stat().st_uid == os.getuid()
        ):
            shutil.rmtree(temp_dir)


def main(arguments=None):
    arguments = sys.argv[1:] if arguments is None else arguments
    if arguments == ["--send-operation"]:
        return run_send_operation()
    if len(arguments) == 2 and arguments[0] == "--serve":
        if not re.fullmatch(r"[0-9a-f]{64}", arguments[1]):
            raise SystemExit("公開候補の識別子が不正です。")
        serve_candidate(arguments[1])
        return 0
    if len(arguments) not in (2, 3) or arguments[0] != "--test-session":
        raise SystemExit(
            "使用方法: orca-publication --serve <candidate-id> | "
            "--test-session /tmp/codex/orca-publication-test.XXXXXX [candidate-id]"
        )
    if (
        "microsoft" not in os.uname().release.lower()
        or not os.environ.get("WSL_INTEROP")
    ):
        raise SystemExit("このコマンドは WSL2 専用です。")
    candidate_id = arguments[2] if len(arguments) == 3 else None
    if candidate_id is not None and not re.fullmatch(r"[0-9a-f]{64}", candidate_id):
        raise SystemExit("公開候補の識別子が不正です。")
    windows_candidate_id = candidate_id or CANDIDATE["id"]
    try:
        state_home = test_session_dir(arguments[1])
    except ValueError as error:
        raise SystemExit(str(error)) from None
    fixed_demo_test = candidate_id is None
    server = create_server(state_home, candidate_id, fixed_demo_test=fixed_demo_test)
    if candidate_id is not None:
        try:
            candidate = server.app.current_candidate(candidate_id)
            if candidate.get("operation") not in ("create", "update"):
                raise HttpFailure(409, "candidate operation is not supported")
        except HttpFailure as error:
            server.server_close()
            raise SystemExit(error.message) from None
    service_thread = threading.Thread(target=server.serve_forever, daemon=True)
    service_thread.start()
    print(f"専用のローカル試験状態: {state_home}", flush=True)
    print("WSL2 の localhost 確認サービスを起動しました。", flush=True)
    try:
        launch_windows_app(
            server.origin, windows_candidate_id,
            test_session_name=state_home.name if fixed_demo_test else None,
        )
    finally:
        server.shutdown()
        server.server_close()
        service_thread.join(timeout=5)


if __name__ == "__main__":
    raise SystemExit(main())
