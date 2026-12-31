"""Where the answers go besides the card's description: files, the contact who answered and custom fields; and taking
every answer out as a spreadsheet."""

import unittest
from datetime import date
from decimal import Decimal
from unittest import mock

from django.apps import apps
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from formularios import servicos
from formularios.lugares import Lugares
from formularios.models import Formulario, Pergunta, Resposta
from organizacoes import servicos as organizacoes
from trabalho import servicos as trabalho
from trabalho.models import Card
from trabalho.tests.fabrica import fluxo, ler_xlsx, membro_de

from .test_formularios import Base as BaseDosFormularios

Tipo = Pergunta.Tipo


class Base(BaseDosFormularios):
    def pergunta(self, rotulo, tipo=Tipo.TEXTO, **mais):
        return Pergunta.objects.create(formulario=self.formulario, rotulo=rotulo, tipo=tipo, ordem=9, **mais)

    def responder(self, respostas=None, **mais):
        """Answers the form, with {question: answer} besides the usual ones."""
        dados = self.dados(**{f"pergunta_{pergunta.pk}": valor for pergunta, valor in (respostas or {}).items()}, **mais)
        return self.client.post(self.url, dados)

    def editar(self, *perguntas, **mais):
        """Saves the form with these questions, each one a dict."""
        dados = {
            "nome": "Orçamento", "coluna": self.entrada.pk, "publico": "on", "ativo": "on",
            "perguntas-TOTAL_FORMS": len(perguntas), "perguntas-INITIAL_FORMS": 0, **mais,
        }
        for i, pergunta in enumerate(perguntas):
            dados |= {f"perguntas-{i}-{campo}": valor for campo, valor in {"ordem": i, "tipo": "texto", **pergunta}.items()}
        return self.client.post(reverse("formularios:formulario", args=[self.slug, self.formulario.pk]), dados)


@unittest.skipUnless(apps.is_installed("arquivos"), "needs the files")
class ArquivosTestes(Base):
    def setUp(self):
        super().setUp()
        self.planta = self.pergunta("Planta", Tipo.ARQUIVO)

    def test_vao_para_o_card(self):
        self.assertContains(self.client.get(self.url), 'enctype="multipart/form-data"')
        envios = [SimpleUploadedFile("planta.pdf", b"abc"), SimpleUploadedFile("foto.png", b"defg")]
        self.assertContains(self.responder({self.planta: envios}), "Obrigado")
        card = Card.objects.get()
        self.assertEqual(
            sorted(card.arquivos.values_list("nome", "tamanho", "enviado_por")), [("foto.png", 4, None), ("planta.pdf", 3, None)]
        )
        self.assertIn("Planta: planta.pdf, foto.png", card.descricao)
        self.assertIn(["Planta", "planta.pdf, foto.png"], Resposta.objects.get().dados)

    def test_opcional_e_obrigatoria(self):
        self.assertContains(self.responder(), "Obrigado")
        self.planta.obrigatoria = True
        self.planta.save()
        self.assertNotContains(self.responder(), "Obrigado")
        self.assertEqual(Card.objects.count(), 1)

    def test_limites(self):
        muitos = [SimpleUploadedFile(f"{n}.txt", b"a") for n in range(6)]
        self.assertContains(self.responder({self.planta: muitos}), "Mande até 5 arquivos.")
        um = SimpleUploadedFile("grande.pdf", b"a" * 2048)
        with self.settings(ARQUIVOS_TAMANHO_MAXIMO_MB=0.001):
            self.assertContains(self.responder({self.planta: um}), "passa do tamanho máximo")
        um.seek(0)
        with self.settings(ARQUIVOS_COTA_MB=0):
            resposta = self.responder({self.planta: um})
        self.assertContains(resposta, "Não deu para receber os arquivos agora.")
        self.assertNotContains(resposta, "livres")
        um.seek(0)
        with mock.patch("formularios.servicos.MEGAS_POR_HORA", 0.001):
            self.assertContains(self.responder({self.planta: um}), "Muitos arquivos agora.")
            # only visitors have a limit by the hour
            self.client.force_login(self.bia)
            um.seek(0)
            self.assertContains(self.responder({self.planta: um}), "Obrigado")
        self.assertEqual(Card.objects.count(), 1)

    def test_sem_espaco_na_ultima_hora_nao_fica_nada(self):
        with mock.patch("arquivos.respostas.ReceberArquivos.conferir"), self.settings(ARQUIVOS_COTA_MB=0):
            resposta = self.responder({self.planta: SimpleUploadedFile("a.txt", b"a")})
        self.assertContains(resposta, "Não deu para receber os arquivos agora.")
        self.assertFalse(Card.objects.exists() or Resposta.objects.exists())

    def test_modulo_desligado_tira_a_pergunta(self):
        organizacoes.escolher_modulos(self.organizacao, ["formularios"])
        self.planta.obrigatoria = True
        self.planta.save()
        self.assertNotContains(self.client.get(self.url), "Planta")
        self.assertContains(self.responder(), "Obrigado")

    def test_arquivo_nao_da_titulo(self):
        self.client.force_login(self.bia)
        self.assertContains(self.editar({"rotulo": "Planta", "tipo": "arquivo", "titulo": "on"}), "Um arquivo não dá nome ao card.")


