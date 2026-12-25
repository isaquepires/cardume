"""A pretend OpenID Connect provider: it publishes its configuration and keys and exchanges codes for ID tokens signed
with a real RSA key, answering the calls the server makes."""

import io
import json
import time
import urllib.error
from contextlib import contextmanager
from unittest import mock
from urllib.parse import parse_qs, urlsplit

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from django.core.cache import cache

EMISSOR = "https://login.empresa.example"
CHAVE = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OUTRA_CHAVE = rsa.generate_private_key(public_exponent=65537, key_size=2048)


class Provedor:
    def __init__(self, emissor=EMISSOR, chave=CHAVE, kid="chave-1"):
        self.emissor, self.chave, self.kid = emissor, chave, kid
        self.configuracao = {
            "issuer": emissor,
            "authorization_endpoint": f"{emissor}/autorizar",
            "token_endpoint": f"{emissor}/token",
            "jwks_uri": f"{emissor}/chaves",
        }
        self.pessoa = {"sub": "p-1", "email": "bia@empresa.com.br", "name": "Bia Lima"}
        self.usuario = None  # what /pessoa answers
        self.mudar = {}  # claims to change in the next token (None takes one out)
        self.assinar_com = None
        self.algoritmo = "RS256"
        self.pedido = {}  # the parameters the person took to the provider
        self.chamadas = []
        self.erro_no_token = None

    def id_token(self):
        agora = int(time.time())
        dados = {
            "iss": self.emissor,
            "aud": self.pedido.get("client_id"),
            "nonce": self.pedido.get("nonce"),
            "iat": agora,
            "exp": agora + 300,
            **self.pessoa,
            **self.mudar,
        }
        dados = {nome: valor for nome, valor in dados.items() if valor is not None}
        return jwt.encode(dados, self.assinar_com or self.chave, algorithm=self.algoritmo, headers={"kid": self.kid})

    def abrir(self, pedido, timeout=None):
        url = pedido.full_url
        self.chamadas.append(pedido)
        if url.endswith("/.well-known/openid-configuration"):
            return self.responder(self.configuracao)
        if url == self.configuracao["jwks_uri"]:
            chave = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(self.chave.public_key()))
            return self.responder({"keys": [{**chave, "kid": self.kid, "use": "sig", "alg": "RS256"}]})
        if url == self.configuracao["token_endpoint"]:
            if self.erro_no_token:
                corpo = io.BytesIO(json.dumps(self.erro_no_token).encode())
                raise urllib.error.HTTPError(url, 401, "erro", hdrs={}, fp=corpo)
            return self.responder({"id_token": self.id_token(), "access_token": "acesso", "token_type": "Bearer"})
        if url == self.configuracao.get("userinfo_endpoint"):
            return self.responder(self.usuario)
        raise urllib.error.HTTPError(url, 404, "nada", hdrs={}, fp=io.BytesIO(b""))

    @contextmanager
    def responder(self, valor):
        yield io.BytesIO(json.dumps(valor).encode())

    @contextmanager
    def no_ar(self):
        cache.clear()
        with mock.patch("sso.oidc._abridor.open", side_effect=self.abrir):
            yield self

    def ir(self, resposta):
        """The person goes where Cardume sent them; returns what they bring back."""
        endereco = urlsplit(resposta["Location"])
        self.pedido = {nome: valores[0] for nome, valores in parse_qs(endereco.query).items()}
        return {"code": "codigo-1", "state": self.pedido["state"]}

    def formulario_do_token(self):
        pedido = next(item for item in self.chamadas if item.full_url == self.configuracao["token_endpoint"])
        return {nome: valores[0] for nome, valores in parse_qs(pedido.data.decode()).items()}, pedido
