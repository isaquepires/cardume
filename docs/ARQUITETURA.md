# Arquitetura do Cardume

O Cardume é uma plataforma de código aberto (AGPL-3.0) para gestão do trabalho de equipes em **fluxos**. A unidade de trabalho é o **card**, que pode estar em **vários fluxos ao mesmo tempo**: o mesmo projeto pode andar no fluxo comercial, no de produção e no financeiro, cada um com a sua coluna, sem cópias.

Este documento descreve os conceitos, as decisões de arquitetura e o plano por fases. As funcionalidades e a paleta de cores (azul, verde, amarelo e vermelho sobre cinzas neutros) se inspiram no que já existe no mercado de gestão de fluxos de trabalho; o código, os textos, os nomes, o logotipo e o desenho das telas são próprios do projeto.

## Princípios

- **Auto-hospedável:** roda com Python e PostgreSQL, sem depender de serviço pago. Recursos opcionais (e-mail, armazenamento de arquivos, login social) usam padrões abertos (SMTP, S3, OIDC).
- **Um monolito modular:** um único projeto Django, com um app por área do domínio. Mais simples de instalar, testar e manter do que vários serviços.
- **Toda mudança de estado passa por um serviço:** as telas, a API e as automações chamam as mesmas funções de `servicos.py`, que validam, gravam o evento na linha do tempo e avisam quem precisa reagir.
- **Dados mínimos (LGPD):** o sistema guarda só o necessário para o trabalho; nada de rastreamento de terceiros.
- **Português primeiro:** a interface e o domínio estão em pt-BR, com tradução prevista pelo i18n do Django.

## Conceitos

| Conceito | O que é |
|---|---|
| Organização | O espaço de trabalho de uma empresa ou equipe. Todo dado pertence a uma organização. |
| Membro | Uma pessoa numa organização, com um papel: administrador, membro ou convidado. |
| Fluxo | Um quadro de colunas (kanban). Pode ser público na organização ou privado (só os membros do fluxo veem). |
| Coluna | Uma etapa do fluxo. Tem tipo (entrada, andamento ou finalizado), limite de WIP e tempo estimado de permanência. |
| Card | O item de trabalho: projeto, cliente, chamado, pedido. Tem número sequencial na organização, descrição, líder, equipe, tags, prazo, status (ativo, finalizado, cancelado), privacidade (secreto) e pode ter um card pai. |
| Vínculo | A presença de um card num fluxo: em qual coluna está, em que posição e desde quando. Um card tem no máximo um vínculo por fluxo, e quantos vínculos quiser em fluxos diferentes. |
| Tarefa | Algo a fazer, com responsável, prazo e prioridade, ligado ou não a um card. |
| Tag | Etiqueta colorida da organização, usada em cards para filtrar e, mais tarde, para condicionar automações. |
| Evento | Uma linha na linha do tempo do card: criação, comentário, movimentação, vínculo, mudança de status, tarefa concluída, edição. É também a base dos indicadores. |
| Contato *(fase 3)* | Cliente, fornecedor ou parceiro, ligado a cards; reúne o histórico de todos os cards dele. |
| Automação *(fase 2)* | Regra presa a uma coluna: quando um card entra nela (ou outro gatilho), depois de um tempo, se as condições valerem, executa ações. |
| Formulário *(fase 3)* | Página pública ou interna cujas respostas viram cards num fluxo. |
| Portal *(fase 6)* | Área onde os contatos (clientes) acompanham os cards publicados para eles e fazem pedidos. |

## Camadas

```
navegador (HTML + HTMX)        app móvel / integrações (fase 5)
        │                                   │
   views HTML (Django)               API REST (fase 5)
        └───────────────┬───────────────────┘
                 serviços (regras)
                        │  grava Evento e dispara sinais de domínio (após o commit)
        ┌───────────────┼───────────────┬──────────────┐
   automações       webhooks       notificações     indicadores
   (fase 2)         (fase 5)       (fase 3)         (lêem os Eventos)
                        │
                 modelos (PostgreSQL)
```

- **Modelos** (`models.py`): dados e consultas reutilizáveis, como `Fluxo.objects.visiveis_para(membro)` e `Card.objects.visiveis_para(membro)`.
- **Serviços** (`servicos.py`): as únicas funções que mudam o estado do trabalho (`criar_card`, `mover_card`, `vincular_card`, `comentar`...). Cada uma roda numa transação, grava um `Evento` e, depois do commit, dispara um sinal de `sinais.py` (`card_entrou_na_coluna`, `tarefa_concluida`...). Assim, as automações e os webhooks das próximas fases só precisam escutar os sinais, sem tocar nas telas.
- **Views:** recebem o pedido, resolvem a organização e o papel (`organizacoes/acesso.py`), chamam serviços e devolvem HTML. As partes dinâmicas usam HTMX (adicionar card sem recarregar, concluir tarefa) e um JavaScript pequeno e próprio para arrastar e soltar no quadro.