@unittest.skipUnless(apps.is_installed("contatos"), "needs the contacts")
class ContatosTestes(Base):
    def setUp(self):
        super().setUp()
        from contatos.models import Contato

        self.contatos = Contato.objects
        Pergunta.objects.filter(pk=self.nome.pk).update(destino="contatos.nome")
        Pergunta.objects.filter(pk=self.email.pk).update(destino="contatos.email")
        self.empresa = self.pergunta("Empresa", destino="contatos.empresa")
        self.telefone = self.pergunta("Telefone", Tipo.TELEFONE, destino="contatos.telefone")

    def test_cria_o_contato_e_a_empresa(self):
        self.responder({self.empresa: "Padaria Pão Quente", self.telefone: "11 99999-0000"})
        marta = self.contatos.get(nome="Marta Lopes")
        self.assertEqual((marta.email, marta.telefone, marta.tipo), ("marta@example.com", "11 99999-0000", "pessoa"))
        self.assertEqual((marta.empresa.nome, marta.empresa.tipo), ("Padaria Pão Quente", "empresa"))
        self.assertEqual(list(Card.objects.get().contatos.all()), [marta])

    def test_quem_ja_e_contato_so_e_ligado(self):
        from contatos.models import Contato

        marta = Contato.objects.create(organizacao=self.organizacao, nome="Marta", email="Marta@example.com")
        self.responder({self.telefone: "11 99999-0000", self.empresa: "Outra"})
        marta.refresh_from_db()
        self.assertEqual((marta.nome, marta.telefone, marta.empresa), ("Marta", "", None))
        self.assertEqual(self.contatos.count(), 1)
        self.assertEqual(list(Card.objects.get().contatos.all()), [marta])

    def test_sem_email_acha_pelo_telefone(self):
        from contatos.models import Contato

        marta = Contato.objects.create(organizacao=self.organizacao, nome="Marta", telefone="(11) 99999-0000")
        self.responder({self.email: "", self.telefone: "11999990000"})
        self.assertEqual(list(Card.objects.get().contatos.all()), [marta])
        self.responder({self.email: "", self.telefone: "123"})
        self.assertEqual(self.contatos.count(), 2)

    def test_visitante_nao_entra_numa_empresa_conhecida(self):
        from contatos.models import Contato

        Contato.objects.create(organizacao=self.organizacao, nome="Padaria Pão Quente", tipo="empresa")
        self.responder({self.empresa: "padaria pao quente"})
        marta = self.contatos.get(nome="Marta Lopes")
        self.assertIsNone(marta.empresa)
        self.assertIn("disse ser da empresa Padaria Pão Quente", marta.observacoes)
        # someone of the organization is believed
        self.client.force_login(self.bia)
        self.responder({self.email: "joao@example.com", self.empresa: "padaria pao quente"})
        self.assertEqual(self.contatos.get(email="joao@example.com").empresa.nome, "Padaria Pão Quente")

    def test_campo_do_contato(self):
        from contatos.models import CampoDeContato

        cnpj = CampoDeContato.objects.create(organizacao=self.organizacao, nome="CNPJ", tipo="texto")
        self.responder({self.pergunta("CNPJ", destino=f"contatos.campo.{cnpj.pk}"): "12.345.678/0001-90"})
        self.assertEqual(self.contatos.get(nome="Marta Lopes").valores.get().texto, "12.345.678/0001-90")

    def test_modulo_desligado_nao_cria(self):
        organizacoes.escolher_modulos(self.organizacao, ["formularios"])
        self.assertContains(self.responder(), "Obrigado")
        self.assertFalse(self.contatos.exists())

    def test_quem_nao_cuida_dos_contatos_nao_escolhe(self):
        perfil = organizacoes.criar_perfil(self.organizacao, "Atendente", ["fluxos.ver_publicos", "formularios.gerenciar"])
        organizacoes.alterar_papel(membro_de(self.organizacao, self.bia), f"perfil:{perfil.pk}")
        self.client.force_login(self.bia)
        pagina = self.client.get(reverse("formularios:formulario", args=[self.slug, self.formulario.pk]))
        # what the question already has stays; a new one does not get it
        self.assertContains(pagina, 'value="contatos.nome" selected', count=1)
        self.assertContains(pagina, 'value="contatos.nome"', count=1)


