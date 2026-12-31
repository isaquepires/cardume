"""The REST API: keys and how they are checked, reading and changing the work through it, and the key pages."""

import json
from datetime import timedelta
from unittest import mock

from django.core.cache import cache
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from api import servicos
from api.models import ChaveDeApi
from contas.sinais import conta_retomada
from organizacoes import servicos as organizacoes
from organizacoes.models import RegistroDeAuditoria
from trabalho import servicos as trabalho
from trabalho.models import Card, Evento, Tarefa
from trabalho.tests.fabrica import fluxo, membro, membro_de, organizacao_com_admin


class Base(TestCase):
    def setUp(self):
        cache.clear()
        self.organizacao, self.ana = organizacao_com_admin()
        self.organizacao.estado_dos_modulos = {"api": True}
        self.organizacao.save()
        self.slug = self.organizacao.slug
        self.bia = membro(self.organizacao, "bia@example.com", nome="Bia Lima")
        self.quadro = fluxo(self.organizacao, self.ana, colunas=("Entrada", "Fazendo", "Feito"))
        self.entrada, self.fazendo, self.feito = self.quadro.colunas.order_by("ordem")
        self.chave_da_bia, self.texto_da_bia = servicos.criar_chave(self.organizacao, self.bia, "Planilha")
        self.chave_da_ana, self.texto_da_ana = servicos.criar_chave(self.organizacao, self.ana, "Backup noturno")

    def endereco(self, nome, *args):
        return reverse(f"api:{nome}", args=[self.slug, *args])

    def pedir(self, metodo, nome, *args, texto=None, dados=None, corpo=None, **parametros):
        texto = self.texto_da_bia if texto is None else texto
        cabecalhos = {"HTTP_AUTHORIZATION": f"Bearer {texto}"} if texto else {}
        if corpo is None and dados is not None:
            corpo = json.dumps(dados)
        return getattr(self.client, metodo)(
            self.endereco(nome, *args) + ("?" + "&".join(f"{k}={v}" for k, v in parametros.items()) if parametros else ""),
            data=corpo or "",
            content_type="application/json",
            **cabecalhos,
        )

    def card(self, titulo, coluna=None, autor=None):
        return trabalho.criar_card(self.organizacao, titulo, autor or self.ana, coluna=coluna or self.entrada)


class ChavesTestes(Base):
    def test_criar(self):
        self.assertTrue(self.texto_da_bia.startswith("cdm_"))
        self.assertEqual(self.chave_da_bia.prefixo, self.texto_da_bia[:12])
        # only the hash is stored
        self.assertNotEqual(self.chave_da_bia.hash, self.texto_da_bia)
        self.assertFalse(ChaveDeApi.objects.filter(hash__contains=self.texto_da_bia[4:]).exists())
        self.assertEqual(servicos.chave_ativa(self.texto_da_bia), self.chave_da_bia)
        self.assertTrue(RegistroDeAuditoria.objects.filter(acao="api_chave_criada", autor=self.bia).exists())

    def test_o_que_nao_vale(self):
        self.assertIsNone(servicos.chave_ativa("outra coisa"))
        self.assertIsNone(servicos.chave_ativa("cdm_nao_existe"))
        vencida, texto = servicos.criar_chave(self.organizacao, self.bia, "Teste", validade_em_dias=30)
        self.assertTrue(vencida.ativa)
        ChaveDeApi.objects.filter(pk=vencida.pk).update(expira_em=timezone.now() - timedelta(minutes=1))
        self.assertIsNone(servicos.chave_ativa(texto))
        self.assertTrue(servicos.revogar_chave(self.chave_da_bia, self.ana))
        self.assertFalse(servicos.revogar_chave(self.chave_da_bia, self.ana))
        self.assertIsNone(servicos.chave_ativa(self.texto_da_bia))
        linha = RegistroDeAuditoria.objects.get(acao="api_chave_revogada")
        self.assertEqual(linha.dados, {"chave": "Planilha", "dono": "Bia Lima"})

    def test_ultimo_uso(self):
        self.assertIsNone(self.chave_da_bia.usada_em)
        self.assertEqual(self.pedir("get", "inicio").status_code, 200)
        self.chave_da_bia.refresh_from_db()
        usada_em = self.chave_da_bia.usada_em
        self.assertIsNotNone(usada_em)
        # within a minute, a request does not write again
        servicos.marcar_uso(self.chave_da_bia)
        self.chave_da_bia.refresh_from_db()
        self.assertEqual(self.chave_da_bia.usada_em, usada_em)

    def test_quem_sai_perde_as_chaves(self):
        organizacoes.remover_membro(membro_de(self.organizacao, self.bia), por=self.ana)
        self.assertFalse(ChaveDeApi.objects.filter(usuario=self.bia).exists())
        self.assertTrue(ChaveDeApi.objects.filter(usuario=self.ana).exists())

    def test_conta_retomada(self):
        """The account went to its email's owner: the keys someone else made with it stop working."""
        conta_retomada.send(sender=None, usuario=self.bia)
        self.assertEqual(self.pedir("get", "inicio").status_code, 401)
        self.assertEqual(self.pedir("get", "inicio", texto=self.texto_da_ana).status_code, 200)
        self.assertTrue(RegistroDeAuditoria.objects.filter(acao="api_chave_revogada", autor=None).exists())

    def test_dados_pessoais(self):
        [item] = servicos.dados_pessoais(self.bia, [self.organizacao.pk])["chaves_de_api"]
        self.assertEqual(item["nome"], "Planilha")
        self.assertEqual(item["organizacao"], self.slug)
        self.assertNotIn("hash", item)


