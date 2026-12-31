"""A rule in words, for the list of a flow's automations."""

from django.contrib.auth import get_user_model
from django.utils.dates import WEEKDAYS
from django.utils.text import get_text_list
from django.utils.translation import get_language, ngettext
from django.utils.translation import gettext as _

from modulos import registro
from trabalho import status as situacao
from trabalho.models import Coluna, Tag


def quando(regra):
    """The trigger and the wait: "When a card enters the column, after 2 hours"."""
    gatilho, uteis = regra.get_gatilho_display(), regra.contagem != regra.Contagem.CORRIDA
    if regra.gatilho == regra.Gatilho.TAREFA_CONCLUIDA and regra.condicoes.get("tarefa"):
        gatilho = _("Quando a tarefa “%(tarefa)s” de um card da coluna é concluída") % {"tarefa": regra.condicoes["tarefa"]}
    if not regra.atraso_em_minutos:
        return f"{gatilho}, {_('na hora, no horário de trabalho') if uteis else _('na hora')}"
    # 24 working hours are not one day
    espera = atraso(regra.atraso_em_minutos, em_dias=regra.contagem != regra.Contagem.HORAS_UTEIS)
    return f"{gatilho}, {_('%(espera)s de trabalho') % {'espera': espera} if uteis else espera}"


def horario(dados):
    """The working hours: "Monday to Friday, from 09:00 to 18:00"."""
    numeros = sorted(dados.dias)
    dias = [str(WEEKDAYS[dia]) for dia in numeros]
    if get_language().startswith("pt"):  # Django gives them ready to start a sentence, and Portuguese has them in lowercase
        dias = [dia.lower() for dia in dias]
    seguidos = len(dias) > 2 and numeros[-1] - numeros[0] == len(dias) - 1
    return _("%(dias)s, das %(inicio)s às %(fim)s") % {
        "dias": _("de %(de)s a %(ate)s") % {"de": dias[0], "ate": dias[-1]} if seguidos else get_text_list(dias, _("e")),
        "inicio": dados.inicio.strftime("%H:%M"),
        "fim": dados.fim.strftime("%H:%M"),
    }


def atraso(minutos, em_dias=True):
    if not minutos:
        return _("na hora")
    if em_dias and minutos % (60 * 24) == 0:
        dias = minutos // (60 * 24)
        return ngettext("depois de %(n)s dia", "depois de %(n)s dias", dias) % {"n": dias}
    if minutos % 60 == 0:
        horas = minutos // 60
        return ngettext("depois de %(n)s hora", "depois de %(n)s horas", horas) % {"n": horas}
    return ngettext("depois de %(n)s minuto", "depois de %(n)s minutos", minutos) % {"n": minutos}


class Nomes:
    """The names of the columns, tags and people the rules point to, fetched once for a whole list."""

    def __init__(self, organizacao):
        self.colunas = {
            coluna.pk: coluna for coluna in Coluna.objects.filter(fluxo__organizacao=organizacao).select_related("fluxo")
        }
        self.tags = dict(Tag.objects.filter(organizacao=organizacao).values_list("pk", "nome"))
        self.pessoas = {
            pessoa.pk: pessoa.nome_de_exibicao
            for pessoa in get_user_model().objects.filter(participacoes__organizacao=organizacao)
        }

        self.equipes = dict(organizacao.equipes.values_list("pk", "nome"))

    def equipe(self, pk):
        return self.equipes.get(pk, _("(equipe apagada)"))

    def coluna(self, pk, com_fluxo=False):
        coluna = self.colunas.get(pk)
        if coluna is None:
            return _("(coluna apagada)")
        return f"{coluna.fluxo.nome} → {coluna.nome}" if com_fluxo else coluna.nome

    def tag(self, pk):
        return self.tags.get(pk, _("(tag apagada)"))

    def pessoa(self, pk):
        return self.pessoas.get(pk, _("(pessoa removida)"))


