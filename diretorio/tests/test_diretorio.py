"""The company's directory: the SCIM messages as Entra ID and Okta send them, who comes in and out, the groups, the
limits of what a directory may do, and the settings page."""

import json
from unittest import mock

from allauth.account.models import EmailAddress
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from contas.servicos import exportar_dados
from contas.sinais import conta_retomada
from diretorio import protocolo, scim, servicos
from diretorio.models import Diretorio, Grupo, Pessoa
from organizacoes import servicos as organizacoes
from organizacoes.models import Convite, Membro, RegistroDeAuditoria
from sso.identidade import EntradaRecusada, Identidade
from sso.models import ContaDaEmpresa, Dominio
from sso.servicos import receber
from trabalho.tests.fabrica import membro, organizacao_com_admin

Usuario = get_user_model()
PATCH = "urn:ietf:params:scim:api:messages:2.0:PatchOp"
EMPRESA = "urn:ietf:params:scim:schemas:extension:enterprise:2.0:User"


def pessoa_do_entra(nome="Bia Lima", email="bia@empresa.com.br", **mudancas):
    primeiro, _espaco, ultimo = nome.partition(" ")
    return {
        "schemas": [protocolo.USUARIO, EMPRESA],
        "externalId": f"id-{email}",
        "userName": email,
        "active": True,
        "displayName": nome,
        "emails": [{"primary": True, "type": "work", "value": email}],
        "meta": {"resourceType": "User"},
        "name": {"formatted": nome, "familyName": ultimo, "givenName": primeiro},
        "phoneNumbers": [{"type": "work", "value": "11 99999-0000"}],
        "password": "1mz050nq",
        "roles": [],
        EMPRESA: {"department": "Vendas"},
        **mudancas,
    }


class ProtocoloTestes(SimpleTestCase):
    def test_filtros(self):
        for texto, termos in {
            'userName eq "ana@x.com"': [("username", "ana@x.com")],
            'USERNAME EQ "a\\"b" and active eq True': [("username", 'a"b'), ("active", True)],
            'emails[type eq "work"].value eq "ana@x.com"': [("emails.value", "ana@x.com")],
            f'{protocolo.USUARIO}:userName eq "ana"': [("username", "ana")],
            'id eq "1" and members.value eq "2"': [("id", "1"), ("members.value", "2")],
        }.items():
            with self.subTest(texto=texto):
                self.assertEqual(protocolo.ler_filtro(texto), termos)
        for texto in ("userName", 'userName co "a"', "userName pr", 'a eq "b" or c eq "d"', 'a eq "b" c', 'a eq "\\x"', "a eq b"):
            with self.subTest(texto=texto), self.assertRaises(protocolo.Erro) as erro:
                protocolo.ler_filtro(texto)
            self.assertEqual(erro.exception.tipo, "invalidFilter")

    def test_so_o_que_se_usa_fica(self):
        self.assertEqual(
            protocolo.ler_pessoa(pessoa_do_entra()),
            {
                "externalId": "id-bia@empresa.com.br",
                "userName": "bia@empresa.com.br",
                "active": True,
                "displayName": "Bia Lima",
                "emails": [{"primary": True, "type": "work", "value": "bia@empresa.com.br"}],
                "name": {"formatted": "Bia Lima", "familyName": "Lima", "givenName": "Bia"},
            },
        )

    def mudar(self, dados, *operacoes):
        corpo = {"schemas": [PATCH], "Operations": [dict(zip(("op", "path", "value"), item, strict=False)) for item in operacoes]}
        return protocolo.mudar_pessoa(dados, protocolo.ler_operacoes(corpo))

    def test_operacoes_do_entra(self):
        dados = protocolo.ler_pessoa(pessoa_do_entra())
        antes = json.dumps(dados)
        mudada = self.mudar(
            dados,
            ("Replace", "active", "False"),
            ("Replace", 'emails[type eq "work"].value', "beatriz@empresa.com.br"),
            ("Add", "name.givenName", "Beatriz"),
            ("Replace", f"{EMPRESA}:department", "Compras"),
            ("Replace", f"{protocolo.USUARIO}:displayName", "Beatriz Lima"),
            ("Remove", "externalId"),
        )
        self.assertEqual(json.dumps(dados), antes)
        self.assertEqual(
            mudada,
            {
                "userName": "bia@empresa.com.br",
                "active": False,
                "displayName": "Beatriz Lima",
                "emails": [{"primary": True, "type": "work", "value": "beatriz@empresa.com.br"}],
                "name": {"formatted": "Bia Lima", "familyName": "Lima", "givenName": "Beatriz"},
            },
        )
        # the stricter form Entra uses with a flag in the address
        mudada = self.mudar(dados, ("replace", None, {"active": False, "name.familyName": "Souza", f"{EMPRESA}:x": 1, "a b": 1}))
        self.assertEqual((mudada["active"], mudada["name"]["familyName"]), (False, "Souza"))

    def test_emails(self):
        dados = protocolo.ler_pessoa({"userName": "bia"})
        com_um = self.mudar(dados, ("Add", 'emails[type eq "work"].value', "b@x.com"))
        self.assertEqual(com_um["emails"], [{"type": "work", "value": "b@x.com"}])
        com_dois = self.mudar(com_um, ("add", "emails", [{"value": "c@x.com", "primary": "True"}, "d@x.com"]))
        self.assertEqual([item["value"] for item in com_dois["emails"]], ["b@x.com", "c@x.com", "d@x.com"])
        trocado = self.mudar(com_dois, ("add", "emails", {"value": "B@x.com", "type": "work", "primary": True}))
        self.assertEqual([item["value"] for item in trocado["emails"] if item.get("primary")], ["B@x.com"])
        self.assertEqual(len(trocado["emails"]), 3)
        self.assertEqual(len(self.mudar(com_dois, ("remove", 'emails[type eq "work"]'))["emails"]), 2)
        self.assertEqual(len(self.mudar(com_dois, ("remove", 'emails[type eq "work"].value'))["emails"]), 2)
        self.assertEqual(len(self.mudar(com_dois, ("remove", "emails", [{"value": "c@x.com"}]))["emails"]), 2)
        self.assertNotIn("emails", self.mudar(com_dois, ("remove", "emails")))
        self.assertEqual(self.mudar(com_dois, ("replace", "emails", ["z@x.com"]))["emails"], [{"value": "z@x.com"}])
        self.assertNotIn("name", self.mudar({"userName": "a", "name": {"givenName": "A"}}, ("remove", "name")))
        self.assertEqual(self.mudar({"userName": "a"}, ("add", "name", {"givenName": "A", "familyName": None}))["name"], {"givenName": "A"})

    def test_recusas(self):
        for operacao, tipo in [
            (("replace", "active", "talvez"), "invalidValue"),
            (("replace", "userName", ["a"]), "invalidValue"),
            (("replace", "userName", "a" * 300), "invalidValue"),
            (("replace", "name", "Bia"), "invalidValue"),
            (("replace", "emails", [3]), "invalidValue"),
            (("replace", "emails", [f"{i}@x.com" for i in range(30)]), "invalidValue"),
            (("replace", None, "Bia"), "invalidValue"),
            (("replace", "emails[type", "a"), "invalidPath"),
            (("remove", None), "noTarget"),
            (("move", "userName", "a"), "invalidSyntax"),
            (("remove", "userName"), "mutability"),
            (("remove", "active"), "mutability"),
        ]:
            with self.subTest(operacao=operacao), self.assertRaises(protocolo.Erro) as erro:
                self.mudar({"userName": "bia"}, operacao)
            self.assertEqual((erro.exception.status, erro.exception.tipo), (400, tipo))
        with self.assertRaises(protocolo.Erro):
            protocolo.ler_operacoes({"Operations": []})


