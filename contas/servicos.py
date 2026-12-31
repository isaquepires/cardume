"""A person's own data (LGPD, GDPR): exporting it and erasing the account. See docs/ARCHITECTURE.md, "Personal data"."""

from allauth.account.models import EmailAddress
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone
from django.utils.translation import gettext as _

from modulos import registro as registro_de_modulos
from organizacoes import auditoria
from organizacoes.models import Convite, Membro, Organizacao, RegistroDeAuditoria
from trabalho.models import Card, Evento, FiltroSalvo, Tarefa


def _data(valor):
    return valor.isoformat() if valor else None


def exportar_dados(usuario):
    """Everything Cardume keeps about the person, as a dict ready for JSON: the account, the organizations they are in,
    and in those organizations the cards they created, lead or are on the team of, their tasks and their comments;
    plus the audit log lines they wrote or that are about them, and what the modules keep about them. The content
    of organizations they left belongs to those organizations, whose admins answer for it."""
    participacoes = list(usuario.participacoes.select_related("organizacao", "perfil").order_by("organizacao__nome"))
    organizacoes = [participacao.organizacao_id for participacao in participacoes]

    cards = (
        Card.objects.filter(organizacao_id__in=organizacoes)
        .filter(Q(criado_por=usuario) | Q(lider=usuario) | Q(equipe=usuario))
        .distinct()
        .select_related("organizacao")
        .prefetch_related("equipe")
        .order_by("organizacao__slug", "numero")
    )
    tarefas = (
        Tarefa.objects.filter(organizacao_id__in=organizacoes)
        .filter(Q(criada_por=usuario) | Q(responsavel=usuario))
        .select_related("organizacao", "card")
        .prefetch_related("tags")
        .order_by("organizacao__slug", "criada_em")
    )
    comentarios = (
        Evento.objects.filter(card__organizacao_id__in=organizacoes, tipo=Evento.Tipo.COMENTARIO, autor=usuario)
        .select_related("card__organizacao")
        .order_by("quando")
    )
    registros = (
        RegistroDeAuditoria.objects.filter(Q(autor=usuario) | Q(pessoa=usuario))
        .select_related("organizacao")
        .order_by("quando")
    )

    def papeis_no_card(card):
        papeis = []
        if card.criado_por_id == usuario.pk:
            papeis.append("criou")
        if card.lider_id == usuario.pk:
            papeis.append("lider")
        if usuario in card.equipe.all():
            papeis.append("equipe")
        return papeis

    return {
        "gerado_em": _data(timezone.now()),
        "conta": {
            "email": usuario.email,
            "nome": usuario.nome,
            "cadastrado_em": _data(usuario.date_joined),
            "ultimo_acesso": _data(usuario.last_login),
            "idioma": usuario.idioma,
            "emails": [
                {"email": endereco.email, "verificado": endereco.verified, "principal": endereco.primary}
                for endereco in EmailAddress.objects.filter(user=usuario).order_by("email")
            ],
        },
        "organizacoes": [
            {
                "nome": participacao.organizacao.nome,
                "endereco": participacao.organizacao.slug,
                "perfil": str(participacao.acesso),
                "desde": _data(participacao.entrou_em),
                "equipes": [equipe.nome for equipe in usuario.equipes.all() if equipe.organizacao_id == participacao.organizacao_id],
            }
            for participacao in participacoes
        ],
        # invitations to the account's email still waiting to be accepted; unconfirmed, the email may be someone else's
        "convites": [
            {"organizacao": convite.organizacao.nome, "perfil": str(convite.acesso), "expira_em": _data(convite.expira_em)}
            for convite in Convite.objects.filter(email=usuario.email.lower()).select_related("organizacao", "perfil")
            if usuario.email_confirmado
        ],
        # the flows at the top of their side menu
        "fluxos_favoritos": [
            {"organizacao": fluxo.organizacao.slug, "fluxo": fluxo.nome}
            for fluxo in usuario.fluxos_favoritos.filter(organizacao_id__in=organizacoes)
            .select_related("organizacao")
            .order_by("organizacao__slug", "nome")
        ],
        # the filters of the board and of the cards page they keep with a name
        "filtros_salvos": [
            {
                "organizacao": filtro.organizacao.slug,
                "fluxo": filtro.fluxo.nome if filtro.fluxo else None,
                "nome": filtro.nome,
                "filtros": filtro.consulta,
            }
            for filtro in FiltroSalvo.objects.filter(dono=usuario, organizacao_id__in=organizacoes)
            .select_related("organizacao", "fluxo")
            .order_by("organizacao__slug", "nome")
        ],
        "cards": [
            {
                "organizacao": card.organizacao.slug,
                "numero": card.numero,
                "titulo": card.titulo,
                "status": card.status,
                "prazo": _data(card.prazo),
                "criado_em": _data(card.criado_em),
                "seus_papeis": papeis_no_card(card),
            }
            for card in cards
        ],
        "tarefas": [
            {
                "organizacao": tarefa.organizacao.slug,
                "card": tarefa.card.numero if tarefa.card else None,
                "titulo": tarefa.titulo,
                "descricao": tarefa.descricao,
                "prazo": _data(tarefa.prazo),
                "hora": f"{tarefa.hora:%H:%M}" if tarefa.hora else None,
                "prioridade": tarefa.prioridade,
                "tags": [tag.nome for tag in tarefa.tags.all()],
                "marco": tarefa.marco,
                "privada": tarefa.privada,
                "criada_em": _data(tarefa.criada_em),
                "concluida_em": _data(tarefa.concluida_em),
                "seus_papeis": [
                    papel
                    for papel, sim in (
                        ("criou", tarefa.criada_por_id == usuario.pk),
                        ("responsavel", tarefa.responsavel_id == usuario.pk),
                    )
                    if sim
                ],
            }
            for tarefa in tarefas
        ],
        "comentarios": [
            {
                "organizacao": comentario.card.organizacao.slug,
                "card": comentario.card.numero,
                "quando": _data(comentario.quando),
                "texto": comentario.texto,
            }
            for comentario in comentarios
        ],
        "registro_de_auditoria": [
            {
                "organizacao": registro.organizacao.nome,
                "quando": _data(registro.quando),
                "acao": registro.acao,
                "voce_fez": registro.autor_id == usuario.pk,
                "sobre_voce": registro.pessoa_id == usuario.pk,
            }
            for registro in registros
        ],
        # what the modules keep about the person (custom fields that name them...), by module code
        "modulos": registro_de_modulos.dados_pessoais(usuario, organizacoes),
    }