def condicoes(regra, nomes):
    dados, partes = regra.condicoes, []
    if dados.get("status"):
        partes.append(_("o status for %(status)s") % {"status": situacao.nome(dados["status"])})
    if dados.get("com_tag"):
        partes.append(_("tiver a tag %(tag)s") % {"tag": nomes.tag(dados["com_tag"])})
    if dados.get("sem_tag"):
        partes.append(_("não tiver a tag %(tag)s") % {"tag": nomes.tag(dados["sem_tag"])})
    if dados.get("sem_lider"):
        partes.append(_("estiver sem líder"))
    return partes


def acoes_dos_modulos(fluxo, acoes):
    """What the rule asks of the modules, in words."""
    partes, guardadas = [], acoes.get("modulos") or {}
    ligadas = registro.acoes_de_automacao(fluxo) if guardadas else {}
    for codigo, acao in guardadas.items():
        modulo = registro.modulo_da_acao(codigo)
        if codigo in ligadas:
            partes.extend(ligadas[codigo].em_palavras(acao, fluxo))
        elif modulo is not None:
            partes.append(_("algo de %(modulo)s, que está desligado") % {"modulo": modulo.titulo})
    return partes


def prazo(dados):
    if dados["de"] == "tirar":
        return _("tirar o prazo")
    dias = dados.get("dias") or 0
    if dados["de"] == "atual":
        return ngettext("adiar o prazo em %(n)s dia", "adiar o prazo em %(n)s dias", dias) % {"n": dias}
    if not dias:
        return _("pôr o prazo para o mesmo dia")
    return ngettext("pôr o prazo para %(n)s dia depois", "pôr o prazo para %(n)s dias depois", dias) % {"n": dias}


def acoes(regra, nomes):
    dados, partes = regra.acoes, []
    if dados.get("mover_para"):
        partes.append(_("mover para %(coluna)s") % {"coluna": nomes.coluna(dados["mover_para"])})
    if dados.get("vincular_a"):
        partes.append(_("colocar em %(coluna)s") % {"coluna": nomes.coluna(dados["vincular_a"], com_fluxo=True)})
    if dados.get("status"):
        partes.append(_("mudar o status para %(status)s") % {"status": situacao.nome(dados["status"])})
    if dados.get("adicionar_tag"):
        partes.append(_("pôr a tag %(tag)s") % {"tag": nomes.tag(dados["adicionar_tag"])})
    if dados.get("remover_tag"):
        partes.append(_("tirar a tag %(tag)s") % {"tag": nomes.tag(dados["remover_tag"])})
    if (dados.get("prazo") or {}).get("de"):
        partes.append(prazo(dados["prazo"]))
    if dados.get("lider"):
        partes.append(_("pôr %(pessoa)s como líder") % {"pessoa": nomes.pessoa(dados["lider"])})
    if dados.get("equipe_por"):
        partes.append(_("pôr na equipe: %(pessoas)s") % {"pessoas": ", ".join(map(nomes.pessoa, dados["equipe_por"]))})
    if dados.get("equipes_por"):
        partes.append(_("pôr no card a equipe: %(equipes)s") % {"equipes": ", ".join(map(nomes.equipe, dados["equipes_por"]))})
    if dados.get("equipe_tirar"):
        partes.append(_("tirar da equipe: %(pessoas)s") % {"pessoas": ", ".join(map(nomes.pessoa, dados["equipe_tirar"]))})
    if dados.get("sigilo"):
        partes.append(_("deixar o card secreto") if dados["sigilo"] == "secreto" else _("tirar o sigilo do card"))
    if (dados.get("tarefa") or {}).get("titulo"):
        partes.append(_("criar a tarefa %(tarefa)s") % {"tarefa": dados["tarefa"]["titulo"]})
    if (dados.get("card_filho") or {}).get("titulo"):
        partes.append(_("criar o card filho %(titulo)s") % {"titulo": dados["card_filho"]["titulo"]})
    if dados.get("modulos"):
        partes.extend(acoes_dos_modulos(regra.coluna.fluxo, dados))
    if dados.get("tirar_do_fluxo"):
        partes.append(_("tirar o card deste fluxo"))
    return partes