@unittest.skipUnless(apps.is_installed("campos"), "needs the custom fields")
class CamposTestes(Base):
    def setUp(self):
        super().setUp()
        from campos import servicos as campos

        self.campos = campos
        self.valor = campos.criar_campo(self.comercial, "Valor", "numero")
        self.quando = campos.criar_campo(self.comercial, "Entrega", "data")
        self.origem = campos.criar_campo(self.comercial, "Origem", "lista", ["Site", "Indicação"])
        self.cliente = campos.criar_campo(self.comercial, "Já é cliente", "sim_nao")
        self.link = campos.criar_campo(self.comercial, "Link", "link")

    def test_preenche_os_campos_do_card(self):
        self.responder({
            self.pergunta("Quanto", Tipo.NUMERO, destino=f"campos.{self.valor.pk}"): "1.500,50",
            self.pergunta("Para quando", Tipo.DATA, destino=f"campos.{self.quando.pk}"): "2027-01-15",
            self.pergunta("Como nos achou", Tipo.LISTA, opcoes="indicação\nSite", destino=f"campos.{self.origem.pk}"): "indicação",
            self.pergunta("Cliente", Tipo.SIM_NAO, destino=f"campos.{self.cliente.pk}"): "nao",
            # not an address: it stays in the description only
            self.pergunta("Site de hoje", destino=f"campos.{self.link.pk}"): "não tenho",
        })
        from campos.models import Valor

        card = Card.objects.get()
        valores = {valor.campo.nome: valor.valor() for valor in Valor.objects.filter(card=card)}
        valores["Origem"] = str(valores["Origem"])
        self.assertEqual(
            valores, {"Valor": Decimal("1500.50"), "Entrega": date(2027, 1, 15), "Origem": "Indicação", "Já é cliente": False}
        )
        self.assertIn("Site de hoje: não tenho", card.descricao)

    def test_campo_apagado_ou_de_outro_fluxo(self):
        outro = self.campos.criar_campo(fluxo(self.organizacao, self.ana, nome="Outro"), "Valor", "numero")
        self.assertContains(
            self.responder({
                self.pergunta("Quanto", Tipo.NUMERO, destino="campos.999999"): "10",
                self.pergunta("E", Tipo.NUMERO, destino=f"campos.{outro.pk}"): "10",
            }),
            "Obrigado",
        )
        self.client.force_login(self.bia)
        errada = {"rotulo": "Quanto", "tipo": "numero", "destino": f"campos.{outro.pk}"}
        self.assertContains(self.editar(errada), "Este lugar não existe no fluxo da coluna escolhida.")

    def test_editor_confere_o_tipo_e_as_opcoes(self):
        self.client.force_login(self.bia)
        valor, origem = f"campos.{self.valor.pk}", f"campos.{self.origem.pk}"
        self.assertContains(self.editar({"rotulo": "Quanto", "destino": valor}), "não recebe respostas do tipo")
        lista = {"rotulo": "Como", "tipo": "lista", "destino": origem}
        self.assertContains(self.editar({**lista, "opcoes": "site\nTelevisão"}), "não tem estas opções: Televisão.")
        numero = {"rotulo": "Quanto", "tipo": "numero", "destino": valor}
        self.assertContains(self.editar(numero, {**numero, "rotulo": "De novo"}), "Outra pergunta já vai para este lugar.")
        self.assertEqual(self.editar(numero, {**lista, "opcoes": "site"}).status_code, 302)
        self.assertEqual(self.formulario.perguntas.get(rotulo="Quanto").destino, valor)

    def test_vai_no_modelo_do_fluxo(self):
        self.pergunta("Quanto", Tipo.NUMERO, destino=f"campos.{self.valor.pk}")
        self.pergunta("Antiga", destino="campos.999999")
        dados = servicos.exportar_fluxo(self.comercial)
        copia = fluxo(self.organizacao, self.ana, nome="Cópia")
        valor = self.campos.criar_campo(copia, "Valor", "numero")
        # a place taken twice, or of another type, is left out
        perguntas = dados["formularios"][0]["perguntas"]
        perguntas += [{**perguntas[-2], "rotulo": "De novo"}, {"rotulo": "Texto", "tipo": "texto", "destino": "campos:Valor"}]
        servicos.importar_fluxo(copia, dados, self.ana)
        destinos = dict(Pergunta.objects.filter(formulario__coluna__fluxo=copia).values_list("rotulo", "destino"))
        self.assertEqual(
            {rotulo: destinos[rotulo] for rotulo in ("Quanto", "Antiga", "De novo", "Texto")},
            {"Quanto": f"campos.{valor.pk}", "Antiga": "", "De novo": "", "Texto": ""},
        )


