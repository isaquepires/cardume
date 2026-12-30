from datetime import date, timedelta
from unittest import mock

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from organizacoes import servicos as servicos_de_organizacao
from organizacoes.models import Membro
from trabalho import servicos, views
from trabalho.models import Card, Coluna, Evento, Tag, Tarefa, Vinculo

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

    def test_painel_separa_as_tarefas_atrasadas_e_as_de_hoje(self):
        hoje = timezone.localdate()
        bia = membro(self.organizacao, "bia@example.com", nome="Bia Lima")
        for titulo, prazo, responsavel in [
            ("Cobrar a gráfica", hoje - timedelta(days=2), self.ana),
            ("Ligar para o cliente", hoje, self.ana),
            ("Mandar o contrato", hoje + timedelta(days=3), self.ana),
            ("Arrumar a sala", None, self.ana),
            ("Tarefa da Bia", hoje, bia),
        ]:
            servicos.criar_tarefa(self.organizacao, titulo, self.ana, responsavel=responsavel, prazo=prazo)
        feita = servicos.criar_tarefa(self.organizacao, "Já feita", self.ana, responsavel=self.ana, prazo=hoje)
        servicos.concluir_tarefa(feita, self.ana)
        resposta = self.client.get(self.url("painel"))
        self.assertEqual([tarefa.titulo for tarefa in resposta.context["atrasadas"]], ["Cobrar a gráfica"])
        self.assertEqual([tarefa.titulo for tarefa in resposta.context["de_hoje"]], ["Ligar para o cliente"])
        self.assertEqual(
            [tarefa.titulo for tarefa in resposta.context["proximas"]], ["Mandar o contrato", "Arrumar a sala"]
        )
        self.assertContains(resposta, "bloco-alerta")
        self.assertNotContains(resposta, "Tarefa da Bia")
        self.assertNotContains(resposta, "Já feita")

    def test_painel_mostra_parte_das_tarefas_e_diz_quantas_faltam(self):
        atraso = {"responsavel": self.ana, "prazo": date(2026, 1, 1)}
        servicos.criar_tarefa(self.organizacao, "Atrasada", self.ana, **atraso)
        self.client.get(self.url("painel"))  # the first page fills the caches
        with CaptureQueriesContext(connection) as com_uma:
            self.client.get(self.url("painel"))
        for numero in range(views.TAREFAS_NO_PAINEL + 2):
            servicos.criar_tarefa(self.organizacao, f"Atrasada {numero}", self.ana, **atraso)
        with self.assertNumQueries(len(com_uma)):
            resposta = self.client.get(self.url("painel"))
        self.assertEqual(len(resposta.context["atrasadas"]), views.TAREFAS_NO_PAINEL)
        self.assertContains(resposta, "Ver mais 3")

    def test_painel_diz_onde_estao_os_cards_da_pessoa(self):
        servicos.editar_card(self.card, self.ana, lider=self.ana, prazo=timezone.localdate())
        segredo = fluxo(self.organizacao, self.ana, "Diretoria", privado=True)
        servicos.vincular_card(self.card, segredo.colunas.first(), self.ana)
        painel = self.client.get(self.url("painel"))
        self.assertContains(painel, "</span>Comercial: Entrada</div>")
        self.assertContains(painel, "</span>Diretoria: Entrada</div>")
        self.assertContains(painel, "hoje</span>")
        bia = membro(self.organizacao, "bia@example.com", nome="Bia Lima")
        servicos.editar_card(self.card, self.ana, equipe=[bia])
        self.client.force_login(bia)
        painel = self.client.get(self.url("painel"))
        self.assertContains(painel, "</span>Comercial: Entrada</div>")
        self.assertNotContains(painel, "Diretoria")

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

    def test_pagina_do_card_tem_a_conversa_ao_lado(self):
        bia = membro(self.organizacao, "bia@example.com", nome="Bia Lima")
        servicos.editar_card(self.card, self.ana, lider=bia)
        servicos.comentar(self.card, bia, "Cliente mandou as fotos.")
        resposta = self.client.get(self.url("card", self.card.numero))
        self.assertContains(resposta, '<section class="conversa-do-card" id="conversa"')
        self.assertContains(resposta, 'id="so-comentarios"')
        # the lead's name comes with the initials, in the summary and beside the comment
        self.assertContains(resposta, 'aria-hidden="true">BL</span>Bia Lima</span>')
        self.assertContains(resposta, 'aria-hidden="true">BL</span>', count=2)
        # in the document: the tasks, then the conversation, then the details
        html = resposta.content.decode()
        partes = [html.index(trecho) for trecho in ("card-principal", ">Tarefas</h2>", 'id="conversa"', "card-detalhes")]
        self.assertEqual(partes, sorted(partes))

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
            "fluxo-cor": self.quadro.cor,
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


