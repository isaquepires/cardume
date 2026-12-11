"""Description versions: keeping them, comparing them and bringing one back."""

from django.test import TestCase
from django.urls import reverse

from contas import servicos as contas
from organizacoes import servicos as organizacoes
from trabalho import servicos as trabalho
from trabalho.tests.fabrica import fluxo, membro, membro_de, organizacao_com_admin
from versoes import servicos
from versoes.models import Versao


class VersoesTestes(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.slug = self.organizacao.slug
        self.bia = membro(self.organizacao, "bia@example.com", nome="Bia Lima")
        quadro = fluxo(self.organizacao, self.ana)
        self.card = trabalho.criar_card(
            self.organizacao, "Site da padaria", self.ana, coluna=quadro.colunas.first(), descricao="Site novo."
        )
        self.historico = reverse("versoes:historico", args=[self.slug, self.card.numero])
        self.pagina = reverse("trabalho:card", args=[self.slug, self.card.numero])

    def editar(self, autor, **valores):
        with self.captureOnCommitCallbacks(execute=True):
            trabalho.editar_card(self.card, autor, **valores)

    def test_guarda_as_versoes(self):
        self.editar(self.ana, titulo="Padaria")
        self.assertFalse(Versao.objects.exists(), "only description changes make versions")
        self.editar(self.bia, descricao="Site novo, com cardápio.")
        original, primeira = Versao.objects.order_by("pk")
        self.assertEqual((original.texto, original.original, original.autor), ("Site novo.", True, None))
        self.assertEqual((primeira.texto, primeira.autor), ("Site novo, com cardápio.", self.bia))
        self.editar(self.ana, descricao="")
        self.assertEqual(Versao.objects.count(), 3)
        self.assertEqual(str(Versao.objects.first()), f"#{self.card.pk} {Versao.objects.first().criada_em:%Y-%m-%d %H:%M}")

        organizacoes.escolher_modulos(self.organizacao, [])
        self.editar(self.ana, descricao="Sem histórico.")
        self.assertEqual(Versao.objects.count(), 3)

    def test_comparar(self):
        self.assertEqual(
            servicos.comparar("Site <novo>.", "Site <novo>, com cardápio."),
            "Site <del>&lt;novo&gt;.</del><ins>&lt;novo&gt;, com cardápio.</ins>",
        )
        self.assertEqual(servicos.comparar("a b c", "a c"), "a <del>b </del>c")

    def test_historico_e_restaurar(self):
        self.client.force_login(self.bia)
        self.assertNotContains(self.client.get(self.pagina), self.historico)
        self.editar(self.bia, descricao="Site novo, com cardápio.")
        self.assertContains(self.client.get(self.pagina), "Ver o histórico (2 versões)")
        pagina = self.client.get(self.historico)
        self.assertContains(pagina, "Texto anterior ao histórico")
        self.assertContains(pagina, "<ins>novo, com cardápio.</ins>", html=True)
        self.assertContains(pagina, "Atual")
        original = Versao.objects.get(original=True)
        resposta = self.client.post(reverse("versoes:restaurar", args=[self.slug, original.pk]), follow=True)
        self.assertContains(resposta, "A descrição voltou ao texto de")
        self.card.refresh_from_db()
        self.assertEqual(self.card.descricao, "Site novo.")

    def test_quem_pode_e_dados_pessoais(self):
        self.editar(self.bia, descricao="Site novo, com cardápio.")
        caio = membro(self.organizacao, "caio@example.com", nome="Caio Prado")
        perfil = organizacoes.criar_perfil(self.organizacao, "Leitura", ["fluxos.ver_publicos"])
        organizacoes.alterar_papel(membro_de(self.organizacao, caio), f"perfil:{perfil.pk}")
        self.client.force_login(caio)
        self.assertNotContains(self.client.get(self.historico), "Voltar a este texto")
        original = Versao.objects.get(original=True)
        self.assertEqual(self.client.post(reverse("versoes:restaurar", args=[self.slug, original.pk])).status_code, 403)
        secreto = trabalho.criar_card(self.organizacao, "Demissão", self.ana)
        trabalho.editar_card(secreto, self.ana, secreto=True)
        self.assertEqual(self.client.get(reverse("versoes:historico", args=[self.slug, secreto.numero])).status_code, 404)

        dados = contas.exportar_dados(self.bia)["modulos"]["versoes"]
        self.assertEqual([(item["card"], item["texto"]) for item in dados], [(self.card.numero, "Site novo, com cardápio.")])
