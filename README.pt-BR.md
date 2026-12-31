<!-- Links and images use full addresses because this file is also the Home page of the repository's wiki. -->
<p align="center">
  <img src="https://raw.githubusercontent.com/isaquepires/cardume/main/docs/images/cardume-logo.png" alt="Cardume" width="290">
</p>

<p align="center"><a href="https://github.com/isaquepires/cardume/blob/main/README.md">English</a> | <strong>Português</strong></p>

<p align="center">Gestão do trabalho em equipe, de código aberto e para hospedar no seu servidor, organizada em <strong>fluxos</strong>.</p>

<p align="center"><em>"Feito com vibe coding, como peixe no rio: só segue o fluxo."</em></p>

![O quadro do fluxo Comercial, ao lado do menu com os fluxos por categoria: cada coluna é uma etapa, e a coluna "Proposta enviada" está amarela porque tem 4 cards para um limite de 3. Abaixo do nome das duas últimas colunas está a soma das propostas. Os cards que pedem atenção ficam amarelos e os que pedem ação, vermelhos, com o motivo escrito neles: atrasado, parado há 8 dias, vence em 2 dias. Cada card mostra as pessoas e o prazo no alto, o valor da proposta, um campo personalizado deste fluxo, os contatos e as tags; um está marcado como aguardando, e alguns têm uma imagem de capa](https://raw.githubusercontent.com/isaquepires/cardume/main/docs/images/pt-BR/board.png)

No Cardume, cada projeto, cliente, chamado ou pedido é um **card**, e o mesmo card pode estar em **vários fluxos ao mesmo tempo**: o projeto de um cliente passa pelo fluxo de vendas, pelo de produção e pelo de cobrança, cada um na sua etapa, sem cópias. Tudo o que acontece com um card fica na linha do tempo dele.

A interface está em português do Brasil e em inglês. Ela segue o idioma do navegador, e cada pessoa pode trocar no menu da conta.

> Situação: **fases 1 a 6 prontas; os aplicativos nativos ficam para depois**: um núcleo com perfis de acesso, registro de auditoria e atendimento aos pedidos de titulares de dados e, sobre ele, automações, sinais de cor, campos personalizados, tarefas recorrentes, versões da descrição, modelos de fluxo, visão em lista e ações em lote. A fase 3 trouxe os contatos, os formulários, os arquivos, a agenda, os convites, as notificações por e-mail, os e-mails para os contatos de um card e a caixa de atendimento. A fase 4 trouxe um relatório para cada fluxo, o registro de horas nos cards, os downloads em Excel, uma visão Gantt e os painéis de indicadores. A fase 5, de integrações, trouxe uma API REST, webhooks assinados, a entrada com contas da empresa, as pessoas entrando e saindo com o diretório da empresa, a importação de dados de planilhas e do Trello e o WhatsApp. A fase 6 trouxe um portal para os seus clientes, um aplicativo que cada pessoa pode instalar e páginas que se atualizam sozinhas. Uma equipe pequena já consegue usar (veja o [roadmap](https://github.com/isaquepires/cardume/blob/main/docs/ARCHITECTURE.md#roadmap), em inglês).

## Recursos

- **Organizações** com **perfis de acesso**: administrador, membro e convidado já vêm prontos, e os administradores criam os seus marcando o que cada perfil pode fazer. Os administradores adicionam pessoas pelo e-mail: quem ainda não tem conta, ou nunca confirmou o e-mail dela, recebe um **convite** por e-mail, que vale por 14 dias. As pessoas podem ser juntadas em **equipes**: um fluxo privado abre para uma equipe inteira e acompanha quem entra e sai dela, a equipe entra de uma vez num card, e `@Design` num comentário chama todos dela. Um **registro de auditoria** mostra aos administradores quem mudou pessoas, perfis, configurações e fluxos.
- **Fluxos** como quadros kanban, públicos ou privados, com colunas de entrada, andamento e finalizado, **limites de WIP** (a coluna enche como um nível de água e fica amarela quando passa do limite) e um **tempo previsto** por coluna (o card ganha um aviso quando fica tempo demais). A coluna também pode ter um responsável, avisado quando um card chega, e **instruções** que abrem no alto dela e na página dos seus cards. O quadro continua rápido com anos de cards entregues: cada coluna mostra os que importam agora, e os mais antigos ficam a um clique.
- **Cards** com número sequencial, descrição, líder, equipe, tags, prazo, status (ativo, aguardando alguém, finalizado, cancelado), card pai e cards filhos, e a opção de deixar um card secreto.
- **Cópias de um card**, até dez de uma vez, com as tarefas, as pessoas, os campos personalizados e os contatos: guarde um card modelo e copie-o sempre que o mesmo tipo de trabalho voltar.
- **Um card em vários fluxos**, movido de forma independente em cada um.
- **Visão em lista** de cada fluxo: uma tabela que se ordena pelas colunas, com os filtros do quadro, os sinais de cor e os campos personalizados do quadro como colunas, onde você marca cards para mover, pôr ou tirar uma tag, definir o líder ou mudar o status de uma vez. Os cards saem numa planilha do Excel ou em CSV.
- **Cronograma** de cada fluxo, em gráfico de Gantt: cada card é uma barra do início ao prazo, agrupada por coluna, em 5 semanas, 3 meses ou 6 meses, com o dia de hoje marcado e os sinais de cor dos cards. O início e o prazo de um card mudam ali mesmo.
- **Painéis de indicadores** montados pela equipe: números de cards com filtros (atrasados, que vencem na semana, com uma tag, liderados por quem está vendo), cards por coluna, líder, tag, status ou fluxo, cards terminados por semana, o lead time e listas de cards, lado a lado. Um painel pode ser mostrado para a organização ou ficar só para quem o montou, e pode começar pelos indicadores sugeridos para um fluxo. Cada pessoa vê os números dos cards que pode ver.
- **Arrastar e soltar** no quadro, também pelo teclado (Alt + setas), com filtros por texto, tag, líder, status e prazo. Um conjunto de filtros pode ser **salvo** com um nome, só para você ou para todos que veem o fluxo.
- **Atualização ao vivo:** um quadro, uma lista, um cronograma ou um card aberto mostra em poucos segundos o que outras pessoas mudam, sem recarregar a página nem mexer no que você está escrevendo.
- **Tarefas** com descrição, responsável, prazo (com hora, se importar), prioridade e tags, dentro de um card (em grupos com nome, cada um com o seu progresso) ou avulsas, e privadas se você quiser, mais a página "Minhas tarefas" (atrasadas, hoje, próximas). Uma tarefa pode ser um **marco de entrega**, com um losango no card, na agenda e no cronograma, e uma que cresceu vira um card, com o que já tinha. Marque várias para concluí-las ou mudar o prazo, o responsável, a prioridade ou as tags de uma vez.
- Uma **linha do tempo** em cada card, com comentários e o registro automático de cada mudança: criação, movimentações, vínculos com fluxos, status, edições e tarefas. Num comentário, o @ chama pessoas pelo nome, com sugestões enquanto você digita; um comentário pode ser editado ou apagado.
- **Links e formatação simples** nas descrições, nos comentários e nas mensagens: os links são clicáveis, e `*negrito*`, `_itálico_`, `~riscado~` e listas funcionam como nos aplicativos de conversa.
- Um **menu lateral** com os fluxos por categoria, cada um com a sua cor, e os seus favoritos no alto.
- Um **painel** pessoal e uma só **busca** para fluxos, cards, tarefas, contatos, arquivos e compromissos, sem precisar de acento nem da frase exata.
- A interface inteira em **português e inglês**, datas incluídas, pronta para mais idiomas.
- **Marca branca:** o nome, a cor e o logo do seu produto em toda a instalação, e a cor, o logo e o domínio próprios de cada organização, com HTTPS automático.
- **As palavras do seu trabalho:** cada organização pode chamar os cards e os fluxos como o seu trabalho chama (chamados, negócios, candidatos; funis), em português e em inglês, em todas as telas.
- **Automações** nas colunas de cada fluxo: quando um card entra, sai, tem uma certa tarefa concluída ou todas elas, na hora ou depois de uma espera (que pode contar só o horário de trabalho), e se as condições valem, o Cardume move o card, coloca em outro fluxo, muda o status, o prazo ou as tags, define o líder e a equipe, deixa o card secreto, cria tarefas ou um card filho, ou o tira do fluxo. Uma coluna pode ficar fechada às pessoas, para que só as automações, os formulários e os e-mails ponham cards nela. Com os outros módulos ligados, o Cardume também preenche campos personalizados, põe um contato no card, manda e-mail aos contatos do card, escreve para eles no portal do cliente e põe no card um grupo de tarefas pronto. Cada execução aparece na linha do tempo do card e no histórico de automações do fluxo.
- **Sinais de cor** no quadro: o card fica amarelo quando o prazo está perto ou quando está parado há alguns dias, e vermelho quando está atrasado, parado há mais tempo ou muito acima do tempo previsto da coluna, com o motivo escrito nele. Cada fluxo define os próprios limites.
- **Campos personalizados** por fluxo: texto curto ou longo, número, data, uma ou várias opções de uma lista, sim ou não, link ou uma pessoa. Eles são preenchidos na página do card, cada mudança vai para a linha do tempo, e os que você marcar aparecem no quadro. Um número pode ser somado no alto de cada coluna: o valor das propostas em aberto, por exemplo.
- **Tarefas recorrentes:** uma tarefa pode se repetir todo dia, toda semana, todo mês ou todo ano; quando ela é concluída, a próxima é criada com o prazo seguinte.
- **Histórico da descrição:** cada mudança na descrição de um card fica guardada, com quem mudou e quando; dá para ver o que mudou e voltar a um texto anterior.
- **Kits de uso:** uma escolha prepara a organização para um tipo de trabalho (agência de comunicação, atendimento ao cliente, vendas, equipe de conteúdo, recrutamento ou só tarefas): liga os módulos que esse trabalho usa, pode desligar os outros e cria as tags e os fluxos, prontos com colunas, campos personalizados, automações e sinais de cor.
- **Modelos de fluxo:** comece um fluxo de um modelo pronto ou de um seu; o modelo guarda as colunas, os limites e os tempos previstos e também os campos personalizados, as automações e os limites dos sinais de cor do fluxo. Os grupos de tarefas prontos fazem o mesmo dentro do card: guarde uma vez as tarefas de um briefing ou de uma entrega e ponha todas com um clique.
- **Só o que você usa:** cada organização pode desligar recursos do núcleo de que não precisa (a visão em lista, um card em vários fluxos, cards filhos, grupos de tarefas, várias tarefas de uma vez, tags em tarefas, marcos de entrega, transformar tarefas em cards, tarefas privadas, cards secretos), para as telas ficarem simples.
- **Contatos:** clientes, fornecedores e parceiros, pessoas e empresas, em grupos, com os campos que a sua empresa precisar, e ligados aos cards; a página de cada contato junta todos os cards e e-mails dele, cada card manda e-mails aos seus contatos e guarda a conversa, e os dados de um contato podem ser baixados ou apagados quando a pessoa pedir.
- **Formulários:** páginas com perguntas, públicas ou para a equipe, cujas respostas viram cards num fluxo, como um pedido de orçamento. Quem responde pode anexar arquivos, e as respostas podem criar o contato e preencher os campos personalizados do card. Baixe todas em Excel ou CSV. Protegidas contra robôs sem rastrear ninguém.
- **Arquivos** nos cards e da organização, guardados no banco junto com todo o resto, então um só backup guarda tudo; com limite por arquivo e cota de espaço por organização. Uma imagem do card pode ir na capa dele no quadro.
- **Agenda:** compromissos de um card ou da equipe, privados se for preciso, num calendário do mês com os prazos de cards e tarefas; cada pessoa acompanha a sua no Google Agenda, no Outlook ou no celular por um link só dela.
- **Caixa de atendimento:** um endereço de e-mail da organização; cada conversa nova vira um card na coluna que você escolher, com o remetente como contato, e as respostas, de um lado e do outro, ficam no card.
- **WhatsApp:** o número da empresa na plataforma oficial da Meta, com um app próprio lá. Cada conversa nova vira um card, a equipe responde pela página dele e vê se a mensagem foi entregue e lida, e as fotos e os documentos que as pessoas mandam vão para os arquivos do card. Fora das 24 horas em que o WhatsApp deixa responder à vontade, ele manda os modelos que a Meta aprovou. A Meta cobra pelas mensagens. O módulo começa desligado. Veja [o passo a passo](https://github.com/isaquepires/cardume/blob/main/docs/WHATSAPP.md) (em inglês).
- **Portal do cliente:** os seus clientes acompanham o trabalho feito para eles numa página com a sua marca, sem senha: escrevem o e-mail e recebem um link para entrar. Eles veem só os cards que você publicar para eles, com o título, o texto, a etapa e o prazo que você escolher mostrar, conversam com a equipe sobre cada um, trocam arquivos e fazem pedidos, que viram cards. As mensagens novas chegam a eles por e-mail. Começa desligado; os kits de agência e de atendimento o ligam. Veja [como funciona](https://github.com/isaquepires/cardume/blob/main/docs/ARCHITECTURE.md#client-portal) (em inglês).
- **Aplicativo no celular:** cada pessoa pode instalar o Cardume da organização no celular ou no computador, direto do navegador, com o nome, a cor e o ícone da organização. Veja [como funciona](https://github.com/isaquepires/cardume/blob/main/docs/ARCHITECTURE.md#installable-app) (em inglês).
- **Notificações**, num sino no topo de todas as páginas e por e-mail: a pessoa fica sabendo quando alguém dá uma tarefa para ela, a faz líder de um card ou a inclui na equipe dele, a chama com @, comenta nos cards de que ela participa, move os cards que ela lidera ou a inclui num compromisso. No e-mail, o que acontece perto vem junto numa mensagem só, sem o que ela já viu, no idioma de cada pessoa. Cada uma escolhe o que recebe em cada lugar.
- **Relatórios:** o relatório de cada fluxo mostra quantos cards terminam por semana ou por mês, o lead time (a mediana e o tempo em que 85% dos cards terminam), o tempo que os cards passam em cada coluna contra o previsto, os cards em cada coluna contra o limite de WIP e os mesmos números por líder, pessoa da equipe e tag, nos últimos 30, 90 ou 365 dias ou nas datas que você escolher. Os cards por trás dele saem numa planilha do Excel ou em CSV.
- **Registro de horas:** cada pessoa registra o tempo que trabalhou num card, digitando `1h30` ou `45min` ou com um cronômetro que corre enquanto ela trabalha, e um card pode ter horas previstas. Cada pessoa tem a sua folha de horas da semana, e os administradores veem as horas da equipe por card e por pessoa e as baixam em Excel ou CSV. Começa desligado; os kits de agência e de atendimento o ligam.
- **API REST** para outros sistemas (uma planilha, um ERP, um script, uma ferramenta de BI) lerem e mudarem os fluxos, cards, comentários e tarefas. Cada pessoa cria as próprias chaves de acesso, somente leitura se quiser, que agem com o acesso dela e podem ser revogadas a qualquer momento; os administradores veem todas as chaves da organização. Começa desligada. Veja a [referência da API](https://github.com/isaquepires/cardume/blob/main/docs/API.md) (em inglês).
- **Webhooks** avisam outros sistemas quando um card é criado, editado, movido ou comentado, muda de status ou ganha ou conclui uma tarefa: o Cardume manda um POST assinado com um segredo (HMAC-SHA256) para o endereço que você der, de todos os fluxos ou de um só. Entregas que falham são tentadas de novo por cerca de dois dias, e um webhook cujas entregas continuam falhando se desliga sozinho. A página dele mostra as últimas entregas, envia um teste e reenvia uma que falhou. Só endereços públicos com HTTPS são aceitos. Começa desligado. Veja [Webhooks](https://github.com/isaquepires/cardume/blob/main/docs/API.md#webhooks) (em inglês).
- **Entrada com a conta da empresa:** as pessoas entram com a conta do Google Workspace, do Microsoft Entra ID ou de outro provedor OpenID Connect ou SAML, sem outra senha. A organização comprova o domínio dos e-mails com um registro no DNS, testa o provedor antes de ligar e pode exigir essa entrada das pessoas dela ou deixar que entrem sem convite. Começa desligada. Veja [o passo a passo](https://github.com/isaquepires/cardume/blob/main/docs/SSO.md) (em inglês).
- **Diretório da empresa:** o Microsoft Entra ID, o Okta ou outro diretório que fale SCIM 2.0 põe as pessoas na organização, mantém o nome e o e-mail delas em dia, dá o perfil de acesso pelos grupos e tira quem saiu da empresa. Ele só alcança quem tem e-mail num domínio que a organização comprovou ser dela, e nunca faz alguém administrador. Começa desligado. Veja [o passo a passo](https://github.com/isaquepires/cardume/blob/main/docs/SCIM.md) (em inglês).
- **Importação de dados:** os cards entram a partir de uma planilha (Excel ou CSV, de qualquer ferramenta) ou de um quadro do Trello, com as listas, as checklists, as etiquetas e os comentários, num fluxo novo ou num que você já tem. O Cardume adivinha para onde vai cada coluna, inclusive os campos personalizados, e mostra o que vai criar e o que não entendeu antes de gravar. Ninguém recebe avisos, as automações não rodam, e uma importação pode ser desfeita: os cards que ninguém usou desde então são apagados. Os contatos entram do mesmo jeito, de uma planilha ou do que o Google Contatos e o Outlook exportam.
- **Módulos:** recursos opcionais se encaixam num núcleo pequeno; cada organização liga ou desliga cada um, e os que dizem respeito aos fluxos (campos personalizados, automações, sinais de cor, relatórios, registro de horas, cronograma) também podem ser desligados num fluxo só. As automações, os sinais de cor, os campos personalizados, as tarefas recorrentes, as versões da descrição, os modelos de fluxo com os kits de uso, os relatórios, o registro de horas, o cronograma, os painéis de indicadores, a API, os webhooks, a entrada com a conta da empresa, o diretório da empresa, a importação de dados, o WhatsApp, o portal do cliente, o aplicativo instalável e a atualização ao vivo são os primeiros.
- **Seus dados, sua decisão (LGPD, GDPR):** qualquer pessoa baixa tudo o que o Cardume guarda sobre ela, ou apaga a própria conta, em Minha conta.

## Telas

Estas telas usam os dados inventados do comando `criar_exemplo`.

**O mesmo card em outro fluxo.** O fluxo Produção tem alguns dos mesmos cards do fluxo Comercial, cada um na sua etapa. O card #3 está vermelho porque está há 5 dias na coluna "Revisão do cliente", mais que o dobro das 48 horas previstas para ela. A linha "Aprovado pelo cliente" é um campo personalizado deste fluxo.

![O quadro do fluxo Produção com quatro colunas, de Briefing a Entregue: a Revisão do cliente tem uma responsável e instruções para abrir, um card vence em 2 dias e outro está muito acima do tempo previsto](https://raw.githubusercontent.com/isaquepires/cardume/main/docs/images/pt-BR/production.png)

**A visão em lista.** O mesmo fluxo Comercial como uma tabela que se ordena por qualquer coluna, com os sinais de cor e o valor da proposta. Os cards marcados podem ser movidos, receber tags, um líder ou um status de uma vez, e a lista sai em Excel ou CSV.

![O fluxo Comercial em lista: uma tabela de cards com coluna, status, líder, prazo, tarefas, tags, valor da proposta e sinais, abaixo de uma barra de ações em lote e dos links para baixar](https://raw.githubusercontent.com/isaquepires/cardume/main/docs/images/pt-BR/list.png)

**A página do card.** As pessoas, o prazo, o status, os marcos de entrega e os fluxos no alto, e as tarefas em grupos abaixo. A conversa fica ao lado: os comentários e cada mudança registrada, inclusive os e-mails com o cliente, ou só os comentários.

![A página do card #1: o líder, a equipe, o prazo e o status, um marco de entrega com a hora, os dois fluxos em que ele está, as tarefas em dois grupos e, ao lado, a linha do tempo, com a caixa para um comentário novo e um comentário da Bia Lima](https://raw.githubusercontent.com/isaquepires/cardume/main/docs/images/pt-BR/card.png)

Embaixo das tarefas ficam os detalhes, cada um de um módulo que pode ser desligado: os compromissos e arquivos do card, os campos personalizados de cada fluxo, os cards filhos, os contatos, as horas e o portal do cliente.

![Os detalhes do card #1: o briefing na agenda, os campos personalizados de cada fluxo, 54 das 60 horas previstas com um cronômetro ligado, um card filho, dois arquivos, um deles na capa, os contatos com o link para os 2 e-mails e a última mensagem do portal do cliente](https://raw.githubusercontent.com/isaquepires/cardume/main/docs/images/pt-BR/card-details.png)

**Um contato.** A página da padaria: os campos que a agência guarda dos clientes, a pessoa dela, os cards sobre ela com os fluxos, os e-mails com ela, as últimas linhas das linhas do tempo desses cards e a opção de baixar ou apagar os dados do contato quando a pessoa pedir.

![A página do contato Padaria Pão Quente: o segmento e o fim do contrato, a pessoa dela, o card, os dois e-mails, o histórico desse card e o painel de dados pessoais](https://raw.githubusercontent.com/isaquepires/cardume/main/docs/images/pt-BR/contact.png)

**E-mails com os contatos.** A conversa do card #1 com a padaria: o e-mail da agência, escrito no card, e a resposta da Marta, que a caixa de atendimento trouxe de volta para o mesmo card.

![Os e-mails do card #1: o e-mail da agência para Marta Lopes e a resposta dela, marcada como recebida](https://raw.githubusercontent.com/isaquepires/cardume/main/docs/images/pt-BR/emails.png)

**O portal do cliente.** O que a Marta, da padaria, vê depois de entrar com um link: o projeto dela, com a etapa e o prazo, e as últimas novidades.

![O portal da agência como a Marta Lopes o vê: o site novo da padaria, na etapa Criação, e as novidades ao lado, com a resposta dela e a mensagem da equipe](https://raw.githubusercontent.com/isaquepires/cardume/main/docs/images/pt-BR/portal.png)

**O painel.** O que precisa da pessoa agora vem primeiro: as tarefas atrasadas e as de hoje. Depois, as próximas (a renovação do domínio se repete todo ano), os cards em que ela está, com o fluxo e a coluna de cada um, a agenda e as horas dela, com o cronômetro ligado no card #1.

![Painel com uma tarefa atrasada e duas de hoje no alto e, depois, as próximas tarefas, os cards da pessoa, a agenda e as horas dela, com um cronômetro ligado](https://raw.githubusercontent.com/isaquepires/cardume/main/docs/images/pt-BR/dashboard.png)

**A agenda.** Os compromissos do mês, de cards ou da equipe (o dentista é um compromisso privado), com os prazos dos cards e das tarefas e os marcos de entrega. Cada pessoa acompanha os seus no Google Agenda, no Outlook ou no celular.

![A agenda de dezembro: compromissos como a reunião de equipe e o briefing com a padaria, os prazos de cards e tarefas, um marco de entrega e o dia de hoje marcado](https://raw.githubusercontent.com/isaquepires/cardume/main/docs/images/pt-BR/calendar.png)

**Automações.** As regras de cada coluna, em palavras, e o que elas fizeram. Aqui um card vai para Criação quando o cliente aprova o briefing, e depois de dois dias de trabalho em Revisão do cliente o líder ganha uma tarefa para cobrar o retorno.

![As automações do fluxo Produção: uma regra na coluna Briefing que espera uma tarefa, uma na coluna Revisão do cliente que conta o tempo de trabalho e a execução que moveu o card #9 para Criação](https://raw.githubusercontent.com/isaquepires/cardume/main/docs/images/pt-BR/automations.png)

**Relatórios.** O fluxo Comercial nos últimos 90 dias: 13 cards fechados, um lead time mediano de 12 dias e quantos fecharam em cada semana. Abaixo, o tempo que os cards passam em cada coluna contra o previsto e os cards em cada coluna agora: Proposta enviada passou do limite de 3. Mais abaixo, os mesmos números por líder, pessoa da equipe e tag, e os cards saem em Excel ou CSV.

![O relatório do fluxo Comercial: cards terminados por semana em 90 dias, o lead time mediano de 12 dias, o tempo em cada coluna com o previsto de Reunião marcada e Proposta enviada acima do limite de WIP](https://raw.githubusercontent.com/isaquepires/cardume/main/docs/images/pt-BR/report.png)

**Folha de horas.** A semana da Bia: as horas em cada card, dia a dia, com o dia de hoje marcado. Cada pessoa vê a sua; os administradores escolhem a de qualquer pessoa, e as horas da equipe somam tudo por card e por pessoa num período.

![A folha de horas de Bia Lima na semana: 14 horas no card #1 em quatro dias e 1 hora no card #9, 15 horas ao todo, com cada registro listado abaixo](https://raw.githubusercontent.com/isaquepires/cardume/main/docs/images/pt-BR/timesheet.png)

**Cronograma.** A Produção em cinco semanas: cada card é uma barra do início ao prazo, abaixo da coluna em que está, com o dia de hoje marcado. O #1 está amarelo, vence em 2 dias, e o losango dele é um marco de entrega; o #3 está vermelho, muito acima do tempo previsto na revisão do cliente. As datas de um card mudam ali mesmo, em "Datas".

![O fluxo Produção em gráfico de Gantt de cinco semanas, de 21 de dezembro a 24 de janeiro: as barras dos cards #11, #1 e #3 agrupadas por coluna, um marco na barra do #1 e uma linha no dia de hoje](https://raw.githubusercontent.com/isaquepires/cardume/main/docs/images/pt-BR/gantt.png)

**Painéis de indicadores.** O painel da agência, mostrado para todos: cards atrasados, propostas em aberto, o lead time da produção, projetos entregues por semana, a produção por coluna, os cards por líder e o que vence nos próximos 7 dias. Qualquer pessoa pode montar o seu, e um painel novo pode começar pelos indicadores sugeridos para um fluxo.

![O painel Visão da agência: os números de cards atrasados e de propostas em aberto, o lead time da produção de 8,5 dias, um gráfico de projetos entregues por semana, barras de cards por coluna e por líder e uma lista dos cards que vencem nos próximos 7 dias](https://raw.githubusercontent.com/isaquepires/cardume/main/docs/images/pt-BR/metrics.png)

**Kits de uso.** Uma escolha prepara a organização para um tipo de trabalho: liga os módulos que ele usa e cria os fluxos, prontos com colunas, campos personalizados, automações e sinais de cor. Aplicar um kit é escolha de administrador e não mexe nos fluxos que já existem.

![A página de kits de uso: agência de comunicação, atendimento ao cliente, vendas e equipe de conteúdo, cada um com os módulos que liga, os fluxos com as colunas e as tags](https://raw.githubusercontent.com/isaquepires/cardume/main/docs/images/pt-BR/kits.png)

**No celular.** As colunas rolam para o lado e o menu abre por um botão.

<img src="https://raw.githubusercontent.com/isaquepires/cardume/main/docs/images/pt-BR/phone.png" alt="O quadro do fluxo Comercial na tela de um celular" width="320">

## Como rodar

Você precisa do Python 3.14 ou 3.15 e do PostgreSQL.

```bash
python3.14 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
cp .env.example .env    # preencha SECRET_KEY, ponha DEBUG=True e ajuste DATABASE_URL
createdb cardume
.venv/bin/python manage.py migrate
.venv/bin/python manage.py runserver
```

Abra http://localhost:8000 e crie sua conta e sua organização.

Para explorar com dados inventados (uma agência com dois fluxos, cards, tarefas, campos personalizados, automações e quatro pessoas), rode `.venv/bin/python manage.py criar_exemplo` e vá para `/o/exemplo/`. O comando só funciona com `DEBUG=True` e diz com qual conta entrar.

### Com Docker Compose

O jeito mais curto de pôr o Cardume num servidor; [docs/SERVER.md](https://github.com/isaquepires/cardume/blob/main/docs/SERVER.md) (em inglês) vai passo a passo desde um servidor vazio, com o DNS, o firewall e a primeira conta. O `compose.yaml` sobe o PostgreSQL, o Cardume (que aplica as migrações ao iniciar), o processo de fundo dele (que roda as automações com espera, envia as notificações por e-mail e lê a caixa de atendimento) e, com `--profile https`, o [Caddy](https://caddyserver.com), que obtém e renova sozinho o certificado HTTPS.

```bash
git clone https://github.com/isaquepires/cardume.git
cd cardume
cp .env.example .env
```

Assim você acompanha a `main`, que muda conforme o trabalho anda. Para ficar numa versão fixa, escolha uma nas [versões publicadas](https://github.com/isaquepires/cardume/releases) e rode `git checkout v0.6.0` (com o nome dela) antes de seguir.

`sh deploy/preparar.sh cardume.exemplo.com.br` (com o seu endereço, no lugar do `cp`) preenche tudo abaixo menos o e-mail, com o cadastro só por convite. À mão, no `.env`:

- `SECRET_KEY` e `SENHA_DO_BANCO`: gere cada um com `python3 -c "import secrets; print(secrets.token_urlsafe(50))"`.
- `ALLOWED_HOSTS` e `DOMINIO`: o seu domínio, que já deve apontar para o servidor, com as portas 80 e 443 abertas.
- `ACESSO_POR_HTTPS=True` e `PROXY_COM_HTTPS=True`.
- `ENDERECO_DO_SITE`: `https://` e o seu domínio, para os links das notificações por e-mail.
- E-mail por SMTP, como na lista mais abaixo, e as variáveis `CAIXA_*` se quiser a caixa de atendimento.

Depois:

```bash
docker compose --profile https up -d --build
```

Sem `--profile https`, o Cardume escuta só em http://127.0.0.1:8000, para quem já tem um proxy na frente. No dia a dia:

| Para | Rode |
|---|---|
| Atualizar, acompanhando a `main` | `git pull && docker compose --profile https up -d --build` |
| Atualizar para outra versão publicada | `git fetch --tags && git checkout v0.6.0 && docker compose --profile https up -d --build`, com o nome da versão nova |
| Acompanhar os logs | `docker compose logs -f app trabalhador` |
| Fazer backup do banco | `docker compose exec -T banco pg_dump -U cardume --format=custom cardume > cardume.dump` (restaurar, agendar e o que mais guardar: [docs/BACKUP.md](https://github.com/isaquepires/cardume/blob/main/docs/BACKUP.md), em inglês) |

Faça um backup antes de atualizar: as migrações mudam o banco quando o Cardume inicia, e voltar a uma versão anterior exige restaurar o backup. O banco fica no volume `cardume_banco`, que sobrevive às atualizações e ao `docker compose down` (mas não ao `down --volumes`).

### Em produção sem Docker

- `DEBUG=False`, uma `SECRET_KEY` longa, `ALLOWED_HOSTS` com o seu domínio e `ACESSO_POR_HTTPS=True` (mais `PROXY_COM_HTTPS=True` e `CSRF_TRUSTED_ORIGINS` quando houver um proxy com TLS na frente).
- E-mail por SMTP (`EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend` e as variáveis `EMAIL_*`), para o cadastro, a troca de senha, os convites e o portal do cliente, em que se entra por um link mandado por e-mail.
- `python manage.py collectstatic` antes de iniciar, e o servidor com `gunicorn config.wsgi`.
- O processo de fundo, `python manage.py trabalhador`, sempre rodando ao lado do servidor (systemd, supervisor...): é ele que faz as automações com espera, envia as notificações por e-mail e os e-mails do portal do cliente e lê a caixa de atendimento.
- `ENDERECO_DO_SITE` com o endereço do site (`https://` e o seu domínio), para os links dos e-mails que o processo de fundo envia.
- Para a caixa de atendimento, uma caixa de e-mail que aceite endereços com "+" (a maioria aceita, Gmail e Microsoft 365 inclusive): `CAIXA_ENDERECO` com o endereço dela e `CAIXA_IMAP_SERVIDOR`, `CAIXA_IMAP_USUARIO` e `CAIXA_IMAP_SENHA` (uma senha de app, onde o provedor tiver); o processo de fundo lê a caixa a cada 2 minutos. Cada organização ganha um endereço próprio nela. Sem essas variáveis, a página da caixa avisa que ela não está configurada, e o resto funciona.
- Para o WhatsApp, nada além do HTTPS, do `ENDERECO_DO_SITE` e do processo de fundo: cada organização conecta o próprio número, como em [docs/WHATSAPP.md](https://github.com/isaquepires/cardume/blob/main/docs/WHATSAPP.md) (em inglês).
- Confira tudo com `python manage.py check --deploy --fail-level WARNING`.
- Faça backup do banco todo dia: veja o [docs/BACKUP.md](https://github.com/isaquepires/cardume/blob/main/docs/BACKUP.md). O [SECURITY.md](https://github.com/isaquepires/cardume/blob/main/SECURITY.md) tem uma lista curta para rodar o Cardume com segurança (os dois em inglês).

### Sua marca e seus módulos

- `MARCA_NOME`, `MARCA_COR` e `MARCA_LOGO` dão à instalação o nome, a cor principal e o ícone do seu produto. Os administradores de cada organização podem definir o nome, a cor e o logo dela em **Configurações**.
- `CODIGO_FONTE` é o endereço do código-fonte, com link no rodapé de todas as páginas. Se você mudar o código, aponte para o seu repositório: a AGPL exige oferecer o código a todos que usam a sua versão pela rede.
- `DOMINIOS_PROPRIOS=True` deixa uma organização atender no próprio endereço, com a marca dela desde a página de entrada. Aponte o DNS do domínio para o servidor, cadastre o domínio na organização pelo admin (`/admin/`) e, com o Caddy (`--profile https`), o certificado HTTPS sai na primeira visita. Mantenha os seus próprios hosts em `ALLOWED_HOSTS`: os outros só são aceitos se uma organização for dona deles.
- `CADASTRO_ABERTO` (padrão `True`): com `False`, só quem foi convidado para uma organização cria conta. A primeira é feita no servidor, com `python manage.py createsuperuser`.
- `MODULOS` lista os módulos da instalação; vazio, vale os que vêm com o Cardume (hoje, a agenda, os arquivos, a caixa de atendimento, as automações, os sinais de cor, os contatos, os campos personalizados, os formulários, as notificações, as tarefas recorrentes, os relatórios, o registro de horas, o cronograma, os painéis de indicadores, a API REST, os webhooks, a entrada com a conta da empresa, o diretório da empresa, a importação de dados, o WhatsApp, o portal do cliente, o aplicativo instalável, a atualização ao vivo, as versões da descrição e os modelos de fluxo), e `nenhum` deixa só o núcleo. Os administradores de cada organização ligam ou desligam cada módulo em **Configurações**. Veja [Modules](https://github.com/isaquepires/cardume/blob/main/docs/ARCHITECTURE.md#modules) (em inglês) para escrever o seu.
- **Planos:** para oferecer pacotes diferentes, crie planos no admin, cada um com os módulos que inclui, e coloque as organizações neles. Uma organização sem plano usa todos os módulos instalados; o plano padrão, se você marcar um, vai para as organizações novas.
- `ARQUIVOS_COTA_MB` (1024 por padrão) é quanto cada organização pode guardar em arquivos, e `ARQUIVOS_TAMANHO_MAXIMO_MB` (20), o maior arquivo. Um plano pode dar outra cota às suas organizações. Os arquivos ficam no banco, então entram no backup dele.
- `WEBHOOKS_REDE_INTERNA` (`False` por padrão): `True` deixa os webhooks chamarem endereços da sua rede interna, também por HTTP, para integrar com os seus próprios sistemas. Sem isso, eles só chamam endereços públicos com HTTPS.
- `SSO_REDE_INTERNA` (`False` por padrão): o mesmo para os provedores de entrada das empresas, quando um deles só existe na sua rede interna.
- `WHATSAPP_API` é o endereço da API da Meta, com a versão (`https://graph.facebook.com/v27.0`). Mude-o para passar a uma versão mais nova, ou para um servidor seu, em testes.
- `AOVIVO_SEGUNDOS` (padrão 5, no mínimo 2) é de quantos em quantos segundos um quadro ou um card aberto pergunta ao servidor se mudou. Um número maior pesa menos no servidor e mostra mais tarde o que os outros mudaram.

Você pode rodar o Cardume com outro nome; mantenha os avisos de licença e o link para o código-fonte, e não apresente uma versão modificada como se fosse o Cardume oficial.

## Testes

```bash
.venv/bin/python manage.py test
.venv/bin/ruff check .
```

Os testes criam e apagam o próprio banco, então o usuário do banco precisa de permissão para criar bancos. Em cada pull request, o GitHub Actions roda as checagens de dependências (`pip check`, `pip-audit`), o `ruff`, as checagens de migrações e de deploy, e os testes com pelo menos 95% de cobertura, num PostgreSQL de verdade, com os módulos que vêm com o Cardume e só com o núcleo. Também sobe o `compose.yaml` como um servidor faria e confere se o Cardume responde.

## Arquitetura

Um monólito Django modular com PostgreSQL, páginas montadas no servidor com HTMX e um pequeno arquivo de JavaScript escrito à mão para o quadro. Toda mudança de estado passa pelos serviços (`trabalho/servicos.py`), que escrevem a linha do tempo e disparam sinais de domínio; as automações e os webhooks escutam esses sinais; os relatórios são refeitos a partir da linha do tempo.

Os nomes no código são em português, como a interface; o [glossário](https://github.com/isaquepires/cardume/blob/main/docs/ARCHITECTURE.md#glossary) traduz esses nomes para o inglês. Comentários e documentação são em inglês.

| Pasta | O que tem |
|---|---|
| `contas/` | O usuário, com entrada por e-mail (django-allauth), e os dados dele: exportação e exclusão (`servicos.py`) |
| `modulos/` | O registro de módulos: instalação, liga e desliga por organização, rotas, itens de menu, painéis, a busca pelos módulos, o que os campos personalizados têm em comum e o processo de fundo (`manage.py trabalhador`) |
| `automacoes/` | O módulo de automações: regras nas colunas, o motor (`motor.py`) e as páginas dele |
| `sinalizacao/` | O módulo de sinais de cor: quando os cards ficam amarelos ou vermelhos, e os limites de cada fluxo |
| `campos/` | O módulo de campos personalizados: os campos de cada fluxo, os valores dos cards e o que o quadro mostra |
| `recorrencia/` | O módulo de tarefas recorrentes: as regras de repetição e a próxima tarefa a cada conclusão |
| `agenda/` | O módulo da agenda: os compromissos, a página do mês e o link de assinatura |
| `arquivos/` | O módulo de arquivos: envio, download e a cota de espaço |
| `notificacoes/` | O módulo de notificações: a lista do sino, o e-mail único por pessoa e as escolhas de cada uma |
| `formularios/` | O módulo de formulários: as perguntas, a página pública e os cards que as respostas viram |
| `atendimento/` | O módulo da caixa de atendimento: a leitura da caixa, as conversas novas como cards e as respostas nos seus |
| `contatos/` | O módulo de contatos: pessoas e empresas, os grupos e os campos próprios, as ligações com os cards e os e-mails dos cards para eles |
| `relatorios/` | O módulo de relatórios: as métricas refeitas a partir da linha do tempo (`metricas.py`), a página do relatório de cada fluxo e o download dela |
| `indicadores/` | O módulo dos painéis de indicadores: os painéis, os indicadores e o cálculo deles (`calculo.py`) |
| `api/` | O módulo da API REST: as chaves de acesso e as páginas delas, a verificação de cada pedido (`acesso.py`) e os endereços da versão 1 (`v1.py`) |
| `webhooks/` | O módulo dos webhooks: os eventos que ele envia (`eventos.py`), a assinatura e o envio com novas tentativas (`entrega.py`) e para onde um webhook pode apontar (`destino.py`) |
| `sso/` | O módulo da entrada com a conta da empresa: a comprovação do domínio (`dominios.py`), a conversa com o provedor (`oidc.py`, `saml.py`) e quem entra (`servicos.py`) |
| `cronograma/` | O módulo do cronograma: o início previsto de cada card, o gráfico (`grafico.py`) e a mudança das datas de um card |
| `whatsapp/` | O módulo do WhatsApp: o que a Meta avisa (`recebimento.py`), a escrita para as pessoas (`envio.py`), os modelos aprovados (`prontos.py`), os arquivos que as pessoas mandam (`midias.py`) e as chamadas à Meta (`grafo.py`) |
| `portal/` | O módulo do portal do cliente: a entrada dos contatos (`acesso.py`), as páginas que eles veem (`views_do_portal.py`), o que é novidade para eles (`novidades.py`) e a publicação, as conversas, os pedidos e os e-mails (`servicos.py`) |
| `aplicativo/` | O módulo do aplicativo instalável: o manifesto (`servicos.py`), os ícones (`icones.py`) e o service worker (`templates/aplicativo/trabalhador.js`) |
| `aovivo/` | O módulo da atualização ao vivo: o que mudou e quando (`mudancas.py`) e o script que põe em dia a página aberta (`static/aovivo/aovivo.js`) |
| `diretorio/` | O módulo do diretório da empresa: as mensagens do SCIM (`protocolo.py`), o serviço que os diretórios chamam (`scim.py`) e o que eles fazem com as pessoas da organização (`servicos.py`) |
| `importacao/` | O módulo de importação de dados: a leitura de planilhas e de quadros do Trello (`leitura.py`), para onde vai cada coluna e o que será criado (`plano.py`), a criação e o desfazer (`servicos.py`), e o mesmo para o que os outros módulos trazem, como os contatos (`outros.py`) |
| `horas/` | O módulo de registro de horas: os registros, o cronômetro, as horas previstas, a folha de horas (`folha.py`), as horas da equipe e o download delas |
| `versoes/` | O módulo de versões da descrição: cada texto da descrição de um card, o que mudou e a volta a um texto anterior |
| `modelos/` | O módulo de modelos de fluxo: os modelos que vêm com o Cardume, os da organização e a criação de fluxos a partir deles |
| `organizacoes/` | Organizações, membros, perfis de acesso (`permissoes.py`), controle de acesso (`acesso.py`), o registro de auditoria (`auditoria.py`) e a marca (`marca.py`) |
| `trabalho/` | Fluxos, colunas, cards, vínculos com fluxos, tarefas, tags e a linha do tempo |
| `locale/` | As traduções da interface (os textos são escritos em português no código) |
| `deploy/` | O ponto de entrada do contêiner e o Caddyfile, usados pelo `Dockerfile` e pelo `compose.yaml`, e o `preparar.sh`, que escreve o `.env` de um servidor novo |
| `docs/ARCHITECTURE.md` | Conceitos, decisões, o roadmap e um glossário dos nomes em português do código (em inglês) |
| `docs/BACKUP.md` | Backup e restauração de uma instalação (em inglês) |

## Como contribuir

Veja o [CONTRIBUTING.md](https://github.com/isaquepires/cardume/blob/main/CONTRIBUTING.md) (em inglês). Ideias e relatos de bugs são bem-vindos nas issues do repositório; problemas de segurança vão em particular, como explica o [SECURITY.md](https://github.com/isaquepires/cardume/blob/main/SECURITY.md).

## Licença

[GNU Affero General Public License v3.0](https://github.com/isaquepires/cardume/blob/main/LICENSE) ou posterior. Você pode usar, estudar, mudar e redistribuir o Cardume; se oferecer uma versão modificada como serviço pela rede, precisa disponibilizar o código-fonte dela aos usuários.
