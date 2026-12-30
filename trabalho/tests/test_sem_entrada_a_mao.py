"""Columns people cannot put cards in: only what comes on its own (an automation, a form, an email) does."""

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from trabalho import consultas, servicos
from trabalho.models import Card, Vinculo

from .fabrica import fluxo, membro, membro_de, organizacao_com_admin

RECUSA = "Na coluna Fechado, os cards não entram à mão."


class SemEntradaAMaoTestes(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.slug = self.organizacao.slug
        self.bia = membro(self.organizacao, "bia@example.com", nome="Bia Lima")
        self.fluxo = fluxo(self.organizacao, self.ana)
        self.entrada, self.proposta, self.fechado = self.fluxo.colunas.order_by("ordem")
        self.fechar(self.fechado)
        self.card = servicos.criar_card(self.organizacao, "Site da padaria", self.ana, coluna=self.entrada)
        self.vinculo = self.card.vinculos.get()
        self.client.force_login(self.bia)

    def fechar(self, *colunas):
        for coluna in colunas:
            coluna.sem_entrada_a_mao = True
            coluna.save()

    def onde(self, card=None):
        return list(Vinculo.objects.filter(card=card or self.card).order_by("pk").values_list("coluna__nome", flat=True))

    def test_o_sistema_poe_as_pessoas_nao(self):
        for por_a_mao in (
            lambda: servicos.mover_card(self.vinculo, self.fechado, self.ana),
            lambda: servicos.criar_card(self.organizacao, "Outro", self.ana, coluna=self.fechado),
        ):
            with self.assertRaisesMessage(ValidationError, RECUSA):
                por_a_mao()
        self.assertEqual((self.onde(), Card.objects.count()), (["Entrada"], 1))
        servicos.mover_card(self.vinculo, self.fechado, None)
        novo = servicos.criar_card(self.organizacao, "De um formulário", self.ana, coluna=self.fechado, a_mao=False)
        self.assertEqual((self.onde(), self.onde(novo)), (["Fechado"], ["Fechado"]))
        # inside the column people put the cards in order, and take them out
        self.assertFalse(servicos.mover_card(self.vinculo, self.fechado, self.bia))
        self.assertTrue(servicos.mover_card(self.vinculo, self.proposta, self.bia))
        servicos.desvincular_card(novo.vinculos.get(), self.bia)

    def test_quadro(self):
        quadro = reverse("trabalho:quadro", args=[self.slug, self.fluxo.pk])
        pagina = self.client.get(quadro)
        self.assertContains(pagina, "Os cards chegam aqui sozinhos", count=1)
        self.assertContains(pagina, "data-fechada", count=1)
        self.assertContains(pagina, 'class="novo-card"', count=2)
        mover = reverse("trabalho:mover", args=[self.slug, self.vinculo.pk])
        resposta = self.client.post(mover, {"coluna": self.fechado.pk})
        self.assertEqual((resposta.status_code, resposta.json()), (422, {"erro": RECUSA}))
        self.assertContains(self.client.get(quadro), RECUSA)
        novo = reverse("trabalho:novo_card", args=[self.slug, self.fluxo.pk, self.fechado.pk])
        self.assertContains(self.client.post(novo, {"titulo": "X"}, follow=True), RECUSA)
        self.assertEqual(self.client.post(novo, {"titulo": "X"}, headers={"HX-Request": "true"}).status_code, 422)
        self.assertEqual(self.onde(), ["Entrada"])

    def test_pagina_do_card(self):
        url = reverse("trabalho:card", args=[self.slug, self.card.numero])
        opcao = f'<option value="{self.fechado.pk}"'
        self.assertNotContains(self.client.get(url), opcao)
        mover = reverse("trabalho:mover", args=[self.slug, self.vinculo.pk])
        self.assertContains(self.client.post(mover, {"coluna": self.fechado.pk, "voltar": url}, follow=True), RECUSA)
        servicos.mover_card(self.vinculo, self.fechado, None)
        self.assertContains(self.client.get(url), f"{opcao} selected")

    def test_lista_e_em_lote(self):
        lista = reverse("trabalho:lista", args=[self.slug, self.fluxo.pk])
        self.assertNotContains(self.client.get(lista), f'<option value="{self.fechado.pk}"')
        dados = {"acao": "mover", "coluna": self.fechado.pk, "vinculos": [self.vinculo.pk]}
        self.assertContains(self.client.post(reverse("trabalho:lote", args=[self.slug, self.fluxo.pk]), dados, follow=True), RECUSA)
        self.assertEqual(self.onde(), ["Entrada"])

    def test_outro_fluxo_recebe_na_primeira_que_aceita(self):
        producao = fluxo(self.organizacao, self.ana, nome="Produção", colunas=("Automática", "Fila", "Pronto"))
        automatica, fila, pronto = producao.colunas.order_by("ordem")
        self.fechar(automatica)
        vincular = reverse("trabalho:vincular", args=[self.slug, self.card.numero])
        self.client.post(vincular, {"fluxo": producao.pk})
        self.assertEqual(self.onde(), ["Entrada", "Fila"])
        servicos.desvincular_card(self.card.vinculos.get(fluxo=producao), self.ana)
        self.fechar(fila, pronto)
        pagina = self.client.get(reverse("trabalho:card", args=[self.slug, self.card.numero]))
        self.assertNotIn(producao, pagina.context["para_vincular"])
        self.assertContains(self.client.post(vincular, {"fluxo": producao.pk}, follow=True), "Em nenhuma coluna de Produção os cards entram à mão.")

    def test_copia_e_tarefa_que_vira_card(self):
        servicos.mover_card(self.vinculo, self.fechado, None)
        self.assertEqual(consultas.colunas_do_card(membro_de(self.organizacao, self.bia), self.card), [self.entrada])
        dados = {"copia-titulo": "Cópia", "copia-copias": 1, "copia-coluna": ""}
        duplicar = reverse("trabalho:duplicar_card", args=[self.slug, self.card.numero])
        self.client.post(duplicar, dados)
        self.assertEqual(self.onde(Card.objects.get(titulo="Cópia")), ["Entrada"])
        self.client.post(duplicar, {**dados, "copia-titulo": "Outra", "copia-coluna": self.fechado.pk})
        self.assertFalse(Card.objects.filter(titulo="Outra").exists())
        self.fechar(self.entrada)
        tarefa = servicos.criar_tarefa(self.organizacao, "Virar", self.ana, card=self.card)
        form = self.client.get(reverse("trabalho:tarefa", args=[self.slug, tarefa.pk])).context["form_virar_card"]
        self.assertEqual(form.fields["coluna"].initial, self.proposta.pk)

    def test_configurar_o_fluxo(self):
        self.client.force_login(self.ana)
        url = reverse("trabalho:configurar_fluxo", args=[self.slug, self.fluxo.pk])
        pagina = self.client.get(url)
        self.assertContains(pagina, "Sem entrada à mão")
        dados = {"fluxo-nome": "Comercial", "fluxo-cor": self.fluxo.cor, "colunas-TOTAL_FORMS": 3, "colunas-INITIAL_FORMS": 3}
        for n, coluna in enumerate((self.entrada, self.proposta, self.fechado)):
            dados.update({f"colunas-{n}-id": coluna.pk, f"colunas-{n}-nome": coluna.nome, f"colunas-{n}-tipo": coluna.tipo, f"colunas-{n}-ordem": n})
        dados["colunas-1-sem_entrada_a_mao"] = "on"
        self.client.post(url, dados)
        self.assertEqual(
            list(self.fluxo.colunas.order_by("ordem").values_list("sem_entrada_a_mao", flat=True)), [False, True, False]
        )
