"""Ephemeral credentials and in-process TLS only. No OS keychain or sockets."""

import json
import ssl
from base64 import urlsafe_b64encode
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from secrets import token_bytes

import cbor2
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from cortexidentity import Operation, RegistryStore
from cortexidentity.gateway import GatewayAuthority, server_context
from cortexidentity.passkeys import Passkeys

HOST = "gateway.example.test"
PASSWORD = "synthetic-only"


class FakeVault:
    def __init__(self):
        self.items = {"tls-server-key": PASSWORD}

    def read(self, account):
        return self.items.get(account)

    def write(self, account, value):
        self.items[account] = value


def certificate(tmp_path, name, issuer=None):
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    now = datetime.now(UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer[0].subject if issuer else subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(days=1))
        .add_extension(
            x509.BasicConstraints(ca=issuer is None, path_length=None), critical=True
        )
        .add_extension(
            x509.SubjectAlternativeName([x509.DNSName(name)]), critical=False
        )
        .sign(issuer[1] if issuer else key, hashes.SHA256())
    )
    (tmp_path / name).write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    (tmp_path / (name + ".key")).write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.BestAvailableEncryption(PASSWORD.encode()),
        )
    )
    return cert, key


def handshake(context, root, client_name):
    client = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    client.load_verify_locations(cafile=root / "ca")
    if client_name:
        client.load_cert_chain(
            root / client_name, root / (client_name + ".key"), PASSWORD
        )
    ci, co, si, so = (ssl.MemoryBIO() for _ in range(4))
    c = client.wrap_bio(ci, co, server_hostname=HOST)
    s = context.wrap_bio(si, so, server_side=True)
    for _ in range(10):
        for peer, output, target in ((c, co, si), (s, so, ci)):
            try:
                peer.do_handshake()
            except ssl.SSLWantReadError:
                pass
            if output.pending:
                target.write(output.read())
        if s.version() and c.version():
            return s
    pytest.fail("TLS handshake incomplete")


@pytest.fixture
def gateway(tmp_path):
    vault = FakeVault()
    ca = certificate(tmp_path, "ca")
    certificate(tmp_path, HOST, ca)
    cert, _ = certificate(tmp_path, "robot", ca)
    certificate(tmp_path, "other", ca)
    context = server_context(
        ca=tmp_path / "ca",
        certificate=tmp_path / HOST,
        encrypted_key=tmp_path / (HOST + ".key"),
        vault=vault,
    )
    provider = Passkeys(HOST, vault)
    with RegistryStore(
        tmp_path / "main.db", tmp_path / "witness.db", create=True
    ) as store:
        auth = GatewayAuthority(context=context, provider=provider, store=store)
        auth.provision_device(
            "a", "PL", "test", cert.fingerprint(hashes.SHA256()).hex()
        )
        auth.register_person("demo")
        yield auth, context, provider


def encode(data):
    return urlsafe_b64encode(data).rstrip(b"=").decode()


class Authenticator:
    def __init__(self):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.identifier = token_bytes(32)

    def reply(
        self, options, *, origin="https://" + HOST, flags=5, count=1, cross=False
    ):
        opts = json.loads(options)
        registration = "user" in opts
        data = json.dumps(
            {
                "type": "webauthn.create" if registration else "webauthn.get",
                "challenge": opts["challenge"],
                "origin": origin,
                "crossOrigin": cross,
            }
        ).encode()
        response = {"clientDataJSON": encode(data)}
        raw = (
            sha256(HOST.encode()).digest()
            + bytes([flags | (64 if registration else 0)])
            + count.to_bytes(4, "big")
        )
        if registration:
            p = self.key.public_key().public_numbers()
            cose = {
                1: 2,
                3: -7,
                -1: 1,
                -2: p.x.to_bytes(32, "big"),
                -3: p.y.to_bytes(32, "big"),
            }
            raw += (
                bytes(16)
                + len(self.identifier).to_bytes(2, "big")
                + self.identifier
                + cbor2.dumps(cose)
            )
            response["attestationObject"] = encode(
                cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": raw})
            )
        else:
            response["authenticatorData"] = encode(raw)
            response["signature"] = encode(
                self.key.sign(raw + sha256(data).digest(), ec.ECDSA(hashes.SHA256()))
            )
        return json.dumps(
            {
                "id": encode(self.identifier),
                "rawId": encode(self.identifier),
                "type": "public-key",
                "response": response,
            }
        )


