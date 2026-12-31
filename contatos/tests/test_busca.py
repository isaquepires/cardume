from django.test import TestCase
from django.urls import reverse

from contatos import servicos
from contatos.busca import buscar
from contatos.models import Contato
from organizacoes.models import Membro
from trabalho.tests import fabrica


class BuscaDeContatos(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.org, cls.admin = fabrica.organizacao_com_admin()
        cls.padaria = servicos.criar_contato(cls.org, {"tipo": Contato.Tipo.EMPRESA, "nome": "Padaria Pão Quente"})
        cls.marta = servicos.criar_contato(
            cls.org,
            {"nome": "Marta Lopes", "empresa": cls.padaria, "email": "marta@pao.example", "telefone": "+55 (41) 99876-5432",
             "observacoes": "Prefere falar de manhã"},
        )

    def achados(self, texto, usuario=None):
        grupos = buscar(fabrica.membro_de(self.org, usuario or self.admin), texto, 10)
        return [achado.titulo for grupo in grupos for achado in grupo.achados]

    def test_nome_empresa_e_observacoes(self):
        self.assertEqual(self.achados("pao quente"), ["Marta Lopes", "Padaria Pão Quente"])
        self.assertEqual(self.achados("marta padaria"), ["Marta Lopes"])
        self.assertEqual(self.achados("manha"), ["Marta Lopes"])

    def test_telefone_de_qualquer_jeito(self):
        for escrito in ("41998765432", "99876 5432", "(41) 9 9876-5432", "5432"):
            self.assertEqual(self.achados(escrito), ["Marta Lopes"], escrito)
        self.assertEqual(self.achados("99999"), [])

    def test_quem_nao_ve_contatos_nao_acha(self):
        convidado = fabrica.membro(self.org, "cliente@example.com", papel=Membro.Papel.CONVIDADO)
        self.assertEqual(self.achados("marta", convidado), [])

    def test_na_pagina_da_busca_e_com_o_modulo_desligado(self):
        self.client.force_login(self.admin)
        endereco = reverse("trabalho:busca", args=[self.org.slug])
        self.assertContains(self.client.get(endereco, {"q": "marta"}), reverse("contatos:contato", args=[self.org.slug, self.marta.pk]))
        self.org.estado_dos_modulos = {"contatos": False}
        self.org.save()
        self.assertNotContains(self.client.get(endereco, {"q": "marta"}), "Marta Lopes")
