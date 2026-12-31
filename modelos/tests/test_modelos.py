"""Flow templates: the built-in ones, saving a flow as one, and creating flows from them."""

from django.test import TestCase
from django.urls import reverse

from modelos.embutidos import EMBUTIDOS
from modelos.models import Modelo
from organizacoes import servicos as organizacoes
from trabalho.models import Coluna, Fluxo
from trabalho.tests.fabrica import fluxo, membro, membro_de, organizacao_com_admin


class ModelosTestes(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.slug = self.organizacao.slug
        self.bia = membro(self.organizacao, "bia@example.com", nome="Bia Lima")
        self.lista = reverse("modelos:lista", args=[self.slug])
        self.client.force_login(self.bia)

    def test_criar_com_um_modelo_do_cardume(self):
        pagina = self.client.get(self.lista)
        self.assertEqual(len(pagina.context["embutidos"]), len(EMBUTIDOS))
        self.assertContains(pagina, "até 10, 120 h")
        resposta = self.client.post(reverse("modelos:usar", args=[self.slug, "vendas"]), {"nome": "Comercial", "privado": "on"})
        novo = Fluxo.objects.get(nome="Comercial")
        self.assertRedirects(resposta, reverse("trabalho:quadro", args=[self.slug, novo.pk]))
        self.assertTrue(novo.privado)
        self.assertIn(self.bia, novo.membros.all())
        colunas = list(novo.colunas.order_by("ordem").values_list("nome", "tipo", "limite_wip", "tempo_estimado_horas"))
        self.assertEqual(colunas[0], ("Contatos", Coluna.Tipo.ENTRADA, None, 48))
        self.assertEqual(colunas[2], ("Proposta enviada", Coluna.Tipo.ANDAMENTO, 10, 120))
        self.assertEqual(colunas[-1][1], Coluna.Tipo.FINALIZADO)
        self.assertTrue(novo.descricao.startswith("Do primeiro contato"))
        # without a name, the flow takes the template's
        self.client.post(reverse("modelos:usar", args=[self.slug, "atendimento"]), {"nome": " "})
        self.assertTrue(Fluxo.objects.filter(nome="Atendimento").exists())
        self.assertEqual(self.client.post(reverse("modelos:usar", args=[self.slug, "inventado"])).status_code, 404)

    def test_salvar_usar_e_apagar_um_modelo_proprio(self):
        producao = fluxo(self.organizacao, self.ana, nome="Produção", colunas=("Briefing", "Criação", "Entregue"))
        criacao = producao.colunas.get(nome="Criação")
        criacao.limite_wip, criacao.tempo_estimado_horas, criacao.sem_entrada_a_mao = 4, 30, True
        criacao.instrucoes = "Confira o briefing"
        criacao.save()
        configuracao = self.client.get(reverse("trabalho:configurar_fluxo", args=[self.slug, producao.pk]))
        self.assertContains(configuracao, "Salvar como modelo")
        resposta = self.client.post(reverse("modelos:salvar", args=[self.slug, producao.pk]), {"nome": "Produção da agência"})
        self.assertRedirects(resposta, self.lista)
        modelo = Modelo.objects.get()
        self.assertEqual(str(modelo), "Produção da agência")
        self.assertEqual(modelo.colunas[1], {
            "nome": "Criação", "tipo": "andamento", "limite_wip": 4, "tempo_estimado_horas": 30, "sem_entrada_a_mao": True, "instrucoes": "Confira o briefing",
        })
        self.assertContains(self.client.get(self.lista), "Modelos de Agência Maré")

        self.client.post(reverse("modelos:usar", args=[self.slug, f"org-{modelo.pk}"]), {"nome": "Produção 2"})
        copia = Fluxo.objects.get(nome="Produção 2")
        igual = copia.colunas.get(nome="Criação")
        self.assertEqual((igual.limite_wip, igual.tempo_estimado_horas, igual.sem_entrada_a_mao), (4, 30, True))
        self.assertEqual(igual.instrucoes, "Confira o briefing")

        self.client.post(reverse("modelos:salvar", args=[self.slug, producao.pk]), {"nome": ""})
        self.assertTrue(Modelo.objects.filter(nome="Produção").exists())

        resposta = self.client.post(reverse("modelos:apagar", args=[self.slug, modelo.pk]), follow=True)
        self.assertContains(resposta, "Modelo Produção da agência apagado.")
        acoes = [registro.acao for registro in self.organizacao.auditoria.all()]
        self.assertIn("modelo_salvo", acoes)
        self.assertIn("modelo_apagado", acoes)
        self.assertEqual(self.client.post(reverse("modelos:usar", args=[self.slug, f"org-{modelo.pk}"])).status_code, 404)

        outra, _admin = organizacao_com_admin("Outra", "zeca@example.com")
        alheio = Modelo.objects.create(organizacao=outra, nome="Alheio", colunas=[{"nome": "Única"}])
        self.assertEqual(self.client.post(reverse("modelos:usar", args=[self.slug, f"org-{alheio.pk}"])).status_code, 404)

    def test_modelo_com_coluna_invalida(self):
        quebrado = Modelo.objects.create(organizacao=self.organizacao, nome="Quebrado", colunas=[{"nome": "A", "tipo": "x"}])
        resposta = self.client.post(reverse("modelos:usar", args=[self.slug, f"org-{quebrado.pk}"]), follow=True)
        self.assertContains(resposta, "Tipo de coluna inválido.")

    def test_quem_pode_e_modulo_desligado(self):
        novo_fluxo = reverse("trabalho:novo_fluxo", args=[self.slug])
        self.assertContains(self.client.get(novo_fluxo), "Veja os modelos de fluxo")
        perfil = organizacoes.criar_perfil(self.organizacao, "Leitura", ["fluxos.ver_publicos"])
        organizacoes.alterar_papel(membro_de(self.organizacao, self.bia), f"perfil:{perfil.pk}")
        self.assertEqual(self.client.get(self.lista).status_code, 403)
        self.assertEqual(self.client.post(reverse("modelos:usar", args=[self.slug, "vendas"])).status_code, 403)
        self.client.force_login(self.ana)
        organizacoes.escolher_modulos(self.organizacao, [])
        self.assertEqual(self.client.get(self.lista).status_code, 404)
        self.assertNotContains(self.client.get(novo_fluxo), "Veja os modelos de fluxo")
