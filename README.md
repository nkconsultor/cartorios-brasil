# Cartórios do Brasil — painel para concursados

Painel com as ~12 mil serventias extrajudiciais do Brasil (dados públicos do Justiça Aberta/CNJ e outras fontes
oficiais) para quem estuda para concurso de cartório escolher e comparar serventias vagas.

**Site:** https://nkconsultor.github.io/cartorios-brasil/ (atualizado automaticamente todo dia 20).

Requisitos: Python 3 + `pip install -r requirements.txt`

```
python coletar_nacional.py                  # todas as ~12 mil serventias (1ª vez: ~1 h; retoma se parar)
python rgv.py                               # listas de vacância dos TJs e editais dos concursos
python coletar_externos.py                  # IDH-M, homicídios, ensino superior, aeroportos, distâncias (1 vez)
python coletar_rais.py --ano 2025 --sete-zip 7z   # salário em cartórios pela RAIS (1 vez por ano; ~4 GB baixados)
python montar_nacional.py                   # gera painel_nacional.html, site/ e serventias_nacional.xlsx
python coletar_nacional.py --refresh-arrec  # novo semestre: rebaixa só arrecadação e pessoal
python coletar_nacional.py --refresh        # rebaixa tudo (situação, decisões, responsáveis)
```

## O que o painel tem

- **Filtros** por situação, concurso, região, UF, atribuições, arrecadação, líquido estimado, população,
  distância de carro até a capital, **distância da sua cidade**, IDH-M, "mudou nos últimos N dias" e "ocultar
  alertas graves". Os filtros ficam no endereço da página: dá para copiar o link e mandar para alguém, e salvar
  buscas com nome (ficam neste navegador).
- **Celular**: no telefone a lista vira cartões, os filtros abrem numa gaveta e a ficha ocupa a tela inteira.
- **Concurso**: situação de cada TJ no Painel Nacional de Vacâncias do CNJ e, nas listas que trazem o CNS, a
  situação e o critério (provimento ou remoção) de cada serventia. Nos editais em que o anexo traz o CNS
  (BA, MS, RN, MT e PA), cada serventia aparece como "no edital do concurso" (com o critério) ou "fora do edital
  atual". Onde a lista do edital não foi lida, vale a data: vacâncias anteriores ao edital aparecem como
  "provável no concurso" e as posteriores como "próximo concurso" (Provimento CNJ 219/2026, art. 7º).
  Os editais ficam em `CONCURSOS`, no início de `rgv.py`: atualize ali quando sair edital novo.
- **Tempo até ter titular**: por estado, a mediana do tempo entre a vacância e a posse do titular seguinte
  (histórico de responsáveis do CNJ, posses desde 2016).
- **Renda líquida estimada**: receita − ISS − repasses − custeio − folha (CLT com encargos + demais) − IR.
  As premissas são ajustáveis no painel, também por estado. SP já desconta a parte dos emolumentos que a
  Lei 11.331/2002 destina a terceiros (37,5%; 16,67% no registro civil). O salário dos colaboradores vem da RAIS
  (mediana dos contratos CLT na atividade 6912-5, Cartórios), no nível de cada estado. O CNJ publica só a receita, então isto é ordem de grandeza.
- **Alertas**: sub judice, intervenção, extinta/anexada na lista do TJ, arrecadação zerada ou não declarada,
  queda forte, receita oscilante, muitos responsáveis em 10 anos e divergência entre CNJ e TJ.
- **Concorrência local**: quantas serventias do mesmo município têm atribuição em comum e a fatia de cada uma.
- **Qualidade de vida e acesso**: IDH-M 2010, homicídios por 100 mil (SIM/DATASUS, média 2022–2024),
  distância e tempo de carro até a capital e até a cidade de 100 mil+ mais próxima (OSRM), aeroporto com voo
  regular mais próximo (OurAirports), cursos superiores presenciais (INEP 2024) e salário mediano em cartórios
  no município (RAIS).
- **O que mudou**: vacâncias, provimentos, intervenções e novos responsáveis dos últimos 18 meses (histórico do CNJ),
  mais a diferença entre esta coleta e a anterior (retratos em `data/snapshots/`).
- **Ficha** de cada serventia com tudo acima, histórico desde 2010, decisões, responsáveis, serventias parecidas
  (e parecidas que estão vagas), botão de imprimir/salvar PDF, link direto e "reportar erro".
- **Minha lista**: as serventias marcadas com ☆, na ordem de preferência para a audiência de escolha, com
  anotações, impressão/PDF, CSV e link para mandar a lista a alguém.
- Mapa, comparação lado a lado, resumo por estado e exportação em CSV.

## Arquivos gerados

- `painel_nacional.html`: arquivo único e offline (dados embutidos). Abre com dois cliques.
- `site/`: versão para hospedar. Carrega uma base leve e baixa o histórico de cada UF só quando a ficha pede.
  Tem também uma página simples por serventia (`s/CNS.html`, com prévia do link no WhatsApp e indexável pelo
  Google), um índice por estado (`s/`), `sitemap.xml` e `robots.txt`.
  Não abre direto do disco (o navegador bloqueia a leitura dos arquivos): precisa de um servidor, por exemplo
  `python -m http.server 8765 --directory site` e abrir http://127.0.0.1:8765.
