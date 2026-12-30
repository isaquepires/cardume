from datetime import date, datetime, time, timedelta

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from cronograma import grafico, servicos
from cronograma.models import Inicio
from organizacoes import servicos as organizacoes
from organizacoes.models import Membro
from trabalho import capas, consultas
from trabalho import servicos as trabalho
from trabalho.models import Evento, Vinculo
from trabalho.tests.fabrica import fluxo, membro, membro_de, organizacao_com_admin

DIA = timedelta(days=1)


class GraficoTestes(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.quadro = fluxo(self.organizacao, self.ana)
        self.entrada, self.proposta, self.fechado = self.quadro.colunas.order_by("ordem")
        self.hoje = timezone.localdate()
        self.segunda = self.hoje - timedelta(days=self.hoje.weekday())

    def card(self, titulo, coluna, prazo=None, inicio=None, entrou=None):
        card = trabalho.criar_card(self.organizacao, titulo, self.ana, coluna=coluna)
        if prazo:
            trabalho.editar_card(card, self.ana, prazo=prazo)
        if inicio:
            Inicio.objects.create(card=card, data=inicio)
        if entrou:
            Vinculo.objects.filter(card=card).update(entrou_no_fluxo_em=timezone.make_aware(datetime.combine(entrou, time(9))))
        return card

    def montar(self, de, escala="trimestre", quem=None):
        membro = membro_de(self.organizacao, quem or self.ana)
        vinculos = capas.preparar(self.organizacao, consultas.vinculos_do_quadro(self.quadro, membro), membro)
        return grafico.montar(self.quadro, vinculos, de, escala, membro)

    def test_marcos_de_entrega(self):
        site = self.card("Site", self.proposta, prazo=self.segunda + 20 * DIA, inicio=self.segunda)
        bia = membro(self.organizacao, "bia@example.com", nome="Bia")

        def tarefa(titulo, dias, **mais):
            prazo = self.segunda + dias * DIA if dias is not None else None
            return trabalho.criar_tarefa(self.organizacao, titulo, self.ana, card=site, prazo=prazo, **{"marco": True, **mais})

        layout = tarefa("Layout aprovado", 4)
        tarefa("Só uma tarefa", 5, marco=False)
        tarefa("Sem data", None)
        tarefa("Longe", 300)
        reservado = tarefa("Contrato", 8, privada=True)
        [linha] = self.montar(self.segunda).grupos[0].linhas
        self.assertEqual(linha.marcos, [(layout, 5), (reservado, 9)])
        [linha] = self.montar(self.segunda, quem=bia).grupos[0].linhas
        self.assertEqual([marco.titulo for marco, _coluna in linha.marcos], ["Layout aprovado"])
        self.client.force_login(self.ana)
        url = reverse("cronograma:fluxo", args=[self.organizacao.slug, self.quadro.pk])
        self.assertContains(self.client.get(url), "marco Layout aprovado em")
        self.organizacao.recursos_desligados = ["marcos"]
        self.organizacao.save()
        [linha] = self.montar(self.segunda).grupos[0].linhas
        self.assertEqual(linha.marcos, [])
        self.assertNotContains(self.client.get(url), "gantt-marco")

    def test_barras(self):
        segunda = self.segunda
        site = self.card("Site", self.proposta, prazo=segunda + 10 * DIA, inicio=segunda + 2 * DIA)
        antigo = self.card("Antigo", self.entrada, prazo=segunda + 3 * DIA, entrou=segunda - 20 * DIA)
        longe = self.card("Longe", self.entrada, prazo=segunda + 200 * DIA, inicio=segunda + 150 * DIA)
        passado = self.card("Passado", self.fechado, prazo=segunda - 30 * DIA, inicio=segunda - 40 * DIA)
        invertido = self.card("Invertido", self.fechado, prazo=segunda + 5 * DIA, entrou=segunda + 9 * DIA)
        sem_prazo = self.card("Sem prazo", self.entrada)

        dados = self.montar(segunda + 3 * DIA)  # any day of a week starts the window on its Monday
        self.assertEqual((dados.de, dados.ate, dados.dias), (segunda, segunda + 90 * DIA, 91))
        self.assertEqual(dados.coluna_de_hoje, self.hoje.weekday() + 1)
        self.assertEqual([grupo.coluna for grupo in dados.grupos], [self.entrada, self.proposta, self.fechado])
        linhas = {linha.card: linha for grupo in dados.grupos for linha in grupo.linhas}
        self.assertEqual([vinculo.card for vinculo in dados.sem_prazo], [sem_prazo])

        # a planned start, inside the window
        self.assertEqual((linhas[site].coluna_inicial, linhas[site].coluna_final), (3, 12))
        self.assertEqual(linhas[site].inicio_previsto, segunda + 2 * DIA)
        # no planned start: from the day the card entered the flow, cut at the window's start
        self.assertEqual((linhas[antigo].inicio, linhas[antigo].inicio_previsto), (segunda - 20 * DIA, None))
        self.assertEqual((linhas[antigo].coluna_inicial, linhas[antigo].coluna_final, linhas[antigo].antes), (1, 5, True))
        # outside the window, on either side
        self.assertFalse(linhas[longe].visivel)
        self.assertFalse(linhas[passado].visivel)
        # a start after the due date shows a single day
        self.assertEqual((linhas[invertido].inicio, linhas[invertido].coluna_inicial, linhas[invertido].coluna_final), (segunda + 5 * DIA, 6, 7))
        # in each column, by start
        self.assertEqual([linha.card for linha in dados.grupos[0].linhas], [antigo, longe])

        # the longer window reaches the far card, cut at its end
        dados = self.montar(segunda, "semestre")
        linha = next(linha for grupo in dados.grupos for linha in grupo.linhas if linha.card == longe)
        self.assertEqual((linha.coluna_inicial, linha.coluna_final, linha.depois), (151, 183, True))

    def test_cabecalho(self):
        dados = self.montar(date(2026, 12, 14), "mes")
        self.assertEqual(len(dados.marcas), 35)
        self.assertEqual(dados.marcas[0], ("14", 1, False))
        self.assertEqual(dados.marcas[5], ("19", 6, True), "Saturday")
        self.assertEqual([(coluna, dias) for _nome, coluna, dias in dados.meses], [(1, 18), (19, 17)])
        dados = self.montar(date(2026, 12, 14))
        self.assertEqual(len(dados.marcas), 13)
        self.assertEqual(dados.marcas[1], ("21", 8, False))
        self.assertEqual(len(dados.meses), 4)


class PaginasTestes(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.slug = self.organizacao.slug
        self.bia = membro(self.organizacao, "bia@example.com", nome="Bia Lima")
        self.quadro = fluxo(self.organizacao, self.ana)
        self.entrada, self.proposta, _fechado = self.quadro.colunas.order_by("ordem")
        self.hoje = timezone.localdate()
        self.site = trabalho.criar_card(self.organizacao, "Site da padaria", self.ana, coluna=self.entrada)
        trabalho.editar_card(self.site, self.ana, prazo=self.hoje + 5 * DIA)
        self.banner = trabalho.criar_card(self.organizacao, "Banner", self.ana, coluna=self.proposta)
        self.pagina = reverse("cronograma:fluxo", args=[self.slug, self.quadro.pk])
        self.datas = reverse("cronograma:datas", args=[self.slug, self.site.numero])
        self.client.force_login(self.ana)

    def test_pagina(self):
        resposta = self.client.get(self.pagina)
        self.assertContains(resposta, f'<a href="{self.pagina}" aria-current="page">Cronograma</a>', html=True)
        self.assertContains(resposta, "Site da padaria")
        self.assertEqual(resposta.context["grafico"].sem_prazo[0].card, self.banner)
        self.assertContains(resposta, "Sem prazo")
        # the board shows the tab, and the scale, the window and the board's filters change what is drawn
        quadro = self.client.get(reverse("trabalho:quadro", args=[self.slug, self.quadro.pk]))
        self.assertContains(quadro, f'<a href="{self.pagina}">Cronograma</a>', html=True)
        # the menu and the star know this page is the flow's too
        trabalho.favoritar_fluxo(self.quadro, self.ana)
        resposta = self.client.get(self.pagina)
        self.assertContains(resposta, "Tirar dos favoritos")
        self.assertContains(resposta, f'<a href="{reverse("trabalho:fluxos", args=[self.slug])}" aria-current="true">')
        resposta = self.client.get(self.pagina, {"escala": "mes", "de": "2026-12-16", "q": "banner"})
        self.assertEqual((resposta.context["grafico"].dias, resposta.context["grafico"].de), (35, date(2026, 12, 14)))
        self.assertEqual(resposta.context["grafico"].grupos, [])
        self.assertContains(resposta, '<input type="hidden" name="escala" value="mes">', html=True)
        self.assertContains(resposta, "?escala=mes&amp;de=2026-11-09&amp;q=banner")
        resposta = self.client.get(self.pagina, {"escala": "inventada", "de": "2026-02-31", "q": "nada"})
        self.assertEqual(resposta.context["grafico"].dias, 91)
        self.assertContains(resposta, "Nenhum card com esses filtros.")

        # finished work from before the window, or without a due date, is only counted
        feito = trabalho.criar_card(self.organizacao, "Folheto entregue", self.ana, coluna=self.quadro.colunas.last())
        encerrado = trabalho.criar_card(self.organizacao, "Cartaz encerrado", self.ana, coluna=self.entrada)
        trabalho.editar_card(encerrado, self.ana, prazo=self.hoje - 60 * DIA)
        trabalho.alterar_status(encerrado, "finalizado", self.ana)
        atrasado = trabalho.criar_card(self.organizacao, "Convite atrasado", self.ana, coluna=self.entrada)
        trabalho.editar_card(atrasado, self.ana, prazo=self.hoje - 60 * DIA)
        resposta = self.client.get(self.pagina)
        self.assertContains(resposta, "2 cards já entregues ficaram de fora")
        self.assertContains(resposta, "Convite atrasado")
        self.assertNotContains(resposta, "Folheto entregue")
        self.assertNotContains(resposta, "Cartaz encerrado")
        resposta = self.client.get(self.pagina, {"de": (self.hoje - 70 * DIA).isoformat()})
        self.assertContains(resposta, "Cartaz encerrado")
        self.assertContains(resposta, "1 card já entregue ficou de fora")
        self.assertNotContains(self.client.get(self.pagina, {"q": feito.titulo}), "Nenhum card com esses filtros.")

        # without the list, the board still offers this view
        organizacoes.escolher_recursos(self.organizacao, [], por=self.ana)
        quadro = self.client.get(reverse("trabalho:quadro", args=[self.slug, self.quadro.pk]))
        self.assertContains(quadro, f'<a href="{self.pagina}">Cronograma</a>', html=True)
        self.assertNotContains(quadro, ">Lista</a>")

        # turned off in the flow, and in the organization
        self.quadro.modulos_desligados = ["cronograma"]
        self.quadro.save()
        self.assertEqual(self.client.get(self.pagina).status_code, 404)
        quadro = self.client.get(reverse("trabalho:quadro", args=[self.slug, self.quadro.pk]))
        self.assertNotContains(quadro, "Cronograma")
        self.assertNotContains(quadro, 'class="visoes"')
        self.quadro.modulos_desligados = []
        self.quadro.save()
        organizacoes.escolher_modulos(self.organizacao, [])
        self.assertEqual(self.client.get(self.pagina).status_code, 404)

    def test_vazio(self):
        vazio = fluxo(self.organizacao, self.ana, nome="Vazio")
        resposta = self.client.get(reverse("cronograma:fluxo", args=[self.slug, vazio.pk]))
        self.assertContains(resposta, "Nenhum card neste fluxo ainda.")

    def test_mudar_datas(self):
        resposta = self.client.post(
            self.datas, {"inicio": f"{self.hoje - DIA}", "prazo": f"{self.hoje + 9 * DIA}", "voltar": f"{self.pagina}?escala=mes"}
        )
        self.assertRedirects(resposta, f"{self.pagina}?escala=mes", fetch_redirect_response=False)
        self.site.refresh_from_db()
        self.assertEqual((self.site.prazo, self.site.inicio_previsto.data), (self.hoje + 9 * DIA, self.hoje - DIA))
        editados = [evento.dados["campos"] for evento in Evento.objects.filter(card=self.site, tipo=Evento.Tipo.EDITADO).order_by("pk")]
        self.assertEqual(editados[-2:], [["prazo"], ["início previsto"]])
        self.assertContains(self.client.get(self.pagina), "Datas do card")

        # nothing new: no message, no timeline line
        quantos = Evento.objects.filter(card=self.site).count()
        resposta = self.client.post(self.datas, {"inicio": f"{self.hoje - DIA}", "prazo": f"{self.hoje + 9 * DIA}"}, follow=True)
        self.assertNotContains(resposta, "Datas do card")
        self.assertEqual(Evento.objects.filter(card=self.site).count(), quantos)

        # the start after the due date
        resposta = self.client.post(self.datas, {"inicio": f"{self.hoje + 10 * DIA}", "prazo": f"{self.hoje + 9 * DIA}"}, follow=True)
        self.assertContains(resposta, "O início precisa ser antes do prazo ou no mesmo dia.")
        with self.assertRaises(ValidationError):
            servicos.mudar_datas(self.site, self.ana, self.hoje + 10 * DIA, self.hoje)

        # an empty start takes it away; an address from elsewhere goes back to the card
        resposta = self.client.post(self.datas, {"inicio": "", "prazo": f"{self.hoje + 9 * DIA}", "voltar": "https://example.org/"})
        self.assertRedirects(resposta, reverse("trabalho:card", args=[self.slug, self.site.numero]), fetch_redirect_response=False)
        self.assertFalse(Inicio.objects.exists())

    def test_quem_muda(self):
        self.client.force_login(self.bia)
        self.assertEqual(self.client.get(self.pagina).status_code, 200)
        self.assertContains(self.client.get(self.pagina), "form-datas")
        # who only reads sees the chart without the forms, and cannot change dates
        leitura = organizacoes.criar_perfil(self.organizacao, "Leitura", ["fluxos.ver_publicos"])
        organizacoes.alterar_papel(membro_de(self.organizacao, self.bia), f"perfil:{leitura.pk}")
        self.assertNotContains(self.client.get(self.pagina), "form-datas")
        self.assertEqual(self.client.post(self.datas, {"prazo": f"{self.hoje}"}).status_code, 403)
        convidado = membro(self.organizacao, "caio@example.com", papel=Membro.Papel.CONVIDADO)
        self.client.force_login(convidado)
        self.assertEqual(self.client.get(self.pagina).status_code, 404)

        # a card in no flow with the module on
        self.client.force_login(self.ana)
        self.quadro.modulos_desligados = ["cronograma"]
        self.quadro.save()
        self.assertEqual(self.client.post(self.datas, {"prazo": f"{self.hoje}"}).status_code, 404)


class CopiarCardTestes(TestCase):
    def test_o_inicio_vai_com_os_prazos(self):
        organizacao, ana = organizacao_com_admin()
        card = trabalho.criar_card(organizacao, "Site", ana)
        Inicio.objects.create(card=card, data=date(2027, 1, 4))
        dona = membro_de(organizacao, ana)
        self.assertFalse(Inicio.objects.filter(card=trabalho.duplicar_card(card, dona, "Sem prazos")).exists())
        copia = trabalho.duplicar_card(card, dona, "Com prazos", prazos=True)
        self.assertEqual(copia.inicio_previsto.data, date(2027, 1, 4))