## Organizações e acesso

- Banco compartilhado: toda tabela do domínio tem `organizacao_id`, e as URLs começam por `/o/<slug>/`.
- Um único ponto resolve o acesso: o decorador `com_organizacao` busca a organização pelo slug, confere que a pessoa é membro (senão responde 404, para não revelar que a organização existe) e entrega `organizacao` e `membro` à view.
- Toda consulta parte de objetos já filtrados pela organização (`visiveis_para`), nunca de um `id` vindo da URL sozinho.
- Visibilidade:
  - **Fluxo privado:** só administradores e os membros do fluxo veem. **Convidados** só veem os fluxos de que são membros, mesmo os públicos.
  - **Card secreto:** só administradores e quem participa (líder, equipe, quem criou) veem.
  - Um card que só está em fluxos que a pessoa não vê fica invisível para ela, a não ser que ela participe dele.
- Papéis: o **administrador** gerencia membros, fluxos e tudo o mais; o **membro** cria e edita fluxos, cards e tarefas; o **convidado** vê e comenta, sem editar. Perfis de acesso finos ficam para a fase 5.

## Decisões técnicas

| Tema | Decisão | Por quê |
|---|---|---|
| Linguagem e framework | Python 3.14, Django 6.1 | Maduro, com admin, ORM, migrações, formulários e segurança prontos. |
| Banco | PostgreSQL | Transações e travas de linha (numeração de cards, reordenação), JSON para campos personalizados, buscas. |
| Interface | Templates do Django + HTMX + JavaScript próprio | Uma só aplicação para instalar, telas rápidas, sem etapa de build de front. |
| Login | django-allauth (e-mail e senha) | Cadastro, recuperação de senha e verificação de e-mail prontos; login social (Microsoft, Google, OIDC) entra só por configuração na fase 5. |
| Configuração | Variáveis de ambiente (`python-decouple`, `DATABASE_URL`) | Padrão de 12 fatores, fácil em qualquer hospedagem. |
| Estáticos | whitenoise | Sem precisar de servidor web separado para começar. |
| Fila e agendamento *(fase 2)* | `django.tasks` (a API de tarefas do Django) com um backend que grava no PostgreSQL | As automações com atraso precisam de agendamento; usar o banco evita exigir Redis. |
| Tempo real *(fase 6)* | Primeiro, atualização periódica por HTMX; depois, Server-Sent Events | Começa simples e não exige infraestrutura extra. |
| Arquivos *(fase 3)* | `django-storages` (S3 ou compatível, como MinIO), ou disco local | Funciona tanto auto-hospedado quanto na nuvem. |
| API *(fase 5)* | REST com tokens por organização e webhooks de saída assinados (HMAC) | Para o app móvel, integrações e ferramentas de BI. |

## Indicadores (fase 4)

Os indicadores saem dos `Eventos` de movimentação (vínculo, movimento, desvínculo), que guardam fluxo, coluna de origem, coluna de destino e o momento:

- **Lead time:** da entrada no fluxo até a chegada numa coluna do tipo finalizado.
- **Cycle time por coluna:** o tempo entre entrar e sair de cada coluna, comparado ao tempo estimado da coluna.
- **Throughput:** cards finalizados por período.
- **WIP:** cards em cada coluna, comparados ao limite.
- **Rankings:** por líder, membro e tag.

## Plano por fases

1. **Núcleo (feito):** organizações e membros; fluxos com colunas (tipo, limite de WIP, tempo estimado); cards com número, descrição, líder, equipe, tags, prazo, status, card pai e privacidade; um card em vários fluxos; quadro kanban com arrastar e soltar e filtros; tarefas; linha do tempo com comentários; painel pessoal; busca de cards.
2. **Automações:** regras por coluna (gatilho, atraso, condições, ações como vincular a outro fluxo, mudar status, inserir tags e tarefas, definir líder, criar card filho), sinalizações por cor (prazo, tempo na coluna, tempo sem interação), campos personalizados, tarefas recorrentes e grupos de tarefas, versões da descrição.
3. **Relacionamento:** contatos e grupos de contatos; formulários que criam cards; arquivos da organização e do card; calendário e eventos; convites por e-mail e notificações; e-mails para os contatos do card.
4. **Indicadores e relatórios:** os indicadores acima, relatório do fluxo, exportação em CSV e Excel, visão em Gantt.
5. **Integrações:** API REST, tokens, webhooks; login social (Microsoft, Google, OIDC); perfis de acesso; importação de dados.
6. **Portal e mobilidade:** portal do cliente com feed e identidade visual da organização; aplicativo instalável (PWA) e, depois, nativo; atualização em tempo real.

Em paralelo: imagem Docker e `docker compose` para auto-hospedagem.
