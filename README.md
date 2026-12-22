# Cartórios do Brasil — painel para concursados

Painel com as ~12 mil serventias extrajudiciais do Brasil (dados públicos do Justiça Aberta/CNJ e outras fontes
oficiais) para quem estuda para concurso de cartório escolher e comparar serventias vagas.

**Site:** https://nkconsultor.github.io/cartorios-brasil/ (atualizado automaticamente todo dia 20).

Requisitos: Python 3 + `pip install -r requirements.txt`

```
python coletar_nacional.py                  # todas as ~12 mil serventias (1ª vez: ~1 h; retoma se parar)
python rgv.py                               # listas de vacância dos TJs (Painel Nacional de Vacâncias do CNJ)
python coletar_externos.py                  # IDH-M, homicídios, ensino superior, aeroportos, distâncias (1 vez)
python montar_nacional.py                   # gera painel_nacional.html, site/ e serventias_nacional.xlsx
python coletar_nacional.py --refresh-arrec  # novo semestre: rebaixa só arrecadação e pessoal
python coletar_nacional.py --refresh        # rebaixa tudo (situação, decisões, responsáveis)
```

## O que o painel tem

- **Filtros** por situação, concurso, região, UF, atribuições, arrecadação, líquido estimado, população,
  distância de carro até a capital, IDH-M, "mudou nos últimos N dias" e "ocultar alertas graves".
  Os filtros ficam no endereço da página: dá para copiar o link e mandar para alguém, e salvar buscas
  com nome (ficam neste navegador).
- **Renda líquida estimada**: receita − ISS − repasses − custeio − folha (CLT com encargos + demais) − IR.
  As premissas são ajustáveis no painel. O salário padrão (R$ 2.084/mês) é a média nacional do IBGE/CEMPRE 2024
  para a atividade "cartórios". O CNJ publica só a receita bruta, então isto é ordem de grandeza.
- **Concurso**: situação de cada TJ no Painel Nacional de Vacâncias do CNJ (concurso em andamento, lista
  definitiva ou provisória) e, nas listas que trazem o CNS, a situação e o critério (provimento ou remoção) de cada serventia.
  Na BA (Edital nº 1 de 17/12/2025), vacâncias anteriores ao edital aparecem como "provável no concurso" e as
  posteriores como "próximo concurso" (Provimento CNJ 219/2026, art. 7º).
- **Alertas**: sub judice, intervenção, extinta/anexada na lista do TJ, arrecadação zerada ou não declarada,
  queda forte, receita oscilante, muitos responsáveis em 10 anos e divergência entre CNJ e TJ.
- **Concorrência local**: quantas serventias do mesmo município têm atribuição em comum e a fatia de cada uma.
- **Qualidade de vida e acesso**: IDH-M 2010, homicídios por 100 mil (SIM/DATASUS, média 2022–2024),
  distância e tempo de carro até a capital e até a cidade de 100 mil+ mais próxima (OSRM), aeroporto com voo
  regular mais próximo (OurAirports) e cursos superiores presenciais (INEP 2024).
- **O que mudou**: vacâncias, provimentos, intervenções e novos responsáveis dos últimos 18 meses (histórico do CNJ),
  mais a diferença entre esta coleta e a anterior (retratos em `data/snapshots/`).
- **Ficha** de cada serventia com tudo acima, histórico desde 2010, decisões, responsáveis, serventias parecidas
  (e parecidas que estão vagas), botão de imprimir/salvar PDF e link direto.
- Mapa, comparação lado a lado, favoritos, resumo por estado e exportação em CSV.

## Arquivos gerados

- `painel_nacional.html`: arquivo único e offline (dados embutidos). Abre com dois cliques.
- `site/`: versão para hospedar. Carrega uma base leve e baixa o histórico de cada UF só quando a ficha pede.
  Não abre direto do disco (o navegador bloqueia a leitura dos arquivos): precisa de um servidor, por exemplo
  `python -m http.server 8765 --directory site` e abrir http://127.0.0.1:8765.
- `serventias_nacional.xlsx`: tabela completa para filtrar no Excel (o líquido usa as premissas padrão).

## Site com atualização mensal (GitHub Pages)

O arquivo `.github/workflows/atualizar.yml` roda todo dia 20 (e também pelo botão **Run workflow** na aba Actions):
coleta o Justiça Aberta do zero, relê as listas de vacância, monta o site, confere se a coleta veio completa
(se não veio, nada é publicado e o site anterior continua no ar), guarda o retrato da coleta em `data/snapshots/`
e publica o site no branch `gh-pages`, que o GitHub Pages serve.

Para montar em outro repositório: envie esta pasta (o `.gitignore` deixa de fora o cache grande), rode o workflow
uma vez e, em Settings → Pages, escolha "Deploy from a branch" → `gh-pages` / `(root)`.
O endereço fica `https://USUARIO.github.io/REPOSITORIO/`. Repositório e site gratuitos são públicos.

Se um dia o CNJ bloquear os servidores do GitHub, rode os comandos do início no seu computador e publique a pasta `site/`.

## Fontes e limites

- Justiça Aberta (CNJ): dados autodeclarados pelas serventias.
- Painel Nacional de Vacâncias (CNJ) e PDFs das listas de cada TJ: lidos automaticamente. Em AP, DF, ES, PI, RO,
  RR e RS a lista não traz o CNS de forma legível e fica só o link; MA, MG, MS, MT, PA, PE e RN estão com
  concurso em andamento e não publicaram lista no painel.
- IBGE (população 2026, PIB 2023, municípios), PNUD (IDH-M 2010, o último por município), DATASUS/SIM
  (óbitos por agressão e intervenção legal, que subestima onde há muitas mortes de causa indeterminada),
  INEP (Censo da Educação Superior), OurAirports (voo regular pode estar desatualizado) e OSRM/OpenStreetMap.
- `data/externos/` guarda essas fontes já processadas. São anuais: não precisam ser refeitas todo mês.
