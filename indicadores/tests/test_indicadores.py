from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from contas import servicos as contas
from indicadores import calculo, servicos
from indicadores.forms import IndicadorForm
from indicadores.models import MAXIMO_DE_INDICADORES, Indicador, Painel
from organizacoes import servicos as organizacoes
from organizacoes.models import Membro, RegistroDeAuditoria
from trabalho import servicos as trabalho
from trabalho.models import Card
from trabalho.tests.fabrica import fluxo, membro, membro_de, organizacao_com_admin

DIA = timedelta(days=1)


class Base(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.slug = self.organizacao.slug
        self.bia = membro(self.organizacao, "bia@example.com", nome="Bia Lima")
        self.quadro = fluxo(self.organizacao, self.ana, colunas=("Entrada", "Fazendo", "Feito"))
        self.entrada, self.fazendo, self.feito = self.quadro.colunas.order_by("ordem")
        self.fazendo.limite_wip = 1
        self.fazendo.save()
        self.urgente = trabalho.criar_tag(self.organizacao, "Urgente", "vermelho")
        self.agora = timezone.now()
        self.hoje = timezone.localdate()
        self.painel = servicos.criar_painel(self.organizacao, "Visão geral", self.ana, compartilhado=True)

    def card(self, titulo, coluna, **campos):
        card = trabalho.criar_card(self.organizacao, titulo, self.ana, coluna=coluna)
        if campos:
            trabalho.editar_card(card, self.ana, **campos)
        return card

    def indicador(self, **campos):
        campos.setdefault("titulo", "Indicador")
        campos.setdefault("tipo", Indicador.Tipo.NUMERO)
        return servicos.salvar_indicador(Indicador(painel=self.painel, **campos), self.ana)

    def calcular(self, indicador, usuario=None):
        indicador.refresh_from_db()
        return calculo.calcular(indicador, membro_de(self.organizacao, usuario or self.ana), self.hoje)


class CalculoTestes(Base):
    def setUp(self):
        super().setUp()
        self.atrasado = self.card("Atrasado", self.entrada, lider=self.ana, tags=[self.urgente], prazo=self.hoje - DIA)
        self.na_semana = self.card("Na semana", self.fazendo, prazo=self.hoje + 3 * DIA)
        self.outro = self.card("Outro", self.fazendo, lider=self.bia)
        self.pronto = self.card("Pronto", self.feito, prazo=self.hoje - 2 * DIA)
        trabalho.alterar_status(self.pronto, Card.Status.FINALIZADO, self.ana)
        self.secreto = self.card("Secreto", self.entrada, secreto=True)
        self.solto = trabalho.criar_card(self.organizacao, "Sem fluxo", self.ana)

    def test_numero(self):
        contar = lambda **campos: self.calcular(self.indicador(**campos)).total  # noqa: E731
        self.assertEqual(contar(), 5, "open cards in any flow and outside one")
        self.assertEqual(contar(fluxo=self.quadro), 4)
        self.assertEqual(contar(status=""), 6)
        self.assertEqual(contar(status=Card.Status.FINALIZADO), 1)
        # a card waiting for somebody is open, and late when its date passes
        trabalho.alterar_status(self.atrasado, Card.Status.AGUARDANDO, self.ana)
        self.assertEqual((contar(), contar(status="ativo"), contar(status="aguardando")), (5, 4, 1))
        # late means active: the finished card past its date does not count
        self.assertEqual(contar(status="", prazo=Indicador.Prazo.ATRASADOS), 1)
        self.assertEqual(contar(prazo=Indicador.Prazo.SEMANA), 1)
        self.assertEqual(contar(prazo=Indicador.Prazo.SEM), 3)
        self.assertEqual(contar(tag=self.urgente), 1)
        self.assertEqual(contar(lider=Indicador.Lider.SEM), 3)
        # "led by whoever is looking" counts each person's own cards
        meus = self.indicador(lider=Indicador.Lider.EU)
        self.assertEqual((self.calcular(meus).total, self.calcular(meus, self.bia).total), (1, 1))
        # a secret card counts only for those who see it
        self.assertEqual(self.calcular(self.indicador(), self.bia).total, 4)

    def test_agrupado(self):
        por = lambda agrupar_por, **campos: [  # noqa: E731
            (str(barra["nome"]), barra["total"])
            for barra in self.calcular(self.indicador(tipo=Indicador.Tipo.AGRUPADO, agrupar_por=agrupar_por, **campos)).barras
        ]
        self.assertEqual(por(Indicador.Agrupar.COLUNA, fluxo=self.quadro), [("Entrada", 2), ("Fazendo", 2), ("Feito", 0)])
        self.assertEqual(por(Indicador.Agrupar.STATUS, status=""), [("Ativo", 5), ("Aguardando", 0), ("Finalizado", 1), ("Cancelado", 0)])
        self.organizacao.recursos_desligados = ["aguardando"]
        self.organizacao.save()
        self.painel.refresh_from_db()
        self.assertEqual([nome for nome, _total in por(Indicador.Agrupar.STATUS)], ["Ativo", "Finalizado", "Cancelado"])
        self.assertEqual(por(Indicador.Agrupar.LIDER), [("Sem líder", 3), ("Ana Souza", 1), ("Bia Lima", 1)])
        self.assertEqual(por(Indicador.Agrupar.TAG), [("Sem tag", 4), ("Urgente", 1)])
        self.assertEqual(por(Indicador.Agrupar.FLUXO), [("Comercial", 4)])

        # the column over its WIP limit, against a scale that reaches the limit
        resultado = self.calcular(self.indicador(tipo=Indicador.Tipo.AGRUPADO, agrupar_por="coluna", fluxo=self.quadro))
        fazendo = resultado.barras[1]
        self.assertEqual((fazendo["limite"], fazendo["acima"], fazendo["largura"], fazendo["referencia"]), (1, True, 100, 50))

        # beyond eight bars, the rest join in "Others"
        for numero in range(9):
            tag = trabalho.criar_tag(self.organizacao, f"Tag {numero}")
            self.card(f"Card {numero}", self.entrada, tags=[tag])
        barras = por(Indicador.Agrupar.TAG)
        self.assertEqual(len(barras), 8)
        self.assertEqual(barras[-1], ("Outros", 4))

    def test_lista(self):
        resultado = self.calcular(self.indicador(tipo=Indicador.Tipo.LISTA, status=""))
        self.assertEqual(resultado.cards, [self.pronto, self.atrasado, self.na_semana, self.outro, self.secreto, self.solto])
        self.assertEqual((resultado.total, resultado.resto), (6, 0))
        for numero in range(5):
            self.card(f"Mais {numero}", self.entrada)
        resultado = self.calcular(self.indicador(tipo=Indicador.Tipo.LISTA))
        self.assertEqual((len(resultado.cards), resultado.total, resultado.resto), (calculo.MAXIMO_NA_LISTA, 10, 2))

    def test_por_periodo(self):
        # finished 3 days and 20 days ago, after 4 days in the flow; the first one left the flow afterwards
        for titulo, dias in (("Entregue", 3), ("Antigo", 20)):
            card = self.card(titulo, self.entrada, tags=[self.urgente])
            card.eventos.update(quando=self.agora - (dias + 4) * DIA)
            trabalho.mover_card(card.vinculos.get(), self.feito, self.ana)
            card.eventos.filter(quando__gte=self.agora - DIA).update(quando=self.agora - dias * DIA)
        trabalho.desvincular_card(Card.objects.get(titulo="Entregue").vinculos.get(), self.ana)

        vazao = self.calcular(self.indicador(tipo=Indicador.Tipo.VAZAO, fluxo=self.quadro, semanas=4))
        self.assertEqual(vazao.terminados, 3, "two moved there and one created there, within four weeks")
        self.assertEqual(len(vazao.vazao["colunas"]), 4)
        self.assertEqual(sum(coluna["total"] for coluna in vazao.vazao["colunas"]), 3)
        self.assertEqual(vazao.vazao["colunas"][0]["de"].weekday(), 0)
        self.assertEqual(self.calcular(self.indicador(tipo=Indicador.Tipo.VAZAO, fluxo=self.quadro, semanas=2)).terminados, 2)

        lead = self.calcular(self.indicador(tipo=Indicador.Tipo.LEAD_TIME, fluxo=self.quadro, tag=self.urgente, semanas=4))
        self.assertEqual((lead.terminados, lead.lead_time, lead.lead_time_85), (2, 4 * DIA, 4 * DIA))
        vazio = self.calcular(self.indicador(tipo=Indicador.Tipo.LEAD_TIME, fluxo=self.quadro, lider=Indicador.Lider.EU))
        self.assertEqual((vazio.terminados, vazio.lead_time), (0, None))

    def test_avisos(self):
        sem_fluxo = self.indicador(tipo=Indicador.Tipo.VAZAO)
        self.assertEqual(self.calcular(sem_fluxo).aviso, "Escolha um fluxo para este indicador.")
        com_tag = self.indicador(tag=self.urgente)
        trabalho.apagar_tag(self.urgente, por=self.ana)
        self.assertIn("A tag Urgente foi apagada", self.calcular(com_tag).aviso)
        do_fluxo = self.indicador(fluxo=self.quadro)
        Indicador.objects.filter(pk=do_fluxo.pk).update(fluxo=None)
        self.assertIn("O fluxo Comercial foi apagado", self.calcular(do_fluxo).aviso)
        privado = fluxo(self.organizacao, self.ana, nome="Diretoria", privado=True)
        do_privado = self.indicador(fluxo=privado)
        self.assertEqual(self.calcular(do_privado).aviso, "")
        self.assertEqual(self.calcular(do_privado, self.bia).aviso, "Este indicador é de um fluxo que você não vê.")

    def test_descricao(self):
        descrever = lambda **campos: calculo.descricao(self.indicador(**campos))  # noqa: E731
        self.assertEqual(descrever(), "Em todos os fluxos, em aberto")
        self.assertEqual(descrever(status="aguardando"), "Em todos os fluxos, aguardando")
        self.assertEqual(
            descrever(fluxo=self.quadro, status="", prazo=Indicador.Prazo.SEMANA, tag=self.urgente, lider="eu"),
            "Em Comercial, que vencem nos próximos 7 dias, com a tag Urgente, liderados por você",
        )
        self.assertEqual(
            descrever(tipo=Indicador.Tipo.VAZAO, fluxo=self.quadro, semanas=6, lider="sem"),
            "Em Comercial, terminados nas últimas 6 semanas, sem líder",
        )
        self.assertEqual(descrever(tipo=Indicador.Tipo.AGRUPADO, agrupar_por="fluxo", status=Card.Status.CANCELADO), "Em todos os fluxos, cancelados")


class FormularioTestes(Base):
    def form(self, **dados):
        membro = membro_de(self.organizacao, self.ana)
        return IndicadorForm({"titulo": "Teste", "largura": "terco", "semanas": 12, "status": "ativo", **dados}, membro=membro)

    def test_campos_de_cada_tipo(self):
        form = self.form(tipo="vazao", fluxo=self.quadro.pk, status="ativo", prazo="atrasados", agrupar_por="lider")
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual((form.cleaned_data["status"], form.cleaned_data["prazo"], form.cleaned_data["agrupar_por"]), ("", "", ""))
        form = self.form(tipo="numero", semanas=20)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["semanas"], 12)
        form = self.form(tipo="lead_time", fluxo=self.quadro.pk, semanas="")
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["semanas"], 12)
        self.assertEqual(list(self.form(tipo="outro").errors), ["tipo"])
        form = self.form(tipo="agrupado", agrupar_por="fluxo", fluxo=self.quadro.pk)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertIsNone(form.cleaned_data["fluxo"])
        for dados in ({"tipo": "lead_time"}, {"tipo": "agrupado", "agrupar_por": ""}):
            form = self.form(**dados)
            self.assertFalse(form.is_valid())
            self.assertEqual(form.errors["fluxo"], ["Escolha o fluxo deste indicador."])
        self.assertFalse(self.form(tipo="vazao", fluxo=self.quadro.pk, semanas=40).is_valid())
        # each field says for which types it shows
        classes = dict((campo.name, classes) for campo, classes in self.form(tipo="numero").campos())
        self.assertEqual((classes["titulo"], classes["semanas"]), ("", "para-vazao para-lead_time"))


