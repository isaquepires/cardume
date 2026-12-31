"""What the organization's search finds among the contacts."""

from django.urls import reverse
from django.utils.translation import gettext as _

from modulos.busca import Achado, grupo, trecho

from .models import Contato


def buscar(membro, texto, limite):
    if not membro.pode("contatos.ver"):
        return
    slug = membro.organizacao.slug
    contatos = Contato.objects.filter(organizacao=membro.organizacao).buscar(texto).select_related("empresa")

    def achado(contato):
        empresa = contato.empresa
        dados = [contato.email, contato.telefone]
        na_ficha = any(trecho(dado, texto) for dado in (contato.nome, contato.cargo, *dados, empresa.nome if empresa else ""))
        return Achado(
            contato.nome,
            reverse("contatos:contato", args=[slug, contato.pk]),
            selo=contato.get_tipo_display() if contato.tipo == Contato.Tipo.EMPRESA else "",
            onde=empresa.nome if empresa else "",
            url_de_onde=reverse("contatos:contato", args=[slug, empresa.pk]) if empresa else "",
            trecho=", ".join(filter(None, dados)) if na_ficha else trecho(contato.observacoes, texto),
        )

    yield grupo("contatos", _("Contatos"), contatos, limite, achado)
