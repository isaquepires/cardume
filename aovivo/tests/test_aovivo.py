"""Live updates: which changes are noted, for which pages, and what an open page hears when it asks."""

from datetime import timedelta
from unittest import mock

from django.db import connection
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from aovivo import mudancas
from aovivo.models import CardMudou, FluxoMudou
from modelos.kits import KITS
from trabalho import servicos
from trabalho.models import Card
from trabalho.tests.fabrica import fluxo, membro, organizacao_com_admin


class ComAoVivo(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.bia = membro(self.organizacao, "bia@example.com", nome="Bia Lima")
        self.fluxo = fluxo(self.organizacao, self.ana, "Produção", colunas=("Fazer", "Feito"))
        self.fazer, self.feito = self.fluxo.colunas.order_by("ordem")
        self.outro = fluxo(self.organizacao, self.ana, "Outro", colunas=("Entrada",))
        self.card = servicos.criar_card(self.organizacao, "Site da padaria", self.ana, coluna=self.fazer)
        self.client.force_login(self.bia)

    def mudaram(self, funcao, *args, **kwargs):
        """What was noted after the change: the names of the flows and the numbers of the cards."""
        # nothing commits in a test: what was changed before would be noted along with this
        setattr(connection, mudancas.PENDENTES, mudancas.NADA)
        FluxoMudou.objects.all().delete()
        CardMudou.objects.all().delete()
        with self.captureOnCommitCallbacks(execute=True):
            funcao(*args, **kwargs)
        return (
            set(FluxoMudou.objects.values_list("fluxo__nome", flat=True)),
            set(CardMudou.objects.values_list("card__numero", flat=True)),
        )

    def perguntar(self, assunto=None, **consulta):
        assunto = assunto or f"fluxo-{self.fluxo.pk}"
        return self.client.get(reverse("aovivo:mudou", args=[self.organizacao.slug]), {"assunto": assunto, **consulta})


class OQueMudaTests(ComAoVivo):
    def test_mudancas_no_card_chegam_a_ele_e_aos_fluxos_dele(self):
        vinculo = self.card.vinculos.get()
        so_dele = ({"Produção"}, {self.card.numero})
        self.assertEqual(self.mudaram(servicos.mover_card, vinculo, self.feito, self.ana), so_dele)
        self.assertEqual(self.mudaram(servicos.comentar, self.card, self.ana, "Oi"), so_dele)
        self.assertEqual(self.mudaram(servicos.alterar_status, self.card, Card.Status.FINALIZADO, self.ana), so_dele)
        entrada = self.outro.colunas.get()
        self.assertEqual(self.mudaram(servicos.vincular_card, self.card, entrada, self.ana), ({"Produção", "Outro"}, {self.card.numero}))
        self.assertEqual(
            self.mudaram(servicos.desvincular_card, self.card.vinculos.get(fluxo=self.outro), self.ana),
            ({"Produção", "Outro"}, {self.card.numero}),
        )

    def test_tarefa_privada_tambem(self):
        # it leaves no line in the timeline, and shows to whoever may see it
        mudou = self.mudaram(servicos.criar_tarefa, self.organizacao, "Só minha", self.ana, card=self.card, privada=True)
        self.assertEqual(mudou, ({"Produção"}, {self.card.numero}))
        self.assertEqual(self.mudaram(servicos.criar_tarefa, self.organizacao, "Sem card", self.ana), (set(), set()))

    def test_ordem_na_coluna_so_interessa_ao_fluxo(self):
        servicos.criar_card(self.organizacao, "Outro card", self.ana, coluna=self.fazer)
        self.assertEqual(self.mudaram(servicos.mover_card, self.card.vinculos.get(), self.fazer, self.ana), ({"Produção"}, set()))

    def test_coluna_do_fluxo(self):
        self.fazer.nome = "A fazer"
        self.assertEqual(self.mudaram(self.fazer.save), ({"Produção"}, set()))
        self.assertEqual(self.mudaram(self.feito.delete), ({"Produção"}, set()))

    def test_cards_importados(self):
        novos = [servicos.CardNovo(titulo=f"Card {n}", coluna=self.fazer) for n in range(3)]
        mudou = self.mudaram(servicos.criar_cards_em_lote, self.organizacao, novos, self.ana, "trouxe de um arquivo")
        self.assertEqual(mudou[0], {"Produção"})

    def test_card_apagado(self):
        self.assertEqual(self.mudaram(self.card.delete), ({"Produção"}, set()))

    def test_muitas_mudancas_sao_gravadas_juntas(self):
        with self.captureOnCommitCallbacks() as depois:
            for n in range(5):
                servicos.comentar(self.card, self.ana, f"Comentário {n}")
        self.assertGreater(len(depois), 4)
        with self.assertNumQueries(4):  # the cards, the flows and one write for each
            for funcao in depois:
                if getattr(funcao, "__module__", "") == mudancas.__name__:
                    funcao()

    def test_desligado_nao_grava(self):
        self.organizacao.estado_dos_modulos = {"aovivo": False}
        self.organizacao.save(update_fields=["estado_dos_modulos"])
        self.assertEqual(self.mudaram(servicos.comentar, self.card, self.ana, "Oi"), (set(), set()))
        self.assertEqual(self.perguntar().status_code, 404)

    def test_falha_ao_gravar_nao_chega_a_quem_mudou(self):
        with mock.patch.object(CardMudou.objects, "bulk_create", side_effect=RuntimeError("banco")), self.assertLogs("django", "ERROR"):
            with self.captureOnCommitCallbacks(execute=True):
                servicos.comentar(self.card, self.ana, "Fica salvo")
        self.assertTrue(self.card.eventos.filter(texto="Fica salvo").exists())


class PerguntarTests(ComAoVivo):
    def test_pela_versao(self):
        self.assertEqual(self.perguntar(versao="").json(), {"mudou": False, "versao": ""})
        self.mudaram(servicos.comentar, self.card, self.ana, "Oi")
        resposta = self.perguntar(versao="").json()
        self.assertTrue(resposta["mudou"])
        self.assertFalse(self.perguntar(versao=resposta["versao"]).json()["mudou"])
        self.mudaram(servicos.comentar, self.card, self.ana, "De novo")
        self.assertTrue(self.perguntar(versao=resposta["versao"]).json()["mudou"])

    def test_da_primeira_vez_pelo_momento_da_pagina(self):
        self.mudaram(servicos.comentar, self.card, self.ana, "Oi")
        antes, depois = timezone.now() - timedelta(minutes=1), timezone.now() + timedelta(minutes=1)
        self.assertTrue(self.perguntar(desde=antes.isoformat()).json()["mudou"])
        self.assertFalse(self.perguntar(desde=depois.isoformat()).json()["mudou"])
        for estranho in ("", "ontem", "2026-13-45T00:00:00Z", "2026-01-01T00:00:00"):
            self.assertTrue(self.perguntar(desde=estranho).json()["mudou"], estranho)

    def test_so_do_que_a_pessoa_ve(self):
        privado = fluxo(self.organizacao, self.ana, "Privado", colunas=("Um",))
        privado.privado = True
        privado.save()
        self.assertEqual(self.perguntar(f"fluxo-{privado.pk}").status_code, 404)
        self.assertEqual(self.perguntar(f"card-{self.card.pk}").status_code, 200)
        self.card.secreto = True
        self.card.save()
        self.assertEqual(self.perguntar(f"card-{self.card.pk}").status_code, 404)
        for estranho in ("fluxo-", "tarefa-1", "fluxo-1;", f"fluxo-{'9' * 40}", "fluxo-999999999"):
            self.assertEqual(self.perguntar(estranho).status_code, 404, estranho)

    def test_quem_saiu_nao_recebe_nada(self):
        self.client.logout()
        self.assertEqual(self.perguntar().status_code, 302)

    def test_consultas_por_pergunta(self):
        # an open page asks this every few seconds: session, person, membership, flow and version
        self.perguntar(versao="")  # the first request also keeps the person's language
        with self.assertNumQueries(5):
            self.perguntar(versao="")


class NasPaginasTests(ComAoVivo):
    def paginas(self):
        slug = self.organizacao.slug
        return {
            reverse("trabalho:quadro", args=[slug, self.fluxo.pk]): f"fluxo-{self.fluxo.pk}",
            reverse("trabalho:lista", args=[slug, self.fluxo.pk]): f"fluxo-{self.fluxo.pk}",
            reverse("cronograma:fluxo", args=[slug, self.fluxo.pk]): f"fluxo-{self.fluxo.pk}",
            reverse("trabalho:card", args=[slug, self.card.numero]): f"card-{self.card.pk}",
        }

    @override_settings(AOVIVO_SEGUNDOS=1)
    def test_dizem_o_que_mostram(self):
        for endereco, assunto in self.paginas().items():
            pagina = self.client.get(endereco)
            self.assertContains(pagina, f'data-ao-vivo="{assunto}"', count=1, msg_prefix=endereco)
            # never more often than every two seconds
            self.assertContains(pagina, 'data-segundos="2"', msg_prefix=endereco)

    def test_desligado_nao_poe_o_script(self):
        self.organizacao.estado_dos_modulos = {"aovivo": False}
        self.organizacao.save(update_fields=["estado_dos_modulos"])
        self.assertNotContains(self.client.get(next(iter(self.paginas()))), "aovivo.js")

    def test_todos_os_kits_ligam(self):
        for kit in KITS:
            self.assertIn("aovivo", kit.modulos, kit.chave)
