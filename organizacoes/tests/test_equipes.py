"""Teams: people of the organization together under a name."""

from django.test import TestCase
from django.urls import reverse

from contas.servicos import exportar_dados
from organizacoes import auditoria, servicos
from organizacoes.models import Equipe, Membro, RegistroDeAuditoria
from trabalho.models import Fluxo
from trabalho.tests.fabrica import fluxo, membro, organizacao_com_admin


class EquipesTestes(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.bia = membro(self.organizacao, "bia@example.com", nome="Bia Lima")
        self.caio = membro(self.organizacao, "caio@example.com", nome="Caio Prado")
        self.pessoas = reverse("membros", args=[self.organizacao.slug])
        self.nova = reverse("nova_equipe", args=[self.organizacao.slug])
        self.client.force_login(self.ana)

    def acoes(self):
        registros = RegistroDeAuditoria.objects.filter(organizacao=self.organizacao).exclude(acao="organizacao_criada")
        return [auditoria.frase(registro) for registro in registros.order_by("pk")]

    def test_criar_mudar_e_apagar(self):
        resposta = self.client.post(self.nova, {"nome": " Design ", "pessoas": [self.bia.pk]}, follow=True)
        self.assertContains(resposta, "Equipe Design salva.")
        equipe = Equipe.objects.get()
        self.assertEqual((equipe.nome, list(equipe.pessoas.all())), ("Design", [self.bia]))
        self.assertContains(resposta, "Bia Lima</div>")

        pagina = reverse("equipe", args=[self.organizacao.slug, equipe.pk])
        financeiro = fluxo(self.organizacao, self.ana, nome="Financeiro", privado=True)
        financeiro.equipes.add(equipe)
        self.assertContains(self.client.get(pagina), "Financeiro")
        self.client.post(pagina, {"nome": "Criação", "pessoas": [self.caio.pk]})
        equipe.refresh_from_db()
        self.assertEqual((equipe.nome, list(equipe.pessoas.all())), ("Criação", [self.caio]))

        self.client.post(pagina, {"acao": "apagar"})
        self.assertFalse(Equipe.objects.exists())
        self.assertTrue(Fluxo.objects.filter(pk=financeiro.pk).exists())
        self.assertEqual(
            [acao for acao in self.acoes() if "equipe" in acao],
            [
                "criou a equipe Design",
                "pôs Bia Lima na equipe Design",
                "mudou o nome da equipe Criação",
                "pôs Caio Prado na equipe Criação",
                "tirou Bia Lima da equipe Criação",
                "apagou a equipe Criação",
            ],
        )

    def test_o_que_nao_da_para_salvar(self):
        servicos.salvar_equipe(self.organizacao, "Design", [])
        self.assertContains(self.client.post(self.nova, {"nome": "DESIGN"}), "Já existe uma equipe com esse nome.")
        self.assertContains(self.client.post(self.nova, {"nome": " "}), "Este campo é obrigatório.")
        _outra, eva = organizacao_com_admin("Outra", "eva@example.com")
        self.assertEqual(self.client.post(self.nova, {"nome": "Mista", "pessoas": [eva.pk]}).status_code, 200)
        self.assertEqual(Equipe.objects.count(), 1)

    def test_so_administradores_mudam_e_todos_veem(self):
        equipe = servicos.salvar_equipe(self.organizacao, "Design", [self.bia])
        self.client.force_login(self.bia)
        pagina = self.client.get(self.pessoas)
        self.assertContains(pagina, "<strong>Design</strong>")
        self.assertNotContains(pagina, "Criar equipe")
        self.assertEqual(self.client.get(self.nova).status_code, 403)
        self.assertEqual(self.client.post(reverse("equipe", args=[self.organizacao.slug, equipe.pk]), {"acao": "apagar"}).status_code, 403)
        outra, eva = organizacao_com_admin("Outra", "eva@example.com")
        self.client.force_login(eva)
        self.assertEqual(self.client.get(reverse("equipe", args=[outra.slug, equipe.pk])).status_code, 404)

    def test_quem_sai_da_organizacao_sai_das_equipes(self):
        equipe = servicos.salvar_equipe(self.organizacao, "Design", [self.bia, self.caio])
        outra, _eva = organizacao_com_admin("Outra", "eva@example.com")
        Membro.objects.create(organizacao=outra, usuario=self.bia)
        la = servicos.salvar_equipe(outra, "Design", [self.bia])
        servicos.remover_membro(Membro.objects.get(organizacao=self.organizacao, usuario=self.bia), por=self.ana)
        self.assertEqual(list(equipe.pessoas.all()), [self.caio])
        self.assertEqual(list(la.pessoas.all()), [self.bia])

    def test_desligadas_na_organizacao(self):
        servicos.salvar_equipe(self.organizacao, "Design", [self.bia])
        self.organizacao.recursos_desligados = ["equipes"]
        self.organizacao.save()
        self.assertNotContains(self.client.get(self.pessoas), "Equipes")
        self.assertEqual(self.client.get(self.nova).status_code, 404)

    def test_dados_pessoais(self):
        servicos.salvar_equipe(self.organizacao, "Design", [self.bia])
        [da_organizacao] = exportar_dados(self.bia)["organizacoes"]
        self.assertEqual(da_organizacao["equipes"], ["Design"])
