import { useState } from "react";
import type { Marca, StatusConferencia } from "../types";
import {
  IAIndisponivelError,
  marcaElegivelParaIA,
  pedirOpiniaoIA,
  recortarRegiao,
  type OpiniaoIA,
} from "../services/arcaService";
import { StatusConferenciaBadge, StatusDeteccaoBadge } from "./Badges";
import { Recorte } from "./Recorte";

interface Props {
  marca: Marca;
  imagemArca: string;
  imagemFisico: string;
  ativa: boolean;
  decisao: StatusConferencia;
  onSelecionar: () => void;
  /** Interruptor de IA ligado em Configurações; desligado, o botão fica oculto. */
  iaAtiva?: boolean;
  protocolo?: string;
}

const ROTULO_SEMELHANTE: Record<OpiniaoIA["semelhante"], string> = {
  sim: "Semelhantes",
  nao: "Diferentes",
  incerto: "Incerto",
};

const opcoes: StatusConferencia[] = ["Confirmado", "Divergente", "Pendente"];

export function MarcaItem({ marca, imagemArca, imagemFisico, ativa, decisao, onSelecionar, iaAtiva = false, protocolo = "" }: Props) {
  const [opiniao, setOpiniao] = useState<OpiniaoIA | null>(null);
  const [carregando, setCarregando] = useState(false);
  const [erroIA, setErroIA] = useState<string | null>(null);

  async function pedirOpiniao() {
    setCarregando(true);
    setErroIA(null);
    try {
      const [recorteArca, recorteFisico] = await Promise.all([
        recortarRegiao(imagemArca, marca.regiao),
        recortarRegiao(imagemFisico, marca.regiao),
      ]);
      setOpiniao(
        await pedirOpiniaoIA({
          protocolo,
          tipo: marca.tipo,
          status: marca.status,
          confianca: marca.confianca,
          recorteArca,
          recorteFisico,
        }),
      );
    } catch (e) {
      setErroIA(e instanceof IAIndisponivelError || !(e instanceof Error) ? "IA indisponível" : e.message);
    } finally {
      setCarregando(false);
    }
  }

  return (
    <li className={`marca-item ${ativa ? "ativa" : ""}`}>
      <div
        className="marca-topo"
        role="button"
        tabIndex={0}
        onClick={onSelecionar}
        onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), onSelecionar())}
        aria-pressed={ativa}
      >
        <div className="marca-recortes">
          <Recorte imagem={imagemArca} regiao={marca.regiao} rotulo="ARCA" />
          <Recorte imagem={imagemFisico} regiao={marca.regiao} rotulo="Físico" />
        </div>
        <div className="marca-info">
          <strong>
            {marca.tipo === "assinatura" ? "Assinatura" : "Carimbo"} · pág. {marca.pagina}
          </strong>
          <span className="muted">{marca.descricao}</span>
          <div className="linha">
            <StatusDeteccaoBadge status={marca.status} />
            <span className="confianca" title="Nível de confiança">
              {marca.confianca}%
            </span>
          </div>
          <div className="barra" aria-hidden>
            <div style={{ width: `${marca.confianca}%` }} />
          </div>
        </div>
      </div>
      <div
        className="decisao bloqueada"
        role="group"
        aria-label="Classificação automática bloqueada por faixa de confiança"
        title="Classificação definida automaticamente pelo percentual de confiança (90%–100%: Confirmado | >50%: Pendente | ≤50%: Divergente)"
      >
        {opcoes.map((o) => {
          const selecionado = decisao === o;
          return (
            <button
              key={o}
              type="button"
              disabled
              className={`op ${o.toLowerCase()} ${selecionado ? "sel" : "inativo-bloq"}`}
              aria-pressed={selecionado}
            >
              {selecionado ? `✓ ${o}` : o}
            </button>
          );
        })}
      </div>
      {iaAtiva && marcaElegivelParaIA(marca.status, marca.confianca) && (
        <div className="opiniao-ia">
          <button type="button" className="btn secundario pequeno" disabled={carregando} onClick={() => void pedirOpiniao()}>
            {carregando ? "Consultando IA..." : "Pedir opinião da IA"}
          </button>
          <small className="muted">Ao usar a IA, a imagem selecionada é enviada ao provedor.</small>
          {erroIA && <p role="alert">{erroIA}</p>}
          {opiniao && (
            <div className="opiniao-ia-resultado" aria-label="Opinião da IA">
              <strong>Opinião da IA: {ROTULO_SEMELHANTE[opiniao.semelhante]}</strong>
              <span>{opiniao.motivo}</span>
              {opiniao.observacoes && <span className="muted">{opiniao.observacoes}</span>}
              <small className="muted">Apenas informativo — não altera o status nem a confiança.</small>
            </div>
          )}
        </div>
      )}
      <div className="sr-only">
        <StatusConferenciaBadge status={decisao} />
      </div>
    </li>
  );
}
