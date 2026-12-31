from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from arquivos import servicos
from organizacoes.models import Membro
from trabalho import servicos as trabalho
from trabalho.tests import fabrica


class BuscaDeArquivos(TestCase):
    def test_os_da_organizacao_e_os_dos_cards_a_vista(self):
        org, admin = fabrica.organizacao_com_admin()
        bia = fabrica.membro(org, "bia@example.com")
        convidado = fabrica.membro(org, "cliente@example.com", papel=Membro.Papel.CONVIDADO)
        aberto = trabalho.criar_card(org, "Aberto", admin, coluna=fabrica.fluxo(org, admin).colunas.first())
        privado = fabrica.fluxo(org, admin, "Diretoria", privado=True)
        fechado = trabalho.criar_card(org, "Fechado", admin, coluna=privado.colunas.first())
        for nome, card in (("Orçamento geral.pdf", None), ("orçamento-1.pdf", aberto), ("orçamento-2.pdf", fechado), ("foto.png", aberto)):
            servicos.enviar(org, SimpleUploadedFile(nome, b"conteudo"), admin, card=card)

        def achados(usuario):
            grupos = servicos.buscar(fabrica.membro_de(org, usuario), "orcamento", 10)
            return {(achado.titulo, achado.onde) for grupo in grupos for achado in grupo.achados}

        da_casa, do_aberto = ("Orçamento geral.pdf", "Arquivos da organização"), ("orçamento-1.pdf", "#1 Aberto")
        self.assertEqual(achados(admin), {da_casa, do_aberto, ("orçamento-2.pdf", "#2 Fechado")})
        self.assertEqual(achados(bia), {da_casa, do_aberto})
        self.assertEqual(achados(convidado), set())
