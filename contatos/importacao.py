"""Contacts from files: a whole list of them (`importador`), or the ones a file of cards names, linked to the cards that
come with them (`destinos`)."""

import re
from dataclasses import dataclass, field
from functools import partial

from django.core.exceptions import ValidationError
from django.core.validators import URLValidator, validate_email
from django.db.models import prefetch_related_objects
from django.urls import reverse
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy, ngettext

from modulos.campos import valores as campos_em_comum
from modulos.campos.leitura import ler, ler_novo, tipo_para
from modulos.importacao import (
    Destino,
    Importador,
    NaoEntendido,
    Opcao,
    Previa,
    Problema,
    casar_colunas,
    mostrar,
    normalizar,
)
from trabalho.servicos import tabelas_com

from . import campos as campos_proprios
from . import servicos
from .models import Contato, GrupoDeContatos, ValorDeContato

Tipo = Contato.Tipo
MAXIMO = {nome: Contato._meta.get_field(nome).max_length for nome in ("nome", "cargo", "email", "telefone", "site")}
AMOSTRA = 10
EXEMPLOS = 5

TIPOS = {
    **dict.fromkeys(("pessoa", "pessoa fisica", "fisica", "pf", "person", "individual", "contato", "contact"), Tipo.PESSOA),
    **dict.fromkeys(
        ("empresa", "pessoa juridica", "juridica", "pj", "company", "organizacao", "organization", "business"), Tipo.EMPRESA
    ),
}
# columns that only lists of companies have
DE_EMPRESAS = {"cnpj", "razao social", "nome fantasia", "fantasia"}
EXPLICACOES = {
    "tipo": gettext_lazy("Nem pessoa nem empresa"),
    "email": gettext_lazy("Não parece um e-mail"),
    "telefone": gettext_lazy("Comprido demais para um telefone"),
    "site": gettext_lazy("Não parece um endereço de site"),
    "cargo": gettext_lazy("Comprido demais para um cargo"),
}
_EMAILS = re.compile(r"[^\s<>(),;:|\"]+@[^\s<>(),;:|\"]+")
_endereco = URLValidator(schemes=["http", "https"])

CONTATO = (
    Destino(
        "nome",
        gettext_lazy("Nome"),
        ("nome completo", "full name", "display name", "name", "first name", "given name", "primeiro nome", "contato",
         "contact", "cliente", "client", "customer", "fornecedor", "supplier", "nome fantasia", "fantasia", "razao social"),
    ),
    Destino("sobrenome", gettext_lazy("Sobrenome"), ("last name", "family name", "surname", "ultimo nome")),
    Destino("tipo", gettext_lazy("Tipo: pessoa ou empresa"), ("tipo", "type", "tipo de pessoa", "tipo de contato")),
    Destino(
        "empresa",
        gettext_lazy("Empresa"),
        ("company", "company name", "organization name", "organization", "organization 1 name", "organizacao", "cliente",
         "client", "nome fantasia", "fantasia", "razao social"),
    ),
    Destino(
        "cargo", gettext_lazy("Cargo"), ("job title", "title", "organization title", "organization 1 title", "funcao", "role")
    ),
    Destino(
        "email",
        gettext_lazy("Email"),
        ("e mail", "e mail address", "email address", "e mail 1 value", "email 1", "e mail 1", "endereco de email",
         "endereco de e mail", "correio eletronico"),
    ),
    Destino(
        "telefone",
        gettext_lazy("Telefone"),
        ("phone", "phone number", "phone 1 value", "celular", "whatsapp", "mobile phone", "mobile", "tel", "fone",
         "telefone 1", "telefone celular", "business phone", "home phone"),
    ),
    Destino("site", gettext_lazy("Site"), ("website", "website 1 value", "web page", "pagina", "url")),
    Destino("grupos", gettext_lazy("Grupos"), ("grupo", "group", "groups", "labels", "categories", "group membership"), True),
    Destino("observacoes", gettext_lazy("Observações"), ("observacao", "obs", "notas", "notes", "note", "comentarios"), True),
)  # fmt: skip


