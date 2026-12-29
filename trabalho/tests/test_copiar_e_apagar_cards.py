"""Copying a card, and deleting one for good: what goes along, who may and what stays."""

from datetime import date
from unittest import mock

from django.test import TestCase
from django.urls import reverse

from organizacoes import auditoria
from organizacoes import servicos as organizacoes
from organizacoes.models import RegistroDeAuditoria
from trabalho import servicos, sinais
from trabalho.models import Card, Evento, Tarefa

from .fabrica import fluxo, membro, membro_de, organizacao_com_admin


class Base(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.slug = self.organizacao.slug
        self.bia = membro(self.organizacao, "bia@example.com", nome="Bia")
        self.fluxo = fluxo(self.organizacao, self.ana)
        self.entrada, self.proposta = self.fluxo.colunas.order_by("ordem")[:2]
        self.card = servicos.criar_card(
            self.organizacao, "Site modelo", self.ana, coluna=self.proposta, descricao="Os passos de sempre."
        )

    def url(self, nome, card=None):
        return reverse(f"trabalho:{nome}", args=[self.slug, (card or self.card).numero])


class DuplicarTestes(Base):
    def setUp(self):
        super().setUp()
        self.tag = servicos.criar_tag(self.organizacao, "Site")
        servicos.editar_card(
            self.card, self.ana, lider=self.bia, equipe=[self.ana], tags=[self.tag], prazo=date(2027, 1, 20)
        )
        self.grupo = servicos.criar_grupo_de_tarefas(self.card, "Textos")
        feita = servicos.criar_tarefa(
            self.organizacao, "Escrever", self.ana, card=self.card, grupo=self.grupo, responsavel=self.bia,
            prazo=date(2027, 1, 10), descricao="Três páginas.",
        )
        servicos.concluir_tarefa(feita, self.bia)
        servicos.criar_tarefa(self.organizacao, "Desconto", self.ana, card=self.card, privada=True)
        servicos.comentar(self.card, self.ana, "Só do original")

    def dados(self, **mudancas):
        return {"copia-titulo": "Site da padaria", "copia-copias": 1, "copia-pessoas": "on", "copia-tarefas": "on", **mudancas}

    def test_pela_pagina(self):
        self.client.force_login(self.bia)
        self.assertContains(self.client.get(self.url("card")), "Duplicar o card")
        with self.captureOnCommitCallbacks(execute=True):
            resposta = self.client.post(self.url("duplicar_card"), self.dados(), follow=True)
        copia = Card.objects.get(titulo="Site da padaria")
        self.assertRedirects(resposta, self.url("card", copia))
        self.assertContains(resposta, f"criou o card, uma cópia do #{self.card.numero}.")
        self.assertEqual(
            (copia.descricao, copia.lider, list(copia.equipe.all()), list(copia.tags.all()), copia.prazo, copia.criado_por),
            ("Os passos de sempre.", self.bia, [self.ana], [self.tag], None, self.bia),
        )
        self.assertEqual(copia.vinculos.get().coluna, self.proposta)
        # Bia does not see Ana's private task, so it does not come along
        tarefa = copia.tarefas.get()
        self.assertEqual(
            (tarefa.titulo, tarefa.descricao, tarefa.grupo.nome, tarefa.responsavel, tarefa.concluida, tarefa.prazo),
            ("Escrever", "Três páginas.", "Textos", self.bia, False, None),
        )
        self.assertNotEqual(tarefa.grupo, self.grupo)
        self.assertFalse(copia.eventos.filter(tipo=Evento.Tipo.COMENTARIO).exists())

    def test_escolhas(self):
        self.client.force_login(self.ana)
        dados = self.dados(**{"copia-coluna": self.entrada.pk, "copia-copias": 3, "copia-prazos": "on"})
        del dados["copia-pessoas"]
        resposta = self.client.post(self.url("duplicar_card"), dados, follow=True)
        self.assertContains(resposta, "3 cópias criadas: #2, #3, #4.")
        copias = Card.objects.filter(titulo="Site da padaria")
        self.assertEqual({copia.vinculos.get().coluna for copia in copias}, {self.entrada})
        for copia in copias:
            self.assertEqual((copia.lider, copia.equipe.count(), copia.prazo), (None, 0, date(2027, 1, 20)))
            self.assertEqual(copia.tarefas.get(titulo="Escrever").prazo, date(2027, 1, 10))
            self.assertIsNone(copia.tarefas.get(titulo="Escrever").responsavel)
            self.assertTrue(copia.tarefas.get(titulo="Desconto").privada)

    def test_sem_tarefas(self):
        copia = servicos.duplicar_card(self.card, membro_de(self.organizacao, self.ana), "Outro", tarefas=False)
        self.assertFalse(copia.tarefas.exists() or copia.grupos_de_tarefas.exists() or copia.vinculos.exists())

    def test_formulario_invalido(self):
        self.client.force_login(self.ana)
        for errados in ({"copia-titulo": ""}, {"copia-copias": 11}, {"copia-coluna": 99999}):
            with self.subTest(errados=errados):
                resposta = self.client.post(self.url("duplicar_card"), self.dados(**errados), follow=True)
                self.assertContains(resposta, "Não deu para duplicar.")
        self.assertEqual(Card.objects.count(), 1)

    def test_fluxo_que_a_pessoa_nao_ve(self):
        escondido = fluxo(self.organizacao, self.ana, nome="Diretoria", privado=True)
        servicos.vincular_card(self.card, escondido.colunas.first(), self.ana)
        self.client.force_login(self.bia)
        # neither in the choices nor in the timeline, which said the card went into it
        self.assertNotContains(self.client.get(self.url("card")), "Diretoria")
        self.client.force_login(self.ana)
        self.assertContains(self.client.get(self.url("card")), "colocou o card em Diretoria")
        self.client.force_login(self.bia)
        self.client.post(self.url("duplicar_card"), self.dados())
        self.assertEqual(Card.objects.get(titulo="Site da padaria").vinculos.get().fluxo, self.fluxo)
        resposta = self.client.post(
            self.url("duplicar_card"), self.dados(**{"copia-coluna": escondido.colunas.first().pk}), follow=True
        )
        self.assertContains(resposta, "Não deu para duplicar.")

    def test_card_secreto_com_pai(self):
        pai = servicos.criar_card(self.organizacao, "Conta", self.ana)
        filho = servicos.criar_card(self.organizacao, "Demissão", self.ana, card_pai=pai)
        servicos.editar_card(filho, self.ana, secreto=True)
        antes = pai.eventos.count()
        copia = servicos.duplicar_card(filho, membro_de(self.organizacao, self.ana), "Outra demissão")
        copia.refresh_from_db()
        self.assertEqual((copia.secreto, copia.card_pai), (True, pai))
        self.assertEqual(pai.eventos.count(), antes, "the title stays out of a timeline others read")

    def test_quem_saiu_nao_vai_para_a_copia(self):
        membro_de(self.organizacao, self.bia).delete()
        copia = servicos.duplicar_card(self.card, membro_de(self.organizacao, self.ana), "Sem a Bia")
        self.assertIsNone(copia.lider)
        self.assertIsNone(copia.tarefas.get(titulo="Escrever").responsavel)

    def test_sem_permissao(self):
        perfil = organizacoes.criar_perfil(self.organizacao, "Recepção", ["fluxos.ver_publicos", "cards.criar"])
        organizacoes.alterar_papel(membro_de(self.organizacao, self.bia), f"perfil:{perfil.pk}")
        self.client.force_login(self.bia)
        self.assertNotContains(self.client.get(self.url("card")), "Duplicar o card")
        self.assertEqual(self.client.post(self.url("duplicar_card"), self.dados()).status_code, 403)


class ApagarTestes(Base):
    def test_confirmar_e_apagar(self):
        filho = servicos.criar_card(self.organizacao, "Logo", self.ana, card_pai=self.card)
        servicos.criar_tarefa(self.organizacao, "Escrever", self.ana, card=self.card)
        servicos.comentar(self.card, self.bia, "Oi")
        self.client.force_login(self.ana)
        self.assertContains(self.client.get(self.url("card")), self.url("apagar_card"))
        pagina = self.client.get(self.url("apagar_card"))
        for texto in ("1 tarefa", "1 comentário", "1 card filho continua, sem o card pai."):
            self.assertContains(pagina, texto)
        self.assertTrue(Card.objects.filter(pk=self.card.pk).exists(), "asking deletes nothing")
        resposta = self.client.post(self.url("apagar_card"), follow=True)
        self.assertRedirects(resposta, reverse("trabalho:quadro", args=[self.slug, self.fluxo.pk]))
        self.assertContains(resposta, "Card #1 apagado.")
        self.assertFalse(Card.objects.filter(pk=self.card.pk).exists() or Tarefa.objects.exists())
        filho.refresh_from_db()
        self.assertIsNone(filho.card_pai)
        registro = RegistroDeAuditoria.objects.get(acao=auditoria.Acao.CARD_APAGADO)
        self.assertEqual((registro.autor, registro.dados["titulo"]), (self.ana, "Site modelo"))
        # its number is never used again
        self.assertEqual(servicos.criar_card(self.organizacao, "Novo", self.ana).numero, 3)
        self.assertRedirects(self.client.post(self.url("apagar_card", filho)), reverse("trabalho:cards", args=[self.slug]))

    def test_quem_criou_apaga_enquanto_ninguem_mexeu(self):
        dela = servicos.criar_card(self.organizacao, "Engano", self.bia, coluna=self.entrada)
        bia = membro_de(self.organizacao, self.bia)
        self.assertTrue(servicos.pode_apagar_card(bia, dela))
        with servicos.por_automacao("Etiqueta"):
            servicos.editar_card(dela, None, titulo="Engano!")
        self.assertTrue(servicos.pode_apagar_card(bia, dela), "an automation is nobody")
        privada = servicos.criar_tarefa(self.organizacao, "Ver", self.ana, card=dela, privada=True)
        self.assertFalse(servicos.pode_apagar_card(bia, dela))
        servicos.apagar_tarefa(privada, self.ana)
        servicos.comentar(dela, self.ana, "Precisa mesmo?")
        self.assertFalse(servicos.pode_apagar_card(bia, dela))
        self.client.force_login(self.bia)
        for card in (dela, self.card):
            self.assertNotContains(self.client.get(self.url("card", card)), self.url("apagar_card", card))
            self.assertEqual(self.client.get(self.url("apagar_card", card)).status_code, 403)
            self.assertEqual(self.client.post(self.url("apagar_card", card)).status_code, 403)

    def test_permissao_propria(self):
        perfil = organizacoes.criar_perfil(self.organizacao, "Gestão", ["fluxos.ver_publicos", "cards.apagar"])
        organizacoes.alterar_papel(membro_de(self.organizacao, self.bia), f"perfil:{perfil.pk}")
        self.assertTrue(servicos.pode_apagar_card(membro_de(self.organizacao, self.bia), self.card))
        servicos.editar_card(self.card, self.ana, secreto=True)
        self.client.force_login(self.bia)
        self.assertEqual(self.client.post(self.url("apagar_card")).status_code, 404, "only the cards they see")

    def test_o_sinal_vem_antes(self):
        existia = []

        def ouvir(card, **_kwargs):
            existia.append(Card.objects.filter(pk=card.pk).exists())

        with mock.patch.object(sinais.card_sera_apagado, "receivers", []):
            sinais.card_sera_apagado.connect(ouvir, weak=False)
            servicos.apagar_card(self.card, self.ana)
        self.assertEqual(existia, [True])
