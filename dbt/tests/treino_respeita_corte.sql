{{ config(severity='error') }}

select ouvinte, artista, ouvido_utc, recebido_utc, publicado_utc
from {{ ref('escutas_treino') }}
where ouvido_utc < timestamp '{{ var("inicio_treino_utc") }}'
   or ouvido_utc >= timestamp '{{ var("inicio_validacao_utc") }}'
   or recebido_utc is null
   or recebido_utc >= timestamp '{{ var("inicio_validacao_utc") }}'
   or publicado_utc is null
   or publicado_utc >= timestamp '{{ var("limite_publicacao_treino_utc") }}'