@dataclass
class Novo:
    """A contact to create."""

    nome: str = ""
    sobrenome: str = ""
    tipo: str = ""
    empresa: str = ""
    cargo: str = ""
    email: str = ""
    telefone: str = ""
    site: str = ""
    grupos: list = field(default_factory=list)
    observacoes: list = field(default_factory=list)
    campos: dict = field(default_factory=dict)  # {index of the file's column: value of a custom field}
    numero: int = 0


@dataclass
class PreviaDeContatos(Previa):
    novos: list = field(default_factory=list)
    grupos_novos: dict = field(default_factory=dict)  # {normalized name: name}


def _em_partes(valor):
    """The parts of a cell with several values, as Google Contacts writes them."""
    return [parte.strip() for parte in mostrar(valor).split(":::") if parte.strip()]


def _alguns(nomes):
    nomes = list(nomes)
    return ", ".join(nomes[:EXEMPLOS]) + ("…" if len(nomes) > EXEMPLOS else "")


class ImportarContatos(Importador):
    titulo = gettext_lazy("Contatos")
    ajuda = gettext_lazy(
        "Uma planilha do Excel (.xlsx) ou um arquivo .csv com um contato por linha e os nomes das colunas na primeira."
    )
    dicas = (
        (
            gettext_lazy("Google Contatos"),
            gettext_lazy("escolha Exportar e o formato CSV do Google. Os marcadores viram grupos."),
        ),
        (gettext_lazy("Outlook"), gettext_lazy("na página de contatos, escolha Gerenciar contatos e Exportar contatos.")),
        (
            gettext_lazy("Excel, Google Planilhas e outros programas"),
            gettext_lazy("salve ou baixe a planilha como .xlsx ou .csv, com uma coluna para cada informação."),
        ),
    )
    obrigatorio = "nome"
    falta = gettext_lazy("Escolha a coluna do arquivo que tem o nome dos contatos.")
    ficam = gettext_lazy("Os grupos e os campos criados com ela ficam.")
    opcoes = (
        Opcao(
            "tipo",
            gettext_lazy("Quando o arquivo não diz, são"),
            ((Tipo.PESSOA.value, gettext_lazy("Pessoas")), (Tipo.EMPRESA.value, gettext_lazy("Empresas"))),
        ),
        Opcao(
            "repetidos",
            gettext_lazy("Contatos que já existem"),
            (("pular", gettext_lazy("Deixar de fora")), ("criar", gettext_lazy("Criar mesmo assim"))),
        ),
    )
    feita = "contatos_importados"
    desfeita = "importacao_contatos_desfeita"

    def pode(self, membro):
        return membro.pode("contatos.gerenciar")

    def destinos(self, membro):
        lugares = [
            Destino(f"campos.{campo.pk}", campo.nome, ler=partial(ler, campo), gravar=partial(_gravar_campo, campo))
            for campo in campos_proprios.campos(membro.organizacao)
        ]
        if membro.pode("contatos.configurar"):
            novo = _("Campo novo, com o nome da coluna")
            lugares.append(Destino("campos.novo", novo, varias=True, ler=ler_novo, gravar=_gravar_campo_novo))
        return [(_("Contato"), list(CONTATO)), *([(_("Campos próprios"), lugares)] if lugares else [])]

    def sugerir(self, cabecalho, linhas, membro):
        destinos = casar_colunas(cabecalho, [destino for _titulo, lista in self.destinos(membro) for destino in lista])
        de_empresas = "empresa" not in destinos and any(normalizar(nome) in DE_EMPRESAS for nome in cabecalho)
        if "nome" not in destinos and "empresa" in destinos:
            # a list of companies, with nobody's name
            destinos[destinos.index("empresa")] = "nome"
            de_empresas = True
        return destinos, {"tipo": (Tipo.EMPRESA if de_empresas else Tipo.PESSOA).value, "repetidos": "pular"}

    def planejar(self, arquivo, opcoes, membro):
        previa = PreviaDeContatos(colunas=(_("Nome"), _("Tipo"), _("Empresa"), _("Email"), _("Telefone"), _("Grupos")))
        lidos, sem_nome = _ler(arquivo, opcoes, previa)
        empresas, repetidos = _escolher(previa, lidos, opcoes, membro.organizacao)
        _agrupar(previa, membro.organizacao)
        previa.total = len(previa.novos)
        previa.amostra = [
            (novo.nome, Tipo(novo.tipo).label, novo.empresa, novo.email, novo.telefone, ", ".join(novo.grupos))
            for novo in previa.novos[:AMOSTRA]
        ]
        if empresas:
            previa.resumo.append(
                ngettext(
                    "%(n)s é uma empresa que o arquivo cita e ainda não está nos contatos: %(nomes)s.",
                    "%(n)s são empresas que o arquivo cita e ainda não estão nos contatos: %(nomes)s.",
                    len(empresas),
                )
                % {"n": len(empresas), "nomes": _alguns(empresas)}
            )
        if previa.grupos_novos:
            previa.resumo.append(_("Grupos novos: %(nomes)s.") % {"nomes": _alguns(previa.grupos_novos.values())})
        campos_novos = [arquivo.cabecalho[i] for i, destino in arquivo.destinos.items() if destino.codigo == "campos.novo"]
        if campos_novos:
            previa.resumo.append(_("Campos novos: %(nomes)s.") % {"nomes": ", ".join(campos_novos)})
        if repetidos:
            previa.avisos.append(
                ngettext(
                    "%(n)s já existe ou se repete no arquivo, e fica de fora: %(nomes)s",
                    "%(n)s já existem ou se repetem no arquivo, e ficam de fora: %(nomes)s",
                    len(repetidos),
                )
                % {"n": len(repetidos), "nomes": _alguns(repetidos)}
            )
        if sem_nome:
            previa.avisos.append(_("Linhas sem nome, que ficam de fora: %(linhas)s") % {"linhas": _alguns(map(str, sem_nome))})
        return previa

    def gravar(self, previa, arquivo, membro):
        organizacao = membro.organizacao
        grupos = {normalizar(grupo.nome): grupo for grupo in GrupoDeContatos.objects.filter(organizacao=organizacao)}
        for chave, nome in previa.grupos_novos.items():
            grupos[chave] = servicos.criar_grupo(organizacao, nome)

        # the companies first, for the people to point at them
        empresas = empresas_por_nome(organizacao)
        contatos = {}
        for tipo in (Tipo.EMPRESA, Tipo.PESSOA):
            posicoes = [i for i, novo in enumerate(previa.novos) if novo.tipo == tipo]
            criados = Contato.objects.bulk_create(
                [_contato(organizacao, previa.novos[i], empresas.get(normalizar(previa.novos[i].empresa))) for i in posicoes],
                batch_size=500,
            )
            contatos |= dict(zip(posicoes, criados, strict=True))
            if tipo == Tipo.EMPRESA:
                for criado in criados:
                    empresas.setdefault(normalizar(criado.nome), criado)
        Contato.grupos.through.objects.bulk_create(
            Contato.grupos.through(contato=contatos[i], grupodecontatos=grupos[normalizar(nome)])
            for i, novo in enumerate(previa.novos)
            for nome in novo.grupos
        )
        for coluna, destino in arquivo.destinos.items():
            valores = {contatos[i]: novo.campos[coluna] for i, novo in enumerate(previa.novos) if coluna in novo.campos}
            if destino.gravar and valores:
                destino.gravar(organizacao, arquivo.cabecalho[coluna], valores, arquivo.leitor, membro.usuario)
        return sorted(contato.pk for contato in contatos.values())

    def sem_uso(self, organizacao, ids, desde):
        intactos = Contato.objects.filter(organizacao=organizacao, pk__in=ids, atualizado_em__lte=desde)
        livres = set(intactos.values_list("pk", flat=True))
        # what comes with the contact is not a use of it
        do_contato = {f"contatos.{tabela}" for tabela in ("Contato.empresa", "Contato_grupos.contato", "ValorDeContato.contato")}
        for tabela, usados in tabelas_com(Contato, livres).items():
            if tabela not in do_contato:
                livres -= usados
        # a company stays while someone who stays works there
        ficam = Contato.objects.filter(empresa__in=livres).exclude(pk__in=livres)
        return livres - set(ficam.values_list("empresa_id", flat=True))

    def apagar(self, organizacao, ids):
        Contato.objects.filter(organizacao=organizacao, pk__in=ids).delete()

    def contar(self, n):
        return ngettext("%(n)s contato", "%(n)s contatos", n) % {"n": n}

    def endereco(self, organizacao):
        return reverse("contatos:lista", args=[organizacao.slug])


