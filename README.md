# PRESERVA-SCAN — módulo de varredura (esqueleto)

Varre discos e nuvem do acervo, **somente leitura**, e produz o inventário
(caminho, SHA-256, formato, metadados). É a fase E1 do projeto Porto Iracema
e a base do produto que poderá ser oferecido a outras instituições.

## Arquitetura (quem roda o quê)

```
  MÁQUINA DA ESCOLA (local)                       NUVEM
  ┌──────────────────────────────┐
  │  PRESERVA-SCAN (Docker)       │   só metadados   ┌──────────────┐      ┌──────────────┐
  │  rclone · Siegfried ·         │ ───────────────▶ │  Supabase    │ ◀─── │  Dashboard    │
  │  MediaInfo · ExifTool · hash  │   (inventário)   │ (PostgreSQL) │      │  (Vercel)     │
  │  + painel de operação :8080   │                  └──────────────┘      └──────────────┘
  └──────────────────────────────┘
     ▲ lê os discos (99 TB                              ▲ os 99 TB          ▲ o GESTOR acompanha
       NUNCA saem daqui)                                  nunca sobem         de qualquer lugar
     operado pelo PROFISSIONAL INTERNO
```

- **Profissional interno (na escola):** liga os discos e opera o scanner pelo painel `http://localhost:8080`.
- **Gestor/consultor (remoto):** acompanha resultados pelo **dashboard no Vercel**, que lê o Supabase. Não precisa de VPN nem de acesso à máquina.
- **Importante:** o scanner **não roda no Vercel** (serverless não acessa discos locais). Só o dashboard roda lá.

## Modo mais simples: o executável (PreservaScan.exe)

Para quem vai **operar em campo sem mexer em terminal**. O `PreservaScan.exe`
é um programa único, **não precisa de Python nem de Docker instalados**.

**Para o operador (uso diário):**
1. Dê **duplo-clique** em `PreservaScan.exe`. Abre uma janela preta (pode
   minimizar) e, sozinho, o navegador no painel. O endereço do painel também
   fica escrito na janela preta **e** salvo no arquivo `ENDERECO_DO_PAINEL.txt`
   ao lado do `.exe` — use-o se o navegador abrir a página errada (o programa
   escolhe uma porta livre automaticamente, para não colidir com outros apps).
2. No painel: **selecione o disco**, dê uma **etiqueta**, clique em iniciar.
3. Acompanhe pela **barra de progresso** (tempo restante, velocidade). Se algo
   travar ou falhar, o painel avisa em destaque.
4. Para **encerrar**, feche a janela preta.

Os relatórios (manifestos CSV/JSON e o log de cada varredura) aparecem numa
pasta **`manifestos/`** criada **ao lado do `.exe`**.

**De onde vem o `.exe`:** ele é gerado automaticamente numa máquina Windows pelo
GitHub Actions (não é versionado no repositório). Veja
[`packaging/README.md`](packaging/README.md) para baixá-lo ou gerar uma nova versão.

## Atualização automática (a partir da v0.8.7)

O `PreservaScan.exe` se atualiza sozinho. Ao abrir, consulta em segundo plano a última
Release pública deste repositório; se houver versão mais nova, baixa o `.exe` para
`PreservaScan.novo.exe` (ao lado do programa) e confere o **SHA-256 publicado pelo
GitHub** — arquivo que não confere é apagado. Na **próxima abertura** (ou no botão
*Atualizar agora*, que não funciona durante uma varredura), o programa antigo inicia o
novo e fecha; o novo espera o antigo terminar, copia a si mesmo por cima do
`PreservaScan.exe` e abre o programa atualizado. Se a troca falhar, abre a versão que
já estava; depois de 3 falhas a versão baixada é descartada. Inventários, fichas e
catálogo não são tocados.

- Tela **Configuração › Atualizações**: versão em uso, progresso, novidades da versão,
  *Verificar agora* e liga/desliga.
