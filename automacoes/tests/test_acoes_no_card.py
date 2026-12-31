"""The actions on the card itself: its due date, team and secrecy, and taking it out of the flow."""

from datetime import timedelta

from django.urls import reverse
from django.utils import timezone, translation

from automacoes import motor, resumo
from automacoes import servicos as automacoes
from automacoes.models import Automacao, Execucao
from organizacoes import servicos as organizacoes
from organizacoes.servicos import salvar_equipe
from trabalho import servicos
from trabalho.models import Evento, Tarefa, Vinculo
from trabalho.tests.fabrica import membro

from .test_automacoes import Base, Gatilho


class AcoesNoCardTestes(Base):
    def rodar(self, card):
        self.mover(card, self.proposta)
        card.refresh_from_db()
        return motor.textos(self.ultima())

    def test_prazo_a_partir_de_hoje_ou_do_atual(self):
        hoje = timezone.localdate()
        regra = self.regra(self.proposta, prazo={"de": "hoje", "dias": 5})
        card = self.card()
        with translation.override("pt-br"):
            self.assertEqual(self.rodar(card), [f"Mudou o prazo para {hoje + timedelta(days=5):%d/%m/%Y}."])
        self.assertEqual(card.prazo, hoje + timedelta(days=5))

        regra.acoes = {"prazo": {"de": "atual", "dias": 7}}
        regra.save()
        self.mover(card, self.entrada)
        self.rodar(card)
        self.assertEqual(card.prazo, hoje + timedelta(days=12))
        # a card without a due date counts from today
        outro = self.card("Sem prazo")
        self.rodar(outro)
        self.assertEqual(outro.prazo, hoje + timedelta(days=7))

        regra.acoes = {"prazo": {"de": "tirar"}}
        regra.save()
        self.mover(card, self.entrada)
        self.assertEqual(self.rodar(card), ["Tirou o prazo."])
        self.assertIsNone(card.prazo)
        self.mover(card, self.entrada)
        self.assertEqual(self.rodar(card), ["Nada precisou mudar."])

    def test_equipe_e_sigilo_numa_linha_so(self):
        caio = membro(self.organizacao, "caio@example.com", nome="Caio Reis")
        self.regra(
            self.proposta, nome="Fechar a equipe", equipe_por=[self.bia.pk, caio.pk], equipe_tirar=[self.ana.pk],
            sigilo="secreto", lider=self.bia.pk,
        )
        card = self.card()
        servicos.editar_card(card, self.ana, equipe=[self.ana, caio])
        self.assertEqual(
            self.rodar(card),
            ["Pôs Bia Lima como líder.", "Pôs na equipe: Bia Lima.", f"Tirou da equipe: {self.ana.nome_de_exibicao}.",
             "Deixou o card secreto."],
        )
        self.assertEqual(set(card.equipe.all()), {self.bia, caio})
        self.assertTrue(card.secreto)
        edicao = Evento.objects.filter(card=card, tipo=Evento.Tipo.EDITADO, autor=None).get()
        self.assertEqual(set(edicao.dados["campos"]), {"lider", "equipe", "secreto"})
        self.assertEqual(edicao.dados["automacao"], "Fechar a equipe")

    def test_equipes_inteiras(self):
        caio = membro(self.organizacao, "caio@example.com", nome="Caio Prado")
        design = salvar_equipe(self.organizacao, "Design", [self.bia, caio])
        regra = self.regra(self.proposta, equipes_por=[design.pk, 999999], equipe_por=[self.bia.pk])
        self.assertIn("pôr no card a equipe: Design, (equipe apagada)", resumo.acoes(regra, resumo.Nomes(self.organizacao)))
        card = self.card()
        self.mover(card, self.proposta)
        self.assertCountEqual(card.equipe.all(), [self.bia, caio])
        self.assertEqual(
            motor.textos(self.ultima()),
            ["Pulei um passo: uma equipe para pôr no card já não existe.", "Pôs na equipe: Bia Lima, Caio Prado."],
        )
        # who is on the team counts when the rule runs
        dora = membro(self.organizacao, "dora@example.com", nome="Dora Ramos")
        salvar_equipe(self.organizacao, "Design", [dora], equipe=design)
        outro = self.card("Outro")
        self.mover(outro, self.proposta)
        self.assertCountEqual(outro.equipe.all(), [self.bia, dora])
        self.organizacao.recursos_desligados = ["equipes"]
        self.organizacao.save()
        terceiro = self.card("Terceiro")
        self.mover(terceiro, self.proposta)
        self.assertCountEqual(terceiro.equipe.all(), [self.bia])
        self.assertIn("Pulei um passo: as equipes estão desligadas na organização.", motor.textos(self.ultima()))

    def test_quem_saiu_da_organizacao_fica_de_fora_da_equipe(self):
        self.regra(self.proposta, equipe_por=[999999, self.bia.pk], equipe_tirar=[999999])
        card = self.card()
        self.assertEqual(
            self.rodar(card), ["Pulei um passo: alguém para pôr na equipe já não existe.", "Pôs na equipe: Bia Lima."]
        )

    def test_tirar_o_sigilo_e_recurso_desligado(self):
        regra = self.regra(self.proposta, sigilo="aberto")
        card = self.card()
        servicos.editar_card(card, self.ana, secreto=True)
        self.assertEqual(self.rodar(card), ["Deixou o card visível para quem vê o fluxo."])
        self.assertFalse(card.secreto)
        organizacoes.escolher_recursos(self.organizacao, ["lista"])
        regra.acoes = {"sigilo": "secreto"}
        regra.save()
        self.mover(card, self.entrada)
        self.assertEqual(self.rodar(card), ["Pulei um passo: os cards secretos estão desligados na organização."])
        self.assertFalse(card.secreto)

    def test_tirar_do_fluxo_vem_depois_do_resto(self):
        self.regra(self.proposta, tirar_do_fluxo=True, vincular_a=self.cobranca.pk, tarefa={"titulo": "Cobrar"})
        card = self.card()
        self.assertEqual(
            self.rodar(card),
            ["Colocou o card em Financeiro, na coluna Cobrança.", "Criou a tarefa Cobrar.", "Tirou o card de Comercial."],
        )
        self.assertEqual([vinculo.fluxo for vinculo in Vinculo.objects.filter(card=card)], [self.financeiro])
        self.assertTrue(Tarefa.objects.filter(card=card, titulo="Cobrar").exists())
        # on the way out the card is no longer there, and there is nothing to take
        self.regra(self.cobranca, Gatilho.SAIU, tirar_do_fluxo=True)
        with self.captureOnCommitCallbacks(execute=True):
            servicos.desvincular_card(Vinculo.objects.get(card=card), self.ana)
        self.assertEqual(motor.textos(self.ultima()), ["Nada precisou mudar."])

    def test_em_palavras(self):
        nomes = resumo.Nomes(self.organizacao)

        def frases(**acoes):
            return resumo.acoes(Automacao(acoes=acoes), nomes)

        self.assertEqual(
            frases(prazo={"de": "hoje", "dias": 1}, equipe_por=[self.bia.pk], equipe_tirar=[999999], sigilo="secreto", tirar_do_fluxo=True),
            ["pôr o prazo para 1 dia depois", "pôr na equipe: Bia Lima", "tirar da equipe: (pessoa removida)",
             "deixar o card secreto", "tirar o card deste fluxo"],
        )
        self.assertEqual(frases(prazo={"de": "hoje", "dias": 0}), ["pôr o prazo para o mesmo dia"])
        self.assertEqual(frases(prazo={"de": "atual", "dias": 3}), ["adiar o prazo em 3 dias"])
        self.assertEqual(frases(prazo={"de": "tirar"}, sigilo="aberto"), ["tirar o prazo", "tirar o sigilo do card"])