class AcessoTestes(Base):
    def test_sem_chave(self):
        resposta = self.pedir("get", "inicio", texto="")
        self.assertEqual(resposta.status_code, 401)
        self.assertEqual(resposta.json()["erro"]["codigo"], "chave_ausente")
        self.assertIn("Bearer", resposta["WWW-Authenticate"])
        # the browser's session does not count: only a key
        self.client.force_login(self.bia)
        self.assertEqual(self.pedir("get", "inicio", texto="").status_code, 401)

    def test_sem_csrf(self):
        # a key, not a cookie, authenticates the request, so the API needs no CSRF token
        cliente = Client(enforce_csrf_checks=True)
        resposta = cliente.post(
            self.endereco("cards"),
            data=json.dumps({"titulo": "Pelo script"}),
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {self.texto_da_bia}",
        )
        self.assertEqual(resposta.status_code, 201)

    def test_chave_invalida(self):
        for texto in ("cdm_errada", "Basic abc"):
            with self.subTest(texto=texto):
                resposta = self.pedir("get", "inicio", texto=texto)
                self.assertEqual(resposta.status_code, 401)
        servicos.revogar_chave(self.chave_da_bia, self.bia)
        self.assertEqual(self.pedir("get", "inicio").json()["erro"]["codigo"], "chave_invalida")

    def test_chave_de_outra_organizacao(self):
        outra, carla = organizacao_com_admin("Outra", "carla@example.com")
        outra.estado_dos_modulos = {"api": True}
        outra.save()
        _chave, texto = servicos.criar_chave(outra, carla, "Dela")
        self.assertEqual(self.pedir("get", "inicio", texto=texto).status_code, 401)

    def test_pessoa_desativada(self):
        self.bia.is_active = False
        self.bia.save()
        self.assertEqual(self.pedir("get", "inicio").status_code, 401)

    def test_modulo_desligado(self):
        self.organizacao.estado_dos_modulos = {"api": False}
        self.organizacao.save()
        resposta = self.pedir("get", "inicio")
        self.assertEqual(resposta.status_code, 404)
        self.assertEqual(resposta.json()["erro"]["codigo"], "modulo_desligado")

    def test_perfil_sem_a_api(self):
        leitura = organizacoes.criar_perfil(self.organizacao, "Leitura", ["fluxos.ver_publicos"])
        organizacoes.alterar_papel(membro_de(self.organizacao, self.bia), f"perfil:{leitura.pk}")
        self.assertEqual(self.pedir("get", "inicio").json()["erro"]["codigo"], "sem_permissao")

    def test_somente_leitura(self):
        _chave, texto = servicos.criar_chave(self.organizacao, self.bia, "Leitura", somente_leitura=True)
        self.assertEqual(self.pedir("get", "cards", texto=texto).status_code, 200)
        resposta = self.pedir("post", "cards", texto=texto, dados={"titulo": "Novo"})
        self.assertEqual(resposta.status_code, 403)
        self.assertEqual(resposta.json()["erro"]["codigo"], "somente_leitura")

    def test_metodo(self):
        resposta = self.pedir("delete", "cards")
        self.assertEqual(resposta.status_code, 405)
        self.assertEqual(resposta["Allow"], "GET, POST")

    def test_limite(self):
        with mock.patch("api.acesso.LIMITE_POR_MINUTO", 2):
            self.assertEqual(self.pedir("get", "inicio").status_code, 200)
            self.assertEqual(self.pedir("get", "inicio").status_code, 200)
            resposta = self.pedir("get", "inicio")
        self.assertEqual(resposta.status_code, 429)
        self.assertEqual(resposta["Retry-After"], "60")

    def test_json_invalido(self):
        for corpo in ("{nao e json", "[1, 2]"):
            with self.subTest(corpo=corpo):
                resposta = self.pedir("post", "cards", corpo=corpo)
                self.assertEqual(resposta.status_code, 400)
                self.assertEqual(resposta.json()["erro"]["codigo"], "json_invalido")

    def test_nao_encontrado(self):
        resposta = self.pedir("get", "card", 999)
        self.assertEqual(resposta.status_code, 404)
        self.assertEqual(resposta.json()["erro"]["codigo"], "nao_encontrado")

    def test_vocabulario(self):
        self.organizacao.vocabulario = {"pt-br": {"card": "chamado"}}
        self.organizacao.save()
        resposta = self.pedir("post", "cards", dados={"titulo": "  "}, HTTP_ACCEPT_LANGUAGE="pt-br")
        self.assertEqual(resposta.status_code, 400)