- Desligar também com `PRESERVASCAN_ATUALIZAR=0` no `.env`.
- O programa precisa estar numa pasta onde o usuário grava (Documentos, Área de Trabalho).
- Registro em `atualizacao.log`, ao lado do programa.
- Versões até a v0.8.6 não têm o atualizador: é preciso baixar a v0.8.7 uma última vez.

## Tela inicial: o Acervo

Ao abrir o programa, a primeira tela é o **Acervo**: um cartão por HD, montado só
com o que está neste computador (manifestos, fichas dos discos e registros das
operações) — **funciona sem banco e sem internet**. Cada cartão mostra:

- o **ícone do tipo físico** do HD (portátil 2,5″, de mesa 3,5″, SSD, interno,
  pendrive), a **marca e a linha**, lidos do próprio disco na varredura;
- a **etiqueta** do catálogo e o **grupo** (antigo, uso contínuo, transporte);
- a **situação**, agrupada por prioridade: *em andamento*, *precisam de você*
  (varredura incompleta ou interrompida), *ligados agora fora do catálogo*,
  *completar dados* (faltam formato ou dados de mídia), *na fila* e *concluídos*;
- o **espaço livre**, em vermelho abaixo de 10%;
- o **botão da próxima ação** — "Continuar varredura" e "Completar dados" abrem o
  formulário já com a etiqueta certa preenchida.

Há busca por etiqueta, marca ou modelo, filtro por grupo e modo lista. HDs
inventariados antes da v0.8.0 aparecem sem marca até serem ligados de novo.

## Conectar ao banco (Supabase) — opcional

Por padrão o programa roda **offline** (dados só nos manifestos locais). Para
enviar o inventário à nuvem e habilitar o dashboard, conecte um PostgreSQL/Supabase:

1. Aplique o `sql/schema.sql` no **SQL Editor** do Supabase (cria tabelas + views,
   inclusive a coluna `mediainfo`).
2. Copie a **connection string** pelo botão **Connect** (no topo do Supabase) →
   aba **Session pooler** (funciona sem IPv6, evitando erro de conexão).
3. **No próprio painel**, clique no selo **"modo offline — conectar banco"** (ou
   abra `/config`), cole a string e clique em **Testar e conectar**. O programa
   testa a conexão na hora e **guarda sozinho** (grava o `.env` ao lado do `.exe`) —
   sem criar arquivo à mão nem mexer em variável de ambiente. O selo passa a
   "conectado ao banco". Alternativa manual: criar o `.env` você mesmo (veja
   `.env.example`).

Re-varreduras e o botão **"Completar metadados"** atualizam o banco por upsert
(`ON CONFLICT (disco_label, caminho)`), inclusive o `mediainfo` — sem duplicar.

## Instalação na máquina da escola (na viagem)

Pré-requisitos: Docker + Docker Compose. (No Windows, Docker Desktop com WSL2.)

```bash
git clone <este-repo> preserva-scan && cd preserva-scan
cp .env.example .env          # preencha DATABASE_URL com a string do Supabase
# edite docker-compose.yml: aponte o volume :ro para o disco ligado
docker compose up --build     # sobe o painel em http://localhost:8080
```

Sem Supabase (modo offline, dados só locais):
```bash
docker compose --profile local up --build   # sobe um Postgres local também
```

## Como usar

1. Ligue um HD e monte-o (ex.: `/mnt/hd_antigos_c`); ajuste o volume `:ro` no compose.
2. Abra `http://localhost:8080`, informe **etiqueta** e **ponto de montagem**, clique em iniciar.
3. Acompanhe pelo log; ao fim, o disco aparece no resumo e no dashboard.
4. Repita para cada HD (prioridade: grupo **antigos** primeiro).

Ou por linha de comando, direto no container:
```bash
docker compose exec scanner python scan.py --disco "Antigos-C" --raiz /mnt/hd --grupo antigos
```

## Garantias de segurança