importador = ImportarContatos()


# Reading the rows


def _ler(arquivo, opcoes, previa):
    """The contacts in the rows, and the numbers of the rows without a name."""
    lidos, sem_nome, problemas = [], [], {}
    for numero, valores in zip(arquivo.numeros, arquivo.linhas, strict=True):
        novo = Novo(numero=numero)

        def nao_entrou(i, valor, codigo="", novo=novo):
            texto = mostrar(valor)
            explicacao = str(EXPLICACOES.get(codigo) or _("Valores que o campo não aceita"))
            problema = problemas.setdefault((i, explicacao), Problema(arquivo.cabecalho[i], explicacao))
            problema.valores[texto if len(texto) <= 60 else texto[:59] + "…"] += 1
            novo.observacoes.append(f"{arquivo.cabecalho[i]}: {texto}")

        for i, destino in arquivo.destinos.items():
            if valores[i] is not None:
                _por_no_lugar(novo, i, destino, valores[i], arquivo, nao_entrou)

        novo.nome = " ".join(filter(None, (novo.nome, novo.sobrenome)))
        novo.tipo = novo.tipo or opcoes["tipo"]
        if not novo.nome and novo.empresa:
            # an address book keeps a company this way
            novo.nome, novo.tipo = novo.empresa, Tipo.EMPRESA.value
        novo.nome = novo.nome or novo.email
        if not novo.nome:
            sem_nome.append(numero)
            continue
        if novo.tipo == Tipo.EMPRESA:
            novo.empresa = novo.cargo = ""
        for campo in ("nome", "empresa"):
            texto = getattr(novo, campo)
            if len(texto) > MAXIMO["nome"]:
                novo.observacoes.insert(0, texto)
                setattr(novo, campo, texto[: MAXIMO["nome"] - 1].rstrip() + "…")
        lidos.append(novo)
    previa.problemas = list(problemas.values())
    return lidos, sem_nome