class LeituraTestes(Base):
    def test_inicio(self):
        dados = self.pedir("get", "inicio").json()
        self.assertEqual(dados["organizacao"]["slug"], self.slug)
        self.assertEqual(dados["pessoa"], {"id": self.bia.pk, "nome": "Bia Lima"})
        self.assertEqual(dados["chave"]["nome"], "Planilha")
        self.assertIn("cards.criar", dados["permissoes"])
        self.assertTrue(dados["enderecos"]["cards"].endswith(self.endereco("cards")))

    def test_fluxos(self):
        privado = fluxo(self.organizacao, self.ana, nome="Diretoria", privado=True)
        arquivado = fluxo(self.organizacao, self.ana, nome="Antigo")
        arquivado.arquivado = True
        arquivado.save()
        dados = self.pedir("get", "fluxos").json()
        self.assertEqual([item["nome"] for item in dados["resultados"]], ["Comercial"])
        self.assertEqual([coluna["nome"] for coluna in dados["resultados"][0]["colunas"]], ["Entrada", "Fazendo", "Feito"])
        self.assertEqual(len(self.pedir("get", "fluxos", arquivados=1).json()["resultados"]), 2)
        self.assertEqual(self.pedir("get", "fluxo", self.quadro.pk).json()["colunas"][2]["tipo"], "finalizado")
        fazendo = self.quadro.colunas.get(nome="Fazendo")
        fazendo.responsavel, fazendo.instrucoes = self.ana, "Um por vez"
        fazendo.save()
        coluna = self.pedir("get", "fluxo", self.quadro.pk).json()["colunas"][1]
        self.assertEqual((coluna["responsavel"], coluna["instrucoes"]), ({"id": self.ana.pk, "nome": "Ana Souza"}, "Um por vez"))
        self.assertEqual(self.pedir("get", "fluxo", privado.pk).status_code, 404)
        # the admin sees the private flow
        nomes = [item["nome"] for item in self.pedir("get", "fluxos", texto=self.texto_da_ana).json()["resultados"]]
        self.assertEqual(nomes, ["Comercial", "Diretoria"])

    def test_cards(self):
        proposta = self.card("Proposta da padaria")
        trabalho.editar_card(proposta, self.ana, lider=self.bia, prazo=timezone.localdate())
        self.card("Site da escola", coluna=self.fazendo)
        segredo = self.card("Segredo")
        trabalho.editar_card(segredo, self.ana, secreto=True)
        dados = self.pedir("get", "cards").json()
        self.assertEqual(dados["total"], 2)
        self.assertEqual({item["titulo"] for item in dados["resultados"]}, {"Proposta da padaria", "Site da escola"})
        item = self.pedir("get", "card", proposta.numero).json()
        self.assertEqual(item["lider"], {"id": self.bia.pk, "nome": "Bia Lima"})
        self.assertEqual(item["fluxos"][0]["coluna_nome"], "Entrada")
        self.assertTrue(item["url"].endswith(reverse("trabalho:card", args=[self.slug, proposta.numero])))
        self.assertEqual(self.pedir("get", "card", segredo.numero).status_code, 404)

    def test_filtros_dos_cards(self):
        proposta = self.card("Proposta da padaria")
        urgente = trabalho.criar_tag(self.organizacao, "Urgente", "vermelho")
        trabalho.editar_card(proposta, self.ana, lider=self.bia, tags=[urgente])
        site = self.card("Site da escola", coluna=self.fazendo)
        trabalho.alterar_status(site, Card.Status.FINALIZADO, self.ana)
        sem_fluxo = trabalho.criar_card(self.organizacao, "Ideia solta", self.ana)
        privado = fluxo(self.organizacao, self.ana, nome="Diretoria", privado=True)
        trabalho.vincular_card(proposta, privado.colunas.first(), self.ana)

        def titulos(**filtros):
            return {item["titulo"] for item in self.pedir("get", "cards", **filtros).json()["resultados"]}

        self.assertEqual(titulos(fluxo=self.quadro.pk), {"Proposta da padaria", "Site da escola"})
        self.assertEqual(titulos(fluxo=privado.pk), set())
        self.assertEqual(titulos(coluna=self.fazendo.pk), {"Site da escola"})
        self.assertEqual(titulos(status="finalizado"), {"Site da escola"})
        self.assertEqual(titulos(tag=urgente.pk), {"Proposta da padaria"})
        self.assertEqual(titulos(lider="eu"), {"Proposta da padaria"})
        self.assertEqual(titulos(lider="nenhum"), {"Site da escola", "Ideia solta"})
        self.assertEqual(titulos(busca="padaria"), {"Proposta da padaria"})
        self.assertEqual(titulos(busca=f"%23{sem_fluxo.numero}"), {"Ideia solta"})
        Card.objects.filter(pk=site.pk).update(atualizado_em=timezone.now() - timedelta(days=3))
        desde = (timezone.now() - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%S")
        self.assertEqual(titulos(atualizados_desde=desde), {"Proposta da padaria", "Ideia solta"})
        # the card is in a private flow the person does not see: that flow stays out
        [item] = self.pedir("get", "cards", busca="padaria").json()["resultados"]
        self.assertEqual([vinculo["fluxo_nome"] for vinculo in item["fluxos"]], ["Comercial"])
        for filtros in ({"status": "talvez"}, {"atualizados_desde": "ontem"}, {"fluxo": "x"}):
            with self.subTest(filtros=filtros):
                self.assertEqual(self.pedir("get", "cards", **filtros).status_code, 400)

    def test_paginas(self):
        for numero in range(3):
            self.card(f"Card {numero}")
        dados = self.pedir("get", "cards", por_pagina=2).json()
        self.assertEqual((dados["total"], dados["paginas"], len(dados["resultados"])), (3, 2, 2))
        self.assertIsNone(dados["anterior"])
        self.assertIn("pagina=2", dados["proxima"])
        segunda = self.pedir("get", "cards", por_pagina=2, pagina=2).json()
        self.assertEqual(len(segunda["resultados"]), 1)
        self.assertIsNone(segunda["proxima"])
        self.assertEqual(self.pedir("get", "cards", pagina=9).status_code, 404)

    def test_tarefas(self):
        card = self.card("Proposta")
        minha = trabalho.criar_tarefa(self.organizacao, "Ligar", self.ana, card=card, responsavel=self.bia)
        trabalho.criar_tarefa(self.organizacao, "Orçar", self.ana, card=card)
        trabalho.criar_tarefa(self.organizacao, "Particular", self.ana, card=card, privada=True)
        feita = trabalho.criar_tarefa(self.organizacao, "Briefing", self.ana, card=card, responsavel=self.bia)
        trabalho.concluir_tarefa(feita, self.bia)

        def titulos(**filtros):
            return [item["titulo"] for item in self.pedir("get", "tarefas", **filtros).json()["resultados"]]

        self.assertEqual(set(titulos()), {"Ligar", "Orçar", "Briefing"})
        self.assertEqual(titulos(responsavel="eu", concluidas=0), ["Ligar"])
        self.assertEqual(titulos(concluidas=1), ["Briefing"])
        self.assertEqual(titulos(responsavel="nenhum"), ["Orçar"])
        do_card = self.pedir("get", "tarefas_do_card", card.numero).json()["resultados"]
        # the open ones first
        self.assertEqual(do_card[-1]["titulo"], "Briefing")
        item = self.pedir("get", "tarefa", minha.pk).json()
        self.assertEqual((item["card"], item["responsavel"]["nome"], item["concluida"]), (card.numero, "Bia Lima", False))

    def test_comentarios_tags_e_pessoas(self):
        card = self.card("Proposta")
        trabalho.comentar(card, self.ana, "Primeiro")
        trabalho.comentar(card, self.bia, "Segundo")
        comentarios = self.pedir("get", "comentarios", card.numero).json()["resultados"]
        self.assertEqual([item["texto"] for item in comentarios], ["Primeiro", "Segundo"])
        trabalho.criar_tag(self.organizacao, "Urgente", "vermelho")
        self.assertEqual(self.pedir("get", "tags").json()["resultados"][0]["cor"], "vermelho")
        pessoas = self.pedir("get", "pessoas").json()["resultados"]
        self.assertEqual([item["nome"] for item in pessoas], ["Ana Souza", "Bia Lima"])
        self.assertNotIn("email", pessoas[0])
        # emails only for admins
        pessoas = self.pedir("get", "pessoas", texto=self.texto_da_ana).json()["resultados"]
        self.assertEqual(pessoas[1]["email"], "bia@example.com")


class EscritaTestes(Base):
    def test_criar_card(self):
        resposta = self.pedir("post", "cards", dados={"titulo": "Pedido do site", "coluna": self.entrada.pk})
        self.assertEqual(resposta.status_code, 201)
        dados = resposta.json()
        card = Card.objects.get(numero=dados["numero"])
        self.assertEqual((card.titulo, card.criado_por), ("Pedido do site", self.bia))
        self.assertEqual(dados["fluxos"][0]["coluna"], self.entrada.pk)
        self.assertTrue(card.eventos.filter(tipo=Evento.Tipo.CRIADO, autor=self.bia).exists())

    def test_criar_card_completo(self):
        urgente = trabalho.criar_tag(self.organizacao, "Urgente", "vermelho")
        pai = self.card("Projeto")
        resposta = self.pedir(
            "post",
            "cards",
            dados={
                "titulo": "Briefing",
                "descricao": "Pelo telefone",
                "prazo": "2027-01-15",
                "lider": self.ana.pk,
                "equipe": [self.bia.pk],
                "tags": [urgente.pk],
                "card_pai": pai.numero,
            },
        )
        self.assertEqual(resposta.status_code, 201, resposta.content)
        card = Card.objects.get(numero=resposta.json()["numero"])
        self.assertEqual((card.descricao, str(card.prazo), card.lider, card.card_pai), ("Pelo telefone", "2027-01-15", self.ana, pai))
        self.assertEqual(list(card.equipe.all()), [self.bia])
        self.assertFalse(card.vinculos.exists())

    def test_criar_card_invalido(self):
        for dados, campo in (
            ({"titulo": ""}, "titulo"),
            ({"titulo": "Novo", "lider": 9999}, "lider"),
            ({"titulo": "Novo", "coluna": 9999}, "coluna"),
            ({"titulo": "Novo", "prazo": "amanhã"}, "prazo"),
            ({"titulo": "Novo", "card_pai": 9999}, "card_pai"),
        ):
            with self.subTest(dados=dados):
                resposta = self.pedir("post", "cards", dados=dados)
                self.assertEqual(resposta.status_code, 400)
                self.assertIn(campo, resposta.json()["erro"]["campos"])
        resposta = self.pedir("post", "cards", dados={"titulo": "Novo", "cor": "azul"})
        self.assertEqual(resposta.json()["erro"]["codigo"], "campos_desconhecidos")
        self.assertFalse(Card.objects.exists())

    def test_permissoes_ao_criar(self):
        so_criar = organizacoes.criar_perfil(self.organizacao, "Só criar", ["fluxos.ver_publicos", "cards.criar", "api.usar"])
        organizacoes.alterar_papel(membro_de(self.organizacao, self.bia), f"perfil:{so_criar.pk}")
        self.assertEqual(self.pedir("post", "cards", dados={"titulo": "Só o título"}).status_code, 201)
        # the other fields are an edit
        resposta = self.pedir("post", "cards", dados={"titulo": "Com líder", "lider": self.ana.pk})
        self.assertEqual(resposta.status_code, 403)

    def test_recursos_desligados(self):
        self.organizacao.recursos_desligados = ["cards_secretos", "cards_filhos", "tarefas_privadas", "grupos_de_tarefas"]
        self.organizacao.save()
        card = self.card("Proposta")
        for nome, args, dados in (
            ("cards", (), {"titulo": "Filho", "card_pai": card.numero}),
            ("card", (card.numero,), {"secreto": True}),
            ("tarefas_do_card", (card.numero,), {"titulo": "Ligar", "privada": True}),
            ("tarefas_do_card", (card.numero,), {"titulo": "Ligar", "grupo": 1}),
        ):
            with self.subTest(nome=nome, dados=dados):
                resposta = self.pedir("post" if nome != "card" else "patch", nome, *args, dados=dados)
                self.assertEqual(resposta.json()["erro"]["codigo"], "recurso_desligado")

    def test_marcos_de_entrega(self):
        card = self.card("Proposta")
        criada = self.pedir("post", "tarefas_do_card", card.numero, dados={"titulo": "Layout", "marco": True}).json()
        outra = self.pedir("post", "tarefas_do_card", card.numero, dados={"titulo": "Ligar"}).json()
        self.assertEqual((criada["marco"], outra["marco"]), (True, False))
        for valor, esperada in (("1", criada), ("0", outra)):
            resultados = self.pedir("get", "tarefas", marcos=valor).json()["resultados"]
            self.assertEqual([tarefa["id"] for tarefa in resultados], [esperada["id"]])
        self.assertFalse(self.pedir("patch", "tarefa", criada["id"], dados={"marco": False}).json()["marco"])
        self.organizacao.recursos_desligados = ["marcos"]
        self.organizacao.save()
        resposta = self.pedir("patch", "tarefa", criada["id"], dados={"marco": True})
        self.assertEqual(resposta.json()["erro"]["codigo"], "recurso_desligado")

    def test_tags_em_tarefas(self):
        card = self.card("Proposta")
        dados = {"titulo": "Ligar", "tags": [1]}
        self.assertEqual(self.pedir("post", "tarefas_do_card", card.numero, dados=dados).status_code, 400, "there are no tags")
        urgente = trabalho.criar_tag(self.organizacao, "Urgente", "vermelho")
        dados["tags"] = [urgente.pk]
        criada = self.pedir("post", "tarefas_do_card", card.numero, dados=dados).json()
        self.assertEqual(criada["tags"], [{"id": urgente.pk, "nome": "Urgente", "cor": "vermelho"}])
        trabalho.criar_tarefa(self.organizacao, "Sem tag", self.ana, card=card)
        filtradas = self.pedir("get", "tarefas", tag=urgente.pk).json()["resultados"]
        self.assertEqual([tarefa["id"] for tarefa in filtradas], [criada["id"]])
        self.assertEqual(self.pedir("patch", "tarefa", criada["id"], dados={"titulo": "Ligar já"}).json()["tags"], criada["tags"])
        self.assertEqual(self.pedir("patch", "tarefa", criada["id"], dados={"tags": []}).json()["tags"], [])
        self.organizacao.recursos_desligados = ["tags_em_tarefas"]
        self.organizacao.save()
        resposta = self.pedir("patch", "tarefa", criada["id"], dados={"tags": [urgente.pk]})
        self.assertEqual(resposta.json()["erro"]["codigo"], "recurso_desligado")

    def test_hora_nas_tarefas(self):
        card = self.card("Proposta")
        dados = {"titulo": "Ligar", "prazo": "2027-01-10", "hora": "14:30"}
        criada = self.pedir("post", "tarefas_do_card", card.numero, dados=dados).json()
        self.assertEqual((criada["prazo"], criada["hora"]), ("2027-01-10", "14:30"))
        # a time alone goes on the day the task already has
        mudada = self.pedir("patch", "tarefa", criada["id"], dados={"hora": "09:00"}).json()
        self.assertEqual((mudada["prazo"], mudada["hora"]), ("2027-01-10", "09:00"))
        mudada = self.pedir("patch", "tarefa", criada["id"], dados={"prazo": None}).json()
        self.assertEqual((mudada["prazo"], mudada["hora"]), (None, None))
        self.assertEqual(self.pedir("patch", "tarefa", criada["id"], dados={"hora": "09:00"}).status_code, 400)
        self.assertEqual(
            self.pedir("post", "tarefas_do_card", card.numero, dados={"titulo": "Ligar", "hora": "14:30"}).status_code, 400
        )
        self.organizacao.recursos_desligados = ["hora_nas_tarefas"]
        self.organizacao.save()
        resposta = self.pedir("post", "tarefas_do_card", card.numero, dados=dados)
        self.assertEqual(resposta.json()["erro"]["codigo"], "recurso_desligado")
        del dados["hora"]
        self.assertEqual(self.pedir("post", "tarefas_do_card", card.numero, dados=dados).status_code, 201)

    def test_tarefa_vira_card(self):
        card = self.card("Proposta")
        tarefa = trabalho.criar_tarefa(self.organizacao, "Orçar a gráfica", self.bia, card=card, responsavel=self.bia)
        for dados in ({"filho": "sim"}, {"coluna": 999999}, {"outro": 1}):
            with self.subTest(dados=dados):
                self.assertEqual(self.pedir("post", "virar_card", tarefa.pk, dados=dados).status_code, 400)
        resposta = self.pedir("post", "virar_card", tarefa.pk, dados={"coluna": self.fazendo.pk})
        self.assertEqual(resposta.status_code, 201, resposta.content)
        novo = resposta.json()
        self.assertEqual((novo["titulo"], novo["card_pai"], novo["lider"]["id"]), ("Orçar a gráfica", card.numero, self.bia.pk))
        self.assertEqual([item["coluna"] for item in novo["fluxos"]], [self.fazendo.pk])
        self.assertEqual(self.pedir("get", "tarefa", tarefa.pk).status_code, 404)

        solta = trabalho.criar_tarefa(self.organizacao, "Festa", self.bia, responsavel=self.bia)
        self.assertEqual(self.pedir("post", "virar_card", solta.pk, dados={"filho": True}).status_code, 400)
        trabalho.concluir_tarefa(solta, self.bia)
        self.assertEqual(self.pedir("post", "virar_card", solta.pk, dados={}).status_code, 400)
        trabalho.reabrir_tarefa(solta, self.bia)
        self.organizacao.recursos_desligados = ["tarefa_vira_card"]
        self.organizacao.save()
        self.assertEqual(self.pedir("post", "virar_card", solta.pk, dados={}).json()["erro"]["codigo"], "recurso_desligado")

    def test_editar_card(self):
        card = self.card("Proposta")
        urgente = trabalho.criar_tag(self.organizacao, "Urgente", "vermelho")
        resposta = self.pedir(
            "patch", "card", card.numero, dados={"titulo": "Proposta revista", "tags": [urgente.pk], "status": "finalizado"}
        )
        self.assertEqual(resposta.status_code, 200, resposta.content)
        card.refresh_from_db()
        self.assertEqual((card.titulo, card.status), ("Proposta revista", "finalizado"))
        self.assertEqual(list(card.tags.all()), [urgente])
        editado = card.eventos.get(tipo=Evento.Tipo.EDITADO)
        self.assertEqual((editado.autor, sorted(editado.dados["campos"])), (self.bia, ["tags", "titulo"]))
        self.assertTrue(card.eventos.filter(tipo=Evento.Tipo.STATUS).exists())
        # the fields not sent stay as they were
        self.pedir("patch", "card", card.numero, dados={"prazo": None})
        card.refresh_from_db()
        self.assertEqual(card.titulo, "Proposta revista")
        for dados in ({"status": "talvez"}, {"numero": 5}, {"titulo": ""}):
            with self.subTest(dados=dados):
                self.assertEqual(self.pedir("patch", "card", card.numero, dados=dados).status_code, 400)

    def test_tornar_secreto(self):
        card = self.card("Proposta")
        resposta = self.pedir("patch", "card", card.numero, dados={"secreto": True})
        # Bia does not take part in the card, but still gets the answer for the change she made
        self.assertEqual(resposta.status_code, 200)
        self.assertTrue(resposta.json()["secreto"])
        self.assertEqual(self.pedir("get", "card", card.numero).status_code, 404)

    def test_mover(self):
        card = self.card("Proposta")
        outro = self.card("Site", coluna=self.fazendo)
        resposta = self.pedir("post", "mover", card.numero, dados={"coluna": self.fazendo.pk, "antes_de": outro.numero})
        self.assertEqual(resposta.status_code, 200, resposta.content)
        self.assertEqual(resposta.json()["fluxos"][0]["coluna"], self.fazendo.pk)
        ordem = list(self.fazendo.vinculos.order_by("posicao").values_list("card__titulo", flat=True))
        self.assertEqual(ordem, ["Proposta", "Site"])
        self.assertTrue(card.eventos.filter(tipo=Evento.Tipo.MOVIDO, autor=self.bia).exists())
        outro_fluxo = fluxo(self.organizacao, self.ana, nome="Produção")
        resposta = self.pedir("post", "mover", card.numero, dados={"coluna": outro_fluxo.colunas.first().pk})
        self.assertEqual(resposta.json()["erro"]["codigo"], "fora_do_fluxo")
        resposta = self.pedir("post", "mover", card.numero, dados={"coluna": self.feito.pk, "antes_de": 9999})
        self.assertIn("antes_de", resposta.json()["erro"]["campos"])
        self.assertEqual(self.pedir("post", "mover", card.numero, dados={"coluna": "x"}).status_code, 400)

    def test_comentar(self):
        card = self.card("Proposta")
        resposta = self.pedir("post", "comentarios", card.numero, dados={"texto": "Cliente aprovou"})
        self.assertEqual(resposta.status_code, 201)
        self.assertEqual(resposta.json()["autor"]["id"], self.bia.pk)
        self.assertTrue(card.eventos.filter(tipo=Evento.Tipo.COMENTARIO, texto="Cliente aprovou").exists())
        for dados in ({"texto": "  "}, {}):
            with self.subTest(dados=dados):
                self.assertEqual(self.pedir("post", "comentarios", card.numero, dados=dados).status_code, 400)

    def test_tarefas(self):
        card = self.card("Proposta")
        resposta = self.pedir(
            "post",
            "tarefas_do_card",
            card.numero,
            dados={"titulo": "Ligar", "responsavel": self.bia.pk, "prazo": "2027-01-10", "prioridade": 4},
        )
        self.assertEqual(resposta.status_code, 201, resposta.content)
        tarefa = Tarefa.objects.get(pk=resposta.json()["id"])
        self.assertEqual((tarefa.responsavel, tarefa.prioridade, tarefa.criada_por), (self.bia, 4, self.bia))
        resposta = self.pedir("patch", "tarefa", tarefa.pk, dados={"concluida": True})
        self.assertTrue(resposta.json()["concluida"])
        self.assertTrue(self.pedir("patch", "tarefa", tarefa.pk, dados={"concluida": False}).json()["concluida"] is False)
        self.assertEqual(self.pedir("patch", "tarefa", tarefa.pk, dados={"concluida": "sim"}).status_code, 400)
        resposta = self.pedir("post", "tarefas_do_card", card.numero, dados={"titulo": "", "prioridade": 9})
        self.assertEqual(set(resposta.json()["erro"]["campos"]), {"titulo", "prioridade"})

    def test_duplicar_e_apagar_card(self):
        card = self.card("Proposta")
        trabalho.criar_tarefa(self.organizacao, "Ligar", self.ana, card=card)
        resposta = self.pedir("post", "duplicar", card.numero, dados={"titulo": "Outra", "tarefas": False})
        self.assertEqual(resposta.status_code, 201, resposta.content)
        copia = Card.objects.get(numero=resposta.json()["numero"])
        self.assertEqual((copia.titulo, copia.tarefas.count(), copia.vinculos.count()), ("Outra", 0, card.vinculos.count()))
        noutra = self.pedir("post", "duplicar", card.numero, dados={"coluna": self.entrada.pk}).json()
        self.assertEqual((noutra["titulo"], noutra["fluxos"][0]["coluna"]), ("Proposta", self.entrada.pk))
        for errados in ({"titulo": 3}, {"titulo": " "}, {"tarefas": "sim"}, {"coluna": 99999}, {"copias": 2}):
            with self.subTest(errados=errados):
                self.assertEqual(self.pedir("post", "duplicar", card.numero, dados=errados).status_code, 400)
        # Bia deletes the copy she made, not the card with other people's work
        self.assertEqual(self.pedir("delete", "card", copia.numero).status_code, 204)
        self.assertFalse(Card.objects.filter(pk=copia.pk).exists())
        self.assertEqual(self.pedir("delete", "card", card.numero).status_code, 403)

    def test_editar_e_apagar_comentario(self):
        card = self.card("Proposta")
        da_ana, da_bia = trabalho.comentar(card, self.ana, "Da Ana"), trabalho.comentar(card, self.bia, "Da Bia")
        self.assertIsNone(self.pedir("get", "comentario", card.numero, da_bia.pk).json()["editado_em"])
        resposta = self.pedir("patch", "comentario", card.numero, da_bia.pk, dados={"texto": "Da Bia, corrigido"})
        self.assertEqual(resposta.json()["texto"], "Da Bia, corrigido")
        self.assertEqual(resposta.json()["mencoes"], [])
        self.assertIsNotNone(resposta.json()["editado_em"])
        resposta = self.pedir("patch", "comentario", card.numero, da_bia.pk, dados={"texto": "Veja, @Ana"})
        self.assertEqual(resposta.json()["mencoes"], [self.ana.pk])
        self.assertEqual(self.pedir("patch", "comentario", card.numero, da_bia.pk, dados={"texto": 3}).status_code, 400)
        self.assertEqual(self.pedir("patch", "comentario", card.numero, da_ana.pk, dados={"texto": "X"}).status_code, 403)
        self.assertEqual(self.pedir("delete", "comentario", card.numero, da_ana.pk).status_code, 403)
        self.assertEqual(self.pedir("delete", "comentario", card.numero, da_bia.pk).status_code, 204)
        self.assertEqual(self.pedir("get", "comentario", card.numero, da_bia.pk).status_code, 404)
        self.assertEqual(self.pedir("get", "comentario", card.numero + 1, da_ana.pk).status_code, 404)

    def test_editar_e_apagar_tarefa(self):
        card = self.card("Proposta")
        tarefa = trabalho.criar_tarefa(self.organizacao, "Ligar", self.ana, card=card, responsavel=self.ana)
        resposta = self.pedir(
            "patch", "tarefa", tarefa.pk,
            dados={"titulo": "Ligar já", "descricao": "Antes das 10h", "prazo": "2027-01-10", "responsavel": None, "concluida": True},
        )
        self.assertEqual(resposta.status_code, 200, resposta.content)
        dados = resposta.json()
        self.assertEqual(
            (dados["titulo"], dados["descricao"], dados["prazo"], dados["responsavel"], dados["concluida"], dados["prioridade"]),
            ("Ligar já", "Antes das 10h", "2027-01-10", None, True, 2),
        )
        evento = card.eventos.get(tipo=Evento.Tipo.TAREFA_EDITADA)
        self.assertEqual(evento.dados["campos"], ["titulo", "descricao", "prazo", "responsavel"])
        for errados in ({"titulo": ""}, {"descricao": 3}, {"concluida": None}, {"card": 2}, {"privada": True, "grupo": 99999}):
            with self.subTest(errados=errados):
                self.assertEqual(self.pedir("patch", "tarefa", tarefa.pk, dados=errados).status_code, 400)
        self.assertEqual(self.pedir("delete", "tarefa", tarefa.pk).status_code, 204)
        self.assertEqual(self.pedir("get", "tarefa", tarefa.pk).status_code, 404)

    def test_quem_edita_tarefas(self):
        da_ana = trabalho.criar_tarefa(self.organizacao, "Orçar", self.ana, card=self.card("Proposta"), responsavel=self.bia)
        da_bia = trabalho.criar_tarefa(self.organizacao, "Minha", self.bia, responsavel=self.bia)
        perfil = organizacoes.criar_perfil(self.organizacao, "Equipe", ["fluxos.ver_publicos", "api.usar"])
        organizacoes.alterar_papel(membro_de(self.organizacao, self.bia), f"perfil:{perfil.pk}")
        self.assertEqual(self.pedir("patch", "tarefa", da_ana.pk, dados={"concluida": True}).status_code, 200)
        self.assertEqual(self.pedir("patch", "tarefa", da_ana.pk, dados={"titulo": "X"}).status_code, 403)
        self.assertEqual(self.pedir("delete", "tarefa", da_ana.pk).status_code, 403)
        self.assertEqual(self.pedir("patch", "tarefa", da_bia.pk, dados={"titulo": "X"}).json()["titulo"], "X")
        # given to someone else, a loose task leaves their sight only if they did not create it
        self.assertEqual(self.pedir("patch", "tarefa", da_bia.pk, dados={"responsavel": self.ana.pk}).status_code, 200)
        self.assertEqual(self.pedir("delete", "tarefa", da_bia.pk).status_code, 204)

    def test_quem_conclui_tarefas(self):
        card = self.card("Proposta")
        da_ana = trabalho.criar_tarefa(self.organizacao, "Orçar", self.ana, card=card, responsavel=self.ana)
        sem_gerenciar = organizacoes.criar_perfil(
            self.organizacao, "Equipe", ["fluxos.ver_publicos", "cards.criar", "api.usar"]
        )
        organizacoes.alterar_papel(membro_de(self.organizacao, self.bia), f"perfil:{sem_gerenciar.pk}")
        self.assertEqual(self.pedir("patch", "tarefa", da_ana.pk, dados={"concluida": True}).status_code, 403)
        self.assertEqual(self.pedir("post", "tarefas_do_card", card.numero, dados={"titulo": "X"}).status_code, 403)


class PaginasTestes(Base):
    def test_lista(self):
        self.client.force_login(self.bia)
        resposta = self.client.get(reverse("api:chaves", args=[self.slug]))
        self.assertContains(resposta, "Planilha")
        self.assertContains(resposta, self.chave_da_bia.prefixo)
        self.assertNotContains(resposta, "Backup noturno")
        self.assertNotContains(resposta, self.texto_da_bia)
        # admins see everyone's keys
        self.client.force_login(self.ana)
        resposta = self.client.get(reverse("api:chaves", args=[self.slug]))
        self.assertContains(resposta, "Planilha")
        self.assertContains(resposta, "Backup noturno")

    def test_criar(self):
        self.client.force_login(self.bia)
        resposta = self.client.post(
            reverse("api:chaves", args=[self.slug]), {"nome": "Script", "validade": "30", "somente_leitura": "on"}
        )
        chave = ChaveDeApi.objects.get(nome="Script")
        self.assertTrue(chave.somente_leitura)
        self.assertAlmostEqual(chave.expira_em, timezone.now() + timedelta(days=30), delta=timedelta(minutes=1))
        texto = resposta.context["texto"]
        self.assertContains(resposta, texto)
        self.assertEqual(servicos.chave_ativa(texto), chave)
        resposta = self.client.post(reverse("api:chaves", args=[self.slug]), {"nome": "Sem prazo", "validade": "0"})
        self.assertIsNone(ChaveDeApi.objects.get(nome="Sem prazo").expira_em)

    def test_maximo(self):
        self.client.force_login(self.bia)
        with mock.patch("api.views.MAXIMO_DE_CHAVES_ATIVAS", 1):
            resposta = self.client.post(reverse("api:chaves", args=[self.slug]), {"nome": "Outra", "validade": "90"})
        self.assertContains(resposta, "Revogue uma antes")
        self.assertFalse(ChaveDeApi.objects.filter(nome="Outra").exists())

    def test_revogar(self):
        self.client.force_login(self.bia)
        # someone else's key: only admins
        resposta = self.client.post(reverse("api:revogar", args=[self.slug, self.chave_da_ana.pk]))
        self.assertEqual(resposta.status_code, 404)
        resposta = self.client.post(reverse("api:revogar", args=[self.slug, self.chave_da_bia.pk]))
        self.assertRedirects(resposta, reverse("api:chaves", args=[self.slug]))
        self.chave_da_bia.refresh_from_db()
        self.assertIsNotNone(self.chave_da_bia.revogada_em)
        self.client.force_login(self.ana)
        outra, _texto = servicos.criar_chave(self.organizacao, self.bia, "Outra")
        self.client.post(reverse("api:revogar", args=[self.slug, outra.pk]))
        outra.refresh_from_db()
        self.assertEqual(outra.revogada_por, self.ana)

    def test_revogar_sem_a_permissao(self):
        leitura = organizacoes.criar_perfil(self.organizacao, "Leitura", ["fluxos.ver_publicos"])
        organizacoes.alterar_papel(membro_de(self.organizacao, self.bia), f"perfil:{leitura.pk}")
        self.client.force_login(self.bia)
        self.assertEqual(self.client.get(reverse("api:chaves", args=[self.slug])).status_code, 403)
        resposta = self.client.post(reverse("api:revogar", args=[self.slug, self.chave_da_bia.pk]))
        self.assertRedirects(resposta, reverse("trabalho:painel", args=[self.slug]))

    def test_modulo_desligado(self):
        self.organizacao.estado_dos_modulos = {}
        self.organizacao.save()
        self.client.force_login(self.ana)
        self.assertEqual(self.client.get(reverse("api:chaves", args=[self.slug])).status_code, 404)

    def test_menu_e_configuracoes(self):
        self.client.force_login(self.ana)
        resposta = self.client.get(reverse("configuracoes", args=[self.slug]))
        self.assertContains(resposta, reverse("api:chaves", args=[self.slug]))