- **Somente leitura:** os discos são montados com `:ro`; o scanner só lê. Nunca move, copia ou apaga o acervo.
- **Idempotência / retomada:** re-rodar não duplica registros (chave `disco_label + caminho`); arquivo já lido, com mesmo tamanho e data, é pulado. Um mesmo arquivo com hash diferente do anterior = alerta de alteração/corrupção. Funciona **mesmo offline** (lê o próprio manifesto local): se uma varredura de horas cair, basta **rodar de novo o mesmo disco** — ele continua de onde parou, sem refazer o que já foi feito. Para forçar uma varredura do zero, use `--force`.
- **Um manifesto por disco (nome estável):** `manifesto_<etiqueta>.csv`/`.jsonl` — é atualizado a cada passada (não cria um arquivo novo por dia), o que é o que permite a retomada.
- **Escrita durável:** o manifesto é gravado **linha a linha em disco**; uma interrupção (queda de energia, USB solto, janela fechada) perde no máximo 1 registro, e CSV e JSONL nunca ficam dessincronizados.
- **Redundância do inventário:** tudo é gravado em manifesto local (CSV + JSON) **antes** de ir ao banco. O catálogo é, ele próprio, objeto de preservação.

## Metadados de mídia (MediaInfo / ExifTool)

Para um acervo audiovisual, os metadados técnicos (codec, resolução, duração,
taxa de amostragem, profundidade de bits…) são parte da preservação. O scanner
usa **MediaInfo** (áudio/vídeo) e **ExifTool** (imagens); o **Siegfried** já
identifica o formato/PRONOM.

Onde o programa procura essas ferramentas (nesta ordem): **embutidas no `.exe`**
(quando a build conseguiu incluí-las) → uma pasta **`ferramentas/` ao lado do
`.exe`** → o **PATH** do sistema. O painel mostra em selos quais estão
disponíveis.

Para preencher a pasta `ferramentas/` à mão (sem instalar nada, sem PATH): coloque
`MediaInfo.exe` (o CLI, autossuficiente) e, para o ExifTool, **o `exiftool.exe`
junto da pasta `exiftool_files`** (o `exiftool.exe` sozinho é só um lançador e não
roda sem essa pasta ao lado). Para o **Siegfried**, coloque `sf.exe` **junto do
arquivo de assinaturas `default.sig`** (gere-o uma vez com `sf -update`); sem o
`default.sig` ao lado, o `sf.exe` roda mas **não identifica formato** — por isso o
painel pode mostrar "Siegfried: ausente" mesmo com o binário presente. O `.exe`
gerado pela CI já vem com os três embutidos quando a build consegue baixá-los.

**Identificação de formato rápida e à prova de travamento:** o `.exe` embute uma
assinatura do Siegfried que examina só o **primeiro e o último 1 MiB** de cada
arquivo (detalhes e validação em [`packaging/siegfried/README.md`](packaging/siegfried/README.md)).
A assinatura padrão (`sf -update`) lia cada vídeo **inteiro**, e a fase
"Identificando formatos" relia o HD todo antes do checksum, levando horas sem
progresso. A identificação roda em **lotes**: o painel mostra "N de M arquivos",
e um arquivo que trave o Siegfried (setor defeituoso) é isolado e pulado sem
parar a varredura. O ExifTool também tem tempo-limite.

**Completar metadados que faltaram (sem re-hashear):** se um disco foi varrido
sem MediaInfo/ExifTool — **ou por uma versão antiga do `.exe` que rodava o
Siegfried sem o `default.sig`** (hash correto, mas o campo **formato/PRONOM** em
branco) — não é preciso refazer a varredura (horas de hash). Use o botão
**"Completar metadados"** no painel, ou:

```bash
python scanner/scan.py --disco "TRANSPORTE A" --raiz F:\ --backfill
```

Ele percorre o manifesto e, **sem recalcular o SHA-256**:

- roda **MediaInfo/ExifTool** nos arquivos de mídia que ainda não têm metadados;
- roda o **Siegfried** para preencher o **formato/PUID** só onde ficou vazio (o que
  já foi identificado não é reprocessado; arquivo sem correspondência continua vazio,
  nunca inventado).

