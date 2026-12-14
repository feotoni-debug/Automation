import { useState } from "react";
import {
  IAIndisponivelError,
  lerCamposIA,
  type CamposLidos,
  type ComparacaoCampos,
  type SituacaoCampo,
} from "../services/arcaService";

interface Props {
  protocolo: string;
  /** Primeira página do documento físico (data URL). Só ela é enviada. */
  paginaFisico?: string;
  camposArca?: Partial<CamposLidos>;
}

const ROTULOS: Record<keyof CamposLidos, string> = {
  protocolo: "Protocolo",
  nomes: "Nomes",
  documentos: "CPF/CNPJ",
  datas: "Datas",
};
const SITUACAO: Record<SituacaoCampo, string> = {
  igual: "Confere com a ARCA",
  parcial: "Parcialmente parecido",
  diferente: "Diferente da ARCA",
  nao_lido: "Não lido pela IA",
  sem_referencia: "Sem dado da ARCA para comparar",
};

/** "Ler campos com IA": nada automático; só informa, não altera status nem confiança. Texto sempre via React (escapado). */
export function CamposIA({ protocolo, paginaFisico, camposArca }: Props) {
  const [carregando, setCarregando] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  const [lido, setLido] = useState<{ campos: CamposLidos; comparacao: ComparacaoCampos | null } | null>(null);

  async function ler() {
    if (!paginaFisico) return;
    setCarregando(true);
    setErro(null);
    try {
      const blob = await (await fetch(paginaFisico)).blob();
      setLido(await lerCamposIA(protocolo, [blob], camposArca));
    } catch (e) {
      setErro(e instanceof IAIndisponivelError || !(e instanceof Error) ? "IA indisponível" : e.message);
    } finally {
      setCarregando(false);
    }
  }

  return (
    <section className="campos-ia" aria-label="Leitura de campos com IA">
      <button type="button" className="btn secundario pequeno" disabled={carregando || !paginaFisico} onClick={() => void ler()}>
        {carregando ? "Lendo..." : "Ler campos com IA"}
      </button>
      <small className="muted">Ao usar a IA, a imagem selecionada é enviada ao provedor.</small>
      {erro && <p role="alert">{erro}</p>}
      {lido && (
        <dl className="campos-ia-resultado">
          {(Object.keys(ROTULOS) as Array<keyof CamposLidos>).map((k) => {
            const v = lido.campos[k];
            const texto = v === null ? "—" : Array.isArray(v) ? (v.length ? v.join(", ") : "—") : v;
            const comp = lido.comparacao?.[k];
            return (
              <div key={k}>
                <dt>{ROTULOS[k]}</dt>
                <dd>
                  {texto}
                  {comp && <span className={`campo-${comp.situacao}`}> · {SITUACAO[comp.situacao]}</span>}
                </dd>
              </div>
            );
          })}
        </dl>
      )}
    </section>
  );
}