def _por_no_lugar(novo, i, destino, valor, arquivo, nao_entrou):
    codigo = destino.codigo
    if codigo in ("nome", "sobrenome", "empresa"):
        setattr(novo, codigo, re.sub(r"\s+", " ", mostrar(valor)).strip())
    elif codigo == "observacoes":
        texto = mostrar(valor)
        # with two columns, each says which one it is
        varias = sum(outro.codigo == codigo for outro in arquivo.destinos.values()) > 1
        novo.observacoes.append(f"{arquivo.cabecalho[i]}: {texto}" if varias else texto)
    elif codigo == "grupos":
        nomes = [nome for parte in _em_partes(valor) for nome in arquivo.leitor.lista(parte)]
        # "* myContacts" is Google's own, not a group someone made
        novo.grupos += [nome[:60].strip() for nome in nomes if not nome.startswith("*")]
    elif codigo == "tipo":
        novo.tipo = TIPOS.get(normalizar(mostrar(valor)), "")
        if not novo.tipo:
            nao_entrou(i, valor, codigo)
    elif codigo in ("email", "telefone", "site", "cargo"):
        partes = _em_partes(valor)
        if codigo == "email":
            # "Marta <marta@example.com>", or several with anything between them
            partes = [email for parte in partes for email in _EMAILS.findall(parte) or [parte]]
        for parte in partes:
            texto = _aceito(codigo, parte)
            if texto is None:
                nao_entrou(i, parte, codigo)
            elif not getattr(novo, codigo):
                setattr(novo, codigo, texto)
            else:
                novo.observacoes.append(f"{arquivo.cabecalho[i]}: {texto}")
    else:
        try:
            lido = destino.ler(valor, arquivo.leitor)
        except NaoEntendido:
            nao_entrou(i, valor)
        else:
            if lido is not None:
                novo.campos[i] = lido


