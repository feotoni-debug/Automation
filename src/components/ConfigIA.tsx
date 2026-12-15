import { useEffect, useState } from "react";
import {
  PROVEDORES_IA,
  definirIAAtiva,
  obterConfigIA,
  removerChaveIA,
  salvarChaveIA,
  type EstadoChaveIA,
} from "../services/arcaService";

/** Seção "IA": a chave vive só no campo enquanto se digita; é limpa após salvar. */
export function ConfigIA() {
  const [estado, setEstado] = useState<EstadoChaveIA | null>(null);
  const [provedor, setProvedor] = useState(PROVEDORES_IA[0].valor);
  const [chave, setChave] = useState("");
  const [ocupado, setOcupado] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  const [confirmo, setConfirmo] = useState(false);

  const [falhaCarga, setFalhaCarga] = useState(false);
  const [tentativa, setTentativa] = useState(0);

  useEffect(() => {
    let ativo = true;
    setFalhaCarga(false);
    setErro(null);
    obterConfigIA()
      .then((e) => {
        if (!ativo) return;
        setEstado(e);
        if (PROVEDORES_IA.some((p) => p.valor === e.provedor)) setProvedor(e.provedor);
      })
      .catch((e) => {
        if (!ativo) return;
        setFalhaCarga(true);
        setErro(e instanceof Error ? e.message : "Não foi possível consultar a configuração de IA.");
      });
    return () => {
      ativo = false;
    };
  }, [tentativa]);

  async function executar(acao: () => Promise<EstadoChaveIA>) {
    setOcupado(true);
    setErro(null);
    try {
      setEstado(await acao());
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Erro inesperado.");
    } finally {
      setChave("");
      setOcupado(false);
    }
  }

  const local = provedor === "local";
  // O interruptor vale para o provedor SALVO; hospedado = a imagem sai desta máquina (LGPD).
  const salvo = estado?.provedor ?? provedor;
  const hospedado = salvo === "anthropic" || salvo === "nvidia";
  const nomeSalvo = salvo === "nvidia" ? "NVIDIA" : "Anthropic";
  useEffect(() => setConfirmo(false), [salvo]); // trocar de provedor exige confirmar de novo
  const consultando = !estado && !falhaCarga;
  const textoEstado = falhaCarga
    ? "Configuração de IA indisponível."
    : local
    ? !estado
      ? "Consultando..."
      : estado.provedor === "local" && estado.pronto
        ? `Servidor local pronto (${estado.endereco}). Chave opcional.`
        : "Servidor local não configurado: defina ARCA_IA_URL_LOCAL (127.0.0.1 ou localhost) e ARCA_IA_MODELO no servidor."
    : consultando
    ? "Consultando..."
    : estado?.configurada
      ? `Chave configurada (termina em ...${estado.final})${estado.origem === "ambiente" ? " — definida por variável de ambiente" : ""}`
      : "Nenhuma chave configurada";

  return (
    <section className="config-ia" aria-labelledby="config-ia-titulo">
      <h3 id="config-ia-titulo">IA</h3>
      <label className="config-ia-interruptor">
        <input
          type="checkbox"
          checked={estado?.ativa ?? false}
          disabled={ocupado || !estado || (hospedado && !estado.ativa && !confirmo)}
          onChange={(e) => {
            const ligar = e.target.checked;
            void executar(() => definirIAAtiva(ligar, ligar && hospedado && confirmo));
            if (!ligar) setConfirmo(false);
          }}
        />
        Usar IA na conferência (desligado por padrão)
      </label>
      <p className="config-ia-aviso">
        {salvo === "local"
          ? "Provedor local: a imagem é processada nesta máquina e nada é enviado para fora."
          : `Ao usar a IA, a imagem selecionada é enviada ao provedor (${nomeSalvo}). Use apenas documentos de exemplo até conferir a política de retenção e privacidade do serviço.`}
      </p>
      {hospedado && (
        <label className="config-ia-confirmo">
          <input
            type="checkbox"
            checked={confirmo}
            disabled={ocupado || !estado || estado.ativa}
            onChange={(e) => setConfirmo(e.target.checked)}
          />
          Entendo e confirmo o envio da imagem ao provedor ({nomeSalvo}).
        </label>
      )}
      <form
        className="config-ia-form"
        autoComplete="off"
        onSubmit={(e) => {
          e.preventDefault();
          if (chave || local) void executar(() => salvarChaveIA(provedor, chave || undefined));
        }}
      >
        <label>
          Provedor
          <select value={provedor} onChange={(e) => setProvedor(e.target.value)} disabled={ocupado}>
            {PROVEDORES_IA.map((p) => (
              <option key={p.valor} value={p.valor}>
                {p.rotulo}
              </option>
            ))}
          </select>
        </label>
        <label>
          {local ? "Chave da API (opcional)" : "Chave da API"}
          <input
            type="password"
            name="chave-api-ia"
            autoComplete="off"
            spellCheck={false}
            value={chave}
            onChange={(e) => setChave(e.target.value)}
            disabled={ocupado}
          />
        </label>
        <button type="submit" className="btn pequeno" disabled={ocupado || (!local && !chave)}>
          Salvar
        </button>
        <button
          type="button"
          className="btn secundario pequeno"
          disabled={ocupado || !estado?.configurada || estado.origem === "ambiente"}
          onClick={() => void executar(removerChaveIA)}
        >
          Remover
        </button>
      </form>
      <p className="config-ia-estado" role="status">
        {textoEstado}
      </p>
      {erro && (
        <p className="config-ia-erro" role="alert">
          {erro}
          {falhaCarga && (
            <>
              {" "}
              <button type="button" className="btn secundario pequeno" onClick={() => setTentativa((n) => n + 1)}>
                Tentar novamente
              </button>
            </>
          )}
        </p>
      )}
    </section>
  );
}
