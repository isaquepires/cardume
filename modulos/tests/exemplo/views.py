from django.http import HttpResponse

from organizacoes.acesso import com_organizacao


@com_organizacao(modulo="exemplo", permissao="exemplo.ver")
def inicio(request, organizacao, membro):
    return HttpResponse(f"Página do exemplo em {organizacao.nome}")
