"""The modules' setup of a flow going into templates and kits, and the use kits."""

import unittest

from django.apps import apps
from django.test import TestCase
from django.urls import reverse

from modelos import kits, servicos
from modelos.models import Modelo
from modulos import registro
from organizacoes import servicos as organizacoes
from organizacoes.models import Plano
from trabalho import servicos as trabalho
from trabalho.models import Fluxo, Tag
from trabalho.tests.fabrica import fluxo, membro, organizacao_com_admin

TODOS = all(apps.is_installed(app) for app in ("automacoes", "campos", "formularios", "sinalizacao", "recorrencia", "versoes"))


@unittest.skipUnless(TODOS, "needs the modules that come with Cardume")
class ConfiguracaoDoFluxoTestes(TestCase):
    def setUp(self):
        from automacoes import servicos as automacoes
        from campos.models import Campo, Opcao
        from sinalizacao.models import Configuracao

        self.organizacao, self.ana = organizacao_com_admin()
        self.bia = membro(self.organizacao, "bia@example.com", nome="Bia Lima")
        self.comercial = fluxo(self.organizacao, self.ana)
        self.entrada, self.proposta, self.fechado = self.comercial.colunas.order_by("ordem")
        outro = fluxo(self.organizacao, self.ana, nome="Produção")
        vip = trabalho.criar_tag(self.organizacao, "VIP")
        origem = Campo.objects.create(
            organizacao=self.organizacao, fluxo=self.comercial, nome="Origem", tipo="lista", no_quadro=True, ordem=2
        )
        Opcao.objects.create(campo=origem, nome="Site")
        Campo.objects.create(organizacao=self.organizacao, fluxo=self.comercial, nome="Valor", tipo="numero", ordem=1)
        automacoes.criar_automacao(
            self.organizacao,
            {
                "nome": "Proposta VIP",
                "coluna": self.proposta,
                "gatilho": "entrou",
                "atraso_em_minutos": 60,
                "condicoes": {"com_tag": vip.pk, "status": "ativo"},
                "acoes": {
                    "mover_para": self.fechado.pk,
                    "vincular_a": outro.colunas.first().pk,
                    "status": "",
                    "adicionar_tag": vip.pk,
                    "remover_tag": None,
                    "lider": self.bia.pk,
                    "tarefa": {"titulo": "Ligar", "responsavel": self.bia.pk, "prazo_em_dias": 1},
                    "card_filho": {"titulo": ""},
                },
                "ativa": True,
            },
        )
        Configuracao.objects.create(fluxo=self.comercial, dias_parado_amarelo=2, dias_parado_vermelho=4)

    def test_salvar_e_usar_um_modelo_com_os_modulos(self):
        from automacoes.models import Automacao
        from sinalizacao.models import Configuracao

        modelo = servicos.salvar_como_modelo(self.comercial, "Comercial VIP", por=self.ana)
        self.assertEqual(sorted(modelo.modulos), ["automacoes", "campos", "sinalizacao"])
        self.assertEqual([campo["nome"] for campo in modelo.modulos["campos"]["campos"]], ["Valor", "Origem"])
        regra = modelo.modulos["automacoes"]["regras"][0]
        self.assertEqual((regra["coluna"], regra["condicoes"]["com_tag"]), (1, "VIP"))
        self.assertEqual(
            (regra["acoes"]["mover_para"], regra["acoes"]["vincular_a"], regra["acoes"]["lider"]), (2, None, None)
        )
        self.assertEqual((regra["acoes"]["adicionar_tag"], regra["acoes"]["tarefa"]["responsavel"]), ("VIP", ""))
        self.assertEqual(modelo.modulos["sinalizacao"]["dias_parado_vermelho"], 4)

        outra, admin = organizacao_com_admin("Outra", "zeca@example.com")
        novo, deixados = servicos.criar_fluxo(outra, "Vendas", modelo.colunas, "", admin, modulos=modelo.modulos)
        self.assertEqual(deixados, [])
        self.assertEqual(list(novo.campos.values_list("nome", "tipo", "no_quadro")), [("Valor", "numero", False), ("Origem", "lista", True)])
        self.assertEqual(list(novo.campos.get(nome="Origem").opcoes.values_list("nome", flat=True)), ["Site"])
        copia = Automacao.objects.get(coluna__fluxo=novo)
        colunas = list(novo.colunas.order_by("ordem"))
        self.assertEqual((copia.coluna, copia.acoes["mover_para"], copia.acoes["vincular_a"]), (colunas[1], colunas[2].pk, None))
        tag = Tag.objects.get(organizacao=outra, nome="VIP")
        self.assertEqual((copia.condicoes["com_tag"], copia.acoes["adicionar_tag"]), (tag.pk, tag.pk))
        self.assertEqual(copia.atraso_em_minutos, 60)
        self.assertEqual(Configuracao.objects.get(fluxo=novo).dias_parado_amarelo, 2)
        self.assertIn("campo_criado", [registro_.acao for registro_ in outra.auditoria.all()])

        # a module off in the organization leaves its part out
        organizacoes.escolher_modulos(outra, ["automacoes", "sinalizacao", "modelos"])
        terceiro, deixados = servicos.criar_fluxo(outra, "Sem campos", modelo.colunas, "", admin, modulos=modelo.modulos)
        self.assertEqual(deixados, ["campos"])
        self.assertFalse(terceiro.campos.exists())

    def test_partes_que_nao_cabem_ficam_de_fora(self):
        from automacoes.models import Automacao
        from sinalizacao.models import Configuracao

        novo = fluxo(self.organizacao, self.ana, nome="Novo")
        deixados = registro.importar_fluxo(
            self.organizacao,
            novo,
            {
                "campos": {"campos": [
                    {"nome": "Valor", "tipo": "numero"}, {"nome": "valor", "tipo": "texto"},
                    {"nome": "Estranho", "tipo": "cor"}, {"nome": " ", "tipo": "texto"},
                    {"nome": "Canais", "tipo": "varias", "ordem": "x", "opcoes": ["A", "A", " "]},
                ]},
                "automacoes": {"regras": [
                    {"nome": "Sem coluna", "coluna": 9, "gatilho": "entrou", "acoes": {"status": "finalizado"}},
                    {"nome": "Gatilho estranho", "coluna": 0, "gatilho": "pulou", "acoes": {"status": "finalizado"}},
                    {"nome": "Faz nada", "coluna": 0, "gatilho": "entrou", "acoes": {"status": "sumido"}},
                    {"nome": "", "coluna": 2, "gatilho": "saiu", "atraso_em_minutos": -5, "ativa": False,
                     "acoes": {"card_filho": {"titulo": "Pós-venda"}}},
                ]},
                "sinalizacao": {"dias_parado_amarelo": 5, "dias_parado_vermelho": 3},
                "inventado": {"x": 1},
            },
        )
        self.assertEqual(deixados, ["inventado"])
        self.assertEqual(list(novo.campos.values_list("nome", flat=True)), ["Valor", "Canais"])
        self.assertEqual(list(novo.campos.get(nome="Canais").opcoes.values_list("nome", flat=True)), ["A"])
        regra = Automacao.objects.get(coluna__fluxo=novo)
        self.assertEqual((regra.nome, regra.atraso_em_minutos, regra.ativa), ("Fechado", 0, False))
        self.assertFalse(Configuracao.objects.filter(fluxo=novo).exists(), "red before yellow is left out")
        registro.importar_fluxo(self.organizacao, novo, {"sinalizacao": {"coluna_vermelho": 999}})
        self.assertFalse(Configuracao.objects.filter(fluxo=novo).exists())
        self.assertEqual(registro.exportar_fluxo(self.organizacao, fluxo(self.organizacao, self.ana, nome="Vazio")), {})


