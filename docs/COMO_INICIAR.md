# Como iniciar o app

| Modo | Comando | Endereço |
|------|---------|----------|
| Uso normal (recomendado) | duplo clique em `iniciar_demo.bat` (ou `npm start`) | http://127.0.0.1:5173 |
| Desenvolvimento (recarga automática) | `npm run dev:tudo` | http://localhost:5173 |

Os dois sobem frontend **e** backend (a API de IA, o scanner e o token local). `npm run dev` sozinho sobe só o Vite:
sem o backend na porta 8000 e sem token, o painel "IA" mostra erro. O `dev:tudo` gera um token e o passa aos dois lados.

Se o painel "IA" mostrar "O servidor local não está respondendo" ou "não recebeu o token local", inicie pelo modo acima e clique em
**Tentar novamente**.

## Pasta da digitalizadora

A tela Digitalizadora monitora, por padrão, **`C:\Digitalizações`** (no Windows). Essa pasta é também a **raiz permitida**:
só ela e suas subpastas podem ser escolhidas na tela (caminhos fora dela, `..`, UNC e links que escapem são recusados).
O servidor cria a pasta ao iniciar, se não existir. Configure o software do scanner para salvar os PDFs lá.

Para usar outra raiz, defina `ARCA_SCANNER_ROOT` antes de subir o servidor (ex.: `set ARCA_SCANNER_ROOT=D:\Scans`).
O padrão está em `DEFAULT_SCANNER_DIR` (`backend/app/scanner_monitor.py`); fora do Windows o padrão é `entrada_scanner/`.
