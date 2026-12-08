import React, { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import "@fontsource-variable/dm-sans";
import "@fontsource/dm-serif-display/latin-400.css";
import "./style.css";

type Artista = { id: string; nome: string };
type Sugestao = Artista & {
  origem: string;
  ouvintes: number;
  artista_em_comum: string | null;
  conexoes?: { artista: string; ouvintes_em_comum: number }[];
};
type Metricas = {
  ouvintes: number;
  acertos: number;
  hit_rate_5: number;
  artistas_recomendados: number;
  cobertura_catalogo?: number;
  vagas_completadas_por_popularidade: number;
};
type Experimento = {
  validacao: {
    campeao: string;
    catalogo: number;
    metodos: Record<string, Metricas>;
  };
  teste: {
    dia?: string;
    sha256?: string;
    metodo: string;
    metricas: Metricas;
  } | null;
};
const metodos: Record<string, string> = {
  popularidade: "Popularidade",
  cosseno: "Similaridade de cosseno",
  svd: "SVD",
};
const inteiro = (v: number) => v.toLocaleString("pt-BR");
const pct = (v: number) =>
  (100 * v).toLocaleString("pt-BR", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }) + "%";
async function consultar<T>(url: string, opcoes?: RequestInit): Promise<T> {
  const r = await fetch(url, opcoes);
  if (!r.ok) throw new Error("Falha na consulta");
  return r.json();
}
function Icone({
  nome,
}: {
  nome: "busca" | "seta" | "disco" | "mais" | "fechar";
}) {
  const paths = {
    busca: (
      <>
        <circle cx="10" cy="10" r="6" />
        <path d="m15 15 5 5" />
      </>
    ),
    seta: (
      <>
        <path d="M4 12h15m-6-6 6 6-6 6" />
      </>
    ),
    disco: (
      <>
        <circle cx="12" cy="12" r="9" />
        <circle cx="12" cy="12" r="3" />
        <path d="M6 11a6 6 0 0 1 5-5" />
      </>
    ),
    mais: <path d="M12 5v14M5 12h14" />,
    fechar: <path d="m6 6 12 12M18 6 6 18" />,
  };
  return (
    <svg
      className="icone"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {paths[nome]}
    </svg>
  );
}
function ExperimentoView() {
  const [dados, setDados] = useState<Experimento | null>(null);
  const [erro, setErro] = useState(false);
  const [tentativa, tentar] = useState(0);
  useEffect(() => {
    const c = new AbortController();
    setErro(false);
    consultar<Experimento>("/experimento", { signal: c.signal })
      .then(setDados)
      .catch(() => {
        if (!c.signal.aborted) setErro(true);
      });
    return () => c.abort();
  }, [tentativa]);
  return (
    <section className="experimento">
      <p className="kicker">Por dentro do modelo</p>
      <h1>O que a escuta revelou.</h1>
      <p className="abertura">
        Comparamos cinco recomendações por ouvinte com os artistas que essa
        pessoa ouviu pela primeira vez no histórico observado.
      </p>
      {erro ? (
        <p role="alert">
          O relatório está indisponível.{" "}
          <button className="link" onClick={() => tentar(tentativa + 1)}>
            Tentar novamente
          </button>
        </p>
      ) : !dados ? (
        <p role="status">Carregando o experimento…</p>
      ) : (
        <>
          <div className="dados-chave">
            <div>
              <small>Método selecionado</small>
              <strong>
                {metodos[dados.validacao.campeao] ?? dados.validacao.campeao}
              </strong>
            </div>
            <div>
              <small>Ouvintes avaliados</small>
              <strong>
                {inteiro(
                  dados.validacao.metodos[dados.validacao.campeao].ouvintes,
                )}
              </strong>
            </div>
            <div>
              <small>Artistas no catálogo</small>
              <strong>{inteiro(dados.validacao.catalogo)}</strong>
            </div>
          </div>
          <h2>Validação de 3 de dezembro</h2>
          <p>
            Hit Rate@5 é a proporção de ouvintes que tiveram pelo menos um
            acerto nas cinco sugestões.
          </p>
          <div className="quadro">
            <table>
              <thead>
                <tr>
                  <th>Método</th>
                  <th>Hit Rate@5</th>
                  <th>Ouvintes com acerto</th>
                  <th>Artistas indicados</th>
                  <th>Cobertura</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(dados.validacao.metodos).map(([k, m]) => {
                  const campeao = k === dados.validacao.campeao;
                  return (
                    <tr key={k} className={campeao ? "campeao" : undefined}>
                      <th>
                        {metodos[k] ?? k}
                        {campeao && <span className="selo">Campeão</span>}
                      </th>
                      <td>{pct(m.hit_rate_5)}</td>
                      <td>{inteiro(m.acertos)}</td>
                      <td>{inteiro(m.artistas_recomendados)}</td>
                      <td>
                        {m.cobertura_catalogo !== undefined
                          ? pct(m.cobertura_catalogo)
                          : "—"}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <div className="nota">
            <strong>Teste de 4 de dezembro</strong>
            <p>
              {dados.teste
                ? `O modelo congelado (${metodos[dados.teste.metodo] ?? dados.teste.metodo}${dados.teste.sha256 ? `, versão ${dados.teste.sha256.slice(0, 12)}` : ""}) obteve ${pct(dados.teste.metricas.hit_rate_5)} de Hit Rate@5 (${inteiro(dados.teste.metricas.acertos)} de ${inteiro(dados.teste.metricas.ouvintes)} ouvintes), indicando ${inteiro(dados.teste.metricas.artistas_recomendados)} artistas${dados.teste.metricas.cobertura_catalogo !== undefined ? ` (${pct(dados.teste.metricas.cobertura_catalogo)} do catálogo)` : ""}.`
                : "Resultado pendente da coleta do dia completo e da avaliação do modelo congelado."}
            </p>
          </div>
        </>
      )}
    </section>
  );
}

function Descobrir() {
  const [escolhas, setEscolhas] = useState<Artista[]>([]);
  const [texto, setTexto] = useState("");
  const [foco, setFoco] = useState(false);
  const [opcoes, setOpcoes] = useState<Artista[]>([]);
  const [inspiracao, setInspiracao] = useState<Artista[]>([]);
  const [buscaErro, setBuscaErro] = useState(false);
  const [buscando, setBuscando] = useState(false);
  const [indice, setIndice] = useState(-1);
  const [sugestoes, setSugestoes] = useState<Sugestao[]>([]);
  const [metodo, setMetodo] = useState("");
  const [carregando, setCarregando] = useState(false);
  const [erro, setErro] = useState(false);
  const entrada = useRef<HTMLInputElement>(null);
  const pedido = useRef<AbortController | null>(null);
  useEffect(() => {
    const c = new AbortController();
    consultar<Artista[]>("/artistas?limite=6", { signal: c.signal })
      .then(setInspiracao)
      .catch(() => {});
    return () => {
      c.abort();
      pedido.current?.abort();
    };
  }, []);
  useEffect(() => {
    const c = new AbortController();
    setOpcoes([]);
    setIndice(-1);
    setBuscaErro(false);
    if (!foco || escolhas.length === 3) {
      setBuscando(false);
      return () => c.abort();
    }
    setBuscando(true);
    const timer = window.setTimeout(
      () =>
        consultar<Artista[]>(
          "/artistas?limite=10&q=" + encodeURIComponent(texto),
          { signal: c.signal },
        )
          .then((lista) => {
            if (!c.signal.aborted)
              setOpcoes(
                lista
                  .filter((a) => !escolhas.some((e) => e.id === a.id))
                  .slice(0, 6),
              );
          })
          .catch(() => {
            if (!c.signal.aborted) setBuscaErro(true);
          })
          .finally(() => {
            if (!c.signal.aborted) setBuscando(false);
          }),
      120,
    );
    return () => {
      window.clearTimeout(timer);
      c.abort();
    };
  }, [texto, escolhas, foco]);
  function mudar(novas: Artista[]) {
    pedido.current?.abort();
    setCarregando(false);
    setErro(false);
    setSugestoes([]);
    setEscolhas(novas);
    setIndice(-1);
    setTexto("");
    setFoco(false);
  }
  function adicionar(a: Artista) {
    if (escolhas.length < 3 && !escolhas.some((e) => e.id === a.id)) {
      mudar([...escolhas, a]);
      if (escolhas.length < 2) {
        entrada.current?.focus();
        setFoco(true);
      }
    }
  }
  async function descobrir() {
    const c = new AbortController();
    pedido.current?.abort();
    pedido.current = c;
    setCarregando(true);
    setErro(false);
    setFoco(false);
    try {
      const r = await consultar<{ metodo: string; sugestoes: Sugestao[] }>(
        "/recomendacoes",
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ artistas: escolhas.map((e) => e.id) }),
          signal: c.signal,
        },
      );
      if (!c.signal.aborted) {
        setSugestoes(r.sugestoes);
        setMetodo(r.metodo);
      }
    } catch {
      if (!c.signal.aborted) setErro(true);
    } finally {
      if (!c.signal.aborted) setCarregando(false);
    }
  }
  const listaAberta = foco && escolhas.length < 3;
  return (
    <>
      <section className="hero">
        <div className="hero-texto">
          <p className="kicker">
            <span className="sinal" />
            Descoberta musical
          </p>
          <h1>
            Seu gosto tem
            <br />
            um <em>lado B.</em>
          </h1>
          <p>
            Escolha três artistas de que você gosta. Descubra outros cinco para
            a sua próxima escuta.
          </p>
        </div>
        <div className="foto">
          <img
            src="/toca-discos.webp"
            alt="Agulha de um toca-discos sobre um disco de vinil preto"
          />
        </div>
      </section>
      <div className="mesa">
        <section className="painel escolhas">
          <div className="titulo-painel">
            <div>
              <p className="kicker">Ponto de partida</p>
              <h2>Seus artistas</h2>
            </div>
            <span className="contador" aria-live="polite">
              {escolhas.length} de 3
            </span>
          </div>
          <div
            className="busca-area"
            onBlur={(e) => {
              if (!e.currentTarget.contains(e.relatedTarget as Node))
                setFoco(false);
            }}
          >
            <label htmlFor="busca">Buscar no catálogo</label>
            <div className="caixa-busca">
              <Icone nome="busca" />
              <input
                ref={entrada}
                id="busca"
                role="combobox"
                aria-autocomplete="list"
                aria-expanded={listaAberta}
                aria-controls="opcoes"
                aria-activedescendant={
                  indice >= 0 ? `opcao-${indice}` : undefined
                }
                disabled={escolhas.length === 3}
                placeholder={
                  escolhas.length === 3
                    ? "Trio completo"
                    : "Digite o nome de um artista"
                }
                value={texto}
                onFocus={() => setFoco(true)}
                onClick={() => setFoco(true)}
                onChange={(e) => {
                  setTexto(e.target.value);
                  setFoco(true);
                }}
                onKeyDown={(e) => {
                  if (e.key === "Escape") {
                    setFoco(false);
                    setIndice(-1);
                  } else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
                    e.preventDefault();
                    setFoco(true);
                    setIndice((i) =>
                      opcoes.length
                        ? i < 0 && e.key === "ArrowUp"
                          ? opcoes.length - 1
                          : (i +
                              (e.key === "ArrowDown" ? 1 : -1) +
                              opcoes.length) %
                            opcoes.length
                        : -1,
                    );
                  } else if (
                    e.key === "Enter" &&
                    listaAberta &&
                    opcoes[indice]
                  ) {
                    e.preventDefault();
                    adicionar(opcoes[indice]);
                  }
                }}
              />
            </div>
            {listaAberta && (
              <div className="dropdown">
                <ul
                  role="listbox"
                  id="opcoes"
                  aria-label="Artistas encontrados"
                >
                  {opcoes.map((a, i) => (
                    <li
                      key={a.id}
                      id={`opcao-${i}`}
                      role="option"
                      aria-selected={i === indice}
                      onMouseDown={(e) => e.preventDefault()}
                      onClick={() => adicionar(a)}
                    >
                      {a.nome}
                      <Icone nome="mais" />
                    </li>
                  ))}
                </ul>
                {!opcoes.length && (
                  <p role="status">
                    {buscaErro
                      ? "Busca indisponível. Tente novamente."
                      : buscando
                        ? "Buscando…"
                        : "Nenhum artista encontrado."}
                  </p>
                )}
              </div>
            )}
          </div>
          {escolhas.length > 0 && (
            <div className="selecionados">
              {escolhas.map((a) => (
                <button
                  key={a.id}
                  onClick={() => mudar(escolhas.filter((e) => e.id !== a.id))}
                  aria-label={"Remover " + a.nome}
                >
                  {a.nome}
                  <Icone nome="fechar" />
                </button>
              ))}
            </div>
          )}
          {escolhas.length < 3 && inspiracao.length > 0 && (
            <div className="inspiracao">
              <p>Experimente com</p>
              <div>
                {inspiracao
                  .filter((a) => !escolhas.some((e) => e.id === a.id))
                  .slice(0, 4)
                  .map((a) => (
                    <button key={a.id} onClick={() => adicionar(a)}>
                      <Icone nome="mais" />
                      {a.nome}
                    </button>
                  ))}
              </div>
            </div>
          )}
          <button
            className="acao"
            onClick={descobrir}
            disabled={escolhas.length !== 3 || carregando}
          >
            {carregando ? "Buscando sugestões…" : "Descobrir artistas"}
            <Icone nome="seta" />
          </button>
          {erro && (
            <p role="alert" className="falha">
              A consulta falhou. Você pode tentar de novo com o mesmo trio.
            </p>
          )}
        </section>
        <section
          className="painel resultado"
          aria-live="polite"
          aria-busy={carregando}
        >
          <div className="titulo-painel">
            <div>
              <p className="kicker">Para ouvir depois</p>
              <h2>Suas descobertas</h2>
            </div>
            <Icone nome="disco" />
          </div>
          {sugestoes.length ? (
            <>
              <p className="criterio">
                {metodo === "cosseno"
                  ? "O modelo soma a afinidade de cada sugestão com os três artistas que você escolheu. A afinidade leva em conta o tamanho de cada público."
                  : `Cinco indicações por ${(metodos[metodo] ?? metodo).toLowerCase()}.`}
              </p>
              <ol className="faixas">
                {sugestoes.map((a, i) => (
                  <li key={a.id}>
                    <span>{String(i + 1).padStart(2, "0")}</span>
                    <div>
                      <strong>{a.nome}</strong>
                      <small>
                        {a.origem === "popularidade"
                          ? `Popular no catálogo · ${inteiro(a.ouvintes)} ouvintes`
                          : a.artista_em_comum
                            ? `Maior afinidade com ${a.artista_em_comum}`
                            : "Sugestão por afinidade com o trio"}
                      </small>
                      {a.origem === "afinidade" && a.conexoes?.length === 3 && (
                        <details className="conexoes">
                          <summary aria-label={`Ver conexões com o trio para ${a.nome}`}>
                            Ver conexões com o trio
                          </summary>
                          <p>Cada linha conta quem ouviu {a.nome} e o artista indicado durante o treino.</p>
                          <dl>
                            {a.conexoes.map((c) => (
                              <div key={c.artista}>
                                <dt>{c.artista}</dt>
                                <dd>{inteiro(c.ouvintes_em_comum)}</dd>
                              </div>
                            ))}
                          </dl>
                        </details>
                      )}
                    </div>
                  </li>
                ))}
              </ol>
            </>
          ) : (
            <div className="vazio">
              <div className="capa" aria-hidden="true">
                <i />
                <b />
              </div>
              <strong>À espera do seu trio</strong>
              <p>Suas cinco sugestões aparecem aqui.</p>
            </div>
          )}
        </section>
      </div>
    </>
  );
}
function App() {
  const [aba, setAba] = useState(
    location.hash === "#experimento" ? "experimento" : "descobrir",
  );
  useEffect(() => {
    const muda = () =>
      setAba(location.hash === "#experimento" ? "experimento" : "descobrir");
    window.addEventListener("hashchange", muda);
    return () => window.removeEventListener("hashchange", muda);
  }, []);
  return (
    <>
      <header>
        <div className="barra">
          <a className="marca" href="#descobrir" aria-label="Lado B, início">
            <img src="/disco.svg" alt="" />
            Lado B<span>.</span>
          </a>
          <nav aria-label="Navegação principal">
            <a
              href="#descobrir"
              aria-current={aba === "descobrir" ? "page" : undefined}
            >
              Descobrir
            </a>
            <a
              href="#experimento"
              aria-current={aba === "experimento" ? "page" : undefined}
            >
              Experimento
            </a>
          </nav>
        </div>
      </header>
      <main>{aba === "descobrir" ? <Descobrir /> : <ExperimentoView />}</main>
      <footer>
        <span>Lado B · Descoberta musical</span>
        <span>Dados do ListenBrainz</span>
      </footer>
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
