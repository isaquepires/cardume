"""What a team does in the flows and cards."""

from django.test import TestCase
from django.urls import reverse

from organizacoes.models import Membro
from organizacoes.servicos import salvar_equipe
from trabalho import mencoes, servicos
from trabalho.models import Card, Evento, Fluxo
from trabalho.tests.fabrica import fluxo, membro, organizacao_com_admin


class EquipesNosFluxosTestes(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.bia = membro(self.organizacao, "bia@example.com", nome="Bia Lima")
        self.caio = membro(self.organizacao, "caio@example.com", Membro.Papel.CONVIDADO, nome="Caio Prado")
        self.design = salvar_equipe(self.organizacao, "Design", [self.bia, self.caio])
        self.fluxo = fluxo(self.organizacao, self.ana, nome="Financeiro", privado=True)
        self.entrada = self.fluxo.colunas.order_by("ordem").first()
        self.client.force_login(self.ana)

    def url(self, nome, *args):
        return reverse(f"trabalho:{nome}", args=[self.organizacao.slug, *args])

    def ve(self, usuario):
        ele = Membro.objects.get(organizacao=self.organizacao, usuario=usuario)
        return Fluxo.objects.visiveis_para(ele).filter(pk=self.fluxo.pk).exists()

    def test_o_fluxo_abre_para_a_equipe(self):
        card = servicos.criar_card(self.organizacao, "Folha", self.ana, coluna=self.entrada)
        self.assertFalse(self.ve(self.bia) or self.ve(self.caio))
        self.fluxo.equipes.add(self.design)
        self.assertTrue(self.ve(self.bia) and self.ve(self.caio))
        self.client.force_login(self.caio)
        self.assertContains(self.client.get(self.url("quadro", self.fluxo.pk)), "Folha")
        self.assertEqual(self.client.get(self.url("card", card.numero)).status_code, 200)
        # it follows the team
        salvar_equipe(self.organizacao, "Design", [self.bia], equipe=self.design)
        self.assertTrue(self.ve(self.bia))
        self.assertFalse(self.ve(self.caio))
        self.assertEqual(self.client.get(self.url("card", card.numero)).status_code, 404)

    def test_estar_no_fluxo_e_na_equipe_conta_uma_vez(self):
        self.fluxo.equipes.add(self.design, salvar_equipe(self.organizacao, "Bia e Caio", [self.bia, self.caio]))
        self.fluxo.membros.add(self.bia)
        ela = Membro.objects.get(organizacao=self.organizacao, usuario=self.bia)
        self.assertEqual(Fluxo.objects.visiveis_para(ela).filter(pk=self.fluxo.pk).count(), 1)

    def test_nas_configuracoes_do_fluxo(self):
        pagina = self.url("configurar_fluxo", self.fluxo.pk)
        self.assertContains(self.client.get(pagina), "Equipes do fluxo")
        self.organizacao.recursos_desligados = ["equipes"]
        self.organizacao.save()
        self.assertNotContains(self.client.get(pagina), "Equipes do fluxo")
        # turned off, the ones the flow is open to still show, to be taken out
        self.fluxo.equipes.add(self.design)
        self.assertContains(self.client.get(pagina), "Equipes do fluxo")

    def editar(self, card, **dados):
        dados = {"titulo": card.titulo, **dados}
        return self.client.post(self.url("editar_card", card.numero), dados)

    def test_a_equipe_inteira_num_card(self):
        card = servicos.criar_card(self.organizacao, "Folha", self.ana, coluna=self.entrada)
        self.assertContains(self.client.get(self.url("card", card.numero)), "Pôr uma equipe inteira")
        self.editar(card, equipe=[self.ana.pk], equipe_inteira=self.design.pk)
        self.assertCountEqual(card.equipe.all(), [self.ana, self.bia, self.caio])
        # the people stay, whatever becomes of the team
        self.design.delete()
        self.assertEqual(card.equipe.count(), 3)
        self.assertNotContains(self.client.get(self.url("card", card.numero)), "Pôr uma equipe inteira")

    def test_em_lote(self):
        cards = [servicos.criar_card(self.organizacao, nome, self.ana, coluna=self.entrada) for nome in ("Um", "Dois")]
        servicos.editar_card(cards[0], self.ana, equipe=[self.ana, self.bia, self.caio])
        marcados = [card.vinculos.get().pk for card in cards]
        lista = self.url("lista", self.fluxo.pk)
        self.assertContains(self.client.get(lista), f'<option value="equipe-{self.design.pk}">Design</option>')

        def pedir(quem):
            dados = {"vinculos": marcados, "acao": "por_equipe", "quem": quem}
            return self.client.post(self.url("lote", self.fluxo.pk), dados, follow=True)

        self.assertContains(pedir(f"equipe-{self.design.pk}"), "1 card alterado.")
        self.assertCountEqual(cards[1].equipe.all(), [self.bia, self.caio])
        self.assertContains(pedir(self.ana.pk), "1 card alterado.")
        self.assertCountEqual(cards[1].equipe.all(), [self.ana, self.bia, self.caio])
        for errado in ("", "equipe-", "equipe-0", "equipe-x", "0"):
            self.assertEqual(pedir(errado).status_code, 404, errado)

    def test_filtro_por_lider_da_equipe(self):
        for titulo, lider in (("Da Bia", self.bia), ("Do Caio", self.caio), ("Da Ana", self.ana), ("De ninguém", None)):
            card = servicos.criar_card(self.organizacao, titulo, self.ana, coluna=self.entrada)
            servicos.editar_card(card, self.ana, lider=lider)
        valor = f"equipe-{self.design.pk}"
        pagina = self.client.get(self.url("cards"), {"lider": valor})
        self.assertCountEqual([card.titulo for card in pagina.context["cards"]], ["Da Bia", "Do Caio"])
        self.assertContains(pagina, f'<option value="{valor}" selected>Design</option>')
        self.design.delete()
        pagina = self.client.get(self.url("quadro", self.fluxo.pk), {"lider": valor})
        self.assertContains(pagina, "(equipe apagada)")
        self.assertContains(pagina, "Limpar")

    def test_chamar_a_equipe_num_comentario(self):
        self.fluxo.equipes.add(self.design)
        card = servicos.criar_card(self.organizacao, "Folha", self.ana, coluna=self.entrada)
        self.assertContains(self.client.get(self.url("card", card.numero)), '"Design"')
        self.client.post(self.url("comentar", card.numero), {"texto": "@design, vejam isto"})
        comentario = card.eventos.get(tipo=Evento.Tipo.COMENTARIO)
        self.assertCountEqual(comentario.ids_mencionados, [self.bia.pk, self.caio.pk])
        # a person's name wins over a team's
        salvar_equipe(self.organizacao, "Bia", [self.caio])
        self.assertEqual(mencoes.achar(self.organizacao, "@Bia"), {"@Bia": [self.bia]})
        self.organizacao.recursos_desligados = ["equipes"]
        self.organizacao.save()
        self.organizacao = type(self.organizacao).objects.get(pk=self.organizacao.pk)
        self.assertEqual(mencoes.achar(self.organizacao, "@Design"), {})

    def test_apagar_a_equipe_fecha_o_fluxo(self):
        self.fluxo.equipes.add(self.design)
        self.design.delete()
        self.assertFalse(self.ve(self.bia))
        self.assertEqual(Card.objects.count(), 0)
