# Conferência de Títulos (ARCA × Documento Físico)

Aplicação web e API para apoio à conferência de títulos, comparando documentos da **ARCA** com **documentos físicos** (PDFs ou imagens). O sistema realiza o pareamento automático de páginas em massa, alinha os documentos, localiza carimbos e assinaturas, aponta divergências estruturais/textuais e monitora pastas de digitalização (scanner).

> [!IMPORTANT]
> **Aviso:** O resultado gerado pela aplicação destina-se exclusivamente à **conferência humana** e **não representa validação de autenticidade** documental.

---

## Esteira de Análise (7 Etapas)

Orquestrada em `backend/app/pipeline.py`, com cada etapa isolada em `backend/app/adapters/`:

| Etapa | Componente(s) | Adaptador | Função |
|---|---|---|---|
| 1 | OCRmyPDF | `ocr.py` | Normalização e pré-processamento documental |
| 2 | DIRD + OpenCV 5.x | `alinhamento.py` | Alinhamento geométrico e retificação de página (ORB + Homografia) |
| 3 | diff-pdf | `diff_visual.py` | Diferenciação estrutural global da página |
| 4 | Docling + deepdoctection | `layout_doc.py` | Mapeamento de layout (isola corpo de texto) |
| 5 | Stamp-Signature-Segregate | `segregacao.py` | Localização de carimbos e assinaturas (YOLOv12 + Morfologia) |
| 6 | DocTamper + OpenCV | `adulteracao.py` | Verificação de indício de adulteração e similaridade dos recortes |
| 7 | RapidFuzz | `texto_fuzz.py` | Fiscalização de conformidade textual em segundo plano |

---

## Endpoints da API (`backend/app/main.py`)

- `GET /api/saude` — Retorna o status dos repositórios integrados na esteira e dos modelos ativos.
- `POST /api/previa` — Gera prévia em imagem das páginas enviadas.
- `POST /api/comparar` — Executa a conferência em massa entre arquivos ARCA e Físico.
- **Monitoramento de Scanner (`entrada_scanner/`):**
  - `GET /api/scanner/arquivos` — Lista arquivos disponíveis na pasta monitorada.
  - `GET /api/scanner/config` / `POST /api/scanner/config` — Consulta ou altera a pasta monitorada.
  - `GET /api/scanner/arquivos/{nome}/paginas` — Retorna as páginas de um arquivo do scanner.
  - `GET /api/scanner/arquivos/{nome}/download` — Faz o download de um arquivo do scanner.
  - `DELETE /api/scanner/arquivos/{nome}` / `DELETE /api/scanner/limpar` — Remove um arquivo ou limpa a pasta.
  - `POST /api/scanner/simular` — Simula uma digitalização para testes.

---

## Como Instalar e Rodar

### Pré-requisitos

- **Node.js** e **npm** (frontend React + Vite + TypeScript)
- **Python 3.12+** (backend FastAPI)

### 1. Frontend

Na raiz do projeto:

```powershell
npm install
```

### 2. Backend

Entre na pasta `backend/`, crie o ambiente virtual e instale as dependências:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

*(Opcional)* Para ativar o DocTamper (detecção de adulteração com GPU NVIDIA), instale as dependências comentadas em `backend/requirements.txt` e baixe os pesos do modelo conforme `backend/README.md`.

### 3. Executando

**Modo unificado (recomendado para uso local / demo):**

Na raiz do projeto, execute `iniciar_demo.bat` ou:

```powershell
npm run start
```

Isso compila o frontend (`dist/`) e inicia o servidor FastAPI unificado em `http://127.0.0.1:5173`.

**Modo desenvolvimento (frontend e backend separados):**

Terminal 1 (Backend na porta 8000):

```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000
```

Terminal 2 (Frontend Vite):

```powershell
npm run dev
```

---

## Variáveis de Ambiente

Copie `.env.example` para `.env.local` na raiz do projeto quando rodar o frontend separado do backend (`npm run dev`):

```env
VITE_API_URL=http://127.0.0.1:8000
```

---

## Testes

Para executar o teste de fumaça do pipeline com imagens sintéticas:

```powershell
cd backend
.\.venv\Scripts\python.exe teste_pipeline.py
```

---

## Recursos em branches ainda não mesclados ao `main`

Os itens abaixo existem em outros branches do repositório e **não estão no `main`**. Não se aplicam ao código deste branch até serem mesclados.

### Painel de IA (`feat/ia-provedor-nvidia`)

- Provedores de IA configuráveis: NVIDIA hospedada, provedor local compatível com OpenAI (apenas `localhost`) e chave por provedor.
- Variáveis de ambiente lidas pelo backend: `ARCA_IA_API_KEY`, `ARCA_IA_URL`, `ARCA_IA_URL_NVIDIA`, `ARCA_IA_URL_LOCAL`, `ARCA_IA_MODELO`, `ARCA_IA_TIMEOUT_S`, `ARCA_IA_MAX_CHAMADAS_DOC`, `ARCA_IA_MAX_CHAMADAS_HORA` e `ARCA_IA_TETO_DIARIO_BRL`. Os valores reais não vão para o repositório.
- O painel mostra a causa do erro (chave inválida, servidor fora do ar, resposta não JSON) e tem o botão **Tentar novamente**. A chave nunca é exibida.

### Modo de desenvolvimento com token local (`feat/ia-provedor-nvidia`)

- `npm run dev:tudo` (`scripts/dev.mjs`) sobe o backend na porta 8000 e o Vite na 5173 com um token local gerado a cada execução, sem gravar em disco.
- `npm run dev` sozinho sobe só o Vite. Sem o backend e sem o token, o painel de IA mostra erro.
- Guia de inicialização: `docs/COMO_INICIAR.md` (no branch).

### Segurança da API do scanner (`fix/seguranca-a1-a2-a6`, commit `9fd51a8`)

- As rotas `/api/scanner/*` exigem o cabeçalho `X-Scanner-Token`, comparado em tempo constante.
- CORS restrito a `127.0.0.1` e `localhost`; o host também é validado.
- A pasta do scanner só pode ser uma subpasta de `ARCA_SCANNER_ROOT` (padrão `entrada_scanner/`); UNC e `~` são recusados.
- Download, páginas e remoção só aceitam as extensões de imagem e PDF previstas.
- O protocolo de `POST /api/scanner/simular` precisa seguir o formato `AAAA-NNNNNN`.
- Pendências registradas pela auditoria: `/api/previa` e `/api/comparar` ainda sem token; `VITE_SCANNER_TOKEN` não deve ser definido no build.

### Dependências de terceiros (`docs/DEPENDENCIAS.md`, no branch de segurança)

- `backend/vendor/` e `Disk1/` saem do repositório. O app funciona sem o `vendor/`: os adaptadores caem na implementação em OpenCV/NumPy quando a pasta não existe.
- O `Disk1/` era um instalador proprietário do fabricante do scanner e não deve ser redistribuído pelo repositório. Baixe-o do site oficial.
- Licenças copyleft (GPL) e o dataset do DocTamper (uso não comercial) devem ser verificados antes de redistribuir ou usar comercialmente.
- Pesos carregados com pickle só devem ser usados com o SHA-256 conferido. A tabela de hashes está em `docs/DEPENDENCIAS.md`.
