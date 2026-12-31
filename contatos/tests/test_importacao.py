"""Bringing contacts from files: a list of them, or the ones a file of cards names."""

import json
from datetime import date
from unittest import skipUnless

from django.apps import apps
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from contatos import campos, servicos
from contatos.models import CampoDeContato, Contato, GrupoDeContatos, OpcaoDeContato
from organizacoes.models import Membro, RegistroDeAuditoria
from trabalho import servicos as trabalho
from trabalho.models import Card
from trabalho.tests import fabrica

LISTA = """Nome,Empresa,Cargo,E-mail,Celular,Site,Grupos,CNPJ,Segmento,Obs
Marta Lopes,Padaria Pão Quente,Proprietária,marta@paoquente.example,(11) 98888-0001,,"Clientes, VIP",,,Prefere ligação
Renato Alves,Clínica Sorriso,Gerente,renato arroba clinica,(11) 98888-0002,,clientes,,,
,Gráfica Ponto,,contato@grafica.example,(11) 3000-0000,grafica.example,Fornecedores,12.345.678/0001-90,Impressão,
,,,,,,Clientes,,,sem nome
Júlia Prado,padaria pao quente,,julia@paoquente.example,,,,,Moda,
"""

GOOGLE = """First Name,Last Name,Organization Name,Labels,E-mail 1 - Label,E-mail 1 - Value,Phone 1 - Label,Phone 1 - Value
Davi,Rocha,Café Grão,Clientes ::: * myContacts,* Work,davi@cafegrao.example ::: davi@casa.example,Mobile,(11) 97777-0000
,,,* myContacts,,so-email@example.com,,
"""