Atualiza o manifesto (**CSV e JSONL, mantidos em sincronia**) e o banco por upsert.
O Siegfried só é acionado quando há de fato formato a preencher — senão o backfill
não relê a árvore à toa.

## Importar inventários de outras máquinas

Quando os discos foram varridos em **computadores diferentes**, as etapas de análise
(relatório, deduplicação, espelhamento, mapa entre discos, execução) só enxergam o que
está na pasta `manifestos/` **desta** máquina. Para juntá-los: no painel, menu
**"Importar manifestos"** — selecione os `manifesto_<disco>.jsonl` (ou `.csv`, ou um
`.zip` com eles), ou aponte uma pasta (ex.: o pendrive). Pela linha de comando:

```bash
python scanner/importar.py --origem E:\manifestos --manifestos ./manifestos
```

- A etiqueta do disco vem do **conteúdo** do manifesto, não do nome do arquivo.
- Prefira o `.jsonl`: o `.csv` sozinho é aceito, mas não traz os metadados de mídia.
- Linhas corrompidas (última linha cortada) são descartadas **e contadas**; registros
  repetidos do mesmo caminho ficam só com o mais recente.
- Disco que já existe aqui com conteúdo **diferente** não é sobrescrito (pode ser
  outra passada — ou dois discos com a mesma etiqueta). Com **"substituir"**
  (`--substituir`), o antigo vai para `manifestos/_substituidos/<data>/`.
- A importação é local: não envia ao banco.

## Menu: Acervo · Análise · Operação

O menu lateral é organizado pelo que a pessoa quer fazer, não pela ordem do projeto:

- **Acervo** — *Visão geral dos HDs* (cartões), *Buscar arquivo* e *Catálogo de obras*.
- **Análise** — *Relatório do acervo*, *Duplicatas*, *Cópias de segurança* (compra de
  discos) e *Mapa entre HDs*. Ao reabrir, cada tela mostra o último cálculo salvo.
- **Operação** — *Varrer HD*, *Enviar resultados*, *Importar inventários* e
  *Executar limpeza* (a única tela que mexe em arquivos, sempre via quarentena).

Todos os tamanhos usam **base decimal** (1 TB = 10¹² bytes), a mesma da etiqueta do
HD e do cálculo de compra de discos — um HD de 4 TB aparece como "4 TB".

### Buscar arquivo (todos os HDs)

