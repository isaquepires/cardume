from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from organizacoes.models import Membro
from trabalho import servicos
from trabalho.models import Card, Coluna, Evento, Tag, Tarefa

from .fabrica import fluxo, membro, organizacao_com_admin


class TelasTestes(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.slug = self.organizacao.slug
        self.quadro = fluxo(self.organizacao, self.ana)
        self.entrada, self.proposta, self.fechado = self.quadro.colunas.all()
        self.card = servicos.criar_card(self.organizacao, "Site da padaria", self.ana, coluna=self.entrada)
        self.client.force_login(self.ana)

    def url(self, nome, *args):
        return reverse(f"trabalho:{nome}", args=[self.slug, *args])

    def test_paginas_abrem(self):
        servicos.criar_tarefa(self.organizacao, "Briefing", self.ana, card=self.card, responsavel=self.ana)
        servicos.criar_tag(self.organizacao, "Urgente")
        servicos.comentar(self.card, self.ana, "Primeiro contato feito.")
        paginas = [
            self.url("painel"),
            self.url("fluxos"),
            self.url("novo_fluxo"),
            self.url("quadro", self.quadro.pk),
            self.url("configurar_fluxo", self.quadro.pk),
            self.url("card", self.card.numero),
            self.url("cards"),
            self.url("cards") + "?q=padaria&status=todos",
            self.url("cards") + f"?q=%23{self.card.numero}",
            self.url("tarefas"),
            self.url("tags"),
            reverse("membros", args=[self.slug]),
        ]
        for pagina in paginas:
            with self.subTest(pagina=pagina):
                self.assertEqual(self.client.get(pagina).status_code, 200)

    def test_quadro_mostra_cards_nas_colunas_e_filtra(self):
        resposta = self.client.get(self.url("quadro", self.quadro.pk))
        self.assertContains(resposta, "Site da padaria")
        self.assertContains(resposta, "data-quadro")
        tag = servicos.criar_tag(self.organizacao, "Urgente")
        resposta = self.client.get(self.url("quadro", self.quadro.pk), {"tag": tag.pk, "q": "padaria", "lider": "eu"})
        self.assertNotContains(resposta, "Site da padaria")
        servicos.alterar_status(self.card, Card.Status.CANCELADO, self.ana)
        self.assertNotContains(self.client.get(self.url("quadro", self.quadro.pk)), "Site da padaria")
        resposta = self.client.get(self.url("quadro", self.quadro.pk), {"cancelados": "1", "q": f"#{self.card.numero}"})
        self.assertContains(resposta, "Site da padaria")

    def test_criar_fluxo(self):
        resposta = self.client.post(
            self.url("novo_fluxo"), {"nome": "Produção", "colunas": "Briefing\nCriação\nEntregue", "descricao": ""}
        )
        novo = self.organizacao.fluxos.get(nome="Produção")
        self.assertRedirects(resposta, self.url("quadro", novo.pk))
        self.assertEqual(novo.colunas.count(), 3)
        resposta = self.client.post(self.url("novo_fluxo"), {"nome": "Vazio", "colunas": "  \n "})
        self.assertEqual(resposta.status_code, 200)

    def test_novo_card_por_htmx_devolve_a_capa(self):
        resposta = self.client.post(
            self.url("novo_card", self.quadro.pk, self.proposta.pk), {"titulo": "Logo"}, headers={"HX-Request": "true"}
        )
        self.assertContains(resposta, "Logo")
        self.assertContains(resposta, 'draggable="true"')
        self.assertTrue(Card.objects.filter(titulo="Logo", vinculos__coluna=self.proposta).exists())
        resposta = self.client.post(
            self.url("novo_card", self.quadro.pk, self.proposta.pk), {"titulo": " "}, headers={"HX-Request": "true"}
        )
        self.assertEqual(resposta.status_code, 422)

    def test_novo_card_sem_htmx_volta_ao_quadro(self):
        resposta = self.client.post(self.url("novo_card", self.quadro.pk, self.entrada.pk), {"titulo": "Cartaz"})
        self.assertRedirects(resposta, self.url("quadro", self.quadro.pk))
        resposta = self.client.post(self.url("novo_card", self.quadro.pk, self.entrada.pk), {"titulo": ""})
        self.assertRedirects(resposta, self.url("quadro", self.quadro.pk))

    def test_mover_pelo_quadro_e_pela_pagina_do_card(self):
        vinculo = self.card.vinculos.get()
        resposta = self.client.post(self.url("mover", vinculo.pk), {"coluna": self.proposta.pk, "antes_de": ""})
        self.assertEqual(resposta.json(), {"mudou_de_coluna": True})
        voltar = self.url("card", self.card.numero)
        resposta = self.client.post(self.url("mover", vinculo.pk), {"coluna": self.fechado.pk, "voltar": voltar})
        self.assertRedirects(resposta, voltar)
        vinculo.refresh_from_db()
        self.assertEqual(vinculo.coluna, self.fechado)
        resposta = self.client.post(self.url("mover", vinculo.pk), {"coluna": "https://example.com", "voltar": voltar})
        self.assertEqual(resposta.status_code, 404)

    def test_voltar_para_outro_site_e_ignorado(self):
        vinculo = self.card.vinculos.get()
        resposta = self.client.post(
            self.url("mover", vinculo.pk), {"coluna": self.proposta.pk, "voltar": "https://example.com/"}
        )
        self.assertRedirects(resposta, self.url("card", self.card.numero))

    def test_editar_card_e_status(self):
        bia = membro(self.organizacao, "bia@example.com")
        tag = servicos.criar_tag(self.organizacao, "Urgente", Tag.Cor.VERMELHO)
        dados = {
            "titulo": "Site da padaria Pão Quente",
            "descricao": "Três páginas.",
            "lider": bia.pk,
            "equipe": [self.ana.pk, bia.pk],
            "tags": [tag.pk],
            "prazo": "2027-01-15",
        }
        self.client.post(self.url("editar_card", self.card.numero), dados)
        self.card.refresh_from_db()
        self.assertEqual((self.card.titulo, self.card.lider, str(self.card.prazo)), (dados["titulo"], bia, "2027-01-15"))
        resposta = self.client.post(self.url("editar_card", self.card.numero), {"titulo": ""}, follow=True)
        self.assertContains(resposta, "Não deu para salvar")
        self.client.post(self.url("alterar_status", self.card.numero), {"status": "finalizado"})
        self.card.refresh_from_db()
        self.assertEqual(self.card.status, Card.Status.FINALIZADO)
        resposta = self.client.post(self.url("alterar_status", self.card.numero), {"status": "x"}, follow=True)
        self.assertContains(resposta, "Status inválido")

    def test_comentar(self):
        resposta = self.client.post(
            self.url("comentar", self.card.numero), {"texto": "Cliente aprovou."}, headers={"HX-Request": "true"}
        )
        self.assertContains(resposta, "Cliente aprovou.")
        resposta = self.client.post(self.url("comentar", self.card.numero), {"texto": ""}, headers={"HX-Request": "true"})
        self.assertEqual(resposta.status_code, 422)
        resposta = self.client.post(self.url("comentar", self.card.numero), {"texto": ""})
        self.assertRedirects(resposta, self.url("card", self.card.numero))
        resposta = self.client.post(self.url("comentar", self.card.numero), {"texto": "Sem htmx."})
        self.assertRedirects(resposta, self.url("card", self.card.numero))
        self.assertEqual(self.card.eventos.filter(tipo=Evento.Tipo.COMENTARIO).count(), 2)

    def test_vincular_desvincular_e_filho(self):
        financeiro = fluxo(self.organizacao, self.ana, nome="Financeiro")
        self.client.post(self.url("vincular", self.card.numero), {"fluxo": financeiro.pk})
        self.assertEqual(self.card.vinculos.count(), 2)
        resposta = self.client.post(self.url("vincular", self.card.numero), {"fluxo": financeiro.pk}, follow=True)
        self.assertContains(resposta, "já está no fluxo")
        sem_colunas = fluxo(self.organizacao, self.ana, nome="Sem colunas")
        Coluna.objects.filter(fluxo=sem_colunas).delete()
        resposta = self.client.post(self.url("vincular", self.card.numero), {"fluxo": sem_colunas.pk}, follow=True)
        self.assertContains(resposta, "não tem colunas")

        vinculo = self.card.vinculos.get(fluxo=financeiro)
        self.client.post(self.url("desvincular", vinculo.pk))
        self.assertEqual(self.card.vinculos.count(), 1)

        self.client.post(self.url("novo_filho", self.card.numero), {"titulo": "Fotos"})
        self.assertTrue(self.card.filhos.filter(titulo="Fotos").exists())
        resposta = self.client.post(self.url("novo_filho", self.card.numero), {"titulo": ""}, follow=True)
        self.assertContains(resposta, "precisa de um título")

    def test_tarefas_do_card_e_soltas(self):
        self.client.post(
            self.url("nova_tarefa", self.card.numero),
            {"tarefa-titulo": "Fotos", "tarefa-responsavel": self.ana.pk, "tarefa-prioridade": 3},
        )
        tarefa = self.card.tarefas.get()
        resposta = self.client.post(
            self.url("alternar_tarefa", tarefa.pk), {"na_pagina_do_card": "1"}, headers={"HX-Request": "true"}
        )
        self.assertContains(resposta, "feita")
        resposta = self.client.post(self.url("alternar_tarefa", tarefa.pk))
        self.assertRedirects(resposta, self.url("tarefas"))
        tarefa.refresh_from_db()
        self.assertFalse(tarefa.concluida)
        resposta = self.client.post(self.url("nova_tarefa", self.card.numero), {"tarefa-titulo": ""}, follow=True)
        self.assertContains(resposta, "Escreva o título")

        ontem = timezone.localdate() - timedelta(days=1)
        self.client.post(
            self.url("tarefas"),
            {"titulo": "Pagar boleto", "responsavel": self.ana.pk, "prazo": ontem.isoformat(), "prioridade": 2},
        )
        resposta = self.client.get(self.url("tarefas"))
        self.assertContains(resposta, "Atrasadas")
        self.assertContains(resposta, "Pagar boleto")
        self.assertEqual(self.client.post(self.url("tarefas"), {"titulo": ""}).status_code, 200)

    def test_tags(self):
        self.client.post(self.url("tags"), {"nome": "Cliente VIP", "cor": "roxo"})
        tag = Tag.objects.get(nome="Cliente VIP")
        self.assertEqual(self.client.post(self.url("tags"), {"nome": ""}).status_code, 200)
        self.client.post(self.url("apagar_tag", tag.pk))
        self.assertFalse(Tag.objects.filter(pk=tag.pk).exists())

    def test_configurar_fluxo(self):
        dados = {
            "fluxo-nome": "Comercial B2B",
            "fluxo-descricao": "",
            "colunas-TOTAL_FORMS": "4",
            "colunas-INITIAL_FORMS": "3",
            "colunas-MIN_NUM_FORMS": "0",
            "colunas-MAX_NUM_FORMS": "1000",
        }
        for i, coluna in enumerate([self.entrada, self.proposta, self.fechado]):
            dados.update(
                {
                    f"colunas-{i}-id": coluna.pk,
                    f"colunas-{i}-nome": coluna.nome,
                    f"colunas-{i}-tipo": coluna.tipo,
                    f"colunas-{i}-ordem": i,
                    f"colunas-{i}-limite_wip": "",
                    f"colunas-{i}-tempo_estimado_horas": "",
                }
            )
        dados.update({"colunas-1-limite_wip": "5", "colunas-3-nome": "Perdido", "colunas-3-tipo": "finalizado", "colunas-3-ordem": "9"})
        resposta = self.client.post(self.url("configurar_fluxo", self.quadro.pk), dados)
        self.assertRedirects(resposta, self.url("quadro", self.quadro.pk))
        self.quadro.refresh_from_db()
        self.assertEqual(self.quadro.nome, "Comercial B2B")
        self.assertEqual(self.quadro.colunas.count(), 4)
        self.proposta.refresh_from_db()
        self.assertEqual(self.proposta.limite_wip, 5)

        # the intake column holds the card: it cannot be deleted
        dados["colunas-TOTAL_FORMS"] = "3"
        dados["colunas-0-DELETE"] = "on"
        resposta = self.client.post(self.url("configurar_fluxo", self.quadro.pk), dados)
        self.assertContains(resposta, "tem cards")
        # deleting every column is not allowed either
        for i in range(3):
            dados[f"colunas-{i}-DELETE"] = "on"
        self.card.vinculos.all().delete()
        resposta = self.client.post(self.url("configurar_fluxo", self.quadro.pk), dados)
        self.assertContains(resposta, "pelo menos uma coluna")


class AcessoTestes(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.slug = self.organizacao.slug
        self.quadro = fluxo(self.organizacao, self.ana)
        self.card = servicos.criar_card(self.organizacao, "Site", self.ana, coluna=self.quadro.colunas.first())

    def url(self, nome, *args):
        return reverse(f"trabalho:{nome}", args=[self.slug, *args])

    def test_sem_login_vai_para_o_login(self):
        resposta = self.client.get(self.url("painel"))
        self.assertEqual(resposta.status_code, 302)
        self.assertIn(reverse("account_login"), resposta["Location"])

    def test_quem_nao_e_membro_recebe_404(self):
        outra, beto = organizacao_com_admin("Outra", "beto@example.com")
        self.client.force_login(beto)
        self.assertEqual(self.client.get(self.url("painel")).status_code, 404)
        self.assertEqual(self.client.get(self.url("card", self.card.numero)).status_code, 404)

    def test_convidado_le_e_comenta_mas_nao_edita(self):
        caio = membro(self.organizacao, "caio@example.com", papel=Membro.Papel.CONVIDADO)
        self.quadro.membros.add(caio)
        self.client.force_login(caio)
        resposta = self.client.get(self.url("quadro", self.quadro.pk))
        self.assertEqual(resposta.status_code, 200)
        self.assertNotContains(resposta, "data-quadro")
        self.assertNotContains(resposta, "Novo card")
        self.assertEqual(self.client.get(self.url("card", self.card.numero)).status_code, 200)
        self.client.post(self.url("comentar", self.card.numero), {"texto": "Vi aqui."})
        self.assertTrue(self.card.eventos.filter(tipo=Evento.Tipo.COMENTARIO, autor=caio).exists())

        vinculo = self.card.vinculos.get()
        self.assertEqual(self.client.post(self.url("mover", vinculo.pk), {"coluna": vinculo.coluna_id}).status_code, 403)
        self.assertEqual(self.client.post(self.url("editar_card", self.card.numero), {"titulo": "X"}).status_code, 403)
        self.assertEqual(self.client.get(self.url("novo_fluxo")).status_code, 403)
        self.assertEqual(self.client.post(self.url("tags"), {"nome": "X"}).status_code, 403)

        minha = servicos.criar_tarefa(self.organizacao, "Revisar", self.ana, card=self.card, responsavel=caio)
        dela = servicos.criar_tarefa(self.organizacao, "Aprovar", self.ana, card=self.card, responsavel=self.ana)
        self.client.post(self.url("alternar_tarefa", minha.pk))
        minha.refresh_from_db()
        self.assertTrue(minha.concluida)
        self.assertEqual(self.client.post(self.url("alternar_tarefa", dela.pk)).status_code, 403)

    def test_card_secreto_e_tarefa_alheia_dao_404(self):
        bia = membro(self.organizacao, "bia@example.com")
        servicos.editar_card(self.card, self.ana, secreto=True)
        tarefa = servicos.criar_tarefa(self.organizacao, "Do card secreto", self.ana, card=self.card)
        solta = servicos.criar_tarefa(self.organizacao, "Pessoal da Ana", self.ana)
        self.client.force_login(bia)
        self.assertEqual(self.client.get(self.url("card", self.card.numero)).status_code, 404)
        self.assertEqual(self.client.post(self.url("alternar_tarefa", tarefa.pk)).status_code, 404)
        self.assertEqual(self.client.post(self.url("alternar_tarefa", solta.pk)).status_code, 404)
        self.assertFalse(Tarefa.objects.get(pk=solta.pk).concluida)
        self.assertNotContains(self.client.get(self.url("quadro", self.quadro.pk)), "Site")