- `serventias_nacional.xlsx`: tabela completa para filtrar no Excel (o líquido usa as premissas padrão de cada estado).

## Configuração do site (`site_config.json`)

```json
{"url": "https://nkconsultor.github.io/cartorios-brasil/", "repo": "nkconsultor/cartorios-brasil",
 "dominio": "", "goatcounter": ""}
```

- **Contador de visitas (GoatCounter)**: gratuito e sem cookies. Crie a conta em https://www.goatcounter.com
  (escolha um código, por exemplo `cartoriosbr`) e ponha esse código em `"goatcounter"`. As visitas aparecem
  em `https://CODIGO.goatcounter.com`.
- **Domínio próprio** (ex.: `cartoriosdobrasil.com.br`, registrado no Registro.br): ponha o domínio em `"dominio"`.
  O site passa a gerar o arquivo `CNAME` e todos os links com o domínio novo. No Registro.br, em "Editar zona"
  (DNS do Registro.br), crie:
  - para o domínio sem www: quatro registros **A** com `185.199.108.153`, `185.199.109.153`, `185.199.110.153`
    e `185.199.111.153`;
  - para o `www`: um registro **CNAME** apontando para `nkconsultor.github.io`.
  Depois, no GitHub, em Settings → Pages, confira o domínio e marque "Enforce HTTPS" quando a opção aparecer
  (o certificado leva até 24 h). Para ninguém mais usar o domínio no GitHub, verifique-o nas configurações
  da conta (Settings → Pages → "Add a domain"): o GitHub pede um registro TXT, criado também no Registro.br.
- **Reportar erro**: o link da ficha abre um formulário de issue no GitHub (`.github/ISSUE_TEMPLATE/erro.yml`)
  já com o CNS e o nome da serventia. Quem reporta precisa de uma conta no GitHub.

## Site com atualização mensal (GitHub Pages)

O arquivo `.github/workflows/atualizar.yml` roda todo dia 20 (e também pelo botão **Run workflow** na aba Actions):
coleta o Justiça Aberta do zero, relê as listas de vacância e os editais, monta o site, confere se a coleta veio
completa (se não veio, nada é publicado e o site anterior continua no ar), guarda o retrato da coleta em
`data/snapshots/` e publica o site no branch `gh-pages`, que o GitHub Pages serve.

A API do CNJ limita o ritmo de quem consulta de fora do Brasil (responde "HTTP 429"), então a coleta feita pelo
GitHub leva umas 5 horas (no Brasil, uns 20 minutos). Como cada etapa do GitHub pode durar no máximo 6 horas, o
workflow tem duas: `coletar` para sozinha depois de 5 horas e `atualizar` continua de onde ela parou; se ainda
faltar mais de 2% das serventias, nada é publicado. Para testar o workflow sem publicar, use **Run workflow** com
o campo de UFs preenchido (ex.: `DF,RR,AP`): coleta só essas UFs e relê as listas dos TJs.

Para montar em outro repositório: envie esta pasta (o `.gitignore` deixa de fora o cache grande), rode o workflow
uma vez e, em Settings → Pages, escolha "Deploy from a branch" → `gh-pages` / `(root)`.
O endereço fica `https://USUARIO.github.io/REPOSITORIO/`. Repositório e site gratuitos são públicos.

Se um dia o CNJ bloquear os servidores do GitHub, rode os comandos do início no seu computador e publique a pasta `site/`.

## Fontes e limites

- Justiça Aberta (CNJ): dados autodeclarados pelas serventias. **Atenção:** o manual do Justiça Aberta de
  06/07/2026 mudou o formulário (receita própria, receitas de terceiros, despesas e uma faixa de arrecadação).
  O 1º semestre de 2026 ainda veio com valores exatos. Se um semestre novo vier sem valor numérico, o painel
  continua no último semestre com valores, mostra o texto declarado na ficha e o workflow avisa na aba Actions.
- Painel Nacional de Vacâncias (CNJ) e PDFs das listas de cada TJ: lidos automaticamente. Em AP, PI, RO, RR e RS
  o CNS é lido das tabelas ou do texto do PDF; a lista do DF é uma imagem e é lida por OCR; a do ES não traz CNS
  e é casada pelo município e pelo nome (as linhas sem par seguro ficam de fora). Confira sempre na lista oficial.
- Editais: BA (Edital nº 1/2025, lista do Edital nº 2/2026), MS (Edital nº 01/2025), RN (Edital nº 01/2025),
  MT (Edital DGP nº 48/2025, lista do Edital CGJ nº 04/2026) e PA (Edital nº 001/2025, suspenso pelo CNJ em
  maio/2026). MG, PE e MA estão em `CONCURSOS` sem lista lida.
- IBGE (população 2026, PIB 2023, municípios), PNUD (IDH-M 2010, o último por município), DATASUS/SIM
  (óbitos por agressão e intervenção legal, que subestima onde há muitas mortes de causa indeterminada),
  INEP (Censo da Educação Superior), OurAirports (voo regular pode estar desatualizado), OSRM/OpenStreetMap e
  RAIS (Ministério do Trabalho; só contratos CLT, sem aprendizes e estatutários; municípios com menos de 5 contratos
  não são mostrados; usa-se a mediana porque poucos salários muito altos em cartórios grandes puxam a média para cima).
- `data/externos/` guarda essas fontes já processadas. São anuais: não precisam ser refeitas todo mês.
