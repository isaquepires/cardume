"""What a column says of itself: who looks after it and its instructions."""

from django.test import TestCase
from django.urls import reverse

from organizacoes.models import Membro
from trabalho import servicos
from trabalho.tests.fabrica import fluxo, membro, organizacao_com_admin


class ResponsavelEInstrucoesTestes(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.bia = membro(self.organizacao, "bia@example.com", nome="Bia Lima")
        self.fluxo = fluxo(self.organizacao, self.ana)
        self.entrada, self.proposta, self.fechado = self.fluxo.colunas.order_by("ordem")
        self.card = servicos.criar_card(self.organizacao, "Site da padaria", self.ana, coluna=self.proposta)
        self.client.force_login(self.ana)
        self.quadro = reverse("trabalho:quadro", args=[self.organizacao.slug, self.fluxo.pk])
        self.pagina_do_card = reverse("trabalho:card", args=[self.organizacao.slug, self.card.numero])
        self.configurar = reverse("trabalho:configurar_fluxo", args=[self.organizacao.slug, self.fluxo.pk])

    def dados(self, **mudancas):
        """What the settings form sends, with these changes to its fields."""
        dados = {
            "fluxo-nome": self.fluxo.nome,
            "fluxo-cor": self.fluxo.cor,
            "colunas-TOTAL_FORMS": "3",
            "colunas-INITIAL_FORMS": "3",
        }
        for indice, coluna in enumerate((self.entrada, self.proposta, self.fechado)):
            dados |= {
                f"colunas-{indice}-id": coluna.pk,
                f"colunas-{indice}-nome": coluna.nome,
                f"colunas-{indice}-tipo": coluna.tipo,
                f"colunas-{indice}-ordem": coluna.ordem,
            }
        return dados | mudancas

    def test_configurar_e_ver_no_quadro_e_no_card(self):
        self.assertNotContains(self.client.get(self.quadro), "raia-instrucoes")
        resposta = self.client.post(
            self.configurar,
            self.dados(**{"colunas-1-responsavel": self.bia.pk, "colunas-1-instrucoes": "Confira:\n- *preço*\n- prazo"}),
        )
        self.assertRedirects(resposta, self.quadro)
        self.proposta.refresh_from_db()
        self.assertEqual((self.proposta.responsavel, self.proposta.instrucoes), (self.bia, "Confira:\n- *preço*\n- prazo"))
        quadro = self.client.get(self.quadro)
        self.assertContains(quadro, 'title="Responsável: Bia Lima"', count=1)
        self.assertContains(quadro, "<strong>preço</strong>", count=1)
        card = self.client.get(self.pagina_do_card)
        self.assertContains(card, "Instruções de Proposta")
        self.assertContains(card, "<strong>preço</strong>")
        pagina = self.client.get(self.configurar)
        self.assertContains(pagina, "Responsável e instruções de Proposta")
        self.assertContains(pagina, "com instruções")

    def test_so_quem_e_da_organizacao_e_quem_saiu_continua(self):
        outra, eva = organizacao_com_admin("Outra", "eva@example.com")
        resposta = self.client.post(self.configurar, self.dados(**{"colunas-1-responsavel": eva.pk}))
        self.assertEqual(resposta.status_code, 200)
        self.proposta.refresh_from_db()
        self.assertIsNone(self.proposta.responsavel)

        self.proposta.responsavel = self.bia
        self.proposta.save()
        Membro.objects.filter(usuario=self.bia).delete()
        # saving something else does not take them out, and choosing them for another column is refused
        self.client.post(self.configurar, self.dados(**{"colunas-1-responsavel": self.bia.pk, "colunas-1-nome": "Orçamento"}))
        self.proposta.refresh_from_db()
        self.assertEqual((self.proposta.nome, self.proposta.responsavel), ("Orçamento", self.bia))
        resposta = self.client.post(
            self.configurar, self.dados(**{"colunas-0-responsavel": self.bia.pk, "colunas-1-responsavel": self.bia.pk})
        )
        self.assertEqual(resposta.status_code, 200)

    def test_as_instrucoes_nao_deixam_passar_html(self):
        self.proposta.instrucoes = "<script>alert(1)</script>"
        self.proposta.save()
        for pagina in (self.quadro, self.pagina_do_card):
            self.assertNotContains(self.client.get(pagina), "<script>alert(1)")

    def test_criar_fluxo_com_instrucoes(self):
        novo = servicos.criar_fluxo(
            self.organizacao, "Outro", self.ana, colunas=[{"nome": "A", "instrucoes": "Leia"}, {"nome": "B", "instrucoes": None}]
        )
        self.assertEqual(list(novo.colunas.values_list("instrucoes", flat=True)), ["Leia", ""])