@skipUnless(apps.is_installed("importacao"), "importacao")
class ImportarContatosTestes(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.org, cls.ana = fabrica.organizacao_com_admin()
        cls.bia = fabrica.membro(cls.org, "bia@example.com", nome="Bia Lima")
        cls.clientes = servicos.criar_grupo(cls.org, "Clientes")
        cls.sorriso = servicos.criar_contato(cls.org, {"tipo": Contato.Tipo.EMPRESA, "nome": "Clínica Sorriso"})
        cls.cnpj = CampoDeContato.objects.create(organizacao=cls.org, nome="CNPJ", ordem=1)
        cls.segmento = CampoDeContato.objects.create(
            organizacao=cls.org, nome="Segmento", tipo=CampoDeContato.Tipo.LISTA, ordem=2
        )
        OpcaoDeContato.objects.create(campo=cls.segmento, nome="Impressão")
        cls.inicio = reverse("importacao:de_outro", args=[cls.org.slug, "contatos"])

    def setUp(self):
        self.client.force_login(self.ana)

    def mandar(self, conteudo=LISTA, nome="contatos.csv"):
        resposta = self.client.post(self.inicio, {"arquivo": SimpleUploadedFile(nome, conteudo.encode())})
        self.assertEqual(resposta.status_code, 302, getattr(resposta, "context", None) and resposta.context["form"].errors)
        self.url = resposta.url
        return self.client.get(self.url)

    def importar(self, **dados):
        return self.client.post(self.url, {"acao": "importar", **dados}, follow=True)

    def contato(self, nome):
        return Contato.objects.get(organizacao=self.org, nome=nome)

    def test_confere_antes_e_nada_e_gravado(self):
        pagina = self.mandar()
        plano = pagina.context["plano"]
        self.assertEqual(
            [coluna.destino for coluna in plano.colunas_do_arquivo],
            ["nome", "empresa", "cargo", "email", "telefone", "site", "grupos",
             f"campos.{self.cnpj.pk}", f"campos.{self.segmento.pk}", "observacoes"],
        )  # fmt: skip
        # four rows with something in the name or the company, and the bakery two of them name
        self.assertContains(pagina, "Importar 5 contatos")
        self.assertContains(pagina, "1 é uma empresa que o arquivo cita e ainda não está nos contatos: Padaria Pão Quente.")
        self.assertContains(pagina, "Grupos novos: VIP, Fornecedores.")
        self.assertContains(pagina, "Linhas sem nome, que ficam de fora: 5")
        self.assertContains(pagina, "Não parece um e-mail")
        self.assertEqual(Contato.objects.count(), 1)

    def test_importa_com_empresas_grupos_e_campos(self):
        self.mandar()
        self.assertContains(self.importar(), "Importação feita: 5 contatos.")
        marta, julia, padaria = self.contato("Marta Lopes"), self.contato("Júlia Prado"), self.contato("Padaria Pão Quente")
        self.assertEqual((marta.empresa, julia.empresa), (padaria, padaria))
        self.assertEqual(padaria.tipo, Contato.Tipo.EMPRESA)
        self.assertEqual((marta.cargo, marta.telefone, marta.observacoes), ("Proprietária", "(11) 98888-0001", "Prefere ligação"))
        self.assertEqual({grupo.nome for grupo in marta.grupos.all()}, {"Clientes", "VIP"})
        # what a field does not take goes to the notes, and the company that was there is used
        renato = self.contato("Renato Alves")
        self.assertEqual((renato.email, renato.empresa), ("", self.sorriso))
        self.assertIn("E-mail: renato arroba clinica", renato.observacoes)
        self.assertEqual(list(renato.grupos.all()), [self.clientes])
        self.assertEqual(julia.observacoes, "Segmento: Moda")
        # a row with only the company is the company
        grafica = self.contato("Gráfica Ponto")
        self.assertEqual((grafica.tipo, grafica.site), (Contato.Tipo.EMPRESA, "https://grafica.example"))
        valores = campos.valores([grafica], campos.campos(self.org))[grafica.pk]
        self.assertEqual(valores[self.cnpj.pk].mostrar(), "12.345.678/0001-90")
        self.assertEqual(valores[self.segmento.pk].mostrar(), "Impressão")
        linha = RegistroDeAuditoria.objects.get(acao="contatos_importados")
        self.assertEqual(linha.dados, {"arquivo": "contatos.csv", "n": 5})

    def test_do_google_contatos(self):
        pagina = self.mandar(GOOGLE)
        self.assertContains(pagina, "Davi Rocha")
        self.importar()
        davi = self.contato("Davi Rocha")
        self.assertEqual((davi.email, davi.telefone), ("davi@cafegrao.example", "(11) 97777-0000"))
        self.assertIn("davi@casa.example", davi.observacoes)
        self.assertEqual(davi.empresa.nome, "Café Grão")
        self.assertEqual([grupo.nome for grupo in davi.grupos.all()], ["Clientes"])
        self.assertEqual(self.contato("so-email@example.com").email, "so-email@example.com")

    def test_quem_ja_existe_fica_de_fora_ou_e_criado_de_novo(self):
        servicos.criar_contato(self.org, {"nome": "Marta L.", "email": "MARTA@paoquente.example"})
        pagina = self.mandar("Nome,Email\nMarta Lopes,marta@paoquente.example\nDavi,davi@example.com\nDavi,\n")
        self.assertContains(pagina, "Importar 1 contato")
        self.assertContains(pagina, "2 já existem ou se repetem no arquivo, e ficam de fora: Marta Lopes, Davi")
        self.client.post(self.url, {"opcao-repetidos": "criar"})
        self.assertContains(self.client.get(self.url), "Importar 3 contatos")

    def test_lista_de_empresas(self):
        pagina = self.mandar("Razão social,CNPJ,Telefone\nPadaria Ltda.,1,2\nCafé S.A.,3,4\n")
        self.assertEqual(dict((opcao.codigo, valor) for opcao, valor in pagina.context["plano"].opcoes)["tipo"], "empresa")
        self.importar()
        self.assertEqual(self.contato("Café S.A.").tipo, Contato.Tipo.EMPRESA)

    def test_coluna_que_vira_campo_novo(self):
        self.mandar("Nome,Aniversário\nMarta,04/03/1980\nDavi,25/12/1990\n")
        self.client.post(self.url, {"destino-1": "campos.novo"})
        self.assertContains(self.client.get(self.url), "Campos novos: Aniversário.")
        self.importar()
        campo = CampoDeContato.objects.get(organizacao=self.org, nome="Aniversário")
        self.assertEqual(campo.tipo, CampoDeContato.Tipo.DATA)
        marta = self.contato("Marta")
        self.assertEqual(campos.valores([marta], [campo])[marta.pk][campo.pk].data, date(1980, 3, 4))

    def test_desfazer_deixa_quem_ja_foi_usado(self):
        self.mandar()
        self.importar()
        card = trabalho.criar_card(self.org, "Site", self.ana)
        servicos.vincular(card, self.contato("Marta Lopes"), self.ana)
        grafica = self.contato("Gráfica Ponto")
        servicos.alterar_contato(grafica, {"telefone": "1"})
        pagina = self.client.get(self.url)
        self.assertContains(pagina, "Desfazer e apagar 2 contatos")
        pagina = self.client.post(reverse("importacao:desfazer", args=[self.org.slug, self.url.rstrip("/").split("/")[-1]]), follow=True)
        self.assertContains(pagina, "Apagados: 2 contatos.")
        # the bakery stays with Marta, who is on a card
        nomes = set(Contato.objects.values_list("nome", flat=True))
        self.assertEqual(nomes, {"Clínica Sorriso", "Marta Lopes", "Padaria Pão Quente", "Gráfica Ponto"})
        self.assertTrue(RegistroDeAuditoria.objects.filter(acao="importacao_contatos_desfeita", dados__n=2).exists())
        self.assertTrue(GrupoDeContatos.objects.filter(nome="VIP").exists())

    def test_so_quem_pode_importar_e_gerenciar(self):
        self.client.force_login(self.bia)
        self.assertEqual(self.client.get(self.inicio).status_code, 403)
        self.assertNotContains(self.client.get(reverse("contatos:lista", args=[self.org.slug])), self.inicio)
        Membro.objects.filter(usuario=self.bia).update(papel=Membro.Papel.ADMIN)
        self.assertContains(self.client.get(reverse("contatos:lista", args=[self.org.slug])), self.inicio)
        self.assertEqual(self.client.get(reverse("importacao:de_outro", args=[self.org.slug, "nada"])).status_code, 404)

    def test_arquivo_sem_o_que_importar(self):
        pagina = self.mandar("Coisa,Outra\na,b\nc,d\n")
        self.assertContains(pagina, "Escolha a coluna do arquivo que tem o nome dos contatos.")
        self.assertContains(self.importar(), "Escolha a coluna do arquivo que tem o nome dos contatos.")
        quadro = json.dumps({"name": "Quadro", "lists": [{"id": "1", "name": "A", "pos": 1, "closed": False}],
                             "cards": [{"id": "c", "name": "x", "idList": "1", "pos": 1, "closed": False}]})  # fmt: skip
        resposta = self.client.post(self.inicio, {"arquivo": SimpleUploadedFile("quadro.json", quadro.encode())})
        self.assertContains(resposta, "quadro do Trello")

    def test_volume(self):
        linhas = "".join(f"Pessoa {n},Empresa {n % 50},p{n}@example.com,Clientes\n" for n in range(1000))
        self.mandar("Nome,Empresa,Email,Grupos\n" + linhas)
        with self.assertNumQueries(21):
            self.client.post(self.url, {"acao": "importar"})
        self.assertEqual(Contato.objects.count(), 1051)

    def test_cards_com_os_contatos_deles(self):
        fluxo = fabrica.fluxo(self.org, self.ana)
        arquivo = "Título,Cliente\nSite,clinica sorriso\nFolheto,Gráfica Ponto; Clínica Sorriso\nLogo,\n"
        resposta = self.client.post(
            reverse("importacao:inicio", args=[self.org.slug]),
            {"arquivo": SimpleUploadedFile("cards.csv", arquivo.encode()), "fluxo": fluxo.pk},
        )
        self.client.post(resposta.url, {"acao": "importar"})
        folheto = Card.objects.get(titulo="Folheto")
        self.assertEqual({contato.nome for contato in folheto.contatos.all()}, {"Gráfica Ponto", "Clínica Sorriso"})
        self.assertEqual(list(Card.objects.get(titulo="Site").contatos.all()), [self.sorriso])
        self.assertEqual(self.contato("Gráfica Ponto").tipo, Contato.Tipo.EMPRESA)
        # undoing takes the cards, which nobody touched, and leaves the contacts
        self.client.post(resposta.url + "desfazer/")
        self.assertFalse(Card.objects.filter(titulo="Folheto").exists())
        self.assertTrue(Contato.objects.filter(nome="Gráfica Ponto").exists())

    def test_o_rascunho_e_so_de_quem_mandou_ate_ser_importado(self):
        self.mandar()
        outra = fabrica.membro(self.org, "caio@example.com")
        Membro.objects.filter(usuario=outra).update(papel=Membro.Papel.ADMIN)
        self.client.force_login(outra)
        self.assertEqual(self.client.get(self.url).status_code, 404)
