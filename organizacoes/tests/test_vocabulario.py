"""The organization's own words for "card" and "flow"."""

from django.test import TestCase
from django.urls import reverse
from django.utils.translation import gettext, override

from organizacoes import servicos, vocabulario
from trabalho import servicos as trabalho
from trabalho.tests.fabrica import fluxo, organizacao_com_admin

CHAMADOS = {"pt-br": {"card": "chamado", "cards": "chamados", "fluxo": "funil", "fluxos": "funis"}}


class TrocaTestes(TestCase):
    def test_trocar(self):
        lista = vocabulario.trocas("pt-br", CHAMADOS["pt-br"])
        self.assertEqual(vocabulario.trocar("Cards em que você está", lista), "Chamados em que você está")
        self.assertEqual(vocabulario.trocar("Novo card neste fluxo", lista), "Novo chamado neste funil")
        self.assertEqual(vocabulario.trocar("%(card)s está em %(coluna)s.", lista), "%(card)s está em %(coluna)s.")
        self.assertEqual(vocabulario.trocar("Software do Cardume, com cardápio", lista), "Software do Cardume, com cardápio")
        self.assertEqual(vocabulario.trocas("en", {}), [], "no words of its own, nothing to swap")
        self.assertEqual(vocabulario.trocas("pt-br", {"card": "card", "cards": " "}), [])
        self.assertEqual(vocabulario.trocas("xx", CHAMADOS["pt-br"]), [])
        # outside a request (no active translation), the swap is undone at the end
        organizacao, _ana = organizacao_com_admin()
        organizacao.vocabulario = CHAMADOS
        from django.utils.translation import trans_real

        valor = getattr(trans_real._active, "value", None)
        if valor is not None:
            del trans_real._active.value
        try:
            with vocabulario.ativar(organizacao):
                self.assertEqual(gettext("Cards"), "Chamados")
            self.assertIsNone(getattr(trans_real._active, "value", None))
        finally:
            if valor is not None:
                trans_real._active.value = valor


class VocabularioTestes(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.slug = self.organizacao.slug
        self.quadro = fluxo(self.organizacao, self.ana)
        self.card = trabalho.criar_card(self.organizacao, "Card de visita", self.ana, coluna=self.quadro.colunas.first())
        self.configuracoes = reverse("configuracoes", args=[self.slug])
        self.client.force_login(self.ana)

    def test_as_telas_dizem_as_palavras_da_organizacao(self):
        servicos.alterar_vocabulario(self.organizacao, CHAMADOS)
        quadro = self.client.get(reverse("trabalho:quadro", args=[self.slug, self.quadro.pk]))
        self.assertContains(quadro, "<span>Chamados</span></a>")
        self.assertContains(quadro, "Configurar funil")
        self.assertContains(quadro, "Novo chamado")
        self.assertContains(quadro, "Card de visita", msg_prefix="the people's own content is not touched")
        self.assertContains(quadro, 'data-texto-movido="{card} está em {coluna}."')
        # plural texts go through ngettext
        self.assertContains(self.client.get(reverse("trabalho:lista", args=[self.slug, self.quadro.pk])), "1 chamado.")
        resposta = self.client.post(
            reverse("trabalho:editar_card", args=[self.slug, self.card.numero]), {"titulo": "Card de visita"}, follow=True
        )
        self.assertContains(resposta, "Chamado salvo.")
        # the swap ends with the organization's page
        self.assertEqual(gettext("Cards"), "Cards")
        # English readers keep the English words while the organization has none for English
        self.client.cookies["django_language"] = "en"
        self.assertContains(self.client.get(reverse("trabalho:quadro", args=[self.slug, self.quadro.pk])), "Set up flow")
        servicos.alterar_vocabulario(self.organizacao, {**CHAMADOS, "en": {"card": "ticket", "cards": "tickets"}})
        self.assertContains(self.client.get(reverse("trabalho:quadro", args=[self.slug, self.quadro.pk])), "New ticket")
        with override("en"):
            self.assertEqual(gettext("Cards"), "Cards")

    def test_outra_organizacao_nao_muda(self):
        servicos.alterar_vocabulario(self.organizacao, CHAMADOS)
        outra, zeca = organizacao_com_admin("Outra", "zeca@example.com")
        fluxo(outra, zeca)
        self.client.force_login(zeca)
        self.assertContains(self.client.get(reverse("trabalho:painel", args=[outra.slug])), "<span>Cards</span></a>")

    def test_configuracoes_e_auditoria(self):
        pagina = self.client.get(self.configuracoes)
        self.assertContains(pagina, "Vocabulário")
        dados = {"secao": "vocabulario", "pt-br__card": "chamado", "pt-br__cards": "", "pt-br__fluxo": "", "pt-br__fluxos": ""}
        self.assertContains(self.client.post(self.configuracoes, dados), "Preencha a palavra no singular e no plural")
        self.assertContains(self.client.post(self.configuracoes, {**dados, "pt-br__cards": "chamados!"}), "Use só letras")
        resposta = self.client.post(self.configuracoes, {**dados, "pt-br__cards": "chamados", "en__card": "ticket", "en__cards": "tickets"}, follow=True)
        self.assertContains(resposta, "Vocabulário salvo.")
        self.organizacao.refresh_from_db()
        self.assertEqual(
            self.organizacao.vocabulario,
            {"pt-br": {"card": "chamado", "cards": "chamados"}, "en": {"card": "ticket", "cards": "tickets"}},
        )
        # the section shows the interface's own words as labels, untouched by the swap
        self.assertContains(self.client.get(self.configuracoes), '<label for="id_pt-br__cards">cards:</label>', html=True)
        auditoria = self.client.get(reverse("auditoria", args=[self.slug]))
        self.assertContains(auditoria, "card (pt-br): — → chamado")
        servicos.alterar_vocabulario(self.organizacao, self.organizacao.vocabulario)
        self.assertEqual(self.organizacao.auditoria.filter(acao="vocabulario_alterado").count(), 1)
        # empty words go back to the interface's own
        self.client.post(self.configuracoes, {"secao": "vocabulario"})
        self.organizacao.refresh_from_db()
        self.assertEqual(self.organizacao.vocabulario, {})
