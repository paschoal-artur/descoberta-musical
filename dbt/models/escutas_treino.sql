with filtradas as (
    select
        ouvinte,
        lower(nfc_normalize(trim(artista))) as artista,
        nfc_normalize(trim(artista)) as artista_exibicao,
        ouvido_utc,
        recebido_utc,
        publicado_utc,
        coalesce(nullif(trim(recording_msid), ''), lower(nfc_normalize(trim(artista)))) as chave_gravacao
    from read_parquet({{ lista_parquet(var("arquivos_treino")) }})
    where ouvido_utc >= timestamp '{{ var("inicio_treino_utc") }}'
      and ouvido_utc < timestamp '{{ var("inicio_validacao_utc") }}'
      and recebido_utc < timestamp '{{ var("inicio_validacao_utc") }}'
      and publicado_utc < timestamp '{{ var("limite_publicacao_treino_utc") }}'
      and nullif(trim(artista), '') is not null
)
select
    ouvinte,
    artista,
    artista_exibicao,
    ouvido_utc,
    recebido_utc,
    publicado_utc
from filtradas
qualify row_number() over (
    partition by ouvinte, ouvido_utc, chave_gravacao
    order by publicado_utc, recebido_utc, artista_exibicao
) = 1