class PaginasTestes(Base):
    def setUp(self):
        super().setUp()
        self.card("Site", self.entrada, prazo=self.hoje - DIA)
        self.inicio = reverse("indicadores:inicio", args=[self.slug])
        self.novo = reverse("indicadores:novo", args=[self.slug])
        self.client.force_login(self.ana)

    def url(self, nome, pk):
        return reverse(f"indicadores:{nome}", args=[self.slug, pk])

    def test_ver(self):
        self.indicador(titulo="Atrasados", prazo=Indicador.Prazo.ATRASADOS)
        self.indicador(tipo=Indicador.Tipo.VAZAO, titulo="Entregas", fluxo=self.quadro, largura="metade")
        self.indicador(tipo=Indicador.Tipo.LEAD_TIME, titulo="Lead", fluxo=self.quadro)
        self.indicador(tipo=Indicador.Tipo.AGRUPADO, titulo="Colunas", fluxo=self.quadro, agrupar_por="coluna")
        self.indicador(tipo=Indicador.Tipo.LISTA, titulo="Lista", largura="inteira")
        self.indicador(tipo=Indicador.Tipo.LISTA, titulo="Vazia", tag=self.urgente)
        self.assertRedirects(self.client.get(self.inicio), self.url("painel", self.painel.pk))
        pagina = self.client.get(self.url("painel", self.painel.pk))
        for texto in ("Atrasados", "Entregas", "Colunas", "Lead", "#1 Site", "Nenhum card com esses filtros.", "Editar painel"):
            self.assertContains(pagina, texto)
        self.assertContains(pagina, '<p class="numero-do-indicador">1 <span>card</span></p>', html=True)
        self.assertContains(pagina, 'class="indicador indicador-metade indicador-vazao"')

        # Bia sees the shared dashboard without changing it, and keeps her own to herself
        self.client.force_login(self.bia)
        pagina = self.client.get(self.url("painel", self.painel.pk))
        self.assertNotContains(pagina, "Editar painel")
        self.assertEqual(self.client.get(self.url("editar", self.painel.pk)).status_code, 403)
        resposta = self.client.post(self.novo, {"nome": "Meu painel", "compartilhado": "on"})
        meu = Painel.objects.get(nome="Meu painel")
        self.assertRedirects(resposta, self.url("editar", meu.pk))
        self.assertEqual(meu.dono, self.bia, "members cannot share a dashboard")
        self.assertContains(self.client.get(self.url("painel", meu.pk)), "Só seu")
        self.client.force_login(self.ana)
        self.assertEqual(self.client.get(self.url("painel", meu.pk)).status_code, 404)

    def test_vazio_e_sugerido(self):
        Painel.objects.all().delete()
        self.assertContains(self.client.get(self.inicio), "Monte o primeiro")
        self.assertContains(self.client.get(self.novo), "Começar com os indicadores sugeridos para o fluxo")
        resposta = self.client.post(self.novo, {"nome": "Comercial", "compartilhado": "on", "sugerido": self.quadro.pk})
        painel = Painel.objects.get()
        self.assertRedirects(resposta, self.url("painel", painel.pk))
        self.assertTrue(painel.compartilhado)
        self.assertEqual(painel.indicadores.count(), 7)
        self.assertEqual(set(painel.indicadores.values_list("fluxo", flat=True)), {self.quadro.pk})
        pagina = self.client.get(self.url("painel", painel.pk))
        self.assertNotContains(pagina, "aviso-warning")
        self.assertContains(pagina, "Cards em cada coluna")
        self.assertTrue(RegistroDeAuditoria.objects.filter(acao="painel_criado").exists())

    def test_editar(self):
        editar = self.url("editar", self.painel.pk)
        self.assertContains(self.client.get(editar), "Adicionar um indicador")
        # a throughput chart needs a flow
        resposta = self.client.post(self.url("novo_indicador", self.painel.pk), {"tipo": "vazao", "titulo": "Entregas", "largura": "metade", "semanas": 8, "status": "ativo"})
        self.assertContains(resposta, "Escolha o fluxo deste indicador.")
        dados = {"tipo": "vazao", "titulo": "Entregas", "largura": "metade", "semanas": 8, "fluxo": self.quadro.pk}
        self.assertRedirects(self.client.post(self.url("novo_indicador", self.painel.pk), dados), editar)
        entregas = Indicador.objects.get(titulo="Entregas")
        self.assertEqual((entregas.ordem, entregas.fluxo_nome, entregas.semanas), (0, "Comercial", 8))
        segundo = self.indicador(titulo="Segundo")
        self.assertEqual(segundo.ordem, 1)

        # change, move and delete an indicator
        pagina = self.url("indicador", entregas.pk)
        self.assertContains(self.client.get(pagina), "Salvar indicador")
        self.assertRedirects(self.client.post(pagina, {**dados, "titulo": "Entregas por semana"}), editar)
        self.client.post(self.url("mover_indicador", entregas.pk), {"para": "baixo"})
        self.assertEqual(list(self.painel.indicadores.values_list("titulo", flat=True)), ["Segundo", "Entregas por semana"])
        self.client.post(self.url("mover_indicador", entregas.pk), {"para": "baixo"})
        self.assertEqual(list(self.painel.indicadores.values_list("titulo", flat=True)), ["Segundo", "Entregas por semana"])
        self.assertRedirects(self.client.post(self.url("apagar_indicador", segundo.pk)), editar)
        self.assertEqual(self.painel.indicadores.count(), 1)

        # rename and keep it to Ana; then delete it
        self.assertRedirects(self.client.post(editar, {"nome": "Só da Ana"}), self.url("painel", self.painel.pk))
        self.painel.refresh_from_db()
        self.assertEqual((self.painel.nome, self.painel.dono), ("Só da Ana", self.ana))
        self.assertContains(self.client.post(editar, {"nome": ""}), "Este campo é obrigatório.")
        acoes = list(RegistroDeAuditoria.objects.filter(acao__startswith="painel_").values_list("acao", flat=True))
        self.assertEqual(acoes.count("painel_alterado"), 6, "while shared, each change; the last one made it Ana's")
        self.assertEqual(str(self.painel), "Só da Ana")
        self.assertEqual(str(self.painel.indicadores.get()), "Entregas por semana")
        # a personal one comes and goes without the audit log; a shared one is logged
        outro = servicos.criar_painel(self.organizacao, "Rascunho", self.ana, compartilhado=False)
        self.assertRedirects(self.client.post(self.url("apagar", outro.pk)), self.inicio, fetch_redirect_response=False)
        self.client.post(editar, {"nome": "Para todos", "compartilhado": "on"})
        self.painel.refresh_from_db()
        self.assertIsNone(self.painel.dono)
        self.assertRedirects(self.client.post(self.url("apagar", self.painel.pk)), self.inicio, fetch_redirect_response=False)
        self.assertFalse(Painel.objects.exists())
        apagados = RegistroDeAuditoria.objects.filter(acao="painel_apagado")
        self.assertEqual([registro.dados["painel"] for registro in apagados], ["Para todos"])

    def test_limite(self):
        Indicador.objects.bulk_create(Indicador(painel=self.painel, tipo="numero", titulo=str(n), ordem=n) for n in range(MAXIMO_DE_INDICADORES))
        self.assertContains(self.client.get(self.url("editar", self.painel.pk)), "chegou ao limite")
        resposta = self.client.post(self.url("novo_indicador", self.painel.pk), {"tipo": "numero", "titulo": "Mais"}, follow=True)
        self.assertContains(resposta, "Um painel tem no máximo 24 indicadores.")

    def test_acesso(self):
        indicador = self.indicador()
        convidado = membro(self.organizacao, "caio@example.com", papel=Membro.Papel.CONVIDADO)
        self.client.force_login(convidado)
        self.assertEqual(self.client.get(self.inicio).status_code, 403)
        self.client.force_login(self.bia)
        self.assertEqual(self.client.post(self.url("apagar_indicador", indicador.pk)).status_code, 403)
        self.assertEqual(self.client.get(self.url("indicador", indicador.pk)).status_code, 403)
        self.client.force_login(self.ana)
        # the module builds on the reports: without them it is off too
        organizacoes.escolher_modulos(self.organizacao, ["indicadores"])
        self.assertEqual(self.client.get(self.inicio).status_code, 302)
        estado = {**self.organizacao.estado_dos_modulos, "relatorios": False}
        self.organizacao.estado_dos_modulos = estado
        self.organizacao.save()
        self.assertEqual(self.client.get(self.inicio).status_code, 404)


class DadosPessoaisTestes(Base):
    def test_dados_e_conta_apagada(self):
        meu = servicos.criar_painel(self.organizacao, "Meu", self.bia, compartilhado=False)
        Indicador.objects.create(painel=meu, tipo="numero", titulo="Meus atrasados")
        dados = servicos.dados_pessoais(self.bia, [self.organizacao.pk])
        self.assertEqual(
            dados["paineis"],
            [{"organizacao": self.slug, "nome": "Meu", "compartilhado": False, "criado_em": meu.criado_em.isoformat(), "indicadores": ["Meus atrasados"]}],
        )
        self.assertEqual(len(servicos.dados_pessoais(self.ana, [self.organizacao.pk])["paineis"]), 1)
        contas.apagar_conta(self.bia)
        self.assertEqual(list(Painel.objects.values_list("nome", flat=True)), ["Visão geral"])
