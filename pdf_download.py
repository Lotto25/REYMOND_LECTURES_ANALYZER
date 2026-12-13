"""Pobieranie publicznych PDF-ów z zachowaniem adresu źródła."""

import http.client
import ipaddress
import socket
import ssl
from contextlib import contextmanager
from email.message import Message
from urllib.parse import quote, unquote, urljoin, urlsplit


@contextmanager
def download_pdf(url, limit):
    with download_source(url, limit, pdf_only=True) as response:
        yield response


@contextmanager
def download_source(url, limit, pdf_only=False):
    original = url
    for _ in range(6):
        parts = urlsplit(url)
        host = parts.hostname
        port = 443 if parts.scheme == "https" else 80
        if (parts.scheme not in {"http", "https"} or not host or parts.username is not None
                or parts.port not in {None, port}):
            raise ValueError("Podaj publiczny adres HTTP lub HTTPS do pliku PDF.")
        host = host.encode("idna").decode("ascii")
        addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        ips = [ipaddress.ip_address(address[4][0]) for address in addresses]
        public = [str(address) for address in ips if address.is_global and not address.is_multicast]
        if not public or len(public) != len(addresses):
            raise ValueError("Adres PDF musi prowadzić do publicznego serwisu internetowego.")

        connection = http.client.HTTPConnection(host, port, timeout=30)
        try:
            last_error = None
            for address in dict.fromkeys(public):
                try:
                    connection.sock = socket.create_connection((address, port), timeout=15)
                    break
                except OSError as exc:
                    last_error = exc
            else:
                raise last_error
            if parts.scheme == "https":
                connection.sock = ssl.create_default_context().wrap_socket(connection.sock, server_hostname=host)
            path = quote(parts.path or "/", safe="/:@!$&'()*+,;=%")
            query = quote(parts.query, safe="/:@!?$&'()*+,;=%")
            target = parts._replace(scheme="", netloc="", path=path, query=query, fragment="").geturl()
            connection.request("GET", target, headers={"Accept": "application/pdf,*/*;q=0.5",
                                                        "User-Agent": "Lektury-Reymonta PDF reader"})
            with connection.getresponse() as response:
                location = response.getheader("Location")
                if response.status in {301, 302, 303, 307, 308} and location:
                    url = urljoin(url, location)
                    continue
                if response.status != 200:
                    raise ValueError(f"Serwis zwrócił HTTP {response.status}. Pobierz PDF w przeglądarce i użyj „Dodaj PDF”.")
                if pdf_only and response.getheader("Content-Type", "").lower().startswith("text/html"):
                    raise ValueError("To strona z opisem dokumentu. Otwórz ją i skopiuj bezpośredni adres PDF lub dodaj pobrany plik.")
                if response.length is not None and response.length > limit:
                    raise ValueError("Ten PDF przekracza limit 2 GB.")
                disposition = Message()
                disposition["Content-Disposition"] = response.getheader("Content-Disposition", "")
                name = disposition.get_filename() or unquote(parts.path.rsplit("/", 1)[-1])
                yield response, response.length, name, original
                return
        finally:
            connection.close()
    raise ValueError("Za dużo przekierowań. Otwórz adres w przeglądarce i dodaj pobrany PDF.")