def _aceito(codigo, texto):
    """The text as the contact's field takes it, or None."""
    if codigo == "site" and "://" not in texto:
        texto = f"https://{texto}"
    if len(texto) > MAXIMO[codigo]:
        return None
    try:
        if codigo == "email":
            validate_email(texto)
        elif codigo == "site":
            _endereco(texto)
    except ValidationError:
        return None
    return texto


# Settling what is new


def empresas_por_nome(organizacao):
    """The organization's companies by name; of two with the same name, the first one created."""
    empresas = Contato.objects.filter(organizacao=organizacao, tipo=Tipo.EMPRESA).order_by("-pk")
    return {normalizar(empresa.nome): empresa for empresa in empresas}


class _Conhecidos:
    """Tells whether a contact is already there: the same email, or the same name in the same company, when one of the
    two has no email. A person and a company may share an address."""

    def __init__(self, organizacao):
        self.emails, self.nomes = set(), {}
        contatos = Contato.objects.filter(organizacao=organizacao)
        for tipo, nome, empresa, email in contatos.values_list("tipo", "nome", "empresa__nome", "email"):
            self.anotar(tipo, nome, empresa or "", email)

    @staticmethod
    def _chave(tipo, nome, empresa):
        return tipo, normalizar(nome), normalizar(empresa)

    def anotar(self, tipo, nome, empresa, email):
        if email:
            self.emails.add((tipo, email.casefold()))
        self.nomes.setdefault(self._chave(tipo, nome, empresa), set()).add(email.casefold())

    def tem(self, novo):
        if novo.email and (novo.tipo, novo.email.casefold()) in self.emails:
            return True
        emails = self.nomes.get(self._chave(novo.tipo, novo.nome, novo.empresa))
        return emails is not None and (not novo.email or "" in emails)


def _escolher(previa, lidos, opcoes, organizacao):
    """Keeps the contacts to create, with the companies they need. Returns the names of those companies and of the
    contacts left out because they are already there."""
    repetidos = []
    conhecidos = _Conhecidos(organizacao) if opcoes["repetidos"] == "pular" else None
    ficam = []
    for novo in lidos:
        if conhecidos is not None and conhecidos.tem(novo):
            repetidos.append(novo.nome)
            continue
        if conhecidos is not None:
            conhecidos.anotar(novo.tipo, novo.nome, novo.empresa, novo.email)
        ficam.append(novo)
    existentes = set(empresas_por_nome(organizacao)) | {normalizar(novo.nome) for novo in ficam if novo.tipo == Tipo.EMPRESA}
    citadas = {}
    for novo in ficam:
        if novo.empresa and normalizar(novo.empresa) not in existentes:
            citadas.setdefault(normalizar(novo.empresa), novo.empresa)
    previa.novos = ficam + [Novo(nome=nome, tipo=Tipo.EMPRESA.value) for nome in citadas.values()]
    return list(citadas.values()), repetidos


def _agrupar(previa, organizacao):
    """Gives each contact its groups by the names they already have, and notes the ones to create."""
    nomes = {
        normalizar(nome): nome
        for nome in GrupoDeContatos.objects.filter(organizacao=organizacao).values_list("nome", flat=True)
    }
    for novo in previa.novos:
        for nome in novo.grupos:
            if normalizar(nome) not in nomes:
                nomes[normalizar(nome)] = previa.grupos_novos[normalizar(nome)] = nome
        novo.grupos = list(dict.fromkeys(nomes[normalizar(nome)] for nome in novo.grupos))