def enroll(provider):
    phone = Authenticator()
    options = provider.begin_enrollment("demo")
    provider.finish_enrollment("demo", phone.reply(options, count=0))
    return phone


def test_gateway_end_to_end(gateway, tmp_path):
    auth, context, provider = gateway
    phone = enroll(provider)
    peer = handshake(context, tmp_path, "robot")
    public = auth.connect(peer, "a", "PL")
    req = auth.begin_pairing("a", public, "demo")
    response = phone.reply(provider.options(req))
    proof = auth.exchange("a", public, req.code, response)
    token = auth.finish_pairing("a", public, proof)
    assert auth.resolve_peer(peer, "a", token).person == "demo"
    op = Operation(action="read", resource="event", recipient="demo", channel="phone")
    req = auth.begin_confirmation("a", token, op)
    with pytest.raises(PermissionError):
        auth.exchange("a", token, req.code, response)
    proof = auth.exchange(
        "a", token, req.code, phone.reply(provider.options(req), count=2)
    )
    auth.consume_confirmation("a", token, proof, op)
    with pytest.raises(PermissionError):
        auth.consume_confirmation("a", token, proof, op)
    auth.revoke_device("a")
    with pytest.raises(PermissionError):
        auth.resolve_peer(peer, "a", token)
    with pytest.raises(PermissionError):
        auth.connect(handshake(context, tmp_path, "robot"), "a", "PL")


def test_mutual_tls(gateway, tmp_path):
    auth, context, _ = gateway
    with pytest.raises(ssl.SSLError):
        handshake(context, tmp_path, None)
    with pytest.raises(PermissionError):
        auth.start("a", "PL", key="not-a-certificate")
    other = handshake(context, tmp_path, "other")
    with pytest.raises(PermissionError):
        auth.connect(other, "a", "BE")
    peer = handshake(context, tmp_path, "robot")
    token = auth.connect(peer, "a", "PL")
    with pytest.raises(PermissionError):
        auth.resolve_peer(other, "a", token)
    with pytest.raises(PermissionError):
        auth.connect(peer, "a", "BE")
    with pytest.raises(PermissionError):
        auth.resolve_peer(peer, "a", token)


@pytest.mark.parametrize(
    "changes", [{"flags": 1}, {"cross": True}, {"origin": "https://other.example.test"}]
)
def test_invalid_ceremony(gateway, tmp_path, changes):
    auth, context, provider = gateway
    phone = Authenticator()
    opts = provider.begin_enrollment("demo")
    with pytest.raises(PermissionError):
        provider.finish_enrollment("demo", phone.reply(opts, **changes))
    with pytest.raises(PermissionError):
        provider.finish_enrollment("demo", phone.reply(opts))
    phone = enroll(provider)
    public = auth.connect(handshake(context, tmp_path, "robot"), "a", "PL")
    req = auth.begin_pairing("a", public, "demo")
    with pytest.raises(PermissionError):
        auth.exchange(
            "a", public, req.code, phone.reply(provider.options(req), **changes)
        )
    assert not auth.resolve("a", public).authenticated


def test_rotation_on_existing_connections(gateway, tmp_path):
    auth, context, _ = gateway
    old = handshake(context, tmp_path, "robot")
    replacement = handshake(context, tmp_path, "other")
    token = auth.connect(old, "a", "PL")
    auth.rotate_key("a", sha256(replacement.getpeercert(binary_form=True)).hexdigest())
    with pytest.raises(PermissionError):
        auth.resolve_peer(old, "a", token)
    with pytest.raises(PermissionError):
        auth.connect(old, "a", "PL")
    with pytest.raises(PermissionError):
        auth.resolve_peer(replacement, "a", token)
    assert auth.connect(replacement, "a", "PL")