class ListaDoFluxoTestes(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.slug = self.organizacao.slug
        self.quadro = fluxo(self.organizacao, self.ana)
        entrada, proposta, _fechado = self.quadro.colunas.order_by("ordem")
        self.b = servicos.criar_card(self.organizacao, "Banner", self.ana, coluna=proposta)
        self.a = servicos.criar_card(self.organizacao, "Anúncio", self.ana, coluna=entrada)
        servicos.editar_card(self.a, self.ana, prazo=timezone.localdate() + timedelta(days=30))
        self.url = reverse("trabalho:lista", args=[self.slug, self.quadro.pk])
        self.client.force_login(self.ana)

    def titulos(self, resposta):
        return [vinculo.card.titulo for vinculo in resposta.context["vinculos"]]

    def test_lista_ordem_e_filtros(self):
        resposta = self.client.get(self.url)
        self.assertEqual(self.titulos(resposta), ["Anúncio", "Banner"])
        self.assertContains(resposta, 'aria-current="page">Lista</a>')
        self.assertContains(resposta, "2 cards.")
        self.assertEqual(self.titulos(self.client.get(self.url, {"ordem": "-coluna"})), ["Banner", "Anúncio"])
        self.assertEqual(self.titulos(self.client.get(self.url, {"ordem": "titulo"})), ["Anúncio", "Banner"])
        self.assertEqual(self.titulos(self.client.get(self.url, {"ordem": "-prazo"})), ["Anúncio", "Banner"])
        ordenada = self.client.get(self.url, {"ordem": "prazo"})
        self.assertEqual(self.titulos(ordenada), ["Anúncio", "Banner"], "cards without a due date come last")
        self.assertContains(ordenada, 'aria-sort="ascending"')
        self.assertContains(ordenada, "ordem=-prazo")
        self.assertEqual(self.titulos(self.client.get(self.url, {"ordem": "inventada"})), ["Anúncio", "Banner"])
        filtrada = self.client.get(self.url, {"q": "ban", "ordem": "titulo"})
        self.assertEqual(self.titulos(filtrada), ["Banner"])
        self.assertContains(filtrada, '<input type="hidden" name="ordem" value="titulo">', html=True)
        self.assertContains(self.client.get(self.url, {"q": "nada"}), "Nenhum card com esses filtros.")
        quadro = self.client.get(reverse("trabalho:quadro", args=[self.slug, self.quadro.pk]), {"q": "ban"})
        self.assertContains(quadro, f'href="{self.url}?q=ban"')

    def test_fluxo_vazio(self):
        vazio = fluxo(self.organizacao, self.ana, nome="Vazio")
        resposta = self.client.get(reverse("trabalho:lista", args=[self.slug, vazio.pk]))
        self.assertContains(resposta, "Nenhum card neste fluxo ainda.")


class FluxoCheioTestes(TestCase):
    """A flow with more cards than its pages show at once."""

    @classmethod
    def setUpTestData(cls):
        cls.organizacao, cls.ana = organizacao_com_admin()
        cls.fluxo = fluxo(cls.organizacao, cls.ana)
        cls.entrada, cls.proposta, cls.fechado = cls.fluxo.colunas.order_by("ordem")
        cls.criar(cls.entrada, "Aberto", 5)
        cls.criar(cls.fechado, "Feito", 6)

    @classmethod
    def criar(cls, coluna, titulo, quantos):
        novos = [servicos.CardNovo(f"{titulo} {n}", coluna=coluna) for n in range(quantos)]
        return servicos.criar_cards_em_lote(cls.organizacao, novos, cls.ana, "veio de longe.")

    def setUp(self):
        self.client.force_login(self.ana)
        for nome, valor in (("CARDS_POR_COLUNA", 3), ("MAIS_CARDS", 2), ("CARDS_POR_PAGINA", 4)):
            troca = mock.patch.object(views, nome, valor)
            troca.start()
            self.addCleanup(troca.stop)

    def url(self, nome):
        return reverse(f"trabalho:{nome}", args=[self.organizacao.slug, self.fluxo.pk])

    def quadro(self, **consulta):
        """The board's answer and what each column shows: its cards' titles, the total and how many are left out."""
        resposta = self.client.get(self.url("quadro"), consulta)
        colunas = resposta.context["colunas"]
        return resposta, [([v.card.titulo for v in coluna.lista], coluna.total, coluna.fora) for coluna in colunas]

    def vinculo(self, titulo):
        return Vinculo.objects.get(card__titulo=titulo, fluxo=self.fluxo)

    def test_cada_coluna_mostra_uma_parte_e_conta_todos(self):
        self.entrada.limite_wip = 4
        self.entrada.save()
        resposta, (entrada, proposta, fechado) = self.quadro()
        self.assertEqual(entrada, (["Aberto 0", "Aberto 1", "Aberto 2"], 5, 2))
        self.assertEqual(proposta, ([], 0, 0))
        self.assertEqual(fechado, (["Feito 3", "Feito 4", "Feito 5"], 6, 3))
        self.assertContains(resposta, "5 de 4")
        self.assertContains(resposta, "Mostrar mais (2)")
        self.assertContains(resposta, "Mostrar mais antigos (3)")
        self.assertContains(resposta, f'data-seguinte="{self.vinculo("Aberto 3").pk}"', count=1)
        self.assertContains(resposta, f'hx-get="?ate-{self.entrada.pk}=5"')

        resposta, (entrada, _proposta, fechado) = self.quadro(**{f"ate-{self.entrada.pk}": "5", "q": "e"})
        self.assertEqual((entrada[1:], len(entrada[0])), ((5, 0), 5))
        self.assertEqual(fechado[1:], (6, 3))
        self.assertContains(resposta, f"?ate-{self.entrada.pk}=5&amp;q=e&amp;ate-{self.fechado.pk}=5")
        # less than the usual, or nonsense, is the usual
        for pedido in ("1", "-7", "muitos", "9" * 30):
            self.assertEqual(len(self.quadro(**{f"ate-{self.entrada.pk}": pedido})[1][0][0]), 3, pedido)
        # the filters count and cut what they find
        self.assertEqual(self.quadro(q="Aberto 4")[1], [(["Aberto 4"], 1, 0), ([], 0, 0), ([], 0, 0)])

    def test_coluna_final_mostra_os_que_chegaram_por_ultimo_onde_quer_que_estejam(self):
        servicos.mover_card(self.vinculo("Aberto 0"), self.fechado, self.ana, antes_de=self.vinculo("Feito 0").pk)
        fechado = self.quadro()[1][2]
        self.assertEqual(fechado, (["Aberto 0", "Feito 4", "Feito 5"], 7, 4))

    def test_card_novo_entra_no_alto_da_coluna_onde_esta_o_campo(self):
        def criar(titulo, coluna, **extra):
            url = reverse("trabalho:novo_card", args=[self.organizacao.slug, self.fluxo.pk, coluna.pk])
            return self.client.post(url, {"titulo": titulo}, **extra)

        self.assertContains(criar("Novo", self.entrada, HTTP_HX_REQUEST="true"), "Novo")
        self.assertRedirects(criar("Mais novo", self.entrada), self.url("quadro"))
        entrada = self.quadro(**{f"ate-{self.entrada.pk}": "4"})[1][0]
        self.assertEqual(entrada, (["Mais novo", "Novo", "Aberto 0", "Aberto 1"], 7, 3))
        criar("Primeiro", self.proposta)
        self.assertEqual(self.quadro()[1][1], (["Primeiro"], 1, 0))

    def test_lista_em_paginas(self):
        resposta = self.client.get(self.url("lista"), {"ordem": "-titulo", "pagina": "2"})
        self.assertEqual([v.card.titulo for v in resposta.context["vinculos"]], ["Feito 1", "Feito 0", "Aberto 4", "Aberto 3"])
        self.assertContains(resposta, "11 cards.")
        self.assertContains(resposta, "Página 2 de 3")
        self.assertContains(resposta, "Marcar todos os cards desta página")
        self.assertContains(resposta, 'href="?ordem=-titulo&amp;pagina=3"')
        # another order starts from the first page, and the spreadsheet has every card
        self.assertContains(resposta, 'href="?ordem=numero"')
        planilha = self.client.get(self.url("planilha_da_lista"), {"ordem": "-titulo", "pagina": "2"})
        self.assertEqual(len(planilha.content.decode().strip().splitlines()), 12)
        self.assertNotContains(self.client.get(self.url("lista"), {"q": "Aberto 1"}), "Página")

    def test_as_consultas_nao_crescem_com_os_cards(self):
        for nome in ("quadro", "lista"):
            self.client.get(self.url(nome))  # the first request also reads what stays in memory
            with CaptureQueriesContext(connection) as antes:
                self.client.get(self.url(nome))
            self.criar(self.fechado, f"Mais {nome}", 20)
            with CaptureQueriesContext(connection) as depois:
                self.client.get(self.url(nome))
            self.assertEqual(len(antes), len(depois), nome)

    def test_o_postgresql_nao_compila_as_consultas(self):
        with connection.cursor() as cursor:
            cursor.execute("SHOW jit")
            self.assertEqual(cursor.fetchone(), ("off",))


class AcoesEmLoteTestes(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.slug = self.organizacao.slug
        self.bia = membro(self.organizacao, "bia@example.com", nome="Bia Lima")
        self.quadro = fluxo(self.organizacao, self.ana)
        self.entrada, self.proposta, self.fechado = self.quadro.colunas.order_by("ordem")
        self.cards = [servicos.criar_card(self.organizacao, titulo, self.ana, coluna=self.entrada) for titulo in ("A", "B", "C")]
        self.vinculos = [card.vinculos.get() for card in self.cards]
        self.url = reverse("trabalho:lote", args=[self.slug, self.quadro.pk])
        self.lista = reverse("trabalho:lista", args=[self.slug, self.quadro.pk])
        self.vip = servicos.criar_tag(self.organizacao, "VIP")
        self.client.force_login(self.ana)

    def lote(self, acao, marcados, **mais):
        dados = {"acao": acao, "vinculos": [vinculo.pk for vinculo in marcados], "voltar": self.lista, **mais}
        return self.client.post(self.url, dados, follow=True)

    def test_acoes(self):
        pagina = self.client.get(self.lista)
        self.assertContains(pagina, "Nos cards marcados:")
        self.assertContains(pagina, 'form="lote"', count=3)

        resposta = self.lote("mover", self.vinculos[:2], coluna=self.proposta.pk)
        self.assertRedirects(resposta, self.lista)
        self.assertContains(resposta, "2 cards alterados.")
        self.assertEqual(Card.objects.filter(vinculos__coluna=self.proposta).count(), 2)
        self.assertTrue(Evento.objects.filter(card=self.cards[0], tipo=Evento.Tipo.MOVIDO).exists())

        self.assertContains(self.lote("por_tag", self.vinculos, tag=self.vip.pk), "3 cards alterados.")
        self.assertContains(self.lote("por_tag", self.vinculos, tag=self.vip.pk), "0 cards alterados.")
        self.lote("tirar_tag", self.vinculos[:1], tag=self.vip.pk)
        self.assertEqual(Card.objects.filter(tags=self.vip).count(), 2)

        self.assertContains(self.lote("lider", self.vinculos, lider=self.bia.pk), "3 cards alterados.")
        self.assertEqual(Card.objects.filter(lider=self.bia).count(), 3)
        self.lote("lider", self.vinculos[:1], lider="")
        self.assertEqual(Card.objects.filter(lider__isnull=True).count(), 1)

        self.assertContains(self.lote("status", self.vinculos[1:], status=Card.Status.FINALIZADO), "2 cards alterados.")
        self.assertEqual(Card.objects.filter(status=Card.Status.FINALIZADO).count(), 2)

    def test_erros(self):
        self.assertContains(self.lote("mover", []), "Marque pelo menos um card.")
        self.assertContains(self.lote("inventada", self.vinculos), "Escolha o que fazer com os cards marcados.")
        self.assertContains(self.lote("status", self.vinculos, status="sumido"), "Escolha o que fazer com os cards marcados.")
        outro = fluxo(self.organizacao, self.ana, nome="Outro")
        self.assertEqual(self.lote("mover", self.vinculos, coluna=outro.colunas.first().pk).status_code, 404)
        estranho = membro(organizacao_com_admin("Outra", "zeca@example.com")[0], "eva@example.com")
        self.assertEqual(self.lote("lider", self.vinculos, lider=estranho.pk).status_code, 404)
        # cards of another flow or that the person cannot see are left out
        de_outro_fluxo = servicos.criar_card(self.organizacao, "D", self.ana, coluna=outro.colunas.first())
        resposta = self.lote("status", [de_outro_fluxo.vinculos.get()], status=Card.Status.CANCELADO)
        self.assertContains(resposta, "Marque pelo menos um card.")

    def test_quem_so_ve(self):
        perfil = servicos_de_organizacao.criar_perfil(self.organizacao, "Leitura", ["fluxos.ver_publicos"])
        servicos_de_organizacao.alterar_papel(Membro.objects.get(usuario=self.bia), f"perfil:{perfil.pk}")
        self.client.force_login(self.bia)
        pagina = self.client.get(self.lista)
        self.assertNotContains(pagina, "Nos cards marcados:")
        self.assertNotContains(pagina, 'name="vinculos"')
        self.assertEqual(self.client.post(self.url, {"acao": "mover"}).status_code, 403)
