"""Where the server may connect to on an organization's word (modulos/rede.py)."""

import http.client
import socket
from unittest import mock

from django.test import SimpleTestCase, override_settings

from modulos.rede import DestinoRecusado, Saida

ENDERECO = "https://sistema.example.com/ganchos"
saida = Saida("REDE_DE_TESTE")


def resolver(*ips):
    return mock.patch(
        "modulos.rede.socket.getaddrinfo", return_value=[(None, None, None, "", (ip, 443)) for ip in ips]
    )


@override_settings(REDE_DE_TESTE=False)
class SaidaTestes(SimpleTestCase):
    def test_publico(self):
        with resolver("93.184.216.34"):
            saida.verificar(ENDERECO)

    def test_recusados(self):
        for url, ips in (
            ("http://sistema.example.com/", ["93.184.216.34"]),
            ("ftp://sistema.example.com/", ["93.184.216.34"]),
            (ENDERECO, ["10.0.0.5"]),
            (ENDERECO, ["93.184.216.34", "127.0.0.1"]),
            (ENDERECO, ["169.254.169.254"]),
            (ENDERECO, ["::1"]),
            (ENDERECO, ["fe80::1%eth0"]),
            (ENDERECO, []),
            ("https:///sem-host", ["93.184.216.34"]),
            ("https://sistema.example.com:porta/", ["93.184.216.34"]),
        ):
            with self.subTest(url=url, ips=ips), resolver(*ips), self.assertRaises(DestinoRecusado):
                saida.verificar(url)
        with mock.patch("modulos.rede.socket.getaddrinfo", side_effect=socket.gaierror), self.assertRaises(
            DestinoRecusado
        ):
            saida.verificar(ENDERECO)

    def test_conecta_ao_endereco_conferido(self):
        with resolver("93.184.216.34"), mock.patch("modulos.rede.socket.create_connection") as criar:
            saida.conectar(("sistema.example.com", 443), 10)
        criar.assert_called_once_with(("93.184.216.34", 443), 10, None)
        # the name now answers with an internal address: no connection
        with resolver("10.0.0.5"), mock.patch("modulos.rede.socket.create_connection") as criar, self.assertRaises(
            DestinoRecusado
        ):
            saida.conectar(("sistema.example.com", 443), 10)
        criar.assert_not_called()

    def test_o_abridor_usa_a_conexao_conferida(self):
        abridor = saida.abridor()
        with resolver("10.0.0.5"), self.assertRaises(DestinoRecusado):
            abridor.open(ENDERECO, data=b"{}", timeout=1)
        with resolver("93.184.216.34"), mock.patch(
            "modulos.rede.socket.create_connection", side_effect=ConnectionRefusedError
        ) as criar, self.assertRaises(OSError):
            abridor.open(ENDERECO, data=b"{}", timeout=1)
        self.assertEqual(criar.call_args.args[0], ("93.184.216.34", 443))
        # other connections of the process are untouched
        self.assertIs(http.client.HTTPSConnection("example.com")._create_connection, socket.create_connection)

    def test_sem_redirecionar(self):
        tratador = next(item for item in saida.abridor().handlers if type(item).__name__ == "_SemRedirecionar")
        self.assertIsNone(tratador.redirect_request(None, None, 302, "", {}, "https://outro/"))

    @override_settings(REDE_DE_TESTE=True)
    def test_rede_interna(self):
        with mock.patch("modulos.rede.socket.create_connection") as criar:
            saida.conectar(("localhost", 9000), 5)
        criar.assert_called_once_with(("localhost", 9000), 5, None)
        saida.verificar("http://localhost:9000/ganchos")
        with self.assertRaises(DestinoRecusado):
            saida.verificar("ftp://localhost/")