A caixa no topo do menu (atalho: tecla **/**) procura em **todos os inventários** ao
mesmo tempo, com os HDs desligados. Várias palavras acham o que tem todas; acentos,
maiúsculas, `_` e `-` não importam (`mar aberto` acha `Mar_Aberto-FINAL.mov`). Cópias
idênticas (mesmo SHA-256) aparecem como **um resultado com todos os lugares** onde
estão; buscar pelo começo do SHA-256 lista todas as cópias de um conteúdo. Na tela
de um HD, cada arquivo mostra **"também em"**: em que outros HDs aquele conteúdo existe.

### Catálogo de obras

Transforma "pastas em HDs" em acervo. Uma **obra** tem uma ficha (título, ano, tipo,
direção, ficha técnica, sinopse, assuntos, curso/projeto, direitos) e **versões**, cada
uma apontando para uma pasta de um HD (master, exibição, projeto de edição, bruto, som,
extras). Na tela de um HD, o botão **"Catalogar esta pasta como obra"** abre a ficha já
preenchida pelo caminho (título sem a estrutura de câmera `CAM/M4ROOT/CLIP`, sem
sufixos `.LabAV`/`.CTD` e sem a data colada; ano; tipo de versão) — ou liga a pasta
a uma obra já catalogada. A grade mostra, por obra, volume, duração, versões, HDs,
**se está segura** (todo o volume existe em 2+ HDs) e quanto da ficha está preenchido;
filtros por tipo, ano (linha do tempo) e segurança. Fica em `manifestos/catalogo.json`
(texto aberto, com `.bak` da versão anterior) e exporta planilha em **Dublin Core**.

### Duplicatas: o plano na tela

O plano de deduplicação aparece no painel, não só em CSV: um resumo em linguagem
simples, os três passos (revisar → fazer as cópias de segurança → executar a limpeza
com quarentena), **o que muda em cada HD** (hoje, sai, depois, quanto só existe ali) e
cada conteúdo repetido com a cópia que **fica** e as que **saem** — com o motivo, links
para as pastas e filtros por HD, motivo e nome. Se um inventário muda depois do plano,
as telas de Duplicatas e de Executar limpeza avisam que o plano está desatualizado.

Leituras retomadas ou complementadas podem repetir a linha de um arquivo no
manifesto; as análises contam **a última linha de cada caminho** (antes, a repetição
inflava os totais e fazia o arquivo parecer "cópia de si mesmo").

### Nomes de HD parecidos

Ao varrer, se o nome digitado é o de um HD já conhecido escrito de outro jeito
(`HD_R` × `HD R`, `HDT04` × `HD T04`, `EDIÇÃO` × `EDICAO`), o painel avisa e oferece o
nome existente — cada grafia viraria um HD separado nos relatórios.

## Relatório local (sem banco, sem custo)

A partir dos manifestos já varridos, o sistema gera um **relatório do acervo** —
sem depender de banco ou nuvem. No painel, botão **"Gerar / atualizar relatório"**;
ou pela linha de comando:

```bash
python scanner/relatorio.py --manifestos ./manifestos --saida ./relatorio
```

Saída (na pasta `relatorio/`), tudo em formato aberto que a instituição guarda:

- `dashboard.html` — painel visual **estático** (abre no navegador, offline): volume
  por disco, formatos mais frequentes, duplicatas e resumo.
- `inventario_consolidado.csv` — todos os discos num arquivo só, **com colunas
  audiovisuais** (duração, resolução, codec de vídeo/áudio, bitrate) extraídas do
  MediaInfo/ExifTool. O manifesto cru (`manifesto_<disco>.csv`) é uma tabela enxuta
  e guarda esses metadados técnicos no `.jsonl` ao lado; é o relatório que os traz
  para a planilha, sem precisar abrir o JSON nem re-varrer.
- `duplicatas.csv` — arquivos idênticos (mesmo SHA-256) e **em quantos discos**
  aparecem (responde "está em 1 ou em 2+ discos", como a view `duplicidade` do banco).
- `descartaveis.csv` — **cache regenerável / lixo de sistema** (`.cfa`/`.pek` do Premiere,
  `Thumbs.db`, `desktop.ini`, `.DS_Store`, temporários): não são acervo e podem ser
  removidos sem perda (o programa que os criou regenera). Lista conservadora, só tipos
  inequívocos — nunca inclui projetos (`.prproj`) nem formatos de câmera.
- `resumo.json` — números do acervo, para outras ferramentas.

É a alternativa soberana e de custo zero ao dashboard hospedado: o mesmo valor
analítico, como um arquivo que não expira nem depende de assinatura.

## O que este esqueleto entrega e o que falta

Entregue: varredura (rclone/Siegfried/MediaInfo/ExifTool/SHA-256), idempotência,
manifestos, envio ao Supabase, painel local de operação, empacotamento Docker,
esquema SQL com a **visão de duplicidade** (responde "está em 1 ou em 2+ discos").

Próximo passo (v1): **dashboard no Vercel** (Next.js lendo o Supabase) com volumetria,
mapa de duplicatas, progresso por disco e download dos relatórios — a interface
amigável para o gestor. A tabela `arquivos` e as visões `duplicidade`/`resumo_discos`
já são o contrato de dados desse dashboard.

## Aviso de licenças (para comercializar depois)

As ferramentas chamadas como processo externo (rclone/MIT, Siegfried/Apache-2.0,
MediaInfo/BSD, ExifTool/Artistic, FFmpeg como binário) permitem produto proprietário
por cima. **Não** embutir Archivematica/AtoM (AGPL-3.0). Validar a estratégia de
licenciamento e o arquivo de atribuição (NOTICE) com um advogado de PI antes de vender.
