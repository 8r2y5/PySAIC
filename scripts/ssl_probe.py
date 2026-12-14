"""Find out which TLS settings an IRC server accepts.

Run from the repo root:  python scripts\\ssl_probe.py irc.slashnet.org 6697
It only opens a TLS connection and closes it, nothing is sent to IRC.
"""

import socket
import ssl
import sys

HOST = sys.argv[1] if len(sys.argv) > 1 else "irc.slashnet.org"
PORT = int(sys.argv[2]) if len(sys.argv) > 2 else 6697


def python_default_context():
    return ssl.create_default_context()


def all_ciphers_tls12_context():
    context = ssl.create_default_context()
    context.set_ciphers("DEFAULT")
    return context


def all_ciphers_seclevel1_context():
    context = ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion.TLSv1
    context.set_ciphers("DEFAULT:@SECLEVEL=1")
    return context


def legacy_seclevel0_context():
    context = ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion.TLSv1
    context.set_ciphers("ALL:@SECLEVEL=0")
    return context


def legacy_no_verify_context():
    context = legacy_seclevel0_context()
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    return context


ATTEMPTS = [
    ("1 Python default (what PySAIC uses now)", python_default_context),
    ("2 TLS 1.2+, OpenSSL default ciphers", all_ciphers_tls12_context),
    ("3 TLS 1.0+, SECLEVEL=1", all_ciphers_seclevel1_context),
    ("4 TLS 1.0+, all ciphers, SECLEVEL=0", legacy_seclevel0_context),
    ("5 same as 4, no certificate check", legacy_no_verify_context),
]

print(f"Python {sys.version.split()[0]}, {ssl.OPENSSL_VERSION}")
print(f"Server {HOST}:{PORT}\n")
for attempt_name, make_context in ATTEMPTS:
    try:
        context = make_context()
        with socket.create_connection((HOST, PORT), timeout=15) as raw_socket:
            with context.wrap_socket(
                raw_socket, server_hostname=HOST
            ) as tls_socket:
                certificate = tls_socket.getpeercert() or {}
                print(
                    f"OK    {attempt_name}: {tls_socket.version()}, "
                    f"cipher {tls_socket.cipher()[0]}, "
                    f"cert subject {certificate.get('subject')}, "
                    f"issuer {certificate.get('issuer')}, "
                    f"expires {certificate.get('notAfter')}"
                )
    except Exception as error:
        print(f"FAIL  {attempt_name}: {type(error).__name__}: {error}")
