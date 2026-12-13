# Moderação e como desfazer uma base ruim

Para quem mantém este repositório. Cada pacote vira um pull request, e **nada entra na base sem um mantenedor aceitar**.
Este documento diz o que fazer quando um pacote não deveria entrar, ou quando entrou e não deveria.

## Antes de aceitar um pacote

- Confira uma amostra das correções e **todos os fatos novos** na imagem da página no REATE (o pacote traz o
  documento, a página e a caixa de cada um).
- Leia o nome, a instituição e as observações: eles vão para a base e aparecem para todo mundo no SIAPP.
- Conflito com outra contribuição: compare as duas na imagem e combine no pull request antes de aceitar.

## O que fazer com cada tipo de pacote

| Pacote | O que fazer |
|---|---|
| **Errado, de boa-fé** (leitura trocada, poço errado) | Comentar no pull request o que está errado e pedir para enviar de novo pelo SIAPP. Fechar sem aceitar. |
| **Falso** (dado que não está na página citada, fonte inventada) | Fechar sem aceitar, com um comentário curto ("os dados não conferem com as páginas citadas"). Se a pessoa insistir, tratar como abuso (abaixo). |
| **Ofensivo** (nome, instituição ou observação com ofensa, propaganda, dado pessoal de outra pessoa) | Fechar sem aceitar. Nos comentários ofensivos: menu ⋯ › Hide › Abuse. Se repetir: bloquear a conta (abaixo) e, se for o caso, Report content ao GitHub. |
| **Em massa** (muitos pacotes da mesma pessoa, repetidos ou sem sentido) | Ligar o limite por dia (abaixo), fechar as issues e os pull requests em lote e, se for abuso, bloquear a conta. |

**Bloquear uma conta:** Organização SIAPP-Pocos › Settings › Moderation › Blocked users › Block user. A pessoa deixa de
abrir issues e pull requests nos repositórios da organização (o SIAPP dela não consegue mais enviar). Desfaz-se no
mesmo lugar.

**Limite de pacotes por pessoa por dia** (desligado): Settings › Secrets and variables › Actions › Variables › New
repository variable, nome `LIMITE_PACOTES_POR_DIA`, valor o número por dia (ex.: 5). Quem passar recebe um
comentário explicando e a issue é fechada; mantenedores e colaboradores não têm limite. Para desligar, apague a
variável ou ponha 0. Detalhe em `ferramentas/limite_envios.py`.

**Onda de abuso** (muitas contas ao mesmo tempo): Settings › Moderation options › Interaction limits › "Limit to prior
contributors" por 24 horas. Enquanto estiver ligado, quem nunca contribuiu não consegue enviar pelo SIAPP: desligue
assim que passar.

## Desfazer uma base ruim

O SIAPP de quem usa baixa a **última versão** (Releases › Latest) e, ao aplicar, troca tudo o que veio da base
anterior pela nova. Por isso desfazer é publicar de novo uma base sem o problema.

1. **Na hora (minutos):** Releases › a base anterior, boa › Edit › marque **Set as the latest release** › Update
   release. A partir daí o SIAPP oferece essa base como novidade, e quem aplicar volta ao estado bom. Não apague a
   versão ruim ainda: ela mostra o que foi publicado.
2. **Definitivo:** no pull request do pacote ruim (já aceito), clique em **Revert**. O GitHub abre um pull request que
   tira o arquivo; aceite. O workflow `publicar base` roda sozinho e publica uma base nova (`vAAAA.MM.N` seguinte),
   já sem o pacote e marcada como a última.
3. Depois que a base nova sair, apague a versão ruim em Releases (e a etiqueta em Tags), se quiser, e registre o
   que aconteceu.
4. **Avisar**, se a base ruim ficou no ar por tempo suficiente para alguém aplicar: uma issue fixada (Pin issue)
   explicando, em linguagem simples, que a base X foi substituída e que basta aplicar a nova no SIAPP.

O que isto **não** desfaz: um pacote que a pessoa importou direto no SIAPP (Importar pacote), fora da base. Esse fica
no projeto dela até ser apagado lá.

Se o problema veio de uma conta comprometida (pacote aceito ou workflow mudado por quem não devia), siga também o
plano de incidente do SIAPP: `docs/incidentes.md` no repositório SIAPP.