class PaginaTestes(Base):
    def setUp(self):
        super().setUp()
        self.nova = reverse("automacoes:nova", args=[self.slug, self.comercial.pk])
        self.client.force_login(self.bia)

    def dados(self, **mais):
        return {"nome": "Regra", "coluna": self.proposta.pk, "gatilho": Gatilho.ENTROU, "atraso": 0, "unidade": "minutos",
                "ativa": "on", **mais}

    def test_equipes_so_quando_ha_alguma(self):
        self.assertNotContains(self.client.get(self.nova), "Pôr equipes inteiras")
        design = salvar_equipe(self.organizacao, "Design", [self.bia])
        self.assertContains(self.client.get(self.nova), "Pôr equipes inteiras")
        self.client.post(self.nova, self.dados(equipes_por=[design.pk]))
        regra = Automacao.objects.get()
        self.assertEqual(regra.acoes["equipes_por"], [design.pk])
        pagina = self.client.get(reverse("automacoes:automacao", args=[self.slug, regra.pk]))
        self.assertEqual(pagina.context["form"]["equipes_por"].value(), [design.pk])

    def test_salva_e_volta_com_os_grupos_preenchidos_abertos(self):
        self.client.post(
            self.nova,
            self.dados(prazo_de="atual", prazo_dias=3, equipe_por=[self.bia.pk], sigilo="secreto"),
        )
        regra = Automacao.objects.get()
        self.assertEqual(
            (regra.acoes["prazo"], regra.acoes["equipe_por"], regra.acoes["sigilo"], regra.acoes["tirar_do_fluxo"]),
            ({"de": "atual", "dias": 3}, [self.bia.pk], "secreto", False),
        )
        pagina = self.client.get(reverse("automacoes:automacao", args=[self.slug, regra.pk]))
        grupos = {str(grupo["titulo"]): bool(grupo["aberto"]) for grupo in pagina.context["form"].grupos()}
        self.assertEqual(
            grupos,
            {"Onde o card fica": False, "Status, prazo e tags": True, "Pessoas e sigilo": True, "Tarefas e cards filhos": False,
             "E-mail aos contatos": False},
        )
        self.assertContains(pagina, '<details class="grupo-de-acoes" open>', count=2)
        # saving it again changes nothing
        form = pagina.context["form"]
        self.client.post(
            reverse("automacoes:automacao", args=[self.slug, regra.pk]),
            {campo: valor for campo, valor in form.initial.items() if valor not in (None, "", False)},
        )
        antes, regra = regra.acoes, Automacao.objects.get()
        self.assertEqual(regra.acoes, antes)

    def test_o_que_nao_combina(self):
        for mais, erro in [
            ({"prazo_de": "hoje"}, "Diga quantos dias."),
            ({"prazo_dias": 2, "lider": self.bia.pk}, "Escolha a partir de quando contar os dias."),
            ({"mover_para": self.fechado.pk, "tirar_do_fluxo": "on"}, "Escolha entre mover o card e tirá-lo do fluxo."),
            ({"equipe_por": [self.bia.pk], "equipe_tirar": [self.bia.pk]}, "Não dá para pôr e tirar a mesma pessoa."),
        ]:
            with self.subTest(erro=erro):
                self.assertContains(self.client.post(self.nova, self.dados(**mais)), erro)
        self.assertFalse(Automacao.objects.exists())

    def test_sem_cards_secretos_nao_oferece_o_sigilo(self):
        organizacoes.escolher_recursos(self.organizacao, ["lista"])
        self.assertNotIn("sigilo", self.client.get(self.nova).context["form"].fields)

    def test_vao_no_modelo_do_fluxo_menos_as_pessoas(self):
        self.regra(
            self.proposta, prazo={"de": "hoje", "dias": 2}, sigilo="secreto", tirar_do_fluxo=True, equipe_por=[self.bia.pk],
        )
        self.regra(self.proposta, nome="Só pessoas", equipe_por=[self.bia.pk])
        dados = automacoes.exportar_fluxo(self.comercial)
        novo = servicos.criar_fluxo(self.organizacao, "Outro", self.ana, colunas=["Um", "Dois", "Três"])
        automacoes.importar_fluxo(novo, dados, self.ana)
        copia = Automacao.objects.get(coluna__fluxo=novo)
        self.assertEqual(
            (copia.acoes["prazo"], copia.acoes["sigilo"], copia.acoes["tirar_do_fluxo"], copia.acoes.get("equipe_por")),
            ({"de": "hoje", "dias": 2}, "secreto", True, None),
        )
        # a template edited by hand must not bring in nonsense
        dados["regras"][0]["acoes"].update(prazo={"de": "ontem", "dias": 2}, sigilo="talvez", tirar_do_fluxo="sim")
        dados["regras"][0]["acoes"]["status"] = "finalizado"
        outro = servicos.criar_fluxo(self.organizacao, "Mais um", self.ana, colunas=["Um", "Dois"])
        automacoes.importar_fluxo(outro, dados, self.ana)
        copia = Automacao.objects.get(coluna__fluxo=outro)
        self.assertEqual((copia.acoes["prazo"], copia.acoes["sigilo"], copia.acoes["tirar_do_fluxo"]), ({}, "", False))
        self.assertFalse(Execucao.objects.exists())
