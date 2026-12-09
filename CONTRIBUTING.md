# Como contribuir

Obrigado pelo interesse! O Cardume é feito em português, para equipes brasileiras, e toda ajuda é bem-vinda: código, testes, documentação, tradução, ideias e relatos de erro.

## Antes de começar

- Leia o [docs/ARQUITETURA.md](docs/ARQUITETURA.md): ele explica os conceitos, as decisões e o plano por fases.
- Para algo grande (uma funcionalidade nova, uma mudança no modelo de dados), abra uma issue antes, para combinarmos o caminho.

## Convenções

- **Português no domínio:** nomes de modelos, funções, variáveis e mensagens em português, sem abreviações (`criar_card`, `entrou_na_coluna_em`). Termos técnicos consagrados podem ficar em inglês (`WIP`, `lead time`).
- **Mudanças de estado só pelos serviços:** views, comandos e automações chamam as funções de `servicos.py`, que validam, gravam o `Evento` e disparam os sinais. Não altere `Card`, `Vinculo` ou `Tarefa` direto numa view.
- **Acesso sempre escopado:** toda view de organização usa `@com_organizacao`, e toda consulta parte de `visiveis_para(membro)`. Nada de buscar um objeto só pelo `id` da URL.
- **Textos da interface:** frases curtas, na voz ativa, dizendo o que acontece ("Criar fluxo", não "Enviar"). Mensagens de erro dizem o que houve e como resolver.
- **Acessibilidade:** tudo usável pelo teclado, com rótulos nos campos e foco visível.
- **Sem dependências desnecessárias:** antes de adicionar uma biblioteca, veja se o Django ou algumas linhas resolvem.

## Fluxo de trabalho

1. Crie um branch a partir da `main`.
2. Escreva testes junto com o código (`<app>/tests/`). A cobertura mínima é de 95%.
3. Rode `.venv/bin/ruff check .` e `.venv/bin/python manage.py test`.
4. Se mudou modelos, gere a migração (`makemigrations`) e confira se ela está no commit.
5. Abra o pull request explicando o que muda e por quê.

Ao contribuir, você concorda em licenciar a sua contribuição sob a AGPL-3.0-or-later, a mesma licença do projeto.
