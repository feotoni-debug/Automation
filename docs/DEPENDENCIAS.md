# Dependências de terceiros

Desde a correção A6 da auditoria de segurança, **`backend/vendor/` e `Disk1/` não são mais versionados**
(estão no `.gitignore`; o histórico do git não foi reescrito, então os blobs antigos continuam em commits anteriores).
O app **sobe e funciona sem o vendor**: todos os adaptadores usam `exists()` apenas para informar disponibilidade
em `/api/saude` e, na ausência da pasta, caem na implementação padrão em OpenCV/NumPy.

Dependências Python realmente necessárias: `backend/requirements.txt` (inclui `rapidfuzz`, que o adaptador
`texto_fuzz` importa; ele não vem do vendor).

Onde a coluna *Commit/versão* diz **a preencher**, a origem exata não foi registrada quando o código foi copiado para o
repositório; preencha ao baixar. Quando há versão, ela foi lida dos arquivos da cópia que estava no repositório.

## Repositórios (opcionais; só para os adaptadores avançados)

Pasta de destino: `backend/vendor/<pasta>`.

| Pasta | Origem | Commit / versão | Licença | Uso no app |
|---|---|---|---|---|
| `OCRmyPDF-main` | https://github.com/ocrmypdf/OCRmyPDF | cópia 17.13.1; commit **a preencher** | MPL-2.0 | `adapters/ocr.py` (só `exists()` e `sys.path`) |
| `DIRD-master` | https://github.com/hanquansanren/DIRD | commit **a preencher** (a cópia só tinha o README) | **a preencher** (cópia sem LICENSE) | `adapters/alinhamento.py` (executa `inference.py` se existir) |
| `opencv-5.x` | https://github.com/opencv/opencv (branch 5.x) | cópia 5.1.0-pre; commit **a preencher** | Apache-2.0 | só `exists()` em `/api/saude` |
| `diff-pdf-master` | https://github.com/vslavik/diff-pdf | commit **a preencher** | GPL-2.0-or-later | `adapters/diff_visual.py` (só `exists()`) |
| `docling-main` | https://github.com/DS4SD/docling | cópia 2.144.0; commit **a preencher** | MIT | `adapters/layout_doc.py` (`exists()` e `sys.path`) |
| `deepdoctection-master` | https://github.com/deepdoctection/deepdoctection | commit **a preencher** | Apache-2.0 | `adapters/layout_doc.py` |
| `Stamp-Signature-Segregate` | https://github.com/KumarShivam1908/Stamp-Signature-Segregate | commit **a preencher** | **GPL-3.0** | `adapters/segregacao.py` (pesos YOLO) |
| `DocTamper-main` | https://github.com/qcf-568/DocTamper | commit **a preencher** | código: **a preencher** (cópia sem LICENSE); **dataset: uso não comercial** (README) | `adapters/adulteracao.py` |
| `RapidFuzz-main` | https://github.com/rapidfuzz/RapidFuzz | commit **a preencher** | MIT | só `exists()`; o código usa o pacote pip `rapidfuzz` |

Atenção a licenças copyleft (GPL-2.0/GPL-3.0) e não comercial (dataset DocTamper) antes de redistribuir ou usar comercialmente.

## Pesos e artefatos binários

Os pesos são carregados com pickle (`torch.load`/`pickle.load`), então só use arquivos cujo SHA-256 confira com a tabela.
Os hashes abaixo são os dos arquivos que estavam no repositório em `a462f88` (calculados localmente); não são
hashes publicados pelos autores. Confirme a origem antes de confiar.

| Arquivo (relativo a `backend/vendor/`) | Origem | SHA-256 esperado |
|---|---|---|
| `Stamp-Signature-Segregate/webapp/model_weights/best.pt` (YOLO, ~18,9 MB) | repositório Stamp-Signature-Segregate (acima) | `ea1bc3738e1cba386e3405ee5f25cb322175ecb6698387038790d45b76dc07df` |
| `DocTamper-main/qt_table.pk` | repositório DocTamper | `713b20d5b931bf58fa5dd510a79d419ea35342c291e009e720c1567c4d8ecbec` |
| `DocTamper-main/pks/DocTamperV1-FCD_75.pk` | repositório DocTamper | `db67bd20045099927df492918ed3e340ab55c5a4f0d043f459e39aa6e1b73b0d` |
| `DocTamper-main/pks/DocTamperV1-FCD_80.pk` | repositório DocTamper | `66577ca95cfe6c4f1b6af0b2b415e9a673f364104ebcba06bc826425a003c12c` |
| `DocTamper-main/pks/DocTamperV1-FCD_85.pk` | repositório DocTamper | `b05122996db95b78214692bf3de35fe4995923af40eb3c8ad1e422d0eb8fba48` |
| `DocTamper-main/pks/DocTamperV1-FCD_90.pk` | repositório DocTamper | `3d42e7aa245c80d9566a981b4444c38b3964ac6650b59f07f6b5984915c14b51` |
| `DocTamper-main/models/pths/dtd.pth` (pesos do DocTamper, necessita GPU) | baixar conforme o README do DocTamper; **não estava no repositório** | **a preencher** |
| `DocTamper-main/models/pths/swin_imagenet.pt` | idem | **a preencher** |

Verificação: `sha256sum <arquivo>` (ou `Get-FileHash <arquivo> -Algorithm SHA256` no PowerShell).

## `Disk1/` (instalador PFU)

Era o instalador **Network Setup Tool for fi Series 3.4.0.2** (PFU Limited, `Setup.exe` e `NetworkSetupTool.msi`,
assinatura Authenticode válida segundo a auditoria). É software proprietário: não redistribuir pelo repositório.
Baixe do site oficial de suporte da PFU/Ricoh para a série fi, conferindo a assinatura digital do `Setup.exe`
(CN=PFU Limited). Hash: **a preencher** (não há hash publicado conhecido).

## Configuração do servidor (relacionada à segurança)

| Variável | Efeito |
|---|---|
| `ARCA_SCANNER_ROOT` | Raiz permitida para a pasta da digitalizadora (padrão `entrada_scanner/`). Só subpastas dela são aceitas em `POST /api/scanner/config`. Caminhos UNC não são aceitos; para usar um compartilhamento de rede, mapeie-o como unidade e aponte a raiz para ela. |
| `ARCA_SCANNER_TOKEN` | Fixa o token local (por padrão é gerado a cada boot). Necessário no `vite dev`, junto com `VITE_SCANNER_TOKEN` com o mesmo valor. |
