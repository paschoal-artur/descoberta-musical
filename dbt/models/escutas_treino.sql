select
    ouvinte,
    lower(nfc_normalize(trim(artista))) as artista,
    ouvido_utc,
    publicado_utc
from read_parquet('{{ env_var("ESCUTAS_PARQUET") | replace("'", "''") }}')
where ouvido_utc >= timestamp '{{ var("inicio_treino_utc") }}'
  and ouvido_utc < timestamp '{{ var("inicio_validacao_utc") }}'
  and publicado_utc < timestamp '{{ var("inicio_validacao_utc") }}'
  and nullif(trim(artista), '') is not null
