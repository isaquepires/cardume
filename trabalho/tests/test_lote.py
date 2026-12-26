"""Creating many cards at once, brought from somewhere else, and undoing it."""

from datetime import date

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from trabalho import servicos, sinais
from trabalho.models import Card, Evento, Tarefa, Vinculo
from trabalho.servicos import CardNovo, TarefaNova
from trabalho.tests.fabrica import fluxo, membro, organizacao_com_admin, pessoa


class LoteTestes(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.bia = membro(self.organizacao, "bia@example.com", nome="Bia Lima")
        self.quadro = fluxo(self.organizacao, self.ana)
        self.entrada, self.proposta, self.fechado = self.quadro.colunas.order_by("ordem")

    def criar(self, *novos):
        return servicos.criar_cards_em_lote(self.organizacao, novos, self.ana, "importou o card de %(arquivo)s.", arquivo="a.csv")

    def test_cria_tudo_o_que_o_card_tem(self):
        tag = servicos.criar_tag(self.organizacao, "Urgente")
        antes = servicos.criar_card(self.organizacao, "Já estava", self.ana, coluna=self.entrada)
        cards = self.criar(
            CardNovo(
                "Site da padaria",
                descricao="Com loja",
                coluna=self.entrada,
                prazo=date(2026, 3, 4),
                lider=self.bia,
                equipe=[self.ana, self.ana],
                tags=[tag, tag],
                tarefas=[TarefaNova("Briefing", "Começo", True), TarefaNova("Layout", "Começo"), TarefaNova(" "), TarefaNova("Avulsa")],
                comentarios=["Primeiro", " ", "Segundo"],
            ),
            CardNovo("Folheto", coluna=self.entrada),
            CardNovo("Logo", coluna=self.fechado, status="finalizado"),
            CardNovo("Sem fluxo"),
        )
        self.assertEqual([card.numero for card in cards], [2, 3, 4, 5])
        self.assertEqual(servicos.criar_card(self.organizacao, "Depois", self.ana).numero, 6)
        site = Card.objects.get(numero=2)
        self.assertEqual((site.descricao, site.prazo, site.lider), ("Com loja", date(2026, 3, 4), self.bia))
        self.assertEqual((list(site.equipe.all()), list(site.tags.all())), ([self.ana], [tag]))
        tarefas = {t.titulo: (t.grupo and t.grupo.nome, t.concluida) for t in site.tarefas.all()}
        self.assertEqual(tarefas, {"Briefing": ("Começo", True), "Layout": ("Começo", False), "Avulsa": (None, False)})
        self.assertEqual(site.grupos_de_tarefas.count(), 1)
        self.assertEqual(
            list(site.eventos.order_by("pk").values_list("tipo", "texto")),
            [("modulo", ""), ("vinculado", ""), ("comentario", "Primeiro"), ("comentario", "Segundo")],
        )
        self.assertEqual(site.eventos.get(tipo="modulo").frase_do_modulo, "importou o card de a.csv.")
        ordem = Vinculo.objects.filter(coluna=self.entrada).order_by("posicao").values_list("card__titulo", flat=True)
        self.assertEqual(list(ordem), [antes.titulo, "Site da padaria", "Folheto"])
        self.assertIsNotNone(Card.objects.get(titulo="Logo").finalizado_em)
        self.assertFalse(Vinculo.objects.filter(card__titulo="Sem fluxo").exists())

    def test_nao_avisa_ninguem(self):
        avisos = []

        def anotar(**dados):
            avisos.append(dados)

        for sinal in (sinais.card_criado, sinais.card_entrou_na_coluna, sinais.tarefa_criada, sinais.card_comentado):
            sinal.connect(anotar)
            self.addCleanup(sinal.disconnect, anotar)
        with self.captureOnCommitCallbacks(execute=True):
            self.criar(CardNovo("Site", coluna=self.entrada, tarefas=[TarefaNova("A")], comentarios=["Oi"]))
        self.assertEqual(avisos, [])

    def test_o_numero_de_consultas_nao_cresce_com_os_cards(self):
        def consultas(quantos):
            from django.db import connection
            from django.test.utils import CaptureQueriesContext

            with CaptureQueriesContext(connection, ) as capturadas:
                self.criar(*(CardNovo(f"Card {i}", coluna=self.entrada, lider=self.bia, tarefas=[TarefaNova("A", "G")]) for i in range(quantos)))
            return len(capturadas)

        self.assertEqual(consultas(3), consultas(60))

    def test_recusa_o_que_nao_e_da_organizacao_e_nao_cria_nada(self):
        outra = organizacao_com_admin("Outra", "outra@example.com")[0]
        coluna_de_fora = fluxo(outra, None).colunas.first()
        tag_de_fora = servicos.criar_tag(outra, "Fora")
        for novo in (
            CardNovo(" "),
            CardNovo("A", status="sumiu"),
            CardNovo("A", lider=pessoa("fora@example.com")),
            CardNovo("A", coluna=coluna_de_fora),
            CardNovo("A", tags=[tag_de_fora]),
        ):
            with self.subTest(novo=novo), self.assertRaises(ValidationError):
                self.criar(CardNovo("Bom"), novo)
        self.assertFalse(Card.objects.exists())
        self.assertEqual(self.criar(), [])

    def test_desfazer_deixa_os_cards_que_alguem_usou(self):
        cards = self.criar(*(CardNovo(f"Card {i}", coluna=self.entrada, tarefas=[TarefaNova("A")]) for i in range(1, 8)))
        desde = timezone.now()
        tabelas = list(servicos.tabelas_com_cards([card.pk for card in cards]))
        intacto, movido, comentado, com_tarefa, com_privada, pai, concluida = cards
        servicos.mover_card(movido.vinculos.get(), self.proposta, self.ana)
        servicos.comentar(comentado, self.ana, "Oi")
        servicos.criar_tarefa(self.organizacao, "Nova", self.ana, card=com_tarefa)
        servicos.criar_tarefa(self.organizacao, "Só minha", self.ana, card=com_privada, privada=True)
        servicos.criar_card(self.organizacao, "Filho", self.ana, card_pai=pai)
        servicos.concluir_tarefa(concluida.tarefas.get(), self.ana)

        lote = Card.objects.filter(pk__in=[card.pk for card in cards])
        self.assertEqual(servicos.cards_sem_uso(lote, desde, tabelas), {intacto.pk})
        apagados, ficam = servicos.desfazer_lote(lote, desde, tabelas)
        self.assertEqual((apagados, len(ficam)), (1, 6))
        self.assertFalse(Card.objects.filter(pk=intacto.pk).exists())
        self.assertFalse(Evento.objects.filter(card_id=intacto.pk).exists())
        self.assertEqual(Tarefa.objects.filter(titulo="A").count(), 6)

    def test_uma_tabela_nova_sobre_o_card_mostra_que_ele_foi_usado(self):
        (card,) = self.criar(CardNovo("Card", coluna=self.entrada))
        lote = Card.objects.filter(pk=card.pk)
        tabelas = list(servicos.tabelas_com_cards([card.pk]))
        self.assertEqual(sorted(tabelas), ["trabalho.Evento.card", "trabalho.Vinculo.card"])
        # a change that leaves no line in the timeline
        card.equipe.add(self.bia)
        self.assertEqual(servicos.cards_sem_uso(lote, timezone.now(), tabelas), set())