def test_enrollment_expires_and_cannot_rebind():
    now = [0]
    vault = FakeVault()
    provider = Passkeys(HOST, vault, clock=lambda: now[0])
    phone = Authenticator()
    options = provider.begin_enrollment("demo")
    now[0] = 60
    with pytest.raises(PermissionError):
        provider.finish_enrollment("demo", phone.reply(options))
    phone = enroll(provider)
    with pytest.raises(PermissionError):
        provider.begin_enrollment("demo")
    with pytest.raises(PermissionError):
        provider.finish_enrollment(
            "other", phone.reply(provider.begin_enrollment("other"))
        )


def test_persistent_counter_signature_and_removal():
    from cortexidentity import Challenge

    vault = FakeVault()
    provider = Passkeys(HOST, vault, clock=lambda: 0)
    phone = enroll(provider)
    request = Challenge("a", "PL", "demo", "first", None, 60)
    reply = phone.reply(provider.options(request))
    assert provider.validate(request, reply) == "demo"
    restored = Passkeys(HOST, vault, clock=lambda: 1)
    next_request = Challenge("a", "PL", "demo", "second", None, 60)
    opts = restored.options(next_request)
    assert restored.validate(next_request, phone.reply(opts, count=1)) is None
    other = Authenticator()
    other.identifier = phone.identifier
    assert restored.validate(next_request, other.reply(opts, count=2)) is None
    assert restored.validate(next_request, phone.reply(opts, count=2)) == "demo"
    restored.remove("demo")
    assert restored.validate(next_request, phone.reply(opts, count=3)) is None


def test_vault_unavailable(gateway, tmp_path):
    vault = FakeVault()
    vault.items.clear()
    with pytest.raises(PermissionError):
        server_context(
            ca=tmp_path / "ca",
            certificate=tmp_path / HOST,
            encrypted_key=tmp_path / (HOST + ".key"),
            vault=vault,
        )


def test_no_unencrypted_key(gateway, tmp_path):
    key_path = tmp_path / (HOST + ".key")
    key = serialization.load_pem_private_key(key_path.read_bytes(), PASSWORD.encode())
    key_path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    with pytest.raises(PermissionError):
        server_context(
            ca=tmp_path / "ca",
            certificate=tmp_path / HOST,
            encrypted_key=key_path,
            vault=FakeVault(),
        )


def test_revoke_passkey_invalidates_live_session(gateway, tmp_path):
    auth, context, provider = gateway
    phone = enroll(provider)
    peer = handshake(context, tmp_path, "robot")
    public = auth.connect(peer, "a", "PL")
    req = auth.begin_pairing("a", public, "demo")
    proof = auth.exchange("a", public, req.code, phone.reply(provider.options(req)))
    token = auth.finish_pairing("a", public, proof)
    auth.revoke_passkey("demo")
    with pytest.raises(PermissionError):
        auth.resolve_peer(peer, "a", token)
    with pytest.raises(PermissionError):
        provider.options(req)
    with pytest.raises(PermissionError):
        auth.begin_pairing("a", auth.connect(peer, "a", "PL"), "demo")


def test_passkey_removal_retries_after_vault_failure(gateway, monkeypatch):
    from cortexidentity import RevocationPending

    auth, _, provider = gateway
    enroll(provider)

    def locked(_):
        raise OSError

    with monkeypatch.context() as patch:
        patch.setattr(provider, "remove", locked)
        with pytest.raises(RevocationPending):
            auth.revoke_passkey("demo")
    assert [job.target for job in auth.pending_revocations] == ["passkeys"]
    with pytest.raises(RevocationPending):
        auth.resume_person("demo")
    auth.retry_revocations()
    assert not auth.pending_revocations
    assert provider.begin_enrollment("demo")


def test_options_require_pending_unconsumed_request(gateway, tmp_path):
    auth, context, provider = gateway
    phone = enroll(provider)
    peer = handshake(context, tmp_path, "robot")
    public = auth.connect(peer, "a", "PL")
    with pytest.raises(PermissionError):
        auth.phone_options("a", public)
    request = auth.begin_pairing("a", public, "demo")
    options = auth.phone_options("a", public)
    auth.exchange("a", public, request.code, phone.reply(options))
    with pytest.raises(PermissionError):
        auth.phone_options("a", public)
