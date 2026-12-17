"""Charts shared by the reports and the modules built on them (custom dashboards)."""

import math

from django.utils import formats
from django.utils.translation import ngettext


def dia_e_mes():
    """The short date without the year, in the order of the current language ("14/12" or "12/14")."""
    formato = formats.get_format("SHORT_DATE_FORMAT")
    return formato.replace("/Y", "").replace("Y/", "").replace(".Y", "").replace("-Y", "").replace("Y-", "")


def vazao(itens, rotulos=14):
    """The throughput chart, from a list of `{"de", "ate", "semanal", "total"}`: a column per week or month, on a scale
    whose top is an even whole number, with at most `rotulos` labels under the columns. `relatorios/_vazao.html`
    draws it."""
    maior = max((item["total"] for item in itens), default=0)
    topo = max(2, maior + maior % 2)
    curta = dia_e_mes()
    # with many columns, only every few gets its label under it, so the labels never touch
    passo = max(1, math.ceil(len(itens) / rotulos))
    primeira_maior = next((indice for indice, item in enumerate(itens) if item["total"] == maior), None)
    colunas = []
    for indice, item in enumerate(itens):
        if item["semanal"]:
            rotulo = formats.date_format(item["de"], curta)
            dica = ngettext(
                "Semana de %(dia)s: %(total)s card terminado", "Semana de %(dia)s: %(total)s cards terminados",
                item["total"],
            ) % {"dia": formats.date_format(item["de"], "SHORT_DATE_FORMAT"), "total": item["total"]}
        else:
            rotulo = formats.date_format(item["de"], "M")
            if indice == 0 or item["de"].month == 1:
                rotulo = formats.date_format(item["de"], "M Y")
            dica = ngettext(
                "%(mes)s: %(total)s card terminado", "%(mes)s: %(total)s cards terminados", item["total"]
            ) % {"mes": formats.date_format(item["de"], "YEAR_MONTH_FORMAT"), "total": item["total"]}
        altura = 100 * item["total"] / topo
        colunas.append(
            {
                **item,
                "rotulo": rotulo,
                "dica": dica,
                "altura": altura,
                # the value is written only on the first of the tallest columns and on the last one
                "com_valor": item["total"] > 0 and (indice == primeira_maior or indice == len(itens) - 1),
                "com_rotulo": indice % passo == 0,
            }
        )
    return {"colunas": colunas, "topo": topo, "meio": topo // 2, "semanal": bool(itens) and itens[0]["semanal"]}