def _contato(organizacao, novo, empresa):
    return Contato(
        organizacao=organizacao,
        tipo=novo.tipo,
        nome=novo.nome,
        empresa=empresa if novo.empresa else None,
        cargo=novo.cargo,
        email=novo.email,
        telefone=novo.telefone,
        site=novo.site,
        observacoes="\n".join(novo.observacoes),
    )


def _gravar_campo(campo, _organizacao, _nome, valores, _leitor, _autor):
    campos_em_comum.gravar_em_lote(ValorDeContato, "contato", campo, valores)


def _gravar_campo_novo(organizacao, nome, valores, leitor, autor):
    """Creates the field, of the type all of the column's values fit, and saves them."""
    tipo, opcoes = tipo_para(list(valores.values()), leitor)
    campo = campos_proprios.criar_campo(organizacao, nome, tipo, opcoes, por=autor)
    prefetch_related_objects([campo], "opcoes")
    lidos = {contato: ler(campo, valor, leitor) for contato, valor in valores.items()}
    campos_em_comum.gravar_em_lote(ValorDeContato, "contato", campo, lidos)


# The contacts named in a file of cards


def destinos(_fluxo, membro):
    if not membro.pode("contatos.gerenciar"):
        return []
    return [
        Destino(
            "contatos.empresas",
            _("Contatos do card; os que faltam são criados como empresas"),
            ("cliente", "clientes", "client", "customer", "empresa", "company", "fornecedor", "supplier"),
            ler=_ler_nomes,
            gravar=partial(_ligar, Tipo.EMPRESA),
        ),
        Destino(
            "contatos.pessoas",
            _("Contatos do card; os que faltam são criados como pessoas"),
            ("contato", "contatos", "contact", "contacts"),
            ler=_ler_nomes,
            gravar=partial(_ligar, Tipo.PESSOA),
        ),
    ]


def _ler_nomes(valor, _leitor):
    """The names or emails in the cell. A comma does not separate them: a company may have one in its name."""
    nomes = [re.sub(r"\s+", " ", nome).strip() for nome in re.split(r"[;|\n]", mostrar(valor))]
    if any(len(nome) > MAXIMO["nome"] for nome in nomes):
        raise NaoEntendido
    return list(dict.fromkeys(filter(None, nomes))) or None


def _ligar(tipo, fluxo, _nome, valores, _leitor, _autor):
    """Links the cards to the contacts with these names or emails, creating the ones that do not exist."""
    organizacao = fluxo.organizacao
    por_nome, por_email = {}, {}
    # the type of the column wins over the other, and an older contact over a newer one
    for contato in sorted(Contato.objects.filter(organizacao=organizacao), key=lambda c: (c.tipo == tipo, -c.pk)):
        por_nome[normalizar(contato.nome)] = contato
        if contato.email:
            por_email[contato.email.casefold()] = contato
    novos = {}
    for nome in dict.fromkeys(nome for nomes in valores.values() for nome in nomes):
        if normalizar(nome) not in por_nome and nome.casefold() not in por_email:
            novos.setdefault(
                normalizar(nome),
                Contato(organizacao=organizacao, tipo=tipo, nome=nome, email=_aceito("email", nome) or ""),
            )
    Contato.objects.bulk_create(novos.values())
    por_nome |= novos
    ligacoes = {
        (card.pk, (por_email.get(nome.casefold()) or por_nome[normalizar(nome)]).pk)
        for card, nomes in valores.items()
        for nome in nomes
    }
    Contato.cards.through.objects.bulk_create(
        [Contato.cards.through(card_id=card, contato_id=contato) for card, contato in sorted(ligacoes)],
        ignore_conflicts=True,
    )
