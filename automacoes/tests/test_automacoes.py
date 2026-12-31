"""Automations: the rules on the columns, the engine that runs them and their pages."""

from datetime import timedelta
from unittest import mock

from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from automacoes import motor
from automacoes.models import Automacao, Execucao
from organizacoes import servicos as organizacoes
from organizacoes.models import Membro
from trabalho import servicos
from trabalho.models import Card, Evento, Tarefa, Vinculo
from trabalho.tests.fabrica import fluxo, membro, membro_de, organizacao_com_admin

Gatilho, Estado = Automacao.Gatilho, Execucao.Estado


class Base(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.slug = self.organizacao.slug
        self.bia = membro(self.organizacao, "bia@example.com", nome="Bia Lima")
        self.comercial = fluxo(self.organizacao, self.ana)
        self.entrada, self.proposta, self.fechado = self.comercial.colunas.order_by("ordem")
        self.financeiro = fluxo(self.organizacao, self.ana, nome="Financeiro", colunas=("Cobrança", "Pago"))
        self.cobranca = self.financeiro.colunas.order_by("ordem").first()
        self.vip = servicos.criar_tag(self.organizacao, "VIP")

    def regra(self, coluna, gatilho=Gatilho.ENTROU, *, atraso=0, contagem="corrida", condicoes=None, nome="Regra", **acoes):
        return Automacao.objects.create(
            organizacao=self.organizacao, coluna=coluna, nome=nome, gatilho=gatilho,
            atraso_em_minutos=atraso, contagem=contagem, condicoes=condicoes or {}, acoes=acoes,
        )

    def card(self, titulo="Site da padaria", coluna=None):
        with self.captureOnCommitCallbacks(execute=True):
            return servicos.criar_card(self.organizacao, titulo, self.ana, coluna=coluna or self.entrada)

    def mover(self, card, coluna):
        vinculo = Vinculo.objects.get(card=card, fluxo=coluna.fluxo)
        with self.captureOnCommitCallbacks(execute=True):
            servicos.mover_card(vinculo, coluna, self.bia)

    def ultima(self):
        return Execucao.objects.first()


class MotorTestes(Base):
    def test_ao_entrar_poe_tag_cria_tarefa_e_assina_na_linha_do_tempo(self):
        self.regra(
            self.proposta, nome="Preparar proposta", adicionar_tag=self.vip.pk, lider=self.bia.pk,
            tarefa={"titulo": "Enviar proposta", "responsavel": "lider", "prazo_em_dias": 2},
        )
        card = self.card()
        self.assertFalse(Execucao.objects.exists(), "entering Entrada triggers nothing")
        self.mover(card, self.proposta)
        card.refresh_from_db()
        self.assertEqual(list(card.tags.all()), [self.vip])
        self.assertEqual(card.lider, self.bia)
        tarefa = Tarefa.objects.get(card=card)
        self.assertEqual((tarefa.titulo, tarefa.responsavel), ("Enviar proposta", self.bia))
        self.assertEqual(tarefa.prazo, timezone.localdate() + timedelta(days=2))
        execucao = self.ultima()
        self.assertEqual(execucao.estado, Estado.FEITA)
        self.assertEqual(
            motor.textos(execucao),
            ["Pôs a tag VIP.", "Pôs Bia Lima como líder.", "Criou a tarefa Enviar proposta."],
        )
        evento = Evento.objects.filter(card=card, tipo=Evento.Tipo.TAREFA_CRIADA).get()
        self.assertEqual((evento.autor, evento.dados["automacao"]), (None, "Preparar proposta"))
        self.client.force_login(self.ana)
        pagina = self.client.get(reverse("trabalho:card", args=[self.slug, card.numero]))
        self.assertContains(pagina, "A automação Preparar proposta")

    def test_ao_sair_coloca_em_outro_fluxo(self):
        self.regra(self.entrada, Gatilho.SAIU, vincular_a=self.cobranca.pk)
        card = self.card()
        self.mover(card, self.proposta)
        self.assertEqual(Vinculo.objects.get(card=card, fluxo=self.financeiro).coluna, self.cobranca)
        self.assertEqual(motor.textos(self.ultima()), ["Colocou o card em Financeiro, na coluna Cobrança."])

    def test_ao_concluir_todas_as_tarefas(self):
        self.regra(self.entrada, Gatilho.TAREFAS_CONCLUIDAS, mover_para=self.fechado.pk, status="finalizado")
        card = self.card()
        primeira = servicos.criar_tarefa(self.organizacao, "Briefing", self.ana, card=card)
        segunda = servicos.criar_tarefa(self.organizacao, "Orçamento", self.ana, card=card)
        with self.captureOnCommitCallbacks(execute=True):
            servicos.concluir_tarefa(primeira, self.ana)
        self.assertFalse(Execucao.objects.exists())
        with self.captureOnCommitCallbacks(execute=True):
            servicos.concluir_tarefa(segunda, self.ana)
        card.refresh_from_db()
        self.assertEqual(Vinculo.objects.get(card=card).coluna, self.fechado)
        self.assertEqual(card.status, Card.Status.FINALIZADO)
        self.assertEqual(motor.textos(self.ultima()), ["Moveu para Fechado.", "Mudou o status para Finalizado."])

    def test_condicoes(self):
        self.regra(self.proposta, condicoes={"com_tag": self.vip.pk, "sem_lider": True}, status="cancelado")
        card = self.card()
        self.mover(card, self.proposta)
        self.assertEqual((self.ultima().estado, motor.textos(self.ultima())), (Estado.PULADA, ["O card não tinha a tag pedida."]))
        servicos.editar_card(card, self.ana, tags=[self.vip])
        self.mover(card, self.entrada)
        self.mover(card, self.proposta)
        card.refresh_from_db()
        self.assertEqual(card.status, Card.Status.CANCELADO)

    def test_condicao_em_aberto_vale_para_o_que_espera_por_alguem(self):
        self.regra(self.proposta, condicoes={"status": "aberto"}, status="aguardando")
        self.regra(self.fechado, condicoes={"status": "ativo"}, adicionar_tag=self.vip.pk)
        card = self.card()
        self.mover(card, self.proposta)
        self.assertEqual(motor.textos(self.ultima()), ["Mudou o status para Aguardando."])
        self.mover(card, self.entrada)
        self.mover(card, self.proposta)
        self.assertEqual((self.ultima().estado, motor.textos(self.ultima())), (Estado.FEITA, ["Nada precisou mudar."]))
        self.mover(card, self.fechado)
        self.assertEqual(motor.textos(self.ultima()), ["O card não estava com o status pedido."])
        servicos.alterar_status(card, Card.Status.FINALIZADO, self.ana)
        self.mover(card, self.proposta)
        self.assertEqual(motor.textos(self.ultima()), ["O card não estava com o status pedido."])

    def test_com_espera_o_trabalhador_roda_depois(self):
        self.regra(self.proposta, atraso=60, adicionar_tag=self.vip.pk)
        card = self.card()
        self.mover(card, self.proposta)
        execucao = self.ultima()
        self.assertEqual(execucao.estado, Estado.AGENDADA)
        call_command("trabalhador", "--uma-vez")
        execucao.refresh_from_db()
        self.assertEqual(execucao.estado, Estado.AGENDADA, "not yet")
        Execucao.objects.update(executar_em=timezone.now() - timedelta(minutes=1))
        call_command("trabalhador", "--uma-vez")
        execucao.refresh_from_db()
        self.assertEqual(execucao.estado, Estado.FEITA)
        self.assertTrue(card.tags.filter(pk=self.vip.pk).exists())

    def test_com_espera_pula_se_o_card_saiu_da_coluna(self):
        self.regra(self.proposta, atraso=60, adicionar_tag=self.vip.pk)
        card = self.card()
        self.mover(card, self.proposta)
        self.mover(card, self.fechado)
        Execucao.objects.update(executar_em=timezone.now())
        motor.rodar_agendadas()
        self.assertEqual(motor.textos(self.ultima()), ["O card já não estava na coluna."])
        self.assertFalse(card.tags.exists())

    def test_automacoes_que_se_disparam_param(self):
        self.regra(self.entrada, nome="Vai", mover_para=self.proposta.pk)
        self.regra(self.proposta, nome="Volta", mover_para=self.entrada.pk)
        self.card()
        self.assertEqual(Execucao.objects.filter(estado=Estado.FEITA).count(), motor.PROFUNDIDADE_MAXIMA)
        self.assertEqual(
            motor.textos(Execucao.objects.get(estado=Estado.PULADA)),
            ["Parou aqui uma sequência de automações que disparam umas às outras."],
        )

    def test_erro_fica_registrado_e_nao_desfaz_o_que_a_pessoa_fez(self):
        self.regra(self.proposta, adicionar_tag=self.vip.pk, status="cancelado")
        card = self.card()
        with mock.patch("automacoes.motor.servicos.alterar_status", side_effect=ValidationError("Status travado.")):
            self.mover(card, self.proposta)
        self.assertEqual(Vinculo.objects.get(card=card).coluna, self.proposta)
        self.assertEqual((self.ultima().estado, motor.textos(self.ultima())), (Estado.ERRO, ["Não deu: Status travado."]))
        self.assertFalse(card.tags.exists(), "the automation's other steps were undone")

    def test_passo_que_aponta_para_algo_apagado_e_pulado(self):
        self.regra(self.proposta, lider=self.bia.pk, tarefa={"titulo": "Ligar", "responsavel": "", "prazo_em_dias": None})
        organizacoes.remover_membro(membro_de(self.organizacao, self.bia))
        card = self.card()
        self.mover(card, self.proposta)
        self.assertEqual(
            motor.textos(self.ultima()),
            ["Pulei um passo: a pessoa para liderar o card já não existe.", "Criou a tarefa Ligar."],
        )

    def test_card_filho_com_o_mesmo_lider(self):
        self.regra(self.entrada, card_filho={"titulo": "Contrato"})
        with self.captureOnCommitCallbacks(execute=True):
            card = servicos.criar_card(self.organizacao, "Cliente novo", self.ana)
            servicos.editar_card(card, self.ana, lider=self.bia)
            servicos.vincular_card(card, self.entrada, self.ana)
        filho = Card.objects.get(card_pai=card)
        self.assertEqual((filho.titulo, filho.lider), ("Contrato", self.bia))

    def test_modulo_desligado_nao_faz_nada(self):
        self.regra(self.proposta, adicionar_tag=self.vip.pk)
        organizacoes.escolher_modulos(self.organizacao, [])
        card = self.card()
        self.mover(card, self.proposta)
        self.assertFalse(Execucao.objects.exists())
        self.assertFalse(card.tags.exists())

    def test_regra_desligada_e_limite_por_dia(self):
        regra = self.regra(self.proposta, adicionar_tag=self.vip.pk)
        regra.ativa = False
        regra.save()
        card = self.card()
        self.mover(card, self.proposta)
        self.assertFalse(Execucao.objects.exists())
        regra.ativa = True
        regra.save()
        for _vez in range(motor.LIMITE_POR_DIA):
            Execucao.objects.create(automacao=regra, card=card, estado=Estado.FEITA)
        self.mover(card, self.entrada)
        self.mover(card, self.proposta)
        self.assertEqual(motor.textos(self.ultima()), [f"Esta automação já rodou {motor.LIMITE_POR_DIA} vezes hoje neste card."])

    def test_ao_tirar_do_fluxo_e_tirar_tag(self):
        self.regra(self.entrada, Gatilho.SAIU, remover_tag=self.vip.pk, vincular_a=self.cobranca.pk)
        card = self.card()
        servicos.editar_card(card, self.ana, tags=[self.vip])
        servicos.vincular_card(card, self.cobranca, self.ana)
        with self.captureOnCommitCallbacks(execute=True):
            servicos.desvincular_card(Vinculo.objects.get(card=card, fluxo=self.comercial), self.ana)
        self.assertFalse(card.tags.exists())
        self.assertEqual(motor.textos(self.ultima()), ["Tirou a tag VIP."], "already in Financeiro: not linked again")

    def test_passos_que_apontam_para_coisas_apagadas(self):
        regra = self.regra(self.proposta, mover_para=self.fechado.pk, vincular_a=self.cobranca.pk, adicionar_tag=self.vip.pk)
        regra.acoes.update(mover_para=999999, vincular_a=999999, adicionar_tag=999999)
        regra.save()
        card = self.card()
        self.mover(card, self.proposta)
        self.assertEqual(
            motor.textos(self.ultima()),
            [
                "Pulei um passo: a coluna para onde mover já não existe.",
                "Pulei um passo: a coluna do outro fluxo já não existe.",
                "Pulei um passo: a tag para pôr já não existe.",
            ],
        )


class ResumoTestes(Base):
    def test_a_regra_em_palavras(self):
        from automacoes import resumo

        regra = self.regra(
            self.entrada, Gatilho.SAIU, atraso=60 * 24 * 3,
            condicoes={"status": "ativo", "com_tag": self.vip.pk, "sem_tag": 999999, "sem_lider": True},
            mover_para=self.fechado.pk, vincular_a=self.cobranca.pk, status="finalizado", adicionar_tag=self.vip.pk,
            remover_tag=999999, lider=self.bia.pk, tarefa={"titulo": "Cobrar"}, card_filho={"titulo": "Nota fiscal"},
        )
        nomes = resumo.Nomes(self.organizacao)
        self.assertEqual(
            resumo.condicoes(regra, nomes),
            ["o status for Ativo", "tiver a tag VIP", "não tiver a tag (tag apagada)", "estiver sem líder"],
        )
        self.assertEqual(
            resumo.acoes(regra, nomes),
            [
                "mover para Fechado", "colocar em Financeiro → Cobrança", "mudar o status para Finalizado",
                "pôr a tag VIP", "tirar a tag (tag apagada)", "pôr Bia Lima como líder", "criar a tarefa Cobrar",
                "criar o card filho Nota fiscal",
            ],
        )
        self.assertEqual(
            [resumo.atraso(minutos) for minutos in (0, 1, 90, 60, 120, 1440, 2880)],
            ["na hora", "depois de 1 minuto", "depois de 90 minutos", "depois de 1 hora", "depois de 2 horas",
             "depois de 1 dia", "depois de 2 dias"],
        )
        self.assertEqual(nomes.coluna(999999), "(coluna apagada)")
        self.assertEqual(nomes.pessoa(999999), "(pessoa removida)")


class PaginasTestes(Base):
    def setUp(self):
        super().setUp()
        self.url = reverse("automacoes:fluxo", args=[self.slug, self.comercial.pk])
        self.nova = reverse("automacoes:nova", args=[self.slug, self.comercial.pk])

    def dados(self, **mais):
        return {
            "nome": "Boas-vindas", "coluna": self.entrada.pk, "gatilho": Gatilho.ENTROU, "atraso": 2, "unidade": "horas",
            "se_status": "", "tarefa_titulo": "Ligar para o cliente", "tarefa_responsavel": "lider",
            "tarefa_prazo_em_dias": 1, "ativa": "on", **mais,
        }

    def test_criar_alterar_e_apagar(self):
        self.client.force_login(self.bia)
        self.assertContains(self.client.get(self.url), "Crie uma automação para ver aqui o que ela fez.")
        self.assertRedirects(self.client.post(self.nova, self.dados()), self.url)
        regra = Automacao.objects.get()
        self.assertEqual((regra.atraso_em_minutos, regra.criada_por), (120, self.bia))
        self.assertEqual(regra.acoes["tarefa"], {"titulo": "Ligar para o cliente", "responsavel": "lider", "prazo_em_dias": 1})
        lista = self.client.get(self.url)
        self.assertContains(lista, "Quando um card entra na coluna, depois de 2 horas:")
        self.assertContains(lista, "criar a tarefa Ligar para o cliente.")
        url = reverse("automacoes:automacao", args=[self.slug, regra.pk])
        formulario = self.client.get(url)
        self.assertEqual(formulario.context["form"].initial["unidade"], "horas")
        self.client.post(url, self.dados(nome="Boas-vindas VIP", adicionar_tag=self.vip.pk, ativa=""))
        regra.refresh_from_db()
        self.assertEqual((regra.nome, regra.ativa, regra.acoes["adicionar_tag"]), ("Boas-vindas VIP", False, self.vip.pk))
        self.assertContains(self.client.get(self.url), "Desligada")
        self.client.post(url, {"acao": "apagar"})
        self.assertFalse(Automacao.objects.exists())
        frases = [registro.acao for registro in self.organizacao.auditoria.all()[:3]]
        self.assertEqual(frases, ["automacao_apagada", "automacao_alterada", "automacao_criada"])
        self.client.force_login(self.ana)
        auditoria = self.client.get(reverse("auditoria", args=[self.slug]))
        self.assertContains(auditoria, "<strong>Bia Lima</strong> criou a automação Boas-vindas em Comercial", html=True)

    def test_validacao(self):
        self.client.force_login(self.ana)
        resposta = self.client.post(self.nova, self.dados(tarefa_titulo="", tarefa_prazo_em_dias=""))
        self.assertContains(resposta, "Escolha pelo menos uma ação em Então.")
        resposta = self.client.post(self.nova, self.dados(mover_para=self.entrada.pk))
        self.assertContains(resposta, "O card já está nesta coluna quando a automação roda.")
        self.assertFalse(Automacao.objects.exists())

    def test_so_fluxos_visiveis_e_quem_pode(self):
        secreto = fluxo(self.organizacao, self.ana, nome="Diretoria", privado=True)
        self.client.force_login(self.bia)
        formulario = self.client.get(self.nova)
        self.assertContains(formulario, "Financeiro → Cobrança")
        self.assertNotContains(formulario, "Diretoria")
        self.assertEqual(self.client.get(reverse("automacoes:fluxo", args=[self.slug, secreto.pk])).status_code, 404)
        perfil = organizacoes.criar_perfil(self.organizacao, "Leitura", ["fluxos.ver_publicos"])
        organizacoes.alterar_papel(membro_de(self.organizacao, self.bia), f"perfil:{perfil.pk}")
        self.assertEqual(self.client.get(self.url).status_code, 403)
        quadro = self.client.get(reverse("trabalho:quadro", args=[self.slug, self.comercial.pk]))
        self.assertNotContains(quadro, self.url)

    def test_links_no_quadro_e_na_configuracao_e_modulo_desligado(self):
        self.client.force_login(self.ana)
        self.regra(self.entrada, adicionar_tag=self.vip.pk)
        self.assertContains(self.client.get(reverse("trabalho:quadro", args=[self.slug, self.comercial.pk])), self.url)
        configuracao = self.client.get(reverse("trabalho:configurar_fluxo", args=[self.slug, self.comercial.pk]))
        self.assertContains(configuracao, "1 automação ligada neste fluxo.")
        organizacoes.escolher_modulos(self.organizacao, [])
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.assertNotContains(self.client.get(reverse("trabalho:quadro", args=[self.slug, self.comercial.pk])), self.url)

    def test_historico_esconde_cards_que_a_pessoa_nao_ve(self):
        self.regra(self.proposta, adicionar_tag=self.vip.pk)
        secreto = self.card("Demissão")
        servicos.editar_card(secreto, self.ana, secreto=True)
        self.mover(secreto, self.proposta)
        aberto = self.card("Site")
        self.mover(aberto, self.proposta)
        convidado = membro(self.organizacao, "caio@example.com", papel=Membro.Papel.MEMBRO)
        self.client.force_login(convidado)
        pagina = self.client.get(self.url)
        self.assertContains(pagina, "#%s Site" % aberto.numero)
        self.assertNotContains(pagina, "Demissão")


class DesligadoNoFluxoTestes(Base):
    def test_regras_nao_rodam_no_fluxo_desligado(self):
        self.regra(self.proposta, adicionar_tag=self.vip.pk)
        self.regra(self.cobranca, adicionar_tag=self.vip.pk, nome="No financeiro")
        servicos.escolher_modulos_do_fluxo(self.comercial, ["automacoes"])
        card = self.card()
        self.mover(card, self.proposta)
        self.assertFalse(Execucao.objects.exists())
        self.assertFalse(card.tags.exists())
        # the other flow keeps its automations
        with self.captureOnCommitCallbacks(execute=True):
            servicos.vincular_card(card, self.cobranca, self.ana)
        self.assertTrue(card.tags.filter(pk=self.vip.pk).exists())

    def test_agendada_pula_se_o_fluxo_desligou_depois(self):
        self.regra(self.proposta, atraso=60, adicionar_tag=self.vip.pk)
        card = self.card()
        self.mover(card, self.proposta)
        servicos.escolher_modulos_do_fluxo(self.comercial, ["automacoes"])
        Execucao.objects.update(executar_em=timezone.now())
        motor.rodar_agendadas()
        self.assertEqual(motor.textos(self.ultima()), ["As automações foram desligadas neste fluxo antes da hora."])

    def test_paginas(self):
        servicos.escolher_modulos_do_fluxo(self.comercial, ["automacoes"])
        self.client.force_login(self.ana)
        url = reverse("automacoes:fluxo", args=[self.slug, self.comercial.pk])
        self.assertNotContains(self.client.get(reverse("trabalho:quadro", args=[self.slug, self.comercial.pk])), url)
        self.assertContains(self.client.get(url), "As automações estão desligadas neste fluxo")


class RecursosDesligadosTestes(Base):
    def test_acoes_de_recursos_desligados(self):
        self.regra(self.proposta, vincular_a=self.cobranca.pk, card_filho={"titulo": "Pós-venda"})
        organizacoes.escolher_recursos(self.organizacao, ["lista", "grupos_de_tarefas", "tarefas_privadas", "cards_secretos"])
        self.organizacao.refresh_from_db()
        card = self.card()
        self.mover(card, self.proposta)
        self.assertEqual(
            motor.textos(self.ultima()),
            [
                "Pulei um passo: pôr um card em outro fluxo está desligado na organização.",
                "Pulei um passo: criar cards filhos está desligado na organização.",
            ],
        )
        self.assertFalse(Card.objects.filter(card_pai=card).exists())
        de_espera = self.regra(self.fechado, status="aguardando", condicoes={"status": "ativo"})
        self.mover(card, self.fechado)
        self.assertEqual(motor.textos(self.ultima()), ["Pulei um passo: o status Aguardando está desligado na organização."])
        self.client.force_login(self.ana)
        editar = self.client.get(reverse("automacoes:automacao", args=[self.slug, de_espera.pk])).context["form"]
        self.assertIn("aguardando", dict(editar.fields["status"].choices), "a rule keeps what it had")
        self.assertIn("ativo", dict(editar.fields["se_status"].choices))
        formulario = self.client.get(reverse("automacoes:nova", args=[self.slug, self.comercial.pk]))
        self.assertNotIn("vincular_a", formulario.context["form"].fields)
        self.assertNotIn("filho_titulo", formulario.context["form"].fields)
        self.assertNotIn("aguardando", dict(formulario.context["form"].fields["status"].choices))
        self.assertEqual(
            [valor for valor, _nome in formulario.context["form"].fields["se_status"].choices],
            ["", "aberto", "finalizado", "cancelado"],
        )
