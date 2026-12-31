"""Color signals: the module's rules, the flow's settings and where the signals show."""

from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from modulos import AMARELO, VERMELHO
from organizacoes import servicos as organizacoes
from sinalizacao import regras
from sinalizacao.models import Configuracao
from trabalho import servicos
from trabalho.models import Card, Coluna, Evento, Vinculo
from trabalho.tests.fabrica import fluxo, membro, organizacao_com_admin


class Base(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.slug = self.organizacao.slug
        self.comercial = fluxo(self.organizacao, self.ana)
        self.entrada, self.proposta, self.fechado = self.comercial.colunas.order_by("ordem")
        self.card = servicos.criar_card(self.organizacao, "Site da padaria", self.ana, coluna=self.entrada)

    def vinculo(self):
        return Vinculo.objects.select_related("card", "coluna").get(card=self.card, fluxo=self.comercial)

    def sinais(self):
        return {sinal.chave: sinal for _vinculo, sinal in regras.sinais_de_cor([self.vinculo()])}

    def prazo_em(self, dias):
        Card.objects.filter(pk=self.card.pk).update(prazo=timezone.localdate() + timedelta(days=dias))

    def parado_ha(self, dias):
        self.card.eventos.update(quando=timezone.now() - timedelta(days=dias, hours=1))

    def configurar(self, **campos):
        Configuracao.objects.update_or_create(fluxo=self.comercial, defaults=campos)


class RegrasTestes(Base):
    def test_prazo_chegando(self):
        self.assertNotIn("prazo", self.sinais())
        for dias, texto in ((0, "Vence hoje"), (1, "Vence amanhã"), (2, "Vence em 2 dias")):
            self.prazo_em(dias)
            sinal = self.sinais()["prazo"]
            self.assertEqual((sinal.cor, sinal.texto), (AMARELO, texto))
        self.prazo_em(3)
        self.assertNotIn("prazo", self.sinais())
        self.prazo_em(-1)
        self.assertNotIn("prazo", self.sinais(), "overdue is the core's red")
        self.configurar(dias_antes_do_prazo=None)
        self.prazo_em(0)
        self.assertNotIn("prazo", self.sinais())

    def test_card_parado(self):
        self.assertNotIn("parado", self.sinais())
        self.parado_ha(3)
        sinal = self.sinais()["parado"]
        self.assertEqual((sinal.cor, sinal.texto), (AMARELO, "Parado há 3 dias"))
        self.parado_ha(7)
        self.assertEqual(self.sinais()["parado"].cor, VERMELHO)
        servicos.comentar(self.card, self.ana, "Liguei para o cliente.")
        self.assertNotIn("parado", self.sinais(), "a new line in the timeline restarts the count")
        self.parado_ha(30)
        self.configurar(dias_parado_amarelo=None, dias_parado_vermelho=None)
        self.assertNotIn("parado", self.sinais())

    def test_parado_nao_vale_em_coluna_de_finalizados_nem_fora_do_status_ativo(self):
        self.assertEqual(self.fechado.tipo, Coluna.Tipo.FINALIZADO)
        self.parado_ha(10)
        Vinculo.objects.filter(card=self.card).update(coluna=self.fechado)
        self.assertNotIn("parado", self.sinais())
        Vinculo.objects.filter(card=self.card).update(coluna=self.entrada)
        Card.objects.filter(pk=self.card.pk).update(status=Card.Status.CANCELADO)
        self.assertEqual(self.sinais(), {})

    def test_o_que_espera_por_alguem_so_tem_o_sinal_do_prazo(self):
        self.entrada.tempo_estimado_horas = 1
        self.entrada.save()
        self.parado_ha(30)
        Vinculo.objects.update(entrou_na_coluna_em=timezone.now() - timedelta(days=3))
        self.assertEqual(set(self.sinais()), {"coluna", "parado"})
        Card.objects.update(status=Card.Status.AGUARDANDO)
        self.assertEqual(self.sinais(), {})
        self.prazo_em(1)
        self.assertEqual(set(self.sinais()), {"prazo"})

    def test_muito_tempo_na_coluna(self):
        self.entrada.tempo_estimado_horas = 4
        self.entrada.save()
        Vinculo.objects.filter(card=self.card).update(entrou_na_coluna_em=timezone.now() - timedelta(hours=7))
        self.assertNotIn("coluna", self.sinais(), "over the time, under twice: only the core's yellow")
        Vinculo.objects.filter(card=self.card).update(entrou_na_coluna_em=timezone.now() - timedelta(hours=9))
        sinal = self.sinais()["coluna"]
        self.assertEqual((sinal.cor, sinal.texto), (VERMELHO, "Há 9 horas na coluna"))
        self.assertEqual(sinal.explicacao, "Passou de 2 vezes o tempo previsto")
        Vinculo.objects.filter(card=self.card).update(entrou_na_coluna_em=timezone.now() - timedelta(days=2))
        self.assertEqual(self.sinais()["coluna"].texto, "Há 2 dias na coluna")
        self.configurar(coluna_vermelho=Configuracao.Vezes.TRES)
        Vinculo.objects.filter(card=self.card).update(entrou_na_coluna_em=timezone.now() - timedelta(hours=11))
        self.assertNotIn("coluna", self.sinais())
        self.configurar(coluna_vermelho=None)
        Vinculo.objects.filter(card=self.card).update(entrou_na_coluna_em=timezone.now() - timedelta(days=9))
        self.assertNotIn("coluna", self.sinais())

    def test_card_sem_eventos_e_lista_vazia(self):
        Evento.objects.filter(card=self.card).delete()
        self.assertNotIn("parado", self.sinais())
        self.assertEqual(list(regras.sinais_de_cor([])), [])

    def test_resumo(self):
        padrao = regras.resumo(Configuracao())
        self.assertEqual(
            padrao,
            [
                "Prazo: amarelo quando faltam 2 dias.",
                "Card parado: amarelo depois de 3 dias, vermelho depois de 7.",
                "Tempo na coluna: vermelho quando passar de 2 vezes o tempo previsto.",
            ],
        )
        self.assertEqual(
            regras.resumo(Configuracao(dias_antes_do_prazo=1, dias_parado_amarelo=1, dias_parado_vermelho=None))[:2],
            ["Prazo: amarelo quando falta 1 dia.", "Card parado: amarelo depois de 1 dia."],
        )
        self.assertEqual(
            regras.resumo(Configuracao(dias_antes_do_prazo=0, dias_parado_amarelo=None, dias_parado_vermelho=5))[:2],
            ["Prazo: amarelo no dia do prazo.", "Card parado: vermelho depois de 5 dias."],
        )
        self.assertEqual(
            regras.resumo(
                Configuracao(
                    dias_antes_do_prazo=None, dias_parado_amarelo=None, dias_parado_vermelho=None, coluna_vermelho=None
                )
            ),
            ["Prazo: sem aviso antes do dia.", "Card parado: sem aviso.", "Tempo na coluna: sem vermelho."],
        )


class PaginasTestes(Base):
    def setUp(self):
        super().setUp()
        self.url = reverse("sinalizacao:fluxo", args=[self.slug, self.comercial.pk])
        self.client.force_login(self.ana)

    def test_mudar_os_sinais(self):
        configuracao = self.client.get(reverse("trabalho:configurar_fluxo", args=[self.slug, self.comercial.pk]))
        self.assertContains(configuracao, "Prazo: amarelo quando faltam 2 dias.")
        self.assertContains(configuracao, self.url)
        dados = {"dias_antes_do_prazo": "1", "dias_parado_amarelo": "", "dias_parado_vermelho": "10", "coluna_vermelho": ""}
        self.assertRedirects(self.client.post(self.url, dados), reverse("trabalho:quadro", args=[self.slug, self.comercial.pk]))
        salva = Configuracao.objects.get(fluxo=self.comercial)
        self.assertEqual(
            (salva.dias_antes_do_prazo, salva.dias_parado_amarelo, salva.dias_parado_vermelho, salva.coluna_vermelho),
            (1, None, 10, None),
        )
        self.assertEqual(self.client.get(self.url).context["form"].instance, salva)
        self.assertEqual(str(salva), "Comercial")
        auditoria = self.client.get(reverse("auditoria", args=[self.slug]))
        self.assertContains(auditoria, "<strong>Ana Souza</strong> mudou os sinais de cor de Comercial", html=True)

    def test_vermelho_precisa_vir_depois_do_amarelo(self):
        dados = {"dias_antes_do_prazo": "2", "dias_parado_amarelo": "5", "dias_parado_vermelho": "5", "coluna_vermelho": "200"}
        self.assertContains(self.client.post(self.url, dados), "O vermelho precisa vir depois do amarelo.")
        self.assertFalse(Configuracao.objects.exists())

    def test_quadro_e_card_mostram_os_sinais(self):
        self.prazo_em(1)
        quadro = self.client.get(reverse("trabalho:quadro", args=[self.slug, self.comercial.pk]))
        self.assertContains(quadro, "capa ativo sinal-amarelo")
        self.assertContains(quadro, "Vence amanhã")
        segundo = fluxo(self.organizacao, self.ana, nome="Produção", colunas=("Briefing", "Entregue"))
        servicos.vincular_card(self.card, segundo.colunas.order_by("ordem").first(), self.ana)
        pagina = self.client.get(reverse("trabalho:card", args=[self.slug, self.card.numero]))
        self.assertContains(pagina, '<span class="sinal-texto-amarelo">Vence amanhã</span>: o prazo está chegando</li>')
        self.entrada.tempo_estimado_horas = 1
        self.entrada.save()
        Vinculo.objects.filter(card=self.card, fluxo=self.comercial).update(
            entrou_na_coluna_em=timezone.now() - timedelta(hours=3)
        )
        pagina = self.client.get(reverse("trabalho:card", args=[self.slug, self.card.numero]))
        self.assertContains(pagina, 'Há 3 horas na coluna</span>: passou de 2 vezes o tempo previsto <span class="suave">(Comercial)</span>')

    def test_quem_pode_e_modulo_desligado(self):
        bia = membro(self.organizacao, "bia@example.com", nome="Bia Lima")
        perfil = organizacoes.criar_perfil(self.organizacao, "Leitura", ["fluxos.ver_publicos"])
        organizacoes.alterar_papel(self.organizacao.membros.get(usuario=bia), f"perfil:{perfil.pk}")
        self.client.force_login(bia)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.client.force_login(self.ana)
        self.prazo_em(0)
        organizacoes.escolher_modulos(self.organizacao, [])
        self.assertEqual(self.client.get(self.url).status_code, 404)
        quadro = self.client.get(reverse("trabalho:quadro", args=[self.slug, self.comercial.pk]))
        self.assertNotContains(quadro, "Vence hoje")
        self.assertNotContains(self.client.get(reverse("trabalho:configurar_fluxo", args=[self.slug, self.comercial.pk])), self.url)


class DesligadoNoFluxoTestes(Base):
    def test_sinais_somem_so_no_fluxo_desligado(self):
        self.prazo_em(1)
        producao = fluxo(self.organizacao, self.ana, nome="Produção", colunas=("Briefing", "Entregue"))
        servicos.vincular_card(self.card, producao.colunas.order_by("ordem").first(), self.ana)
        servicos.escolher_modulos_do_fluxo(self.comercial, ["sinalizacao"])
        self.client.force_login(self.ana)
        comercial = self.client.get(reverse("trabalho:quadro", args=[self.slug, self.comercial.pk]))
        self.assertNotContains(comercial, "Vence amanhã")
        self.assertContains(self.client.get(reverse("trabalho:quadro", args=[self.slug, producao.pk])), "Vence amanhã")
        pagina = self.client.get(reverse("sinalizacao:fluxo", args=[self.slug, self.comercial.pk]))
        self.assertContains(pagina, "estão desligados neste fluxo")