class KitsTestes(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.slug = self.organizacao.slug
        self.url = reverse("modelos:kits", args=[self.slug])
        self.client.force_login(self.ana)

    def ligados(self):
        return {modulo.codigo for modulo in registro.ligados(self.organizacao)}

    def test_pagina_e_aplicar(self):
        pagina = self.client.get(self.url)
        self.assertEqual(len(pagina.context["itens"]), len(kits.KITS))
        self.assertContains(pagina, "Agência de comunicação")
        resposta = self.client.post(reverse("modelos:aplicar", args=[self.slug, "agencia"]), follow=True)
        comercial = Fluxo.objects.get(organizacao=self.organizacao, nome="Comercial")
        self.assertRedirects(resposta, reverse("trabalho:quadro", args=[self.slug, comercial.pk]))
        self.assertContains(resposta, "Kit Agência de comunicação aplicado. Fluxos criados: Comercial, Produção.")
        self.assertEqual(Tag.objects.get(organizacao=self.organizacao, nome="Cliente novo").cor, Tag.Cor.VERDE)
        self.assertIn("kit_aplicado", [linha.acao for linha in self.organizacao.auditoria.all()])
        if TODOS:
            self.assertTrue(comercial.campos.filter(nome="Valor").exists())

        self.client.post(reverse("modelos:aplicar", args=[self.slug, "simples"]), {"desligar_outros": "on"})
        self.organizacao.refresh_from_db()
        self.assertEqual(self.ligados(), {"aovivo", "aplicativo", "importacao", "modelos", "notificacoes", "recorrencia"} & {m.codigo for m in registro.instalados()})
        self.assertTrue(Fluxo.objects.filter(organizacao=self.organizacao, nome="Tarefas da equipe").exists())
        self.assertEqual(
            self.organizacao.recursos_desligados, ["cards_filhos", "cards_secretos", "grupos_de_tarefas", "marcos", "tarefa_vira_card", "varios_fluxos"]
        )
        self.assertEqual(self.client.post(reverse("modelos:aplicar", args=[self.slug, "inventado"])).status_code, 404)

    def test_vocabulario_do_kit(self):
        self.client.post(reverse("modelos:aplicar", args=[self.slug, "recrutamento"]))
        self.organizacao.refresh_from_db()
        self.assertEqual(self.organizacao.vocabulario, {})
        pagina = self.client.get(self.url)
        self.assertContains(pagina, "Chamar os cards de chamados")
        self.assertContains(pagina, "Chamar os cards de negócios e os fluxos de funis")
        self.client.post(reverse("modelos:aplicar", args=[self.slug, "atendimento"]), {"usar_vocabulario": "on"})
        self.organizacao.refresh_from_db()
        self.assertEqual(self.organizacao.vocabulario["pt-br"], {"card": "chamado", "cards": "chamados"})
        self.assertEqual(self.organizacao.vocabulario["en"], {"card": "ticket", "cards": "tickets"})

    def test_plano_e_quem_pode(self):
        plano = Plano.objects.create(nome="Básico", modulos=["modelos", "recorrencia"])
        self.organizacao.plano = plano
        self.organizacao.save()
        resposta = self.client.post(reverse("modelos:aplicar", args=[self.slug, "vendas"]), follow=True)
        self.assertContains(resposta, "não estão no plano da organização e ficaram de fora")
        if TODOS:
            vendas = Fluxo.objects.get(organizacao=self.organizacao, nome="Vendas")
            self.assertFalse(vendas.campos.exists())

        bia = membro(self.organizacao, "bia@example.com", nome="Bia Lima")
        self.client.force_login(bia)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertNotContains(self.client.get(reverse("configuracoes", args=[self.slug])), self.url, status_code=403)

    def test_paineis(self):
        painel = reverse("trabalho:painel", args=[self.slug])
        self.assertContains(self.client.get(painel), "Escolher um kit")
        self.assertContains(self.client.get(reverse("configuracoes", args=[self.slug])), "Ver os kits")
        fluxo(self.organizacao, self.ana)
        self.assertNotContains(self.client.get(painel), "Escolher um kit")
        bia = membro(self.organizacao, "bia@example.com")
        Fluxo.objects.all().delete()
        self.client.force_login(bia)
        self.assertNotContains(self.client.get(painel), "Escolher um kit")

    def test_modelos_mostram_o_que_incluem(self):
        pagina = self.client.get(reverse("modelos:lista", args=[self.slug]))
        if TODOS:
            self.assertContains(
                pagina,
                '<p class="pequeno inclui">Inclui: <span>Campos personalizados</span>, <span>Automações</span>, '
                "<span>Sinais de cor</span>, <span>Formulários</span>.</p>",
                html=True,
            )
            organizacoes.escolher_modulos(self.organizacao, ["modelos"])
            pagina = self.client.get(reverse("modelos:lista", args=[self.slug]))
            self.assertContains(pagina, "(desligado)")
            resposta = self.client.post(reverse("modelos:usar", args=[self.slug, "vendas"]), follow=True)
            self.assertContains(resposta, "Ficou de fora do modelo o que é de módulos desligados nesta organização")
        Modelo.objects.create(organizacao=self.organizacao, nome="Vazio", colunas=[{"nome": "Única"}])
        self.assertContains(self.client.get(reverse("modelos:lista", args=[self.slug])), "Vazio")
