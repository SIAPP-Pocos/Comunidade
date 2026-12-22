# Dados públicos da ANP

Todo mês, um robô deste repositório copia da ANP a **tabela de poços** (cadastro) e a **produção de petróleo e gás**, por
poço e por zona, e publica tudo em [Releases, na publicação "Dados públicos da ANP"](https://github.com/SIAPP-Pocos/Comunidade/releases/tag/dados-anp).
Ela é **separada** da base das contribuições: nenhuma pessoa digita nada ali, e uma não muda a outra.

## O que tem na publicação

| Arquivo | O que é |
|---|---|
| `indice.json` | A lista de todos os arquivos, com tamanho, SHA-256, número de linhas, meses e o endereço de origem na ANP |
| `cadastro-pocos-….csv.gz` | A tabela de poços, igual à da ANP |
| `producao-poco-AAAA-….csv.gz` | A produção e a injeção de cada poço, mês a mês, terra e mar juntos |
| `producao-zona-AAAA-….csv.gz` | A vazão média de cada zona produtora, mês a mês |

O final do nome muda quando o conteúdo muda. Para achar o arquivo certo, comece sempre pelo `indice.json`, no endereço
fixo `https://github.com/SIAPP-Pocos/Comunidade/releases/download/dados-anp/indice.json`.

Os valores são os da ANP, sem nenhuma conta, com as unidades no nome da coluna (na produção por poço, "Mm³" é mil m³).
Na produção, o robô só separa os arquivos por ano e padroniza o cabeçalho, a ordem das colunas, o mês (`nov/2025` vira
`11/2025`) e o UTF-8. Alguns arquivos da ANP trazem linhas inteiras entre aspas; ele também as lê. Se dois arquivos da ANP trazem o
mesmo campo, poço, mês e instalação (ou zona), vale o mais novo.

## Uso e citação

- Os [termos do portal da ANP](https://www.gov.br/anp/pt-br/acesso-a-informacao/termos-de-uso-privacidade-e-seguranca-1/termos-uso-portal-anp)
  autorizam a reprodução total ou parcial, **sem fins lucrativos**, com a **fonte citada** e, de preferência, o link do
  original. O [Decreto 8.777/2016](https://planalto.gov.br/ccivil_03/_ato2015-2018/2016/decreto/d8777.htm) trata os
  dados abertos do governo federal como de livre utilização, com crédito à fonte.
- Por isso estes arquivos **não** estão sob a licença CC BY 4.0 das contribuições. Quem usar deve citar a **ANP**.
- Esta cópia não é um serviço da ANP. Na dúvida, vale o que está no site dela.

## Como funciona

O workflow `dados da ANP` roda no dia 6 de cada mês (e em Actions › dados da ANP › **Run workflow**, a qualquer hora):

1. baixa os arquivos da ANP (uns 25 minutos) e compara com a publicação anterior. O site da ANP não informa quando um
   arquivo mudou; se passar a informar, o robô baixa só os anos afetados;
2. confere as colunas, as linhas e os meses contra a publicação anterior;
3. publica só os arquivos que mudaram, depois o índice, e só então apaga os que saíram. Se nada mudou, não publica.

## Quando o robô avisa

Se algo não confere, ele **não publica** (a cópia anterior continua no ar) e abre uma issue com a etiqueta
`dados da ANP`. Quando uma execução seguinte dá certo, a issue é fechada sozinha.

| Aviso | O que fazer |
|---|---|
| **A ANP não entregou…** | O site estava fora do ar. Rode de novo no dia seguinte (Run workflow). |
| **Tinha N linhas e agora tem M**, **sumiram os meses**, **o ano sumiu** | Abra a página da ANP e veja se ela tirou mesmo os dados. Se sim, Run workflow marcando **Publicar mesmo que a ANP tenha tirado linhas**. Diferença de até 0,5% das linhas passa sem aviso. |
| **O motivo está no registro da execução** | A execução passou do tempo ou parou no meio. Abra o registro; se o site da ANP estava lento, rode de novo. |
| **Colunas que o robô não conhece**, **faltam as colunas**, **não achei** | A ANP mudou o formato. É preciso atualizar `ferramentas/dados_anp.py`. |

A publicação `dados-anp` fica marcada como pré-lançamento de propósito: o SIAPP procura a base das contribuições na
publicação marcada como **Latest**. **Nunca marque a `dados-anp` como latest.** Para tirar os dados do ar, apague essa
publicação em Releases; a base das contribuições não é afetada.

O GitHub desliga agendamentos de repositórios parados há 60 dias. O robô renova o próprio agendamento a cada execução;
se ainda assim ele for desligado, o botão para ligar fica em Actions › dados da ANP.