class Base(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.organizacao.estado_dos_modulos = {"sso": True, "diretorio": True}
        self.organizacao.save()
        self.slug = self.organizacao.slug
        Dominio.objects.create(organizacao=self.organizacao, nome="empresa.com.br", confirmado_em=timezone.now())
        self.diretorio, self.chave = servicos.gerar_chave(self.organizacao, self.ana)

    def pedir(self, metodo, caminho, corpo=None, chave=None, **parametros):
        resposta = self.client.generic(
            metodo,
            f"/o/{self.slug}/diretorio/scim/v2/{caminho}",
            data=json.dumps(corpo) if corpo is not None else "",
            content_type="application/scim+json",
            query_params=parametros,
            headers={"Authorization": f"Bearer {chave or self.chave}"},
        )
        if resposta.content:
            self.assertEqual(resposta["Content-Type"], "application/scim+json")
            resposta.dados = resposta.json()
        return resposta

    def criar(self, *args, **mudancas):
        resposta = self.pedir("POST", "Users", pessoa_do_entra(*args, **mudancas))
        self.assertEqual(resposta.status_code, 201, resposta.content)
        return resposta.dados["id"]

    def mudar(self, caminho, *operacoes, status=None):
        corpo = {"schemas": [PATCH], "Operations": [dict(zip(("op", "path", "value"), item, strict=False)) for item in operacoes]}
        for item in corpo["Operations"]:
            if item.get("path") is None:
                item.pop("path", None)
        resposta = self.pedir("PATCH", caminho, corpo)
        self.assertEqual(resposta.status_code, status or (204 if caminho.startswith("Groups") else 200), resposta.content)
        return resposta

    def participa(self, email):
        return Membro.objects.filter(organizacao=self.organizacao, usuario__email=email).first()

    def assertErro(self, resposta, status, tipo=None, texto=""):
        self.assertEqual((resposta.status_code, resposta.dados.get("scimType")), (status, tipo), resposta.content)
        self.assertEqual((resposta.dados["schemas"], resposta.dados["status"]), ([protocolo.ERRO], str(status)))
        self.assertIn(texto, resposta.dados["detail"])


class PessoasTestes(Base):
    def test_o_teste_de_conexao(self):
        resposta = self.pedir("GET", "Users", filter='userName eq "7f4bc1a3-285e"')
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(
            resposta.dados,
            {"schemas": [protocolo.LISTA], "totalResults": 0, "startIndex": 1, "itemsPerPage": 0, "Resources": []},
        )
        self.diretorio.refresh_from_db()
        self.assertIsNotNone(self.diretorio.usado_em)

    def test_a_vida_de_uma_pessoa(self):
        resposta = self.pedir("POST", "Users", pessoa_do_entra())
        self.assertEqual(resposta.status_code, 201)
        pk = resposta.dados["id"]
        local = f"http://testserver/o/{self.slug}/diretorio/scim/v2/Users/{pk}"
        self.assertEqual((resposta["Location"], resposta.dados["meta"]["location"]), (local, local))
        self.assertNotIn("password", resposta.dados)
        self.assertNotIn("phoneNumbers", resposta.dados)
        bia = Usuario.objects.get(pk=pk)
        self.assertEqual((bia.nome, bia.email_confirmado, bia.has_usable_password()), ("Bia Lima", True, False))
        self.assertEqual(self.participa("bia@empresa.com.br").papel, Membro.Papel.MEMBRO)
        registro = RegistroDeAuditoria.objects.get(acao=RegistroDeAuditoria.Acao.MEMBRO_ADICIONADO, pessoa=bia)
        self.assertIsNone(registro.autor)

        # disabled there: out of the organization, but still known
        resposta = self.mudar(f"Users/{pk}", ("Replace", "active", "False"))
        self.assertFalse(resposta.dados["active"])
        self.assertIsNone(self.participa("bia@empresa.com.br"))
        self.assertFalse(self.pedir("GET", f"Users/{pk}").dados["active"])
        self.assertEqual(self.pedir("GET", "Users", filter='externalId eq "id-bia@empresa.com.br"').dados["totalResults"], 1)
        # and back, the way Okta says it
        self.assertTrue(self.mudar(f"Users/{pk}", ("replace", None, {"active": True})).dados["active"])
        self.assertIsNotNone(self.participa("bia@empresa.com.br"))

        self.assertEqual(self.pedir("DELETE", f"Users/{pk}").status_code, 204)
        self.assertIsNone(self.participa("bia@empresa.com.br"))
        self.assertErro(self.pedir("GET", f"Users/{pk}"), 404)
        self.assertErro(self.pedir("DELETE", f"Users/{pk}"), 404)
        self.assertTrue(Usuario.objects.filter(pk=pk).exists())

    def test_put_troca_tudo(self):
        pk = self.criar()
        nova = pessoa_do_entra("Beatriz Lima", externalId=None)
        del nova["active"]
        resposta = self.pedir("PUT", f"Users/{pk}", nova)
        self.assertEqual((resposta.status_code, resposta.dados["active"]), (200, True))
        self.assertNotIn("externalId", resposta.dados)
        self.assertEqual(Usuario.objects.get(pk=pk).nome, "Beatriz Lima")
        self.assertFalse(self.pedir("PUT", f"Users/{pk}", nova | {"active": False}).dados["active"])
        self.assertFalse(self.pedir("PUT", f"Users/{pk}", nova).dados["active"])

    def test_quem_ja_era_membro_e_a_mesma_pessoa(self):
        bia = membro(self.organizacao, "bia@empresa.com.br", papel=Membro.Papel.CONVIDADO, nome="Bia")
        achada = self.pedir("GET", "Users", filter='userName eq "BIA@empresa.com.br"').dados["Resources"]
        self.assertEqual([(item["id"], item["userName"], item["active"]) for item in achada], [(str(bia.pk), bia.email, True)])
        self.assertEqual(self.pedir("GET", "Users", filter='emails.value eq "bia@empresa.com.br"').dados["totalResults"], 1)
        self.assertEqual(self.criar(), str(bia.pk))
        bia.refresh_from_db()
        self.assertEqual((bia.nome, self.participa(bia.email).papel), ("Bia", Membro.Papel.CONVIDADO))
        self.assertErro(self.pedir("POST", "Users", pessoa_do_entra()), 409, "uniqueness")
        self.assertErro(self.pedir("POST", "Users", pessoa_do_entra(userName="outra")), 409, "uniqueness")

    def test_tirar_quem_o_diretorio_nunca_tocou(self):
        bia = membro(self.organizacao, "bia@empresa.com.br")
        self.assertFalse(self.mudar(f"Users/{bia.pk}", ("Replace", "active", False)).dados["active"])
        self.assertEqual(Pessoa.objects.get().usuario, bia)
        caio = membro(self.organizacao, "caio@empresa.com.br")
        self.assertEqual(self.pedir("DELETE", f"Users/{caio.pk}").status_code, 204)
        self.assertIsNone(self.participa(caio.email))

    def test_so_ve_quem_e_da_empresa(self):
        cliente = membro(self.organizacao, "marta@padaria.com.br")
        outra, _beto = organizacao_com_admin("Outra", "beto@empresa.com.br")
        falso = membro(self.organizacao, "x@naoempresa.com.br")
        self.criar()
        lista = self.pedir("GET", "Users").dados
        self.assertEqual([item["userName"] for item in lista["Resources"]], ["bia@empresa.com.br"])
        for usuario in (cliente, falso, self.ana, _beto):
            for metodo in ("GET", "DELETE"):
                self.assertErro(self.pedir(metodo, f"Users/{usuario.pk}"), 404)
        for texto in ("abc", "0", "9" * 30, "²"):
            self.assertErro(self.pedir("GET", f"Users/{texto}"), 404)

    def test_so_dominios_confirmados(self):
        for mudancas in (
            {"email": "eve@gmail.com"},
            {"email": "eve@gmail.com", "userName": "eve@sub.empresa.com.br"},
            {"email": "eve", "emails": []},
            {"email": "a b@empresa.com.br"},
        ):
            with self.subTest(mudancas=mudancas):
                self.assertErro(self.pedir("POST", "Users", pessoa_do_entra(**mudancas)), 400, "invalidValue", "domínio confirmado")
        self.assertFalse(Usuario.objects.filter(email__startswith="eve").exists())
        # the work address may be outside while the user name is the company's
        pk = self.criar("Bia", "bia@empresa.com.br", emails=[{"value": "bia@gmail.com", "type": "home"}])
        self.assertEqual(Usuario.objects.get(pk=pk).email, "bia@empresa.com.br")
        self.assertErro(self.pedir("POST", "Users", pessoa_do_entra(email="", userName="")), 400, "invalidValue")

        # once the domain is lost, nobody else comes in, but whoever is in can still be taken out
        Dominio.objects.update(confirmado_em=None)
        self.assertErro(self.pedir("POST", "Users", pessoa_do_entra("Caio", "caio@empresa.com.br")), 400, "invalidValue")
        self.assertFalse(self.mudar(f"Users/{pk}", ("Replace", "active", False)).dados["active"])
        self.assertErro(self.mudar(f"Users/{pk}", ("Replace", "active", True), status=400), 400, "invalidValue")

    def test_a_conta_de_quem_nunca_confirmou_o_email(self):
        intrusa = Usuario.objects.create_user("bia@empresa.com.br", password="da intrusa")
        EmailAddress.objects.create(user=intrusa, email="eve@gmail.com", verified=True, primary=False)
        avisos = []
        conta_retomada.connect(lambda **dados: avisos.append(dados["usuario"]), weak=False, dispatch_uid="teste")
        self.addCleanup(conta_retomada.disconnect, dispatch_uid="teste")
        self.criar()
        intrusa.refresh_from_db()
        self.assertFalse(intrusa.has_usable_password())
        self.assertEqual(list(intrusa.emailaddress_set.values_list("email", "verified")), [("bia@empresa.com.br", True)])
        self.assertEqual(avisos, [intrusa])

    def test_quem_administra_a_instalacao(self):
        chefe = Usuario.objects.create_superuser("chefe@empresa.com.br", password="x")
        self.assertErro(self.pedir("POST", "Users", pessoa_do_entra("Chefe", chefe.email)), 403)
        chefe.refresh_from_db()
        self.assertTrue(chefe.has_usable_password())
        EmailAddress.objects.create(user=chefe, email=chefe.email, verified=True, primary=True)
        pk = self.criar("Chefe", chefe.email)
        self.mudar(f"Users/{pk}", ("Replace", "displayName", "Outro"), ("Replace", 'emails[type eq "work"].value', "o@empresa.com.br"))
        chefe.refresh_from_db()
        self.assertEqual((chefe.nome, chefe.email), ("", "chefe@empresa.com.br"))

    def test_o_convite_pendente_decide_o_perfil(self):
        organizacoes.convidar(self.organizacao, "bia@empresa.com.br", Membro.Papel.ADMIN, por=self.ana)
        self.criar()
        self.assertTrue(self.participa("bia@empresa.com.br").e_admin)
        self.assertFalse(Convite.objects.exists())

    def test_o_ultimo_administrador_fica(self):
        self.ana.email = "ana@empresa.com.br"
        self.ana.save()
        self.assertErro(self.mudar(f"Users/{self.ana.pk}", ("Replace", "active", False), status=403), 403, None, "administrador")
        self.assertErro(self.pedir("DELETE", f"Users/{self.ana.pk}"), 403)
        self.assertIsNotNone(self.participa(self.ana.email))
        self.assertFalse(Pessoa.objects.exists())
        membro(self.organizacao, "bia@example.com", papel=Membro.Papel.ADMIN)
        self.mudar(f"Users/{self.ana.pk}", ("Replace", "active", False))
        self.assertIsNone(self.participa(self.ana.email))

    def test_criada_ja_desativada(self):
        resposta = self.pedir("POST", "Users", pessoa_do_entra(active=False))
        self.assertEqual((resposta.status_code, resposta.dados["active"]), (201, False))
        self.assertIsNone(self.participa("bia@empresa.com.br"))

    def test_nome_e_email_acompanham(self):
        pk = self.criar()
        bia = Usuario.objects.get(pk=pk)
        self.mudar(
            f"Users/{pk}",
            ("Replace", "displayName", "Bia Souza"),
            ("Replace", 'emails[type eq "work"].value', "bia.souza@empresa.com.br"),
            ("Replace", "userName", "bia.souza@empresa.com.br"),
        )
        bia.refresh_from_db()
        self.assertEqual((bia.nome, bia.email), ("Bia Souza", "bia.souza@empresa.com.br"))
        self.assertEqual(
            list(bia.emailaddress_set.values_list("email", "verified", "primary")), [("bia.souza@empresa.com.br", True, True)]
        )
        registro = RegistroDeAuditoria.objects.get(acao="diretorio_email")
        self.assertEqual((registro.pessoa, registro.dados["antes"]), (bia, "bia@empresa.com.br"))
        # a name the person chose stays
        bia.nome = "Bia S."
        bia.save()
        self.mudar(f"Users/{pk}", ("Replace", "displayName", "Beatriz Souza"))
        bia.refresh_from_db()
        self.assertEqual(bia.nome, "Bia S.")

        # an address that is someone else's is refused, as a main or an extra one
        caio = self.criar("Caio Reis", "caio@empresa.com.br")
        troca = ("Replace", 'emails[type eq "work"].value', "bia.souza@empresa.com.br")
        self.assertErro(self.mudar(f"Users/{caio}", troca, status=409), 409, "uniqueness")
        EmailAddress.objects.create(user=bia, email="extra@empresa.com.br", verified=True, primary=False)
        troca = ("Replace", 'emails[type eq "work"].value', "extra@empresa.com.br")
        self.assertErro(self.mudar(f"Users/{caio}", troca, status=409), 409, "uniqueness")
        self.assertErro(self.pedir("POST", "Users", pessoa_do_entra("Extra", "extra@empresa.com.br")), 409, "uniqueness")
        self.assertErro(self.mudar(f"Users/{caio}", ("Replace", "userName", ""), status=400), 400, "invalidValue")

    def test_email_que_nunca_foi_confirmado_continua_assim(self):
        bia = membro(self.organizacao, "bia@empresa.com.br")
        self.mudar(f"Users/{bia.pk}", ("Replace", "emails", [{"value": "b@empresa.com.br"}]))
        bia.refresh_from_db()
        self.assertEqual((bia.email, bia.email_confirmado), ("b@empresa.com.br", False))

    def test_a_conta_que_foi_para_fora_da_empresa(self):
        pk = self.criar()
        Usuario.objects.filter(pk=pk).update(email="bia@gmail.com", nome="Bia")
        self.mudar(f"Users/{pk}", ("Replace", "displayName", "Outra"), ("Replace", "emails", [{"value": "b@empresa.com.br"}]))
        self.assertEqual(Usuario.objects.get(pk=pk).email, "bia@gmail.com")
        self.mudar(f"Users/{pk}", ("Replace", "active", False))
        self.assertIsNone(self.participa("bia@gmail.com"))
        self.assertErro(self.mudar(f"Users/{pk}", ("Replace", "active", True), status=403), 403)
        self.assertEqual(self.pedir("DELETE", f"Users/{pk}").status_code, 204)
        # while the old address is still an extra one of that account, nobody else gets it
        self.assertErro(self.pedir("POST", "Users", pessoa_do_entra()), 409, "uniqueness")
        EmailAddress.objects.filter(user=pk).delete()
        self.assertNotEqual(self.criar(), pk)

    def test_paginas_e_atributos(self):
        for i in range(5):
            self.criar(f"P{i}", f"p{i}@empresa.com.br")
        lista = self.pedir("GET", "Users", startIndex="2", count="2").dados
        self.assertEqual((lista["totalResults"], lista["startIndex"], lista["itemsPerPage"]), (5, 2, 2))
        self.assertEqual([item["displayName"] for item in lista["Resources"]], ["P1", "P2"])
        lista = self.pedir("GET", "Users", count="0").dados
        self.assertEqual((lista["totalResults"], lista["Resources"]), (5, []))
        self.assertErro(self.pedir("GET", "Users", count="dez"), 400, "invalidValue")
        self.assertErro(self.pedir("GET", "Users", filter='title eq "x"'), 400, "invalidFilter")
        self.assertErro(self.pedir("GET", "Users", filter="a." * 600), 400, "invalidFilter")
        self.assertEqual(self.pedir("GET", "Users", filter="active eq false").dados["totalResults"], 0)
        self.assertEqual(self.pedir("GET", "Users", filter='active eq true and id eq "0"').dados["totalResults"], 0)
        [primeira] = self.pedir("GET", "Users", count="1", attributes=f"{protocolo.USUARIO}:userName,name.givenName").dados["Resources"]
        self.assertEqual(set(primeira), {"schemas", "id", "userName", "name"})
        [primeira] = self.pedir("GET", "Users", count="1", excludedAttributes="emails,meta").dados["Resources"]
        self.assertEqual({"emails", "meta"} & set(primeira), set())

    def test_uma_lista_nao_custa_por_pessoa(self):
        membro(self.organizacao, "caio@empresa.com.br")
        self.criar()
        with self.assertNumQueries(6):
            self.pedir("GET", "Users")
        for i in range(4):
            self.criar(f"P{i}", f"p{i}@empresa.com.br")
            membro(self.organizacao, f"m{i}@empresa.com.br")
        with self.assertNumQueries(6):
            self.pedir("GET", "Users")


class GruposTestes(Base):
    def setUp(self):
        super().setUp()
        self.bia, self.caio = self.criar(), self.criar("Caio Reis", "caio@empresa.com.br")
        self.perfil = organizacoes.criar_perfil(
            self.organizacao, "Vendas", ["cards.criar", "cards.editar", "tags.gerenciar"]
        )

    def grupo(self, nome="Vendas", *membros):
        resposta = self.pedir(
            "POST", "Groups", {"schemas": [protocolo.GRUPO], "displayName": nome, "externalId": f"g-{nome}", "members": [{"value": pk} for pk in membros]}
        )
        self.assertEqual(resposta.status_code, 201, resposta.content)
        return resposta.dados["id"]

    def acesso(self, email="bia@empresa.com.br"):
        return self.participa(email).valor_do_acesso

    def dar(self, pk, acesso):
        servicos.mudar_acesso_do_grupo(Grupo.objects.get(pk=pk), acesso, self.ana)

    def test_a_vida_de_um_grupo(self):
        pk = self.grupo("Vendas", self.bia)
        [achado] = self.pedir("GET", "Groups", filter='displayName eq "vendas"', excludedAttributes="members").dados["Resources"]
        self.assertEqual((achado["id"], "members" in achado), (pk, False))
        self.assertEqual(self.pedir("GET", "Groups", filter=f'id eq "{pk}" and members eq "{self.caio}"').dados["totalResults"], 0)
        self.assertEqual(self.pedir("GET", "Groups", filter='externalId eq "g-Vendas"').dados["totalResults"], 1)
        self.assertEqual(self.pedir("GET", "Groups", filter='id eq "x"').dados["totalResults"], 0)
        self.assertErro(self.pedir("GET", "Groups", filter='owner eq "x"'), 400, "invalidFilter")

        def membros():
            dados = self.pedir("GET", f"Groups/{pk}").dados
            return dados["displayName"], [item["value"] for item in dados["members"]]

        self.mudar(f"Groups/{pk}", ("Add", "members", [{"$ref": None, "value": self.caio}]), ("Replace", "displayName", "Vendas SP"))
        self.assertEqual(membros(), ("Vendas SP", [self.bia, self.caio]))
        self.mudar(f"Groups/{pk}", ("Remove", "members", [{"value": self.bia}]))
        self.assertEqual(membros()[1], [self.caio])
        self.mudar(f"Groups/{pk}", ("remove", f'members[value eq "{self.caio}"]'), ("add", "members", {"value": self.bia}))
        self.assertEqual(membros()[1], [self.bia])
        self.mudar(f"Groups/{pk}", ("replace", None, {"id": pk, "displayName": "Vendas", "members": [{"value": self.caio}]}))
        self.assertEqual(membros(), ("Vendas", [self.caio]))
        self.mudar(f"Groups/{pk}", ("remove", "members"))
        self.assertEqual(membros()[1], [])
        resposta = self.pedir("PUT", f"Groups/{pk}", {"displayName": "Compras", "members": [{"value": self.bia, "display": "Bia"}]})
        self.assertEqual((resposta.dados["displayName"], len(resposta.dados["members"])), ("Compras", 1))

        self.assertErro(self.pedir("POST", "Groups", {"displayName": "compras"}), 409, "uniqueness")
        self.assertErro(self.mudar(f"Groups/{pk}", ("remove", "displayName"), status=400), 400, "mutability")
        self.assertErro(self.pedir("POST", "Groups", {"externalId": "x"}), 400, "invalidValue")
        self.assertErro(self.mudar(f"Groups/{pk}", ("Add", "members", [{"value": "999999"}]), status=400), 400, "invalidValue")
        self.assertErro(self.mudar(f"Groups/{pk}", ("Add", "members", [{"display": "Bia"}]), status=400), 400, "invalidValue")
        self.assertEqual(self.pedir("DELETE", f"Groups/{pk}").status_code, 204)
        for caminho in (f"Groups/{pk}", "Groups/abc"):
            self.assertErro(self.pedir("GET", caminho), 404)

    def test_o_grupo_da_o_perfil(self):
        vendas, todos = self.grupo("Vendas", self.bia), self.grupo("Todos", self.bia, self.caio)
        self.assertEqual(self.acesso(), "membro")
        self.dar(vendas, f"perfil:{self.perfil.pk}")
        self.assertEqual((self.acesso(), self.acesso("caio@empresa.com.br")), (f"perfil:{self.perfil.pk}", "membro"))
        # in two groups, the profile that allows the most
        self.dar(todos, "membro")
        self.assertEqual(self.acesso(), "membro")
        self.dar(todos, "convidado")
        self.assertEqual(self.acesso(), f"perfil:{self.perfil.pk}")
        self.assertEqual(self.acesso("caio@empresa.com.br"), "convidado")
        # out of every group with a profile: back to the profile of who comes in
        self.mudar(f"Groups/{todos}", ("Remove", "members", [{"value": self.caio}]))
        self.assertEqual(self.acesso("caio@empresa.com.br"), "membro")
        self.pedir("DELETE", f"Groups/{todos}")
        self.assertEqual(self.acesso(), f"perfil:{self.perfil.pk}")
        self.dar(vendas, "")
        self.assertEqual(self.acesso(), "membro")
        self.assertEqual(RegistroDeAuditoria.objects.filter(acao="diretorio_grupo").count(), 4)

    def test_o_perfil_volta_com_a_pessoa(self):
        vendas = self.grupo("Vendas", self.bia)
        self.dar(vendas, "convidado")
        self.mudar(f"Users/{self.bia}", ("Replace", "active", False))
        self.mudar(f"Users/{self.bia}", ("Replace", "active", True))
        self.assertEqual(self.acesso(), "convidado")

    def test_o_que_um_administrador_decidiu_fica(self):
        bia = self.participa("bia@empresa.com.br")
        organizacoes.alterar_papel(bia, "convidado", por=self.ana)
        vendas = self.grupo("Vendas", self.bia)
        self.pedir("DELETE", f"Groups/{vendas}")
        self.assertEqual(self.acesso(), "convidado")
        organizacoes.alterar_papel(bia, "admin", por=self.ana)
        self.dar(self.grupo("Vendas", self.bia), "convidado")
        self.assertEqual(self.acesso(), "admin")

    def test_um_perfil_apagado(self):
        vendas = self.grupo("Vendas")
        self.dar(vendas, f"perfil:{self.perfil.pk}")
        servicos.mudar_acesso(self.diretorio, f"perfil:{self.perfil.pk}", self.ana)
        organizacoes.apagar_perfil(self.perfil)
        self.mudar(f"Groups/{vendas}", ("Add", "members", [{"value": self.bia}]))
        self.assertEqual(self.acesso(), "membro")
        self.criar("Duda", "duda@empresa.com.br")
        self.assertEqual(self.acesso("duda@empresa.com.br"), "convidado")

    def test_membro_que_o_diretorio_nunca_tocou(self):
        duda = membro(self.organizacao, "duda@empresa.com.br")
        self.grupo("Vendas", str(duda.pk))
        self.assertTrue(Pessoa.objects.filter(usuario=duda).exists())


class AcessoTestes(Base):
    def test_a_chave(self):
        outra, beto = organizacao_com_admin("Outra", "beto@example.com")
        Dominio.objects.create(organizacao=outra, nome="outra.com.br", confirmado_em=timezone.now())
        _deles, chave_deles = servicos.gerar_chave(outra, beto)
        for chave in (chave_deles, "cdmdir_errada", "cdm_errada", "x"):
            resposta = self.pedir("GET", "Users", chave=chave)
            self.assertErro(resposta, 401)
            self.assertIn("Bearer", resposta["WWW-Authenticate"])
        # a browser's session does not count
        self.client.force_login(self.ana)
        self.assertEqual(self.client.get(f"/o/{self.slug}/diretorio/scim/v2/Users").status_code, 401)

        antiga = self.chave
        self.diretorio, self.chave = servicos.gerar_chave(self.organizacao, self.ana)
        self.assertErro(self.pedir("GET", "Users", chave=antiga), 401)
        self.assertEqual(self.pedir("GET", "Users").status_code, 200)
        self.assertNotIn(self.chave, str(Diretorio.objects.filter(organizacao=self.organizacao).values()))
        servicos.desligar(self.diretorio, self.ana)
        self.assertErro(self.pedir("GET", "Users"), 401)
        self.assertEqual(
            list(RegistroDeAuditoria.objects.filter(organizacao=self.organizacao, acao__startswith="diretorio").order_by("pk").values_list("acao", flat=True)),
            ["diretorio_ligado", "diretorio_chave", "diretorio_desligado"],
        )

    def test_modulo_limite_e_pedidos_errados(self):
        with mock.patch.object(scim, "LIMITE_POR_MINUTO", 0):
            resposta = self.pedir("GET", "Users")
        self.assertErro(resposta, 429)
        self.assertEqual(resposta["Retry-After"], "60")
        with mock.patch.object(scim.cache, "incr", side_effect=ValueError):
            self.assertEqual(self.pedir("GET", "Users").status_code, 200)
        resposta = self.pedir("DELETE", "Users")
        self.assertErro(resposta, 405)
        self.assertEqual(resposta["Allow"], "GET, POST")
        for corpo in ("[]", "{", b"\xff", "[" * 200_000):
            resposta = self.client.post(
                f"/o/{self.slug}/diretorio/scim/v2/Users", corpo, content_type="application/scim+json",
                headers={"Authorization": f"Bearer {self.chave}"},
            )
            self.assertEqual((resposta.status_code, resposta.json()["scimType"]), (400, "invalidSyntax"))
        with self.settings(DATA_UPLOAD_MAX_MEMORY_SIZE=10):
            self.assertErro(self.pedir("POST", "Users", pessoa_do_entra()), 413)
        for caminho, status in {"": 404, "Coisas": 404, "Bulk": 501, "Me": 501, "Users/.search": 501}.items():
            self.assertErro(self.pedir("POST", caminho, {}), status)
        self.organizacao.estado_dos_modulos = {"sso": False, "diretorio": True}
        self.organizacao.save()
        self.assertErro(self.pedir("GET", "Users"), 403)

    def test_o_que_o_servico_faz(self):
        dados = self.pedir("GET", "ServiceProviderConfig").dados
        self.assertEqual((dados["patch"]["supported"], dados["bulk"]["supported"]), (True, False))
        for lista, tipo in (("ResourceTypes", "ResourceType"), ("Schemas", "Schema")):
            dados = self.pedir("GET", lista).dados
            self.assertEqual(dados["totalResults"], 2)
            for item in dados["Resources"]:
                self.assertEqual(item["meta"]["resourceType"], tipo)
                self.assertEqual(self.pedir("GET", item["meta"]["location"].partition("/v2/")[2]).dados, item)
            self.assertErro(self.pedir("GET", f"{lista}/Nada"), 404)
            self.assertErro(self.pedir("GET", lista, filter='id eq "x"'), 403)

    def test_com_barra_no_fim(self):
        self.assertEqual(self.pedir("GET", "Users/").status_code, 200)
        self.assertEqual(self.pedir("POST", "Users/", pessoa_do_entra()).status_code, 201)

    def test_quem_saiu_nao_volta_pela_entrada_da_empresa(self):
        conta = ContaDaEmpresa.objects.create(
            organizacao=self.organizacao, tipo="oidc", emissor="https://login.exemplo", cliente="c", ativa=True, entrada_automatica=True
        )
        identidade = Identidade("sub-1", "bia@empresa.com.br", "Bia Lima")
        pk = self.criar()
        usuario, _senha = receber(conta, identidade)
        self.assertEqual(str(usuario.pk), pk)
        self.mudar(f"Users/{pk}", ("Replace", "active", False))
        with self.assertRaisesMessage(EntradaRecusada, "tirou você"):
            receber(conta, identidade)
        # an admin's invitation still counts
        organizacoes.convidar(self.organizacao, "bia@empresa.com.br", por=self.ana)
        self.assertEqual(receber(conta, identidade)[0], usuario)
        self.assertTrue(self.pedir("GET", f"Users/{pk}").dados["active"])
        # and so does coming in without one, for who the directory does not know
        receber(conta, Identidade("sub-2", "caio@empresa.com.br", "Caio"))
        self.assertIsNotNone(self.participa("caio@empresa.com.br"))

    def test_os_dados_da_pessoa(self):
        pk = self.criar()
        self.pedir("POST", "Groups", {"displayName": "Vendas", "members": [{"value": pk}]})
        [dados] = exportar_dados(Usuario.objects.get(pk=pk))["modulos"]["diretorio"]["diretorio_da_empresa"]
        self.assertEqual((dados["organizacao"], dados["grupos"], dados["dados"]["displayName"]), (self.slug, ["Vendas"], "Bia Lima"))


class PaginaTestes(Base):
    def rota(self, nome):
        return reverse(f"diretorio:{nome}", args=[self.slug])

    def setUp(self):
        super().setUp()
        self.client.force_login(self.ana)

    def test_ligar_escolher_e_desligar(self):
        Diretorio.objects.all().delete()
        Dominio.objects.update(confirmado_em=None)
        self.assertContains(self.client.get(self.rota("configurar")), "Confirmar um domínio")
        self.assertContains(self.client.post(self.rota("gerar_chave"), follow=True), "Confirme um domínio")
        with self.assertRaises(ValidationError):
            servicos.gerar_chave(self.organizacao, self.ana)
        for nome in ("salvar_opcoes", "desligar"):
            self.assertEqual(self.client.post(self.rota(nome)).status_code, 404)
        Dominio.objects.update(confirmado_em=timezone.now())
        self.assertContains(self.client.get(self.rota("configurar")), "Gerar a chave")
        resposta = self.client.post(self.rota("gerar_chave"))
        self.chave = resposta.context["texto"]
        self.assertContains(resposta, self.chave)
        pagina = self.client.get(self.rota("configurar"))
        self.assertNotContains(pagina, self.chave)
        self.assertContains(pagina, "ainda não usou")

        pk = self.criar()
        self.mudar(f"Users/{self.criar('Caio', 'caio@empresa.com.br')}", ("Replace", "active", False))
        membro(self.organizacao, "duda@empresa.com.br", nome="Duda")
        self.pedir("POST", "Groups", {"displayName": "Vendas", "members": [{"value": pk}]})
        grupo = Grupo.objects.get()
        pagina = self.client.get(self.rota("configurar"))
        for texto in ("cuida de 1 pessoa", "fora da organização: 1.", "Duda (duda@empresa.com.br)", "Vendas", "Último contato"):
            self.assertContains(pagina, texto)
        self.assertNotContains(pagina, 'value="admin"')

        escolhas = {"acesso": "convidado", f"grupo-{grupo.pk}": "convidado"}
        self.assertContains(self.client.post(self.rota("salvar_opcoes"), escolhas, follow=True), "Perfis salvos")
        self.assertEqual(self.participa("bia@empresa.com.br").papel, "convidado")
        self.assertContains(self.client.post(self.rota("salvar_opcoes"), escolhas | {"acesso": "admin"}), "errorlist")
        self.criar("Eva", "eva@empresa.com.br")
        self.assertEqual(self.participa("eva@empresa.com.br").papel, "convidado")

        self.assertContains(self.client.post(self.rota("desligar"), follow=True), "Diretório desligado")
        self.assertIsNotNone(self.participa("bia@empresa.com.br"))

    def test_so_administradores(self):
        self.assertContains(self.client.get(reverse("configuracoes", args=[self.slug])), "Configurar o diretório")
        self.client.force_login(membro(self.organizacao, "caio@example.com"))
        for nome in ("configurar", "gerar_chave", "salvar_opcoes", "desligar"):
            metodo = self.client.get if nome == "configurar" else self.client.post
            self.assertEqual(metodo(self.rota(nome)).status_code, 403)
