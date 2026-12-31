"""The filters of a flow's views and of the page of all the cards, and the ones people keep with a name."""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from contas.servicos import exportar_dados
from organizacoes.models import Membro
from trabalho import filtros, servicos
from trabalho.models import Card, FiltroSalvo
from trabalho.tests.fabrica import fluxo, membro, organizacao_com_admin


class Base(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.bia = membro(self.organizacao, "bia@example.com", nome="Bia Lima")
        self.fluxo = fluxo(self.organizacao, self.ana)
        self.entrada = self.fluxo.colunas.order_by("ordem").first()
        self.quadro = self.url("quadro", self.fluxo.pk)
        self.cards = self.url("cards")
        self.client.force_login(self.ana)

    def url(self, nome, *args):
        return reverse(f"trabalho:{nome}", args=[self.organizacao.slug, *args])

    def card(self, titulo, coluna=None, status=None, **valores):
        card = servicos.criar_card(self.organizacao, titulo, self.ana, coluna=coluna or self.entrada)
        servicos.editar_card(card, self.ana, **valores)
        if status:
            servicos.alterar_status(card, status, self.ana)
        return card


class FiltrosTestes(Base):
    def setUp(self):
        super().setUp()
        hoje, dia = timezone.localdate(), timedelta(days=1)
        self.web = servicos.criar_tag(self.organizacao, "Web")
        self.card("Da Ana", lider=self.ana, prazo=hoje - dia, tags=[self.web])
        self.card("Da Bia", lider=self.bia, prazo=hoje + 7 * dia)
        self.card("De ninguém", status=Card.Status.AGUARDANDO, prazo=hoje - dia)
        self.card("Pronto", status=Card.Status.FINALIZADO, prazo=hoje - dia, lider=self.ana)
        self.card("Desistiram", status=Card.Status.CANCELADO, prazo=hoje + 8 * dia)

    def no_quadro(self, **pedido):
        colunas = self.client.get(self.quadro, pedido).context["colunas"]
        return [vinculo.card.titulo for coluna in colunas for vinculo in coluna.lista]

    def na_pagina(self, **pedido):
        return sorted(card.titulo for card in self.client.get(self.cards, pedido).context["cards"])

    def test_no_quadro(self):
        todos = ["Da Ana", "Da Bia", "De ninguém", "Pronto"]
        for pedido, esperado in (
            ({}, todos),
            ({"cancelados": "1"}, [*todos, "Desistiram"]),
            ({"lider": "eu"}, ["Da Ana", "Pronto"]),
            ({"lider": self.bia.pk}, ["Da Bia"]),
            ({"lider": "sem"}, ["De ninguém"]),
            ({"tag": self.web.pk}, ["Da Ana"]),
            ({"status": "aberto"}, ["Da Ana", "Da Bia", "De ninguém"]),
            ({"status": "ativo"}, ["Da Ana", "Da Bia"]),
            ({"status": "aguardando"}, ["De ninguém"]),
            ({"status": "cancelado"}, ["Desistiram"]),
            ({"prazo": "atrasados"}, ["Da Ana", "De ninguém"]),
            ({"prazo": "atrasados", "lider": "eu"}, ["Da Ana"]),
            ({"prazo": "semana"}, ["Da Bia"]),
            ({"prazo": "sem"}, []),
            ({"q": "bia"}, ["Da Bia"]),
            # what makes no sense is left aside
            ({"lider": "x", "tag": "9" * 40, "status": "talvez", "prazo": "ontem", "fluxo": "7"}, todos),
        ):
            with self.subTest(pedido=pedido):
                self.assertEqual(self.no_quadro(**pedido), esperado)

    def test_na_pagina_de_todos_os_cards(self):
        servicos.criar_card(self.organizacao, "Solto", self.ana)
        privado = fluxo(self.organizacao, self.ana, nome="Diretoria", privado=True)
        self.card("Da diretoria", coluna=privado.colunas.first())
        em_aberto = ["Da Ana", "Da Bia", "Da diretoria", "De ninguém", "Solto"]
        for pedido, esperado in (
            ({}, em_aberto),
            ({"status": "todos"}, sorted([*em_aberto, "Pronto", "Desistiram"])),
            ({"status": "finalizado"}, ["Pronto"]),
            ({"fluxo": self.fluxo.pk}, ["Da Ana", "Da Bia", "De ninguém"]),
            ({"fluxo": "sem"}, ["Solto"]),
            ({"fluxo": privado.pk}, ["Da diretoria"]),
            ({"fluxo": self.fluxo.pk, "lider": "eu", "status": "todos"}, ["Da Ana", "Pronto"]),
        ):
            with self.subTest(pedido=pedido):
                self.assertEqual(self.na_pagina(**pedido), esperado)
        self.client.force_login(self.bia)
        self.assertEqual(self.na_pagina(fluxo=privado.pk), [])
        self.assertNotContains(self.client.get(self.cards), "Diretoria")
        self.assertContains(self.client.get(self.cards, {"q": "nada"}), "Nenhum card com esses filtros.")

    def test_a_paginacao_guarda_os_filtros(self):
        for indice in range(51):
            servicos.criar_card(self.organizacao, f"Lote {indice}", self.ana)
        self.assertContains(self.client.get(self.cards, {"q": "lote", "lider": "sem"}), "?q=lote&amp;lider=sem&pagina=2")

    def test_o_que_foi_escolhido_e_ja_nao_existe_aparece(self):
        Membro.objects.filter(usuario=self.bia).delete()
        self.assertContains(self.client.get(self.quadro, {"lider": self.bia.pk}), "(pessoa removida)")
        self.assertNotContains(self.client.get(self.quadro, {"lider": self.ana.pk}), "(pessoa removida)")
        apagada = self.web.pk
        servicos.apagar_tag(self.web)
        self.assertContains(self.client.get(self.quadro, {"tag": apagada}), "(tag apagada)")


class FiltrosSalvosTestes(Base):
    def salvar(self, nome="Atrasados sem líder", consulta="prazo=atrasados&lider=sem", **dados):
        dados = {"nome": nome, "consulta": consulta, "fluxo": self.fluxo.pk, **dados}
        return self.client.post(self.url("salvar_filtro"), dados, follow=True)

    def test_salvar_usar_e_apagar(self):
        self.assertNotContains(self.client.get(self.quadro), "Filtros salvos")
        self.assertContains(self.client.get(self.quadro, {"lider": "sem"}), "Salvar este filtro")
        # only the filters are kept, whatever else the address had
        resposta = self.salvar(consulta="lider=sem&prazo=atrasados&ordem=titulo&next=//mau.example&status=talvez")
        self.assertContains(resposta, "Filtro Atrasados sem líder salvo.")
        salvo = FiltroSalvo.objects.get()
        self.assertEqual((salvo.consulta, salvo.dono, salvo.fluxo), ("lider=sem&prazo=atrasados", self.ana, self.fluxo))

        em_uso = self.client.get(self.quadro + "?prazo=atrasados&lider=sem")
        self.assertContains(em_uso, 'class="nome-do-filtro">Atrasados sem líder<')
        self.assertNotContains(em_uso, "Salvar este filtro")
        self.assertContains(self.client.get(self.quadro), "?lider=sem&amp;prazo=atrasados")
        # the list keeps its order when a saved filter is chosen
        self.assertContains(
            self.client.get(self.url("lista", self.fluxo.pk), {"ordem": "titulo"}), "?lider=sem&amp;prazo=atrasados&amp;ordem=titulo"
        )
        # it belongs to this flow alone
        outro = fluxo(self.organizacao, self.ana, nome="Outro")
        self.assertNotContains(self.client.get(self.url("quadro", outro.pk)), "Atrasados sem líder")
        self.assertNotContains(self.client.get(self.cards), "Atrasados sem líder")

        resposta = self.client.post(self.url("apagar_filtro", salvo.pk), {"voltar": self.quadro + "?lider=sem"}, follow=True)
        self.assertEqual(resposta.redirect_chain[0][0], self.quadro + "?lider=sem")
        self.assertFalse(FiltroSalvo.objects.exists())

    def test_o_mesmo_nome_guarda_os_filtros_novos(self):
        self.salvar()
        self.salvar(nome="  atrasados   sem líder ", consulta="status=aguardando")
        self.assertEqual(list(FiltroSalvo.objects.values_list("nome", "consulta")), [("atrasados sem líder", "status=aguardando")])

    def test_o_que_nao_da_para_salvar(self):
        self.assertContains(self.salvar(nome=" "), "Dê um nome ao filtro.")
        self.assertContains(self.salvar(consulta="ordem=titulo"), "Escolha pelo menos um filtro antes de salvar.")
        self.assertContains(self.salvar(consulta="q=" + "a" * 501), "A busca é longa demais para salvar.")
        FiltroSalvo.objects.bulk_create(
            FiltroSalvo(organizacao=self.organizacao, fluxo=self.fluxo, dono=self.ana, nome=str(numero), consulta="q=a")
            for numero in range(filtros.MAXIMO_POR_LUGAR)
        )
        self.assertContains(self.salvar(), "Há filtros salvos demais aqui.")

    def test_de_todos_ou_so_da_pessoa(self):
        self.salvar(nome="Da equipe", compartilhado="1")
        self.salvar(nome="Só da Ana")
        # a guest of the flow, who may not set flows up
        dora = membro(self.organizacao, "dora@example.com", Membro.Papel.CONVIDADO)
        self.fluxo.membros.add(dora)
        self.client.force_login(dora)
        pagina = self.client.get(self.quadro)
        self.assertNotContains(self.client.get(self.quadro, {"lider": "sem"}), "Mostrar a todos que veem o fluxo")
        self.assertContains(pagina, "Da equipe")
        self.assertNotContains(pagina, "Só da Ana")
        da_equipe, da_ana = (FiltroSalvo.objects.get(nome=nome) for nome in ("Da equipe", "Só da Ana"))
        self.assertEqual(self.client.post(self.url("apagar_filtro", da_ana.pk)).status_code, 404)
        self.assertEqual(self.client.post(self.url("apagar_filtro", da_equipe.pk)).status_code, 403)
        self.assertEqual(self.salvar(nome="De todos", compartilhado="1").status_code, 403)
        self.salvar(nome="Da Dora")
        self.assertEqual(FiltroSalvo.objects.get(nome="Da Dora").dono, dora)

    def test_fluxo_que_a_pessoa_nao_ve(self):
        privado = fluxo(self.organizacao, self.ana, nome="Diretoria", privado=True)
        self.salvar(fluxo=privado.pk, compartilhado="1")
        salvo = FiltroSalvo.objects.get()
        self.client.force_login(self.bia)
        self.assertEqual(self.salvar(fluxo=privado.pk).status_code, 404)
        self.assertEqual(self.client.post(self.url("apagar_filtro", salvo.pk)).status_code, 404)
        outra, eva = organizacao_com_admin("Outra", "eva@example.com")
        self.client.force_login(eva)
        self.assertEqual(self.client.post(reverse("trabalho:apagar_filtro", args=[outra.slug, salvo.pk])).status_code, 404)

    def test_na_pagina_de_todos_os_cards(self):
        self.salvar(nome="Tudo da Bia", consulta=f"status=todos&lider={self.bia.pk}", fluxo="")
        salvo = FiltroSalvo.objects.get()
        self.assertEqual((salvo.fluxo, salvo.consulta), (None, f"lider={self.bia.pk}&status=todos"))
        self.assertContains(self.client.get(self.cards), "Tudo da Bia")
        self.assertNotContains(self.client.get(self.quadro), "Tudo da Bia")

    def test_desligado_na_organizacao(self):
        self.salvar()
        self.organizacao.recursos_desligados = ["filtros_salvos"]
        self.organizacao.save()
        pagina = self.client.get(self.quadro, {"lider": "sem"})
        self.assertNotContains(pagina, "Filtros salvos")
        self.assertNotContains(pagina, "Salvar este filtro")
        self.assertEqual(self.client.post(self.url("salvar_filtro"), {}).status_code, 404)

    def test_dados_pessoais(self):
        self.salvar()
        self.salvar(nome="Da equipe", compartilhado="1")
        [guardado] = exportar_dados(self.ana)["filtros_salvos"]
        self.assertEqual((guardado["fluxo"], guardado["nome"]), ("Comercial", "Atrasados sem líder"))
        get_user_model().objects.filter(pk=self.ana.pk).delete()
        self.assertEqual(FiltroSalvo.objects.get().nome, "Da equipe")
