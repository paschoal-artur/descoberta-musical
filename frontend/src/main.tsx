import React, { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import "@fontsource-variable/dm-sans";
import "./style.css";

type Artista = { id: string; nome: string; ouvintes_homonimo?: number };
type Conexao = { artista: string; ouvintes_em_comum: number; contribuicao?: number; afinidade?: number };
type Sugestao = Artista & {
  origem: string;
  criterio?: string;
  ouvintes: number;
  artista_em_comum: string | null;
  conexoes?: Conexao[];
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
  origem?: string;
  versao?: string;
  validacao: {
    dia: string;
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
  cosseno_assimetrico: "Cosseno assimétrico",
  svd: "SVD",
};
const inteiro = (v: number) => v.toLocaleString("pt-BR");
const dataExtenso = (dia: string) =>
  new Intl.DateTimeFormat("pt-BR", { day: "numeric", month: "long", timeZone: "UTC" }).format(new Date(dia + "T00:00:00Z"));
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
function Explicacao({ sugestao }: { sugestao: Sugestao }) {
  if (sugestao.origem === "popularidade") {
    return <small>Popular no catálogo · {inteiro(sugestao.ouvintes)} ouvintes</small>;
  }
  const conexoes = [...(sugestao.conexoes ?? [])];
  const comPesos = conexoes.length === 3 && conexoes.every(c => typeof c.contribuicao === "number");
  let resumo = "Sugestão por afinidade com o trio";
  const porMinimo = sugestao.criterio === "afinidade_minima";
  if (porMinimo) {
    conexoes.sort((a, b) => a.afinidade! - b.afinidade!);
    resumo = "Tem ouvintes em comum com cada uma das suas escolhas";
  } else if (comPesos) {
    conexoes.sort((a, b) => b.contribuicao! - a.contribuicao!);
    const [primeira, segunda, terceira] = conexoes;
    const margem = 0.05; // Diferença de até cinco pontos percentuais na explicação.
    if (primeira.contribuicao! - terceira.contribuicao! <= margem) {
      resumo = "Os três artistas contribuíram quase por igual";
    } else if (primeira.contribuicao! - segunda.contribuicao! <= margem) {
      resumo = `Contribuições próximas de ${primeira.artista} e ${segunda.artista}`;
    } else {
      resumo = `Maior contribuição de ${primeira.artista}`;
    }
  }
  return (
    <>
      <small>{resumo}</small>
      {conexoes.length === 3 && (
        <details className="conexoes">
          <summary aria-label={`Ver conexões com o trio para ${sugestao.nome}`}>Ver conexões com o trio</summary>
          <p>{porMinimo ? "A menor das três afinidades define a posição. Ela aparece na primeira linha. " : comPesos && "O percentual mostra quanto cada escolha contribuiu para a pontuação. "}
            A contagem mostra quantas pessoas ouviram tanto {sugestao.nome} quanto o artista da linha.</p>
          <table aria-label={`Contribuições para recomendar ${sugestao.nome}`}>
            <thead><tr>
              <th scope="col">Sua escolha</th>
              {porMinimo ? <th scope="col">Afinidade</th> : comPesos && <th scope="col">Parte da pontuação</th>}
              <th scope="col">Ouvintes em comum no treino</th>
            </tr></thead>
            <tbody>{conexoes.map(c => (
              <tr key={c.artista}>
                <th scope="row">{c.artista}</th>
                {porMinimo ? <td>{c.afinidade!.toLocaleString("pt-BR", { minimumFractionDigits: 3, maximumFractionDigits: 3 })}</td> : comPesos && <td>{pct(c.contribuicao!)}</td>}
                <td>{inteiro(c.ouvintes_em_comum)}</td>
              </tr>
            ))}</tbody>
          </table>
        </details>
      )}
    </>
  );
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
  const [original, setOriginal] = useState(false);
  return (
    <section className="experimento">
      <h1>Experimento</h1>
      <div className="selecionar-relatorio" role="group" aria-label="Escolher relatório">
        <button aria-pressed={!original} onClick={() => setOriginal(false)}>Modelo em uso</button>
        <button aria-pressed={original} onClick={() => setOriginal(true)}>Experimento original</button>
      </div>
      <Relatorio key={String(original)} original={original} />
    </section>
  );
}

function Relatorio({ original }: { original: boolean }) {
  const [dados, setDados] = useState<Experimento | null>(null);
  const [erro, setErro] = useState(false);
  const [tentativa, tentar] = useState(0);
  useEffect(() => {
    const c = new AbortController();
    setErro(false);
    consultar<Experimento>(original ? "/experimento" : "/experimento/atual", { signal: c.signal, cache: "no-store" })
      .then(setDados)
      .catch(() => {
        if (!c.signal.aborted) setErro(true);
      });
    return () => c.abort();
  }, [tentativa, original]);
  return (
    <>
      {dados && (
        <p className="abertura">
          {original ? "Relatório histórico do primeiro experimento, que identificava artistas pelo nome."
            : dados.origem === "diario" ? `Rodada diária em uso na API · versão ${dados.versao}`
            : `A API está usando o modelo do experimento original · versão ${dados.versao}`}
        </p>
      )}
      {erro ? (
        <p role="alert">
          As métricas deste relatório estão indisponíveis.{" "}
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
              <small>Ouvintes na validação</small>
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
          <h2>Validação de {dataExtenso(dados.validacao.dia)}</h2>
          <p>
            Hit Rate@5 é a proporção de ouvintes que tiveram pelo menos um
            acerto nas cinco sugestões.
          </p>
          <div className="quadro" tabIndex={0} role="region" aria-label="Comparação dos modelos na validação">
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
            <strong>{dados.teste?.dia ? `Teste de ${dataExtenso(dados.teste.dia)}` : "Teste do campeão"}</strong>
            {dados.teste ? <>
              <p><b>{pct(dados.teste.metricas.hit_rate_5)} de Hit Rate@5</b> · {inteiro(dados.teste.metricas.acertos)} de {inteiro(dados.teste.metricas.ouvintes)} ouvintes receberam pelo menos uma indicação que escutaram no dia de teste.</p>
              <p>O campeão indicou {inteiro(dados.teste.metricas.artistas_recomendados)} artistas distintos{dados.teste.metricas.cobertura_catalogo !== undefined && `, cobrindo ${pct(dados.teste.metricas.cobertura_catalogo)} do catálogo`}.</p>
            </> : <p>A avaliação do campeão está pendente.</p>}
          </div>
        </>
      )}
    </>
  );
}

function Descobrir() {
  const [escolhas, setEscolhas] = useState<Artista[]>([]);
  const [texto, setTexto] = useState("");
  const [exata, setExata] = useState(false);
  const [foco, setFoco] = useState(false);
  const [opcoes, setOpcoes] = useState<Artista[]>([]);
  const [catalogo, setCatalogo] = useState<number | null>(null);
  const [inspiracao, setInspiracao] = useState<Artista[]>([]);
  const [buscaErro, setBuscaErro] = useState(false);
  const [buscando, setBuscando] = useState(false);
  const [indice, setIndice] = useState(-1);
  const [sugestoes, setSugestoes] = useState<Sugestao[]>([]);
  const [metodo, setMetodo] = useState("");
  const [vagasTrio, setVagasTrio] = useState(0);
  const [carregando, setCarregando] = useState(false);
  const [erro, setErro] = useState(false);
  const entrada = useRef<HTMLInputElement>(null);
  const pedido = useRef<AbortController | null>(null);
  const tituloResultado = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    if (foco && indice >= 0) {
      document.getElementById(`opcao-${indice}`)?.scrollIntoView({ block: "nearest" });
    }
  }, [foco, indice]);
  useEffect(() => {
    if (sugestoes.length && tituloResultado.current?.getClientRects().length) {
      tituloResultado.current.focus({ preventScroll: true });
      tituloResultado.current.scrollIntoView({ block: "nearest" });
    }
  }, [sugestoes]);
  useEffect(() => {
    const c = new AbortController();
    consultar<{ artistas: number }>("/saude", { signal: c.signal, cache: "no-store" })
      .then(s => setCatalogo(s.artistas)).catch(() => {});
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
          `/artistas?limite=${exata ? 30 : 10}&exata=${exata}&q=` + encodeURIComponent(texto),
          { signal: c.signal },
        )
          .then((lista) => {
            if (!c.signal.aborted)
              setOpcoes(
                lista
                  .filter((a) => !escolhas.some((e) => e.id === a.id))
                  .slice(0, exata ? 30 : 6),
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
  }, [texto, escolhas, foco, exata]);
  function mudar(novas: Artista[]) {
    pedido.current?.abort();
    setCarregando(false);
    setErro(false);
    setSugestoes([]);
    setEscolhas(novas);
    setIndice(-1);
    setTexto("");
    setExata(false);
    setFoco(false);
  }
  function adicionar(a: Artista) {
    if (escolhas.length < 3 && !escolhas.some((e) => e.id === a.id)) {
      mudar([...escolhas, a]);
      if (escolhas.length < 2) {
        entrada.current?.focus();
        setFoco(false);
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
      const r = await consultar<{ metodo: string; vagas_trio?: number; sugestoes: Sugestao[] }>(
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
        setVagasTrio(r.vagas_trio ?? 0);
      }
    } catch {
      if (!c.signal.aborted) setErro(true);
    } finally {
      if (!c.signal.aborted) setCarregando(false);
    }
  }
  const listaAberta = foco && escolhas.length < 3;
  return (
    <div className="mesa">
      <section className="escolhas" aria-labelledby="titulo-descobrir">
        <div className="introducao">
          <h1 id="titulo-descobrir">Descobrir artistas</h1>
          <p>Escolha três artistas que você ouve. A gente indica outros cinco com base nos hábitos de escuta do público.</p>
        </div>
        <div className="selecao">
          <div className="titulo-painel">
            <h2>Seu trio</h2>
            <span className="contador" aria-live="polite">
              <span className="progresso" aria-hidden="true">
                {[1, 2, 3].map(n => <i key={n} className={n <= escolhas.length ? "preenchido" : undefined} />)}
              </span>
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
            <label htmlFor="busca">Buscar no catálogo{catalogo !== null && <span className="tamanho-catalogo"> · {inteiro(catalogo)} artistas</span>}</label>
            <div className="caixa-busca">
              <Icone nome="busca" />
              <input
                ref={entrada}
                id="busca"
                role="combobox"
                aria-autocomplete="list"
                aria-expanded={listaAberta}
                aria-controls={listaAberta ? "opcoes" : undefined}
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
                  setExata(false);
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
                {Array.from(texto.trim()).length === 1 && (
                  <button type="button" className="filtro-exato" aria-pressed={exata}
                    onClick={() => { setExata(!exata); entrada.current?.focus(); }}>
                    {exata ? "Voltar às sugestões" : `Buscar só o nome “${texto.trim()}”`}
                  </button>
                )}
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
                      <span>{a.nome}
                        {a.ouvintes_homonimo !== undefined && (
                          <small className="detalhe-homonimo" title={a.id}>
                            {inteiro(a.ouvintes_homonimo)} {a.ouvintes_homonimo === 1 ? "ouvinte" : "ouvintes"} · ID {a.id.slice(0, 8)}
                          </small>
                        )}
                      </span>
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
                  aria-label={`Remover ${a.nome}${a.ouvintes_homonimo !== undefined ? " · " + a.id.slice(0, 8) : ""}`}
                >
                  {a.nome}{a.ouvintes_homonimo !== undefined && ` · ${a.id.slice(0, 8)}`}
                  <Icone nome="fechar" />
                </button>
              ))}
            </div>
          )}
          {escolhas.length < 3 && inspiracao.length > 0 && (
            <div className="inspiracao">
              <p>Sugestões do catálogo</p>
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
            {carregando ? "Buscando sugestões…" : "Gerar recomendações"}
            <Icone nome="seta" />
          </button>
          {erro && (
            <p role="alert" className="falha">
              A consulta falhou. Você pode tentar de novo com o mesmo trio.
            </p>
          )}
        </div>
      </section>
      <section
        aria-label="Recomendações"
        className={"resultado" + (sugestoes.length ? " com-lista" : "")}
        aria-live="polite"
        aria-busy={carregando}
      >
        {sugestoes.length ? (
          <>
            <div className="titulo-resultado">
              <h2 ref={tituloResultado} tabIndex={-1}>Seu top 5</h2>
              <Icone nome="disco" />
            </div>
            <details className="criterio">
              <summary>Como a lista foi montada</summary>
              <p>
              {vagasTrio === 2
                ? "As três primeiras sugestões têm a maior soma de afinidades com seu trio. Nas duas últimas vagas, priorizamos quem compartilha público com cada uma das suas escolhas, comparando a ligação mais fraca de cada candidato."
                : metodo === "cosseno" || metodo === "cosseno_assimetrico"
                ? "O modelo soma a afinidade de cada sugestão com os três artistas que você escolheu. A afinidade leva em conta o tamanho de cada público."
                : `Cinco indicações por ${(metodos[metodo] ?? metodo).toLowerCase()}.`}
              </p>
            </details>
            <ol className="faixas">
              {sugestoes.map((a, i) => (
                <li key={a.id}>
                  <span>{String(i + 1).padStart(2, "0")}</span>
                  <div>
                    <strong>{a.nome}</strong>
                    <Explicacao sugestao={a} />
                  </div>
                </li>
              ))}
            </ol>
          </>
        ) : (
          <figure className="capa">
            <img src="/capa-vinil.webp" alt="Disco de vinil preto com rótulo laranja-vivo, parcialmente fora de uma capa cor de cobre" width="1000" height="1000" />
            <figcaption>
              <span className="icone-capa"><Icone nome="disco" /></span>
              <div>
                <h2>Seu top 5</h2>
                <p>{carregando ? "Buscando artistas para o seu trio…"
                  : escolhas.length === 3 ? "Trio completo. Gere suas recomendações."
                  : "Suas recomendações aparecem aqui."}</p>
              </div>
            </figcaption>
          </figure>
        )}
      </section>
    </div>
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
      <svg className="filtros-vinil" width="0" height="0" aria-hidden="true" focusable="false">
        <defs>
          <filter id="cobre-e-laranja" colorInterpolationFilters="sRGB" x="0" y="0" width="100%" height="100%">
            {/* A capa recebe o banho de cobre. O rótulo recupera o laranja da foto original. */}
            <feColorMatrix type="matrix" values=".393 .769 .189 0 0  .349 .686 .168 0 0  .272 .534 .131 0 0  0 0 0 1 0" />
            <feColorMatrix type="saturate" values="2.15" />
            <feColorMatrix type="hueRotate" values="-19" result="cobre" />
            <feColorMatrix in="SourceGraphic" type="matrix" values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  4 0 -4 0 -.44" result="mascaraRotulo" />
            <feComposite in="SourceGraphic" in2="mascaraRotulo" operator="in" result="rotulo" />
            <feComposite in="rotulo" in2="cobre" operator="over" />
          </filter>
        </defs>
      </svg>
      <header>
        <div className="barra">
          <a className="marca" href="#descobrir" aria-label="Lado B, início">
            <img src="/disco.svg" alt="" />
            Lado B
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
      <main>
        <div hidden={aba !== "descobrir"}><Descobrir /></div>
        {aba === "experimento" && <ExperimentoView />}
      </main>
      <footer>
        <span>Lado B <span className="divisor">/</span> Descoberta musical</span>
        <div><a href="https://listenbrainz.org/">Dados do ListenBrainz</a><a href="/docs">API <span aria-hidden="true">↗</span></a></div>
      </footer>
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