def _organizacoes_com_total(usuario):
    # a subquery, not a filter on membros: a filter on the same relation would make Count see only the person's row
    return Organizacao.objects.filter(
        pk__in=Membro.objects.filter(usuario=usuario).values("organizacao_id")
    ).annotate(total=Count("membros"))


def _organizacoes_com_outras_pessoas(usuario):
    return _organizacoes_com_total(usuario).filter(total__gt=1).order_by("nome")


def organizacoes_que_impedem(usuario):
    """The organizations where the person is the only admin while other people remain: someone else must become admin
    there before the account can go."""
    return [
        organizacao
        for organizacao in _organizacoes_com_outras_pessoas(usuario)
        if not organizacao.membros.filter(papel=Membro.Papel.ADMIN).exclude(usuario=usuario).exists()
        and organizacao.membros.filter(usuario=usuario, papel=Membro.Papel.ADMIN).exists()
    ]


def organizacoes_que_somem(usuario):
    """The organizations where the person is the only member: they are deleted with the account."""
    return list(_organizacoes_com_total(usuario).filter(total=1).order_by("nome"))


@transaction.atomic
def apagar_conta(usuario):
    """Erases the account. The organizations where the person was alone go with it; in the others the person leaves,
    the audit log says so, and their cards, tasks and comments stay with the organization, credited to a removed
    person. Refuses while the person is the only admin of an organization that has other people."""
    impedem = organizacoes_que_impedem(usuario)
    if impedem:
        raise ValidationError(
            _("Antes de apagar a conta, passe a administração para outra pessoa em: %(organizacoes)s.")
            % {"organizacoes": ", ".join(organizacao.nome for organizacao in impedem)}
        )
    for organizacao in organizacoes_que_somem(usuario):
        # checked again row by row: never delete an organization someone else is in
        if organizacao.membros.exclude(usuario=usuario).exists():
            raise ValidationError(_("Alguém entrou numa das suas organizações agora. Tente de novo."))
        organizacao.delete()
    for organizacao in _organizacoes_com_outras_pessoas(usuario):
        auditoria.registrar(organizacao, auditoria.Acao.CONTA_APAGADA, usuario)
    Convite.objects.filter(email=usuario.email.lower()).delete()
    usuario.delete()


def ao_confirmar_email(sender, email_address, **kwargs):
    """The first time the account's own email is confirmed, its owner has just shown up."""
    usuario = email_address.user
    if email_address.email.lower() == usuario.email.lower():
        usuario.tirar_outros_enderecos()
