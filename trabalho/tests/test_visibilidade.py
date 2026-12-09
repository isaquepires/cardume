from django.test import TestCase

from organizacoes.models import Membro
from trabalho import servicos
from trabalho.models import Card, Fluxo

from .fabrica import fluxo, membro, membro_de, organizacao_com_admin


class VisibilidadeTestes(TestCase):
    """Quem vê o quê: fluxos privados, cards secretos e convidados."""

    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.bia = membro(self.organizacao, "bia@example.com")
        self.caio = membro(self.organizacao, "caio@example.com", papel=Membro.Papel.CONVIDADO)

        self.publico = fluxo(self.organizacao, self.ana, nome="Público")
        self.privado = fluxo(self.organizacao, self.ana, nome="Diretoria", privado=True)
        self.do_caio = fluxo(self.organizacao, self.ana, nome="Projeto do cliente")
        self.do_caio.membros.add(self.caio)

        self.no_publico = servicos.criar_card(self.organizacao, "No público", self.ana, coluna=self.publico.colunas.first())
        self.no_privado = servicos.criar_card(self.organizacao, "No privado", self.ana, coluna=self.privado.colunas.first())
        self.solto = servicos.criar_card(self.organizacao, "Sem fluxo", self.ana)
        self.secreto = servicos.criar_card(self.organizacao, "Secreto", self.ana, coluna=self.publico.colunas.first())
        servicos.editar_card(self.secreto, self.ana, secreto=True)
        self.do_cliente = servicos.criar_card(
            self.organizacao, "Do cliente", self.ana, coluna=self.do_caio.colunas.first()
        )

    def fluxos(self, usuario):
        return set(Fluxo.objects.visiveis_para(membro_de(self.organizacao, usuario)).values_list("nome", flat=True))

    def cards(self, usuario):
        return set(Card.objects.visiveis_para(membro_de(self.organizacao, usuario)).values_list("titulo", flat=True))

    def test_admin_ve_tudo(self):
        self.assertEqual(self.fluxos(self.ana), {"Público", "Diretoria", "Projeto do cliente"})
        self.assertEqual(self.cards(self.ana), {"No público", "No privado", "Sem fluxo", "Secreto", "Do cliente"})

    def test_membro_nao_ve_privado_nem_secreto(self):
        self.assertEqual(self.fluxos(self.bia), {"Público", "Projeto do cliente"})
        self.assertEqual(self.cards(self.bia), {"No público", "Sem fluxo", "Do cliente"})

    def test_membro_do_fluxo_privado_ve(self):
        self.privado.membros.add(self.bia)
        self.assertIn("Diretoria", self.fluxos(self.bia))
        self.assertIn("No privado", self.cards(self.bia))

    def test_quem_participa_ve_o_card_secreto(self):
        servicos.editar_card(self.secreto, self.ana, equipe=[self.bia])
        self.assertIn("Secreto", self.cards(self.bia))

    def test_convidado_so_ve_os_seus_fluxos(self):
        self.assertEqual(self.fluxos(self.caio), {"Projeto do cliente"})
        self.assertEqual(self.cards(self.caio), {"Do cliente"})

    def test_convidado_ve_card_em_que_e_lider(self):
        servicos.editar_card(self.solto, self.ana, lider=self.caio)
        self.assertIn("Sem fluxo", self.cards(self.caio))

    def test_outra_organizacao_nao_aparece(self):
        outra, beto = organizacao_com_admin("Outra", "beto@example.com")
        fluxo(outra, beto, nome="Alheio")
        servicos.criar_card(outra, "Alheio", beto)
        self.assertNotIn("Alheio", self.fluxos(self.ana))
        self.assertNotIn("Alheio", self.cards(self.ana))
