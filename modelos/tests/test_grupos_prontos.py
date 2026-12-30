"""Ready-made groups of tasks: keeping them, using them on a card and in an automation."""

from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from automacoes import motor
from automacoes import servicos as automacoes
from automacoes.models import Automacao, Execucao
from modelos import grupos
from modelos.automacao import acao
from modelos.models import GrupoPronto
from organizacoes import servicos as organizacoes
from trabalho import servicos
from trabalho.models import Evento, Tarefa, Vinculo
from trabalho.tests.fabrica import fluxo, membro, membro_de, organizacao_com_admin

BRIEFING = [
    {"titulo": "Reunião com o cliente", "do_lider": True, "prazo_em_dias": 1},
    {"titulo": "Escrever o briefing", "prazo_em_dias": 0},
    {"titulo": "Aprovar", "marco": True},
]


class Base(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.slug = self.organizacao.slug
        self.bia = membro(self.organizacao, "bia@example.com", nome="Bia Lima")
        self.fluxo = fluxo(self.organizacao, self.ana)
        self.entrada, self.proposta, self.fechado = self.fluxo.colunas.order_by("ordem")
        self.card = servicos.criar_card(self.organizacao, "Site da padaria", self.ana, coluna=self.entrada)
        self.pagina = reverse("trabalho:card", args=[self.slug, self.card.numero])
        self.client.force_login(self.bia)


class GruposProntosTestes(Base):
    def formulario(self, nome, tarefas, antes=0):
        dados = {"nome": nome, "tarefas-TOTAL_FORMS": len(tarefas), "tarefas-INITIAL_FORMS": antes}
        for n, tarefa in enumerate(tarefas):
            dados.update({f"tarefas-{n}-{campo}": valor for campo, valor in tarefa.items()})
        return dados

    def test_criar_mudar_e_apagar(self):
        lista, nova = reverse("modelos:grupos", args=[self.slug]), reverse("modelos:novo_grupo", args=[self.slug])
        self.assertContains(self.client.get(lista), "Nenhum grupo pronto ainda.")
        self.assertContains(self.client.get(nova), "Prazo, em dias", count=5)
        resposta = self.client.post(
            nova,
            self.formulario("Briefing", [{"titulo": "Reunião", "do_lider": "on", "prazo_em_dias": 2}, {"titulo": ""}, {"titulo": "Aprovar", "marco": "on"}]),
        )
        self.assertRedirects(resposta, lista)
        pronto = GrupoPronto.objects.get()
        self.assertEqual(
            pronto.tarefas,
            [{"titulo": "Reunião", "do_lider": True, "prazo_em_dias": 2, "marco": False},
             {"titulo": "Aprovar", "do_lider": False, "prazo_em_dias": None, "marco": True}],
        )
        self.assertContains(self.client.get(lista), "Reunião, Aprovar")
        url = reverse("modelos:grupo", args=[self.slug, pronto.pk])
        self.assertContains(self.client.get(url), 'value="Reunião"')
        # erasing a title takes the task out
        self.client.post(url, self.formulario("Briefing novo", [{"titulo": ""}, {"titulo": "Aprovar"}], antes=2))
        pronto.refresh_from_db()
        self.assertEqual((pronto.nome, [t["titulo"] for t in pronto.tarefas]), ("Briefing novo", ["Aprovar"]))
        self.assertContains(self.client.post(nova, self.formulario("briefing NOVO", [{"titulo": "X"}])), "Já existe um grupo pronto com esse nome.")
        self.assertContains(self.client.post(nova, self.formulario("Vazio", [{"titulo": ""}])), "Escreva pelo menos uma tarefa.")
        self.client.post(url, {"acao": "apagar"})
        self.assertFalse(GrupoPronto.objects.exists())
        self.assertEqual(
            [r.acao for r in self.organizacao.auditoria.all()[:3]], ["grupo_pronto_apagado", "grupo_pronto_salvo", "grupo_pronto_salvo"]
        )

    def test_usar_no_card(self):
        self.assertNotContains(self.client.get(self.pagina), "Ou use um grupo pronto")
        pronto = grupos.salvar(self.organizacao, "Briefing", BRIEFING)
        servicos.editar_card(self.card, self.ana, lider=self.bia)
        self.assertContains(self.client.get(self.pagina), "Ou use um grupo pronto")
        resposta = self.client.post(reverse("modelos:usar_grupo", args=[self.slug, self.card.numero]), {"grupo": pronto.pk})
        self.assertRedirects(resposta, f"{self.pagina}#tarefas", fetch_redirect_response=False)
        hoje = timezone.localdate()
        self.assertEqual(
            list(Tarefa.objects.filter(grupo__nome="Briefing").order_by("pk").values_list("titulo", "responsavel", "prazo", "marco", "criada_por")),
            [("Reunião com o cliente", self.bia.pk, hoje + timedelta(days=1), False, self.bia.pk),
             ("Escrever o briefing", None, hoje, False, self.bia.pk), ("Aprovar", None, None, True, self.bia.pk)],
        )
        linha = Evento.objects.filter(card=self.card, tipo=Evento.Tipo.MODULO).get()
        self.assertEqual(linha.dados["valores"]["tarefas"], "Reunião com o cliente, Escrever o briefing, Aprovar")
        self.assertContains(self.client.get(self.pagina), "criou o grupo de tarefas Briefing: Reunião com o cliente, Escrever o briefing, Aprovar")

    def test_guardar_o_de_um_card(self):
        servicos.editar_card(self.card, self.ana, lider=self.bia)
        grupo = servicos.criar_grupo_de_tarefas(self.card, "Entrega")
        servicos.criar_tarefa(self.organizacao, "Publicar", self.ana, card=self.card, grupo=grupo, responsavel=self.bia, marco=True)
        servicos.criar_tarefa(self.organizacao, "Segredo", self.ana, card=self.card, grupo=grupo, privada=True)
        self.assertContains(self.client.get(self.pagina), "Guardar como grupo pronto")
        url = reverse("modelos:guardar_grupo", args=[self.slug, grupo.pk])
        resposta = self.client.post(url)
        pronto = GrupoPronto.objects.get()
        self.assertRedirects(resposta, reverse("modelos:grupo", args=[self.slug, pronto.pk]))
        self.assertEqual(pronto.tarefas, [{"titulo": "Publicar", "do_lider": True, "prazo_em_dias": None, "marco": True}])
        self.client.post(url)
        self.assertEqual(sorted(GrupoPronto.objects.values_list("nome", flat=True)), ["Entrega", "Entrega (2)"])
        vazio = servicos.criar_grupo_de_tarefas(self.card, "Vazio")
        resposta = self.client.post(reverse("modelos:guardar_grupo", args=[self.slug, vazio.pk]), follow=True)
        self.assertContains(resposta, "Um grupo pronto precisa de um nome e de pelo menos uma tarefa.")

    def test_quem_pode_e_recurso_desligado(self):
        pronto = grupos.salvar(self.organizacao, "Briefing", BRIEFING)
        perfil = organizacoes.criar_perfil(self.organizacao, "Só tarefas", ["fluxos.ver_publicos", "tarefas.gerenciar"])
        organizacoes.alterar_papel(membro_de(self.organizacao, self.bia), f"perfil:{perfil.pk}")
        self.assertEqual(self.client.get(reverse("modelos:grupos", args=[self.slug])).status_code, 403)
        usar = reverse("modelos:usar_grupo", args=[self.slug, self.card.numero])
        self.assertEqual(self.client.post(usar, {"grupo": pronto.pk}).status_code, 302)
        self.assertEqual(self.client.post(usar, {"grupo": "x"}).status_code, 404)
        self.client.force_login(self.ana)
        organizacoes.escolher_recursos(self.organizacao, ["lista"])
        self.assertEqual(self.client.get(reverse("modelos:grupos", args=[self.slug])).status_code, 404)
        self.assertNotContains(self.client.get(self.pagina), "Ou use um grupo pronto")


class NaAutomacaoTestes(Base):
    def setUp(self):
        super().setUp()
        self.nova = reverse("automacoes:nova", args=[self.slug, self.fluxo.pk])

    def mover(self, coluna):
        with self.captureOnCommitCallbacks(execute=True):
            servicos.mover_card(Vinculo.objects.get(card=self.card), coluna, self.bia)
        return motor.textos(Execucao.objects.first()) if Execucao.objects.exists() else []

    def test_poe_uma_vez_so(self):
        self.assertNotContains(self.client.get(self.nova), "Grupo de tarefas pronto")
        pronto = grupos.salvar(self.organizacao, "Briefing", BRIEFING)
        self.assertContains(self.client.get(self.nova), "Grupo de tarefas pronto")
        self.client.post(
            self.nova,
            {"nome": "Começar", "coluna": self.proposta.pk, "gatilho": "entrou", "atraso": 0, "unidade": "minutos", "ativa": "on",
             "modelos-grupo": pronto.pk},
        )
        regra = Automacao.objects.get()
        self.assertEqual(regra.acoes["modulos"], {"modelos": {"grupo": pronto.pk}})
        lista = reverse("automacoes:fluxo", args=[self.slug, self.fluxo.pk])
        self.assertContains(self.client.get(lista), "pôr no card o grupo de tarefas Briefing.")
        self.assertEqual(self.mover(self.proposta), ["Pôs no card o grupo de tarefas Briefing."])
        self.assertContains(self.client.get(self.pagina), "A automação Começar")
        self.mover(self.entrada)
        self.assertEqual(self.mover(self.proposta), ["O card já tinha o grupo de tarefas Briefing."])
        self.assertEqual(Tarefa.objects.filter(card=self.card).count(), 3)
        grupos.apagar(pronto)
        self.mover(self.entrada)
        self.assertEqual(self.mover(self.proposta), ["O grupo de tarefas pronto já não existe."])
        self.assertContains(self.client.get(lista), "pôr no card o grupo de tarefas (grupo apagado).")

    def test_com_os_grupos_desligados_as_tarefas_vao_soltas(self):
        pronto = grupos.salvar(self.organizacao, "Briefing", BRIEFING)
        organizacoes.escolher_recursos(self.organizacao, ["lista"])
        self.card.organizacao.refresh_from_db()
        grupos.usar(pronto, self.card, self.ana)
        self.assertEqual(set(self.card.tarefas.values_list("grupo", "marco")), {(None, False)})

    def test_vai_com_o_modelo_do_fluxo(self):
        pronto = grupos.salvar(self.organizacao, "Briefing", BRIEFING)
        automacoes.criar_automacao(
            self.organizacao,
            {"nome": "Começar", "coluna": self.proposta, "gatilho": "entrou", "acoes": {"modulos": {"modelos": {"grupo": pronto.pk}}}},
        )
        dados = automacoes.exportar_fluxo(self.fluxo)
        # the same organization has the group; another one gets it with the template
        aqui = servicos.criar_fluxo(self.organizacao, "Aqui", self.ana)
        automacoes.importar_fluxo(aqui, dados, self.ana)
        self.assertEqual(Automacao.objects.get(coluna__fluxo=aqui).acoes["modulos"], {"modelos": {"grupo": pronto.pk}})
        pronto.delete()
        automacoes.importar_fluxo(servicos.criar_fluxo(self.organizacao, "Lá", self.ana), dados, self.ana)
        novo = GrupoPronto.objects.get()
        self.assertEqual((novo.nome, [t["titulo"] for t in novo.tarefas]), ("Briefing", [t["titulo"] for t in BRIEFING]))
        for estranho in ({"nome": "Outro"}, {"nome": "Outro", "tarefas": ["x", {"titulo": ""}]}, {"tarefas": BRIEFING}):
            with self.subTest(estranho=estranho):
                self.assertEqual(acao.importar(estranho, aqui), {})