class SemModulosTestes(Base):
    def test_formulario_novo_e_sem_nenhum_lugar(self):
        organizacoes.escolher_modulos(self.organizacao, ["formularios"])
        self.assertEqual(Lugares(self.organizacao, self.comercial).destinos, {})
        self.client.force_login(self.bia)
        pagina = self.client.get(reverse("formularios:novo", args=[self.slug]))
        self.assertNotContains(pagina, 'value="arquivo"')
        self.assertEqual(self.editar({"rotulo": "Nome"}).status_code, 302)


class ExportarTestes(Base):
    def baixar(self, formato):
        return self.client.get(reverse("formularios:exportar", args=[self.slug, self.formulario.pk, formato]))

    def test_planilha(self):
        quanto, quando = self.pergunta("Quanto", Tipo.NUMERO), self.pergunta("Quando", Tipo.DATA)
        self.responder({quanto: "1.500,50", quando: "2027-01-15"})
        self.email.delete()
        self.client.force_login(self.bia)
        linhas = ler_xlsx(self.baixar("xlsx").content)
        self.assertEqual(
            linhas[0], ["Recebida em", "Card", "Título do card", "Seu nome", "Serviço", "Quanto", "Quando", "Email"]
        )
        card = Card.objects.get()
        self.assertEqual(linhas[1][1:6], [str(card.numero), "Marta Lopes", "Marta Lopes", "Site", "1500.50"])
        self.assertEqual(linhas[1][7], "marta@example.com")
        csv = self.baixar("csv").content.decode("utf-8-sig")
        self.assertIn("1500,50", csv.replace(".", ""))
        self.assertIn("15/01/2027", csv)
        self.assertEqual(self.baixar("pdf").status_code, 404)
        self.assertIn("respostas_exportadas", [registro.acao for registro in self.organizacao.auditoria.all()])

    def test_card_que_a_pessoa_nao_ve(self):
        self.responder()
        card = Card.objects.get()
        trabalho.editar_card(card, self.ana, titulo="Assunto reservado", secreto=True)
        self.client.force_login(self.bia)
        self.assertNotContains(self.client.get(reverse("formularios:formulario", args=[self.slug, self.formulario.pk])), "Assunto reservado")
        csv = self.baixar("csv").content.decode()
        self.assertNotIn("Assunto reservado", csv)
        self.assertIn("Marta Lopes", csv)

    def test_quem_pode(self):
        escondido = fluxo(self.organizacao, self.ana, nome="Diretoria", privado=True)
        Formulario.objects.filter(pk=self.formulario.pk).update(coluna=escondido.colunas.first())
        self.client.force_login(self.bia)
        self.assertEqual(self.baixar("csv").status_code, 404)
