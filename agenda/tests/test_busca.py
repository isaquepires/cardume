from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from agenda import servicos
from agenda.models import Compromisso
from organizacoes.models import Membro
from trabalho.tests import fabrica


class BuscaNaAgenda(TestCase):
    def test_os_proximos_antes_e_os_privados_so_de_quem_e(self):
        org, admin = fabrica.organizacao_com_admin()
        bia = fabrica.membro(org, "bia@example.com")
        convidado = fabrica.membro(org, "cliente@example.com", papel=Membro.Papel.CONVIDADO)

        def marcar(titulo, dias, **campos):
            inicio = timezone.now() + timedelta(days=dias)
            novo = Compromisso(organizacao=org, titulo=titulo, inicio=inicio, fim=inicio + timedelta(hours=1), **campos)
            servicos.salvar(novo, [], admin)

        marcar("Reunião antiga", -9)
        marcar("Reunião de ontem", -1)
        marcar("Reunião distante", 9)
        marcar("Reunião de amanhã", 1)
        marcar("Reunião da diretoria", 2, privado=True)

        def achados(usuario):
            grupos = servicos.buscar(fabrica.membro_de(org, usuario), "reuniao", 10)
            return [achado.titulo for grupo in grupos for achado in grupo.achados]

        self.assertEqual(
            achados(admin),
            ["Reunião de amanhã", "Reunião da diretoria", "Reunião distante", "Reunião de ontem", "Reunião antiga"],
        )
        self.assertEqual(achados(bia), ["Reunião de amanhã", "Reunião distante", "Reunião de ontem", "Reunião antiga"])
        self.assertEqual(achados(convidado), [])
